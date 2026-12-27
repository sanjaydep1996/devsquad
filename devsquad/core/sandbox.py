# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Sandbox: a throwaway copy of the project where staged code is written and tests are run.

What a test writes inside the copy never reaches your project. Dependency folders (node_modules, virtual
environments) are copied too, so tests find their packages and can't change the real ones; without room for a
copy they are linked, and `changed_dependencies` says if a real one changed. Secret values in .env files are
replaced with placeholders. Git history and DevSquad's own state are left out. The copy is deleted when the run ends.

Runs are locked in where the computer can do it (see `lock`): they write only in the copy and reach nobody. They can
still read your files. On Windows, and on Linux older than 5.13, nothing holds them, and the run's log says so.
"""

import contextlib
import math
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

from . import env_files
from .command_guard import CommandGuard
from .lock import Lock
from .runner import LOCK_HINT, REFUSED, SandboxRunner, TestRunResult, lock_in_use

DEPENDENCIES = {"node_modules", ".venv", "venv", "env", "vendor"}
CACHES = {"__pycache__", ".cache", ".vite"}   # tools write these in the real folders all the time
SPARE = 500 * 1024 * 1024                      # disk space a copy must leave free
SKIP = {".git", ".devsquad", "__pycache__", ".pytest_cache", ".mypy_cache", ".tox", ".idea", "dist", "build", "target", ".gradle"}


def time_limit() -> float:
    """How long a test run may take, in seconds: DEVSQUAD_TEST_TIMEOUT, or two minutes."""
    try:
        seconds = float(os.getenv("DEVSQUAD_TEST_TIMEOUT", ""))
    except ValueError:
        return 120.0
    return seconds if math.isfinite(seconds) and seconds > 0 else 120.0


def copy_folder(src: pathlib.Path, dst: pathlib.Path) -> None:
    """Copies a dependency folder, keeping the links inside it. The system's cp is many times faster than Python,
    and makes instant clones where the disk can (macOS, Btrfs, XFS)."""
    cp = {"darwin": ["cp", "-cRp"], "linux": ["cp", "-a", "--reflink=auto"]}.get(sys.platform)
    if cp and shutil.which("cp"):
        if subprocess.run([*cp, str(src), str(dst)], capture_output=True).returncode == 0:
            return
        shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst, symlinks=True)


def snapshot(folder: pathlib.Path) -> Dict[str, Tuple[int, int]]:
    """Size and modification time of every file in a dependency folder, leaving out tools' caches."""
    out = {}
    for where, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in CACHES]
        for name in files:
            path = os.path.join(where, name)
            try:
                info = os.lstat(path)
            except OSError:
                continue
            out[pathlib.Path(path).relative_to(folder).as_posix()] = (info.st_size, info.st_mtime_ns)
    return out


