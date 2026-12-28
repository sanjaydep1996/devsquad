# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Repository context engine: scans project structure, detects frameworks, test harnesses, and rules."""

import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shutil
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from .sandbox import DEPENDENCIES

IGNORE_PATTERNS = {
    ".git", ".venv", "venv", "node_modules", "dist", "build",
    "__pycache__", ".pytest_cache", ".idea", ".vscode", ".next",
    ".DS_Store", "target", "coverage", ".coverage"
}
PYTHON_TEST = re.compile(r"test_.*\.py|.*_test\.py")
# Where a project says how pytest runs here, beside a pytest.ini
PYTEST_PART = {"pyproject.toml": r"\[tool\.pytest\b", "setup.cfg": r"\[tool:pytest\]", "tox.ini": r"\[(?:tool:)?pytest\]"}


def project_mark(root: pathlib.Path) -> str:
    """Tells an open window whether DevSquad is still in the same project. Two can have the same name, so it's made of the whole path, which it doesn't give away."""
    return hashlib.sha256(os.fsencode(pathlib.Path(root).resolve())).hexdigest()[:12]


@dataclass
class TestRunnerConfig:
    name: str
    command: List[str]
    config_file: Optional[str] = None


@dataclass
class RepoMetadata:
    root: pathlib.Path
    languages: List[str] = field(default_factory=list)
    test_runners: List[TestRunnerConfig] = field(default_factory=list)
    rule_files: List[str] = field(default_factory=list)
    total_files: int = 0
    key_files: List[str] = field(default_factory=list)


