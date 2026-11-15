# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Fix my failing test: find which code file a failing test points at.

Files named in the traceback come first (the deepest project file that isn't a test). If the
traceback only names test files, the modules those tests import are the suspects. Files outside the
project (the standard library, installed packages) are never suspects.
"""

import pathlib
import re
from typing import List

TRACE = [
    re.compile(r'File "([^"]+)", line \d+'),                 # Python
    re.compile(r"^\s*([\w./-]+\.(?:py|js|ts|go|rb)):\d+", re.M),  # pytest short form, go, ruby
    re.compile(r"\(([^()\s]+\.(?:js|jsx|ts|tsx)):\d+:\d+\)"),  # Node stack frames
    re.compile(r"at [\w.$<>]+\(([\w./-]+\.java):\d+\)"),       # Java (file name only)
]
SKIP = ("site-packages", "node_modules", "/lib/python", ".venv", "/venv/")


def is_test(rel: str) -> bool:
    name = pathlib.PurePosixPath(rel).name
    return bool(re.search(r"(^|/)(tests?|__tests__|spec)/", rel) or name.startswith("test_") or re.search(r"(_test|\.test|\.spec)\.\w+$", name))


def _project_file(root: pathlib.Path, raw: str) -> str:
    if any(s in raw for s in SKIP):
        return ""
    p = pathlib.Path(raw)
    p = p if p.is_absolute() else root / p
    try:
        p = p.resolve()
        rel = p.relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        return ""
    return rel if p.is_file() else ""


def _imports(root: pathlib.Path, test_rel: str) -> List[str]:
    try:
        text = (root / test_rel).read_text(encoding="utf-8")
    except OSError:
        return []
    found = []
    for mod in re.findall(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", text, re.M):
        name = (mod[0] or mod[1]).replace(".", "/")
        for cand in (f"{name}.py", f"{name}/__init__.py", f"src/{name}.py"):
            if (root / cand).is_file():
                found.append(cand)
                break
    for mod in re.findall(r"""(?:require\(|from\s+)['"](\.{1,2}/[^'"]+)['"]""", text):
        base = (pathlib.PurePosixPath(test_rel).parent / mod).as_posix()
        for ext in ("", ".js", ".ts", ".jsx", ".tsx", "/index.js", "/index.ts"):
            rel = _project_file(root, base + ext)
            if rel:
                found.append(rel)
                break
    return found


def suspects(root: pathlib.Path, output: str) -> List[str]:
    """Project code files the failure points at, most likely first."""
    files: List[str] = []
    for pattern in TRACE:
        for raw in pattern.findall(output or ""):
            rel = _project_file(root, raw)
            if rel and rel not in files:
                files.append(rel)
    code = [f for f in files if not is_test(f)]
    if code:
        return list(reversed(code))          # the deepest frame is the most likely culprit
    out: List[str] = []
    for t in [f for f in files if is_test(f)]:
        for f in _imports(root, t):
            if not is_test(f) and f not in out:
                out.append(f)
    return out
