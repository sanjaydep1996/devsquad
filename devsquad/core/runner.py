# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Subprocess test runner: safely executes test suites and extracts failure diagnostics."""

import os
import pathlib
import re
import subprocess
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import env_files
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
        return n not in HARMLESS and (any(m in n for m in SECRET_MARKERS) or n.startswith(LOGIN_PREFIXES) or n in LOGIN_NAMES)
    return {k: v for k, v in os.environ.items() if not hidden(k)}


NOT_RUN = (124, 126, 127, 5)   # timed out, blocked by the command guard, command not found, no tests collected
# Not "collected 0 items": pytest prints that before a collection error, which is a real red
# (the new test imports code that doesn't exist yet).
NOTHING_RAN = ("NO TESTS RAN", "no tests ran")


def ran_nothing(result: "TestRunResult") -> bool:
    """True when the run didn't execute a single test. Python 3.10 and 3.11 report 'Ran 0 tests ... OK'
    with exit code 0, so an empty run would otherwise count as a pass."""
    out = result.output or ""
    return (result.exit_code in NOT_RUN or any(m in out for m in NOTHING_RAN)
            or re.search(r"^Ran 0 tests\b", out, re.MULTILINE) is not None)


def green(result: "TestRunResult") -> bool:
    """A pass needs evidence: exit code 0 and at least one test that actually ran."""
    return result.passed and not ran_nothing(result)



@dataclass
class TestRunResult:
    passed: bool
    exit_code: int
    duration_s: float
    command: str
    output: str
    failure_summary: Optional[str] = None


class SandboxRunner:
    """Executes local test harnesses with timeouts and structured diagnosis."""

    def __init__(self, root: Optional[pathlib.Path] = None, timeout_s: float = 60.0, guard: Optional[CommandGuard] = None,
                 env: Optional[dict] = None, secrets: Optional[Dict[str, str]] = None):
        self.root = (root or pathlib.Path.cwd()).resolve()
        self.timeout_s = timeout_s
        # Commands are checked against the project's guard; a sandbox copy passes the real project's guard
        self.guard = guard or CommandGuard(self.root)
        self.env = env or {}
        self.secrets = secrets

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
            proc = subprocess.run(
                cmd,
                cwd=str(self.root),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=self.timeout_s,
                env={**scrubbed_environ(), **self.env},
            )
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
