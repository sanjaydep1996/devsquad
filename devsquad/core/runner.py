# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Subprocess test runner: safely executes test suites and extracts failure diagnostics."""

import contextlib
import os
import pathlib
import re
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import env_files, lock
from .command_guard import CommandGuard


SECRET_MARKERS = ("KEY", "SECRET", "TOKEN", "PASSWORD", "CREDENTIAL")
# Logins that work without a secret in the variable itself: an SSH agent, a cloud profile, a cluster
LOGIN_PREFIXES = ("AWS_", "AZURE_", "GOOGLE_", "CLOUDSDK_", "SSH_")
LOGIN_NAMES = {"KUBECONFIG", "DOCKER_CONFIG", "GNUPGHOME"}
HARMLESS = {"AWS_REGION", "AWS_DEFAULT_REGION"}


def scrubbed_environ() -> dict:
    """os.environ without credentials, SSH agents or cloud logins, so generated test code can't use them."""
    def hidden(name: str) -> bool:
        n = name.upper()
        if n.startswith(("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_", "GIT_CONFIG_PARAMETERS")):   # may hold a login, and half of them stop git altogether
            return True
        return n not in HARMLESS and (any(m in n for m in SECRET_MARKERS) or n.startswith(LOGIN_PREFIXES) or n in LOGIN_NAMES)
    return {k: v for k, v in os.environ.items() if not hidden(k)}


NOT_RUN = (124, 126, 127, 5)   # timed out, blocked by the command guard, command not found, no tests collected
# Not "collected 0 items": pytest prints that before a collection error, which is a real red
# (the new test imports code that doesn't exist yet).
NOTHING_RAN = ("NO TESTS RAN", "no tests ran")
# What test tools say, in a line of their own, about tests that aren't there or that were skipped, some with exit code 0 and some with 1
NO_TESTS = re.compile(r"""^[^\S\n]* (?:
      (?:\#|ℹ)\ (?:tests\ 0\b | (?:skipped|todo)\ [1-9])                                         # node
    | No\ tests?(?:\ files?)?\ found,\ exiting\ with | Tests:?\s.*\b[1-9]\d*\ (?:skipped|todo)\b   # jest, vitest
    | Error:\ No\ test\ files\ found | 0\ passing\b                                               # mocha
    | \?\s+\S+\s+\[no\ test\ files\] | ok\s+\S+\s.*\[no\ tests\ to\ run\] | ---\ SKIP:             # go, the last one only with -v
    | running\ 0\ tests\b | test\ result:\ ok\..*\b[1-9]\d*\ ignored\b                              # cargo
    | (?:=+\ )?(?:\d+\ [a-z]+,\ )*[1-9]\d*\ skipped\b.*\ in\ [\d.]+s\b | every\ test\ skipped         # pytest, and unittest: see below
    | (?:npm\ (?:ERR!|error)|×)\ missing\ script:\ "?test\b | error\ Command\ "test"\ not\ found     # npm and pnpm, yarn
    | "?Error:\ no\ test\ specified                                                              # what npm writes into a new project
    )""", re.MULTILINE | re.VERBOSE | re.IGNORECASE)
# Such lines also stand beside tests that passed or failed: one package of many has none, some were skipped, or another tool ran them.
# A test that fails as it was expected to is one that ran
SOME_TESTS = re.compile(r"""^[^\S\n]* (?:
      (?:\#|ℹ)\ (?:pass|fail|cancelled)\s+[1-9]
    | Tests:?\s.*\b[1-9]\d*\ (?:passed|failed)\b                                                # jest, vitest
    | (?:=+\ )?(?:\d+\ [a-z]+,\ )*[1-9]\d*\ (?:(?:subtests\ )?(?:passed|failed)|xfailed|xpassed|errors?|passing|failing)\b    # pytest, mocha
    | ok\s+\S+\s+(?:[\d.]+s|\(cached\))(?!.*\[no\ tests\ to\ run\]) | (?:---\ )?FAIL\b | ---\ PASS:
    | test\ result:.*\b[1-9]\d*\ (?:passed|failed)\b | error:\ test\ failed\b                      # cargo, the last one also when a test took the program down
    | Ran\ [1-9]\d*\ tests?\b
    )""", re.MULTILINE | re.VERBOSE)