class RepoContextEngine:
    """Discovers repository metadata, project conventions, and active test harnesses."""

    def __init__(self, root: Optional[pathlib.Path] = None):
        self.root = (root or pathlib.Path.cwd()).resolve()

    def analyze(self) -> RepoMetadata:
        """Inspects the repository and returns detected languages, test commands, and rules."""
        meta = RepoMetadata(root=self.root)
        extensions: Set[str] = set()
        python_tests = False

        for dirpath, dirnames, filenames in os.walk(self.root):
            # Prune ignored directories
            dirnames[:] = [d for d in dirnames if d not in IGNORE_PATTERNS and not d.startswith(".")]

            rel_dir = pathlib.Path(dirpath).relative_to(self.root)
            depth = len(rel_dir.parts)
            if depth > 5:
                continue

            for f in filenames:
                if f.startswith(".") and f not in (".cursorrules", ".env.example"):
                    continue

                meta.total_files += 1
                python_tests = python_tests or (PYTHON_TEST.fullmatch(f) is not None and not DEPENDENCIES & set(rel_dir.parts))
                ext = pathlib.Path(f).suffix.lower()
                if ext:
                    extensions.add(ext)

                rel_file = (rel_dir / f).as_posix() if str(rel_dir) != "." else f
                if f in ("CLAUDE.md", ".cursorrules", "AGENTS.md", "CONTRIBUTING.md"):
                    meta.rule_files.append(rel_file)
                elif f in ("pyproject.toml", "package.json", "Cargo.toml", "go.mod", "pom.xml", "Makefile"):
                    meta.key_files.append(rel_file)

        # Detect languages
        if any(e in extensions for e in (".py", ".pyw")):
            meta.languages.append("python")
        if any(e in extensions for e in (".ts", ".tsx")):
            meta.languages.append("typescript")
        if any(e in extensions for e in (".js", ".jsx", ".mjs")):
            meta.languages.append("javascript")
        if ".rs" in extensions:
            meta.languages.append("rust")
        if ".go" in extensions:
            meta.languages.append("go")
        if ".java" in extensions:
            meta.languages.append("java")

        # Detect test runners
        self._detect_test_runners(meta, python_tests)
        return meta

    def _has_python_tests(self) -> bool:
        return any(self.root.glob("test_*.py")) or any(self.root.glob("*_test.py"))

    def _pytest_config(self) -> bool:
        """Whether the project says itself that pytest runs its tests."""
        def has(name: str, part: str) -> bool:
            try:
                return re.search(rf"^{part}", (self.root / name).read_text(encoding="utf-8", errors="replace"), re.MULTILINE) is not None
            except OSError:
                return False
        return (self.root / "pytest.ini").exists() or any(has(name, part) for name, part in PYTEST_PART.items())

    def _npm_has_tests(self) -> bool:
        """Whether package.json says how the tests run. Many Python projects have one only for a tool such as prettier, and what npm writes into a new
        project says that nobody has decided yet."""
        try:
            script = json.loads((self.root / "package.json").read_text(encoding="utf-8-sig"))["scripts"]["test"]
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            return False
        return isinstance(script, str) and bool(script.strip()) and "no test specified" not in script

    def _detect_test_runners(self, meta: RepoMetadata, python_tests: bool):
        # Python: pytest / unittest. A folder called test or tests says nothing by itself: other languages have one too
        python = "python" in meta.languages
        pytest_config = self._pytest_config()
        if pytest_config or (self.root / "pyproject.toml").exists() or (python and (self.root / "tests").exists()):
            meta.test_runners.append(TestRunnerConfig(name="pytest", command=["pytest", "-v"]))
        elif python and ((self.root / "test").exists() or self._has_python_tests()):
            # No pytest config: pytest still runs both pytest-style and unittest-style tests, so prefer it when installed
            if importlib.util.find_spec("pytest") is not None:
                meta.test_runners.append(TestRunnerConfig(name="pytest", command=[sys.executable, "-m", "pytest", "-q"]))
            elif shutil.which("pytest"):
                meta.test_runners.append(TestRunnerConfig(name="pytest", command=["pytest", "-q"]))
            else:
                meta.test_runners.append(TestRunnerConfig(name="unittest", command=[sys.executable, "-m", "unittest", "discover"]))

        # Node / JS / TS. Without a test script npm has nothing to run, so it's named only when there's nobody else
        others = python or any((self.root / name).exists() for name in ("Cargo.toml", "go.mod"))
        if (self.root / "package.json").exists() and (self._npm_has_tests() or not others):
            meta.test_runners.append(TestRunnerConfig(name="npm-test", command=["npm", "test"], config_file="package.json"))

        # Rust
        if (self.root / "Cargo.toml").exists():
            meta.test_runners.append(TestRunnerConfig(name="cargo-test", command=["cargo", "test"], config_file="Cargo.toml"))

        # Go
        if (self.root / "go.mod").exists():
            meta.test_runners.append(TestRunnerConfig(name="go-test", command=["go", "test", "./..."], config_file="go.mod"))

        # The first one is used. A script in Python doesn't make it a Python project: without Python tests or a word about pytest, the other language's tests count
        if not (python_tests or pytest_config):
            meta.test_runners.sort(key=lambda runner: runner.name in ("pytest", "unittest"))

    def get_file_tree(self, max_files: int = 120) -> str:
        """Returns a compact visual tree of the repository."""
        lines = []
        count = 0

        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in IGNORE_PATTERNS and not d.startswith(".")]
            rel_dir = pathlib.Path(dirpath).relative_to(self.root)
            depth = len(rel_dir.parts)
            if depth > 3:
                continue

            indent = "  " * depth
            if str(rel_dir) != "." and count < max_files:
                lines.append(f"{indent}📁 {rel_dir.name}/")

            for f in sorted(filenames):
                if f.startswith(".") and f not in (".cursorrules",):
                    continue
                count += 1
                if count <= max_files:
                    lines.append(f"{indent}  📄 {f}")

        if count > max_files:
            lines.append(f"  ... ({count - max_files} more files)")
        return "\n".join(lines)

    def read_rules_context(self) -> str:
        """Loads repository custom rules (CLAUDE.md, .cursorrules) if present."""
        rules = []
        for cand in ("CLAUDE.md", ".cursorrules", "AGENTS.md"):
            p = self.root / cand
            if p.is_file():
                try:
                    content = p.read_text(encoding="utf-8")[:4000]
                    rules.append(f"--- {cand} ---\n{content}\n")
                except Exception:
                    pass
        return "\n".join(rules)
