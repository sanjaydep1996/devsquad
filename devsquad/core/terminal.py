# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The studio terminal: a short list of real commands, run on this project.

Every answer comes from a real run (the project's tests through the command guard, git, the blast-radius
analyzer, the security pattern scan). Anything else is refused with a plain message: this terminal is not a
shell, and it never prints a result it didn't get. Both servers and the WebSocket use this one module.
"""

import pathlib
import subprocess
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from .blast_radius import BlastRadiusAnalyzer
from .command_guard import CommandGuard
from .context import RepoContextEngine
from .runner import SandboxRunner, green, ran_nothing
from .security_vault import SecurityVault

CLEAR = "__CLEAR__"   # the page clears its log when it gets this
MAX_LINES = 40        # the tail of long test output; the full run is in the Review Desk and the logs


@dataclass
class TerminalResult:
    command: str
    output: str
    ran: bool                # something actually ran on the project
    ok: Optional[bool]       # True passed, False failed, None nothing to judge (help, refused, not run)

    def as_dict(self) -> Dict[str, object]:
        return {"command": self.command, "output": self.output, "ran": self.ran, "ok": self.ok}


def _tail(text: str, n: int = MAX_LINES) -> str:
    lines = (text or "").rstrip().splitlines()
    return "\n".join((["…"] if len(lines) > n else []) + lines[-n:])


def _tests(root: pathlib.Path) -> TerminalResult:
    runners = RepoContextEngine(root).analyze().test_runners
    if not runners:
        return TerminalResult("test", "Not run: no test runner was found in this project.", False, None)
    res = SandboxRunner(root).run_tests(list(runners[0].command))
    if green(res):
        verdict, ok = f"PASSED: {res.command} (exit 0, {res.duration_s}s)", True
    elif res.exit_code == 126:
        verdict, ok = "NOT RUN: the command guard blocked it.", None
    elif res.exit_code == 127:
        verdict, ok = f"NOT RUN: '{res.command.split()[0]}' isn't installed or isn't on PATH.", None
    elif ran_nothing(res) and res.exit_code != 124:
        verdict, ok = f"NO TESTS RAN: {res.command} found none, or skipped every one, so nothing was checked.", None
    else:
        verdict, ok = f"FAILED: {res.command} (exit {res.exit_code}, {res.duration_s}s)", False
    ran = res.exit_code not in (126, 127)
    return TerminalResult("test", (_tail(res.output) + "\n" if res.output else "") + verdict, ran, ok)


def _git_status(root: pathlib.Path) -> TerminalResult:
    argv = ["git", "status", "--short", "--branch"]
    verdict = CommandGuard(root).enforce(argv, "studio terminal")
    if not verdict.allowed:
        return TerminalResult("git status", f"Not run: blocked by the command guard. {verdict.reason}", False, None)
    try:
        proc = subprocess.run(argv, cwd=str(root), capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as e:
        return TerminalResult("git status", f"Not run: {e}", False, None)
    if proc.returncode != 0:
        return TerminalResult("git status", (proc.stderr or proc.stdout).strip() or f"git exited with {proc.returncode}.", True, False)
    out = proc.stdout.strip()
    if len(out.splitlines()) == 1:   # only the branch line: nothing changed
        out += "\nNothing changed in the working tree."
    return TerminalResult("git status", out, True, None)


def _blast(root: pathlib.Path) -> TerminalResult:
    analyzer = BlastRadiusAnalyzer(root)
    r = analyzer.analyze(analyzer.changed_files())
    lines = [f"Risk: {r['risk_level']} · {r['modified_count']} changed file(s) · {r['affected_callers_count']} file(s) import them"]
    lines += [f"  {link['source']} imports {link['target']}" for link in r.get("links", [])[:10]]
    lines += r.get("notes", [])
    return TerminalResult("blast", "\n".join(lines), bool(r.get("analyzed")), None)


def _audit(root: pathlib.Path) -> TerminalResult:
    rep = SecurityVault(root).scan_repo()
    if rep.status == "NOT_SCANNED":
        return TerminalResult("audit", rep.recommendations[0], False, None)
    lines = [f"{rep.status}: scanned {rep.files_scanned} files. {rep.critical_count} critical, {rep.high_count} high, "
             f"{rep.medium_count} medium, {rep.low_count} low. Score {rep.security_score}/100."]
    for v in rep.vulnerabilities[:8]:
        lines.append(f"  {v['severity']} {v['rule_id']} {v['file_path']}:{v['line_number']} {v['description']}")
    lines.append("A pattern scan, not a penetration test: it can't find logic flaws or anything it has no rule for.")
    return TerminalResult("audit", "\n".join(lines), True, rep.total_vulnerabilities == 0)


def _chaos(root: pathlib.Path) -> TerminalResult:
    return TerminalResult("heal", "Not run here: Chaos Lab is a simulation. Open it from the server rack; it proposes a "
                          "template patch for a simulated fault and runs nothing on your project.", False, None)


COMMANDS: Dict[str, Tuple[Callable[[pathlib.Path], TerminalResult], str]] = {
    "test": (_tests, "run the project's tests (through the command guard)"),
    "git status": (_git_status, "what's changed in the working tree"),
    "blast": (_blast, "which files import the files you changed"),
    "audit": (_audit, "pattern scan for secrets and unsafe code"),
    "heal": (_chaos, "about Chaos Lab (a simulation)"),
}
ALIASES = {"tests": "test", "pytest": "test", "status": "git status", "blast-radius": "blast",
           "security": "audit", "chaos": "heal"}


def help_text() -> str:
    width = max(len(c) for c in COMMANDS)
    rows = [f"  {name.ljust(width)}  {about}" for name, (_, about) in COMMANDS.items()]
    return "\n".join(["This terminal runs these commands on your project, and nothing else:"] + rows
                     + ["  clear".ljust(width + 4) + "clear the screen", "It is not a shell: use your own terminal for anything else."])


def normalise(command: str) -> str:
    cmd = " ".join((command or "").strip().split()).lower()
    if cmd.startswith("devsquad "):
        cmd = cmd[len("devsquad "):]
    if cmd.startswith("python -m pytest") or cmd.startswith("python3 -m pytest"):
        cmd = "test"
    return ALIASES.get(cmd, cmd)


def run_command(root: pathlib.Path, command: str) -> TerminalResult:
    """Runs one terminal command on the project at `root` and returns what really happened."""
    raw = (command or "").strip()
    cmd = normalise(raw)
    if not cmd:
        return TerminalResult("", "", False, None)
    if cmd in ("clear", "cls"):
        return TerminalResult(cmd, CLEAR, False, None)
    if cmd in ("help", "?"):
        return TerminalResult("help", help_text(), False, None)
    if cmd in COMMANDS:
        return COMMANDS[cmd][0](pathlib.Path(root).resolve())
    return TerminalResult(raw, f"Not run: '{raw}' isn't one of this terminal's commands. Type 'help' to see them, "
                          "or use your own terminal.", False, None)


def known_commands() -> List[str]:
    return list(COMMANDS) + list(ALIASES) + ["clear", "help"]