COLOURS = re.compile(r"\x1b\[[0-9;]*m")
# unittest counts skipped tests as tests that ran, but not the ones of a class that was skipped as a whole. So the numbers alone don't say whether one passed:
# the row of dots above them does, or the word ok
UNITTEST_SKIPS = re.compile(r"^Ran (\d+) tests? in .*\n\s*^OK \(skipped=(\d+)\)", re.MULTILINE)
UNITTEST_PASS = re.compile(r"^[.s]*\.[.s]*$|\.\.\. ok$", re.MULTILINE)


def ran_nothing(result: "TestRunResult") -> bool:
    """True when not a single test passed or failed: there was none, or every one was skipped. Python 3.10 and 3.11 report 'Ran 0 tests ... OK'
    with exit code 0, so an empty run would otherwise count as a pass."""
    out = COLOURS.sub("", result.output or "")
    if result.exit_code in NOT_RUN or any(m in out for m in NOTHING_RAN) or re.search(r"^Ran 0 tests\b", out, re.MULTILINE):
        return True
    if not UNITTEST_PASS.search(out):
        out = UNITTEST_SKIPS.sub(lambda m: "every test skipped" if int(m[2]) >= int(m[1]) else m[0], out)
    if re.search(r"^=== RUN ", out, re.MULTILINE):      # go says "ok" also when every test was skipped, but with -v it names each one
        out = re.sub(r"^ok\s.*", "", out, flags=re.MULTILINE)
    return NO_TESTS.search(out) is not None and SOME_TESTS.search(out) is None


def green(result: "TestRunResult") -> bool:
    """A pass needs evidence: exit code 0 and at least one test that actually ran."""
    return result.passed and not ran_nothing(result)


# What programs say when the lock refuses them
REFUSED = re.compile(r"Permission ?(denied|Error)|Operation not permitted|EACCES|EPERM|Network is unreachable|ENETUNREACH|EAI_AGAIN|name resolution|Could not resolve host|nodename nor servname")
LOCK_HINT = ("Test runs are locked in: they can't write outside the copy or open connections to others. "
             "If that's what failed here, the test has to do without it.")


def lock_in_use() -> lock.Lock:
    """The lock for test runs on this computer, with what the person has opened."""
    held = lock.probe()
    return held._replace(network="open") if held.kind and os.environ.get("DEVSQUAD_TEST_NETWORK") == "1" else held


@dataclass
class TestRunResult:
    passed: bool
    exit_code: int
    duration_s: float
    command: str
    output: str
    failure_summary: Optional[str] = None
    hit_lock: bool = False      # it failed, and it looks like the lock refused something


