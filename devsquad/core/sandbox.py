# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Sandbox: a throwaway copy of the project where staged code is written and tests are run.

Your real files are never touched. Big dependency folders (node_modules, virtual environments) are
linked instead of copied, so tests still find their packages; git history and DevSquad's own state
are left out. The copy is deleted when the run ends.
"""

import os
import pathlib
import shutil
import tempfile
from typing import List, Optional

from .command_guard import CommandGuard
from .runner import SandboxRunner, TestRunResult

LINK = {"node_modules", ".venv", "venv", "env", "vendor"}
SKIP = {".git", ".devsquad", "__pycache__", ".pytest_cache", ".mypy_cache", ".tox", ".idea", "dist", "build", "target", ".gradle"}


class Sandbox:
    def __init__(self, root: pathlib.Path, timeout_s: float = 120.0):
        self.root = pathlib.Path(root).resolve()
        self.timeout_s = timeout_s
        self.path: Optional[pathlib.Path] = None
        self._tmp: Optional[str] = None

    def __enter__(self) -> "Sandbox":
        self._tmp = tempfile.mkdtemp(prefix="devsquad-sandbox-")
        self.path = pathlib.Path(self._tmp) / self.root.name

        def ignore(folder: str, names: List[str]) -> List[str]:
            return [n for n in names if n in SKIP or n in LINK]

        shutil.copytree(self.root, self.path, ignore=ignore, symlinks=True)
        for folder, dirs, _ in os.walk(self.root):
            for name in [d for d in dirs if d in LINK]:
                dep = pathlib.Path(folder) / name
                link = self.path / dep.relative_to(self.root)
                if link.parent.exists() and not link.exists():
                    link.symlink_to(dep, target_is_directory=True)
            dirs[:] = [d for d in dirs if d not in SKIP and d not in LINK]   # never walk into dependencies
        return self

    def __exit__(self, *exc) -> None:
        if self._tmp:
            shutil.rmtree(self._tmp, ignore_errors=True)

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
        return SandboxRunner(self.path, timeout_s=self.timeout_s, guard=CommandGuard(self.root),
                             env={"PYTHONDONTWRITEBYTECODE": "1"}).run_tests(command)