class Sandbox:
    def __init__(self, root: pathlib.Path, timeout_s: Optional[float] = None):
        self.root = pathlib.Path(root).resolve()
        self.timeout_s = timeout_s or time_limit()
        self.path: Optional[pathlib.Path] = None
        self._tmp: Optional[str] = None
        self._short: Optional[str] = None
        self._before: Dict[str, Dict[str, Tuple[int, int]]] = {}
        self.secrets: Dict[str, str] = {}      # {value: name}, blanked out of what the tests print
        self.hidden_env: List[str] = []        # .env files whose secrets were replaced in the copy

    def __enter__(self) -> "Sandbox":
        self._tmp = tempfile.mkdtemp(prefix="devsquad-sandbox-")
        self.path = pathlib.Path(self._tmp) / self.root.name

        real_env = env_files.use_real_values()

        def ignore(folder: str, names: List[str]) -> List[str]:
            return [n for n in names if n in SKIP or n in DEPENDENCIES
                    or (env_files.is_env_file(n) and not (real_env and os.path.isfile(os.path.join(folder, n))))]

        shutil.copytree(self.root, self.path, ignore=ignore, symlinks=True)
        for folder, dirs, files in os.walk(self.root):
            for name in [d for d in dirs if d in DEPENDENCIES]:
                self._bring(pathlib.Path(folder) / name)
            dirs[:] = [d for d in dirs if d not in SKIP and d not in DEPENDENCIES]   # never walk into dependencies
            for name in files:
                if env_files.is_env_file(name):
                    self._bring_env(pathlib.Path(folder) / name, real_env)
        return self

    def _bring(self, dep: pathlib.Path) -> None:
        """Copies a dependency folder into the sandbox, or links it when there's no room for a copy."""
        rel, real = dep.relative_to(self.root), dep.resolve()
        target = self.path / rel
        if not target.parent.exists() or target.exists():
            return
        self._before[rel.as_posix()] = before = snapshot(real)
        try:
            if shutil.disk_usage(target.parent).free < sum(size for size, _ in before.values()) + SPARE:
                raise OSError("not enough room for a copy")
            copy_folder(real, target)
        except OSError:
            shutil.rmtree(target, ignore_errors=True)
            target.symlink_to(real, target_is_directory=True)

    def _bring_env(self, path: pathlib.Path, real_env: bool) -> None:
        """Puts a .env file in the sandbox with its secret values replaced, and remembers them for `run`."""
        if not path.is_file():   # a dead link, or a pipe from a password manager that would block
            return
        try:
            text, secrets = env_files.hide(env_files.read(path))
        except OSError:
            return
        self.secrets = {**secrets, **self.secrets}
        rel = path.relative_to(self.root)
        if real_env:
            if (self.path / rel).is_symlink():              # never a way back to the real file
                (self.path / rel).unlink()
                (self.path / rel).write_bytes(path.read_bytes())
            return
        (self.path / rel).write_bytes(text.encode("utf-8", "surrogateescape"))
        if secrets:
            self.hidden_env.append(rel.as_posix())

    def changed_dependencies(self) -> List[str]:
        """Files in the project's real dependency folders that changed, appeared or went since the run started."""
        out = []
        for rel, before in self._before.items():
            after = snapshot((self.root / rel).resolve())
            out += [f"{rel}/{f}" for f in sorted(before.keys() | after.keys()) if before.get(f) != after.get(f)]
        return out

    def __exit__(self, *exc) -> None:
        for folder in (self._tmp, self._short):
            if folder:
                shutil.rmtree(folder, ignore_errors=True)

    def write(self, rel: str, content: str) -> None:
        target = (self.path / rel).resolve()
        if not target.is_relative_to(self.path.resolve()) or not rel.strip():
            raise ValueError(f"Refusing a file outside the project: {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def remove(self, rel: str) -> None:
        target = (self.path / rel).resolve()
        if target.is_relative_to(self.path.resolve()) and target.is_file():
            target.unlink()

    def run(self, command: List[str]) -> TestRunResult:
        # The real project's guard decides, so what you've allowed there applies here too
        # No compiled-module caches: Python checks them by modification time in whole seconds plus size, so a
        # fix the same length as the code it replaces, written in the same second, would run the old code
        temp = self._temp_folder()
        env = {"PYTHONDONTWRITEBYTECODE": "1", **{name: str(temp) for name in ("TMPDIR", "TEMP", "TMP")}}
        # Test runs can't reach your signing key, so commits that tests make are never signed
        for i, name in enumerate(("commit.gpgsign", "tag.gpgsign")):
            env.update({"GIT_CONFIG_COUNT": str(i + 1), f"GIT_CONFIG_KEY_{i}": name, f"GIT_CONFIG_VALUE_{i}": "false"})
        if self.lock.kind:
            env["GOCACHE"] = str(temp / "go-build")         # Go can't run tests without a cache it may write in
        result = SandboxRunner(self.path, timeout_s=self.timeout_s, guard=CommandGuard(self.root), env=env, secrets=self.secrets,
                               writable=[self._tmp, str(temp)]).run_tests(command)
        if result.exit_code == 124:
            result.failure_summary = f"{result.failure_summary} If your tests need longer, set DEVSQUAD_TEST_TIMEOUT to more seconds."
        if self.lock.kind and not result.passed and REFUSED.search(result.output or ""):
            result.hit_lock = True
            result.failure_summary = f"{result.failure_summary or ''}\n{LOCK_HINT}".strip()
        return result

    def _temp_folder(self) -> pathlib.Path:
        """The run's own temporary folder, gone with the copy. The path of a socket file may have about 100
        characters, and a Mac's temporary folder is so long that a folder in the copy would leave no room."""
        temp = pathlib.Path(self._tmp) / "tmp"
        if len(str(temp)) > 70 and os.path.isdir("/tmp"):
            with contextlib.suppress(OSError):              # refused when DevSquad itself runs inside a locked test run
                self._short = self._short or tempfile.mkdtemp(prefix="ds-", dir="/tmp")
                return pathlib.Path(self._short)
        temp.mkdir(exist_ok=True)
        return temp

    @property
    def lock(self) -> Lock:
        return lock_in_use()
