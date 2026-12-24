# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Command guard: stops risky shell commands before DevSquad runs them.

Every project command DevSquad runs (test commands, the flaky test chamber, git bisect) is checked
first. Commands that can destroy work or the machine, or send code out of it (rm -rf, git reset --hard,
git push, publishing, deploying, curl | sh, sudo, ...) are refused and logged in .devsquad/guard/blocked.jsonl. You can allow an
exact command once you've looked at it; allowed commands are kept in .devsquad/guard/allowed.json.

Commands are read the way a shell reads them: split on ; && || | and checked one by one, and
`sh -c '...'` and npm's test scripts are looked inside, so `echo rm -rf` is fine but `npm test`
whose pretest script wipes a folder is not.
"""

import json
import os
import pathlib
import re
import shlex
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Union

from .safe_io import write_text

Command = Union[str, Sequence[str]]
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
WRAPPERS = {"env", "command", "nohup", "time", "nice", "exec"}
INTERPRETERS = ("python", "node", "ruby", "perl", "php")
# Tools that run another command: the word that starts it, and their options that take a value
RUNNERS = {"uv": "run", "poetry": "run", "pipenv": "run", "conda": "run", "npx": "", "xargs": ""}
RUNNER_VALUES = {"--with", "-p", "--python", "--group", "--extra", "-n", "--name", "--directory", "--project", "--package",
                 "-I", "-L", "-P", "-d", "-s", "-E"}
PUBLISHERS = {"npm", "yarn", "pnpm", "bun", "cargo", "poetry", "uv", "flit", "hatch", "pdm"}
DEPLOYS = {"kubectl": {"apply", "create", "delete", "replace", "patch", "scale", "drain", "rollout"},
           "helm": {"install", "upgrade", "uninstall", "delete", "rollback"},
           "terraform": {"apply", "destroy"}, "tofu": {"apply", "destroy"}, "pulumi": {"up", "destroy"},
           "serverless": {"deploy", "remove"}, "sls": {"deploy", "remove"}}
GH_WRITES = {("release", "create"), ("release", "upload"), ("release", "delete"), ("pr", "merge"), ("repo", "delete")}
REASONS = {
    "rm-rf": "Deletes files recursively without asking.",
    "git-reset-hard": "Throws away uncommitted work.",
    "git-clean": "Deletes untracked files for good.",
    "git-force-push": "Overwrites history on the remote.",
    "git-discard": "Discards changes in your working copy.",
    "git-branch-delete": "Force-deletes a branch, even unmerged work.",
    "pipe-to-shell": "Runs a script straight from the internet.",
    "sudo": "Runs with administrator rights.",
    "disk": "Writes to a disk device directly.",
    "chmod-777": "Makes files writable by everyone.",
    "find-delete": "Deletes every file a search matches.",
    "fork-bomb": "Starts processes until the machine stops responding.",
    "power": "Shuts down or restarts the computer.",
    "publish": "Publishes a package, image or release for others to use.",
    "git-push": "Sends commits or branches to a remote, or deletes them there.",
    "git-remote": "Changes where this repository sends its code.",
    "deploy": "Changes a live server, cluster or cloud account.",
    "xargs-rm": "Deletes every file listed by another command.",
    "unreadable": "The command can't be read safely.",
}


@dataclass
class Verdict:
    allowed: bool
    command: str
    rule: str = ""
    reason: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {"allowed": self.allowed, "command": self.command, "rule": self.rule, "reason": self.reason}


def normalize(command: Command) -> str:
    return command.strip() if isinstance(command, str) else shlex.join([str(a) for a in command])


def _segments(text: str) -> List[List[str]]:
    """Splits shell text into commands; a '|' segment is marked by a leading '|' token."""
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|")
    lex.whitespace_split = True
    segs: List[List[str]] = [[]]
    for tok in lex:
        if tok and set(tok) <= set(";&|"):
            segs.append(["|"] if tok == "|" else [])
        else:
            segs[-1].append(tok)
    return [s for s in segs if s and s != ["|"]]


def _short_flags(args: List[str]) -> str:
    return "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))


class CommandGuard:
    def __init__(self, root: pathlib.Path):
        self.root = pathlib.Path(root)
        self.folder = self.root / ".devsquad" / "guard"

    # ----- what you've allowed -----
    def allowed(self) -> List[str]:
        try:
            data = json.loads((self.folder / "allowed.json").read_text(encoding="utf-8"))
            return [str(c) for c in data] if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save_allowed(self, commands: List[str]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        write_text(self.folder / "allowed.json", json.dumps(sorted(set(commands)), indent=2))

    def allow(self, command: Command) -> str:
        text = normalize(command)
        if not text:
            raise ValueError("Give the exact command to allow.")
        self._save_allowed(self.allowed() + [text])
        return text

    def forget(self, command: Command) -> None:
        text = normalize(command)
        self._save_allowed([c for c in self.allowed() if c != text])

    def blocked(self, limit: int = 50) -> List[Dict[str, Any]]:
        try:
            lines = (self.folder / "blocked.jsonl").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in lines[-limit:]:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    # ----- checking -----
    def check(self, command: Command) -> Verdict:
        text = normalize(command)
        if text in self.allowed():
            return Verdict(True, text)
        try:
            if isinstance(command, str):
                hit = self._check_text(command)
            else:
                hit = self._check_argv([str(a) for a in command], piped_from=None)
        except ValueError:
            hit = ("unreadable", REASONS["unreadable"])
        if hit:
            return Verdict(False, text, hit[0], hit[1])
        return Verdict(True, text)

    def enforce(self, command: Command, where: str) -> Verdict:
        """Checks a command DevSquad is about to run and logs it if it's refused."""
        v = self.check(command)
        if not v.allowed:
            self.folder.mkdir(parents=True, exist_ok=True)
            entry = {"time": time.time(), "where": where, **v.as_dict()}
            with open(self.folder / "blocked.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        return v

    def _check_text(self, text: str, depth: int = 0):
        if re.search(r":\s*\(\s*\)\s*\{", text):
            return "fork-bomb", REASONS["fork-bomb"]
        prev: Optional[List[str]] = None
        for seg in _segments(text):
            piped = seg[0] == "|"
            argv = seg[1:] if piped else seg
            hit = self._check_argv(argv, piped_from=prev if piped else None, depth=depth)
            if hit:
                return hit
            prev = argv
        return None

    def _check_argv(self, argv: List[str], piped_from: Optional[List[str]], depth: int = 0):
        while argv and (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", argv[0]) or os.path.basename(argv[0]) in WRAPPERS):
            argv = argv[1:]
        if not argv:
            return None
        prog, args = os.path.basename(argv[0]), argv[1:]
        from_web = bool(piped_from) and os.path.basename(piped_from[0]) in ("curl", "wget")
        if from_web and (prog in SHELLS or (prog in ("sudo", "doas") and args and os.path.basename(args[0]) in SHELLS)):
            return "pipe-to-shell", REASONS["pipe-to-shell"]
        # `curl ... | python3` runs the page as code; `| python3 -m json.tool` or `| python3 parse.py` only reads it
        if from_web and prog.startswith(INTERPRETERS) and (not args or args[0] == "-"):
            return "pipe-to-shell", REASONS["pipe-to-shell"]
        if prog in ("sudo", "doas", "su"):
            return "sudo", REASONS["sudo"]
        if prog in SHELLS:
            if "-c" in args and args.index("-c") + 1 < len(args) and depth < 3:
                return self._check_text(args[args.index("-c") + 1], depth + 1)
            return None
        flags = _short_flags(args)
        if prog in RUNNERS and depth < 3 and (not RUNNERS[prog] or args[:1] == [RUNNERS[prog]]):
            inner = args[1:] if RUNNERS[prog] else args
            while inner and inner[0].startswith("-"):
                inner = inner[2:] if inner[0] in RUNNER_VALUES else inner[1:]
            if prog == "xargs" and inner and os.path.basename(inner[0]) == "rm":
                return "xargs-rm", REASONS["xargs-rm"]
            return self._check_argv(inner, piped_from=None, depth=depth + 1)
        if prog == "rm":
            recursive = "r" in flags.lower() or "--recursive" in args
            force = "f" in flags or "--force" in args
            if recursive and force:
                return "rm-rf", REASONS["rm-rf"]
        if prog == "git":
            return self._check_git(args)
        if prog == "dd" and any(a.startswith("of=/dev/") for a in args):
            return "disk", REASONS["disk"]
        if prog.startswith("mkfs") or prog in ("diskutil", "fdisk") and any(a in ("eraseDisk", "eraseVolume") for a in args):
            return "disk", REASONS["disk"]
        if prog == "chmod" and "777" in args and ("R" in flags or "--recursive" in args or "/" in args):
            return "chmod-777", REASONS["chmod-777"]
        if prog == "find" and ("-delete" in args or any(a == "-exec" and i + 1 < len(args) and os.path.basename(args[i + 1]) == "rm" for i, a in enumerate(args))):
            return "find-delete", REASONS["find-delete"]
        if prog in ("shutdown", "reboot", "halt", "poweroff"):
            return "power", REASONS["power"]
        words = [a for a in args if not a.startswith("-")]
        if self._publishes(prog, args, words):
            return "publish", REASONS["publish"]
        if any(w in DEPLOYS.get(prog, ()) for w in words[:3]):
            return "deploy", REASONS["deploy"]
        if prog in ("npm", "yarn", "pnpm") and args and (args[0] in ("test", "t") or args[:2] == ["run", "test"]) and depth < 3:
            return self._check_scripts(depth)
        return None

    @staticmethod
    def _publishes(prog: str, args: List[str], words: List[str]) -> bool:
        if prog in PUBLISHERS and words[:1] == ["publish"]:
            return True
        if (prog, *words[:1]) in (("twine", "upload"), ("gem", "push")) or (prog == "gh" and tuple(words[:2]) in GH_WRITES):
            return True
        if prog in ("docker", "podman"):
            return "push" in words[:2] or "--push" in args
        if prog in ("mvn", "mvnw"):
            return any(w == "deploy" or w.startswith(("deploy:", "release:")) for w in words)
        if prog in ("gradle", "gradlew"):
            tasks = [w.rsplit(":", 1)[-1] for w in words]
            return any(t.startswith("publish") and t != "publishToMavenLocal" for t in tasks)
        return False

    def _check_git(self, args: List[str]):
        i = 0
        while i < len(args) and args[i].startswith("-"):
            i += 2 if args[i] in ("-C", "-c") else 1
        if i >= len(args):
            return None
        sub, rest = args[i], args[i + 1:]
        flags = _short_flags(rest)
        if sub == "reset" and "--hard" in rest:
            return "git-reset-hard", REASONS["git-reset-hard"]
        if sub == "clean" and ("f" in flags or "--force" in rest):
            return "git-clean", REASONS["git-clean"]
        if sub == "push" and ("f" in flags or any(a.startswith("--force") for a in rest) or any(a.startswith("+") for a in rest)):
            return "git-force-push", REASONS["git-force-push"]
        if sub == "push":
            return "git-push", REASONS["git-push"]
        if sub == "remote" and rest[:1] and rest[0] in ("add", "set-url"):
            return "git-remote", REASONS["git-remote"]
        if sub == "checkout" and ("f" in flags or "--force" in rest or ("--" in rest and "." in rest[rest.index("--"):])):
            return "git-discard", REASONS["git-discard"]
        if sub == "restore" and "." in rest:
            return "git-discard", REASONS["git-discard"]
        if sub == "branch" and ("D" in flags or ("d" in flags and "--force" in rest)):
            return "git-branch-delete", REASONS["git-branch-delete"]
        return None

    def _check_scripts(self, depth: int):
        try:
            scripts = json.loads((self.root / "package.json").read_text(encoding="utf-8")).get("scripts", {})
        except (OSError, ValueError, AttributeError):
            return None
        for name in ("pretest", "test", "posttest"):
            script = scripts.get(name) if isinstance(scripts, dict) else None
            if isinstance(script, str):
                try:
                    hit = self._check_text(script, depth + 1)
                except ValueError:
                    hit = ("unreadable", REASONS["unreadable"])
                if hit:
                    return hit[0], f"{hit[1]} (in the package.json \"{name}\" script: {script[:120]})"
        return None