class SandboxRunner:
    """Executes local test harnesses with timeouts and structured diagnosis."""

    def __init__(self, root: Optional[pathlib.Path] = None, timeout_s: float = 60.0, guard: Optional[CommandGuard] = None,
                 env: Optional[dict] = None, secrets: Optional[Dict[str, str]] = None, writable: Optional[List[str]] = None):
        self.root = (root or pathlib.Path.cwd()).resolve()
        self.timeout_s = timeout_s
        # Commands are checked against the project's guard; a sandbox copy passes the real project's guard
        self.guard = guard or CommandGuard(self.root)
        self.env = env or {}
        self.secrets = secrets
        self.writable = writable    # lock the run in: these are the only folders it may write in

    def run_tests(self, command: Optional[List[str]] = None) -> TestRunResult:
        """Runs the test suite and captures output, with the project's .env secrets blanked out of it."""
        result = self._run(command)
        secrets = self.secrets if self.secrets is not None else env_files.secrets_in(env_files.at_root(self.root))
        result.output = env_files.mask(result.output, secrets)
        if result.failure_summary:
            result.failure_summary = env_files.mask(result.failure_summary, secrets)
        return result

    def _run(self, command: Optional[List[str]]) -> TestRunResult:
        cmd = command or ["pytest", "-v"]
        cmd_str = " ".join(cmd)
        start = time.time()
        verdict = self.guard.enforce(cmd, "test run")
        if not verdict.allowed:
            msg = (f"Not run: blocked by the command guard ({verdict.rule}). {verdict.reason} "
                   "Allow this exact command in Tools → Command guard if you trust it.")
            return TestRunResult(passed=False, exit_code=126, duration_s=0.0, command=cmd_str, output=msg, failure_summary=msg)

        try:
            proc = self._start(cmd, {**scrubbed_environ(), **self.env})
            duration = time.time() - start
            passed = (proc.returncode == 0)
            output = proc.stdout or ""
            failure_summary = None if passed else self._extract_failure_summary(output)

            return TestRunResult(
                passed=passed,
                exit_code=proc.returncode,
                duration_s=round(duration, 3),
                command=cmd_str,
                output=output,
                failure_summary=failure_summary,
            )

        except FileNotFoundError as e:
            # The test runner isn't installed: that's "not run", never a failing test. Counting it as a
            # failure made a missing pytest look like the red half of a proven change.
            msg = (f"Not run: '{cmd[0]}' isn't installed or isn't on PATH ({e}). "
                   "Install it, or tell DevSquad which test command to use.")
            return TestRunResult(passed=False, exit_code=127, duration_s=round(time.time() - start, 3),
                                 command=cmd_str, output=msg, failure_summary=msg)
        except subprocess.TimeoutExpired as e:
            duration = time.time() - start
            return TestRunResult(
                passed=False,
                exit_code=124,
                duration_s=round(duration, 3),
                command=cmd_str,
                output=f"Test run timed out after {self.timeout_s}s.\n{e.stdout or ''}",
                failure_summary=f"TimeoutExpired: Test execution took longer than {self.timeout_s} seconds.",
            )
        except Exception as e:
            duration = time.time() - start
            return TestRunResult(
                passed=False,
                exit_code=1,
                duration_s=round(duration, 3),
                command=cmd_str,
                output=f"Subprocess execution error: {e}",
                failure_summary=str(e),
            )

    def _start(self, cmd: List[str], env: Dict[str, str]) -> subprocess.CompletedProcess:
        held = lock_in_use() if self.writable is not None else lock.Lock("", "open")
        if not held.kind:
            return subprocess.run(cmd, cwd=str(self.root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=self.timeout_s, env=env)
        if not os.path.dirname(cmd[0]) and not shutil.which(cmd[0], path=env.get("PATH")):
            raise FileNotFoundError(f"{cmd[0]} not found")
        extra = [p for p in os.environ.get("DEVSQUAD_TEST_WRITES", "").split(os.pathsep) if p and os.path.isdir(p)]
        # A session of its own: no way back to your terminal, and whatever it leaves running is stopped with it
        proc = subprocess.Popen(lock.wrap(cmd, [*self.writable, *extra], held), cwd=str(self.root), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, env=env, start_new_session=True)

        def stop() -> None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)
        try:
            out, _ = proc.communicate(timeout=self.timeout_s)
        except subprocess.TimeoutExpired:
            stop()
            out, _ = proc.communicate()
            raise subprocess.TimeoutExpired(cmd, self.timeout_s, output=out) from None
        finally:
            stop()
            proc.wait()
        return subprocess.CompletedProcess(cmd, proc.returncode, out)

    @staticmethod
    def _extract_failure_summary(output: str) -> str:
        """Extracts key traceback or failure summary from test output."""
        lines = output.splitlines()
        failures = []
        capture = False

        for line in lines:
            if "FAILURES" in line or "ERRORS" in line or "AssertionError" in line or "FAILED" in line:
                capture = True
            if capture:
                failures.append(line)
                if len(failures) > 25:
                    failures.append("... [truncated diagnostics]")
                    break

        if not failures:
            # Fallback to the last 15 lines of output
            failures = lines[-15:]

        return "\n".join(failures).strip()
