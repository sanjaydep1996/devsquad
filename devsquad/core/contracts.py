# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Contract drift guard: does every API call the frontend makes still exist on the backend?

The backend side is read from an OpenAPI file (JSON) and from route code in FastAPI, Flask, Django,
Express and Spring. The frontend side is read from fetch, axios and HttpClient calls with a literal
path. Paths are compared after normalising parameters, so /users/{id}, /users/:id, /users/<int:pk>
and `/users/${id}` are the same endpoint.

It compares methods and paths, not request or response fields. No AI is involved, so the same code
always gives the same answer.
"""

import difflib
import json
import os
import pathlib
import re
from typing import Any, Dict, Iterable, List, Optional

BACKEND_EXT = (".py", ".js", ".ts", ".mjs", ".cjs", ".java", ".kt")
FRONTEND_EXT = (".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".mjs")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", ".devsquad", "dist", "build", "target", ".next", "coverage", ".gradle"}
METHODS = ("get", "post", "put", "patch", "delete")
MAX_BYTES, MAX_FILES = 400_000, 4000


def normalize(raw: str) -> str:
    """One shape for a path on both sides: no host or query, parameters as {}."""
    p = (raw or "").strip()
    p = re.sub(r"^[a-z]+://[^/]+", "", p)                     # http://host:port
    p = p.split("?")[0].split("#")[0]
    p = re.sub(r"\$\{[^}]*\}", "{}", p)                         # ${id}
    p = re.sub(r"\{[^}/]*\}", "{}", p)                          # {id}
    p = re.sub(r"<[^>/]*>", "{}", p)                            # <int:pk>
    p = re.sub(r"(?<=/):[A-Za-z_]\w*", "{}", p)                 # :id
    p = re.sub(r"(?<=/)(\d+|[0-9a-f]{8}-[0-9a-f-]{27,})(?=/|$)", "{}", p)   # /users/42, /users/<uuid>
    p = re.sub(r"/+", "/", p)
    if p.startswith("{}/"):                                     # ${API_BASE}/users
        p = p[2:]
    if not p.startswith("/"):
        p = "/" + p
    return p.rstrip("/") or "/"


def read_tree(root: pathlib.Path, overlay: Optional[Dict[str, str]] = None, ext: Iterable[str] = BACKEND_EXT + FRONTEND_EXT + (".json",)) -> Dict[str, str]:
    """Source files by relative path; `overlay` (relative path -> text) stands in for staged changes."""
    root = pathlib.Path(root)
    ext = tuple(ext)
    files: Dict[str, str] = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for n in names:
            if not n.endswith(ext) or (n.endswith(".json") and not re.match(r"(openapi|swagger)", n, re.I)):
                continue
            path = pathlib.Path(folder) / n
            try:
                if path.stat().st_size <= MAX_BYTES:
                    files[path.relative_to(root).as_posix()] = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if len(files) >= MAX_FILES:
                break
    files.update(overlay or {})
    return files


def _line(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _ep(method: str, path: str, file: str, line: int, source: str) -> Dict[str, Any]:
    return {"method": method.upper(), "path": normalize(path), "raw": path, "file": file, "line": line, "source": source}


def backend_endpoints(files: Dict[str, str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for name, text in files.items():
        if name.endswith(".json"):
            try:
                spec = json.loads(text)
            except ValueError:
                continue
            for path, ops in (spec.get("paths") or {}).items() if isinstance(spec, dict) else []:
                for m in (ops or {}):
                    if m.lower() in METHODS:
                        out.append(_ep(m, path, name, 1, "openapi"))
            continue
        if name.endswith(".py"):
            prefixes = dict(re.findall(r"(\w+)\s*=\s*(?:APIRouter|Blueprint)\([^)]*?(?:prefix|url_prefix)\s*=\s*['\"]([^'\"]+)['\"]", text))
            for m in re.finditer(r"@(\w+)\.(get|post|put|patch|delete)\(\s*['\"]([^'\"]*)['\"]", text):
                out.append(_ep(m.group(2), prefixes.get(m.group(1), "") + m.group(3), name, _line(text, m.start()), "fastapi/flask"))
            for m in re.finditer(r"@(\w+)\.route\(\s*['\"]([^'\"]*)['\"]([^)]*)\)", text):
                methods = re.findall(r"['\"](GET|POST|PUT|PATCH|DELETE)['\"]", m.group(3), re.I) or ["GET"]
                for meth in methods:
                    out.append(_ep(meth, prefixes.get(m.group(1), "") + m.group(2), name, _line(text, m.start()), "flask"))
            for m in re.finditer(r"\b(?:re_)?path\(\s*r?['\"]\^?([^'\"]*?)\$?['\"]\s*,", text):
                if "urlpatterns" in text:
                    out.append(_ep("ANY", "/" + m.group(1), name, _line(text, m.start()), "django"))
        elif name.endswith((".js", ".ts", ".mjs", ".cjs")):
            for m in re.finditer(r"\b(app|router|r|api|server|\w+Router)\.(get|post|put|patch|delete)\(\s*['\"`](/[^'\"`]*)['\"`]", text):
                out.append(_ep(m.group(2), m.group(3), name, _line(text, m.start()), "express"))
        elif name.endswith((".java", ".kt")):
            cls = re.search(r"@RequestMapping\(\s*(?:value\s*=\s*|path\s*=\s*)?\"([^\"]*)\"[^)]*\)\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:public\s+)?(?:class|interface)", text)
            prefix = cls.group(1) if cls else ""
            for m in re.finditer(r"@(Get|Post|Put|Patch|Delete)Mapping(?:\(\s*(?:value\s*=\s*|path\s*=\s*)?(?:\{\s*)?\"([^\"]*)\"[^)]*\)|\(\s*\)|(?=\s))", text):
                out.append(_ep(m.group(1), prefix + (m.group(2) or ""), name, _line(text, m.start()), "spring"))
            for m in re.finditer(r"@RequestMapping\(([^)]*)\)\s*(?:public|private|protected|[\w<>]+\s+\w+\()", text):
                path = re.search(r"\"([^\"]*)\"", m.group(1))
                meth = re.search(r"RequestMethod\.(\w+)", m.group(1))
                out.append(_ep(meth.group(1) if meth else "ANY", prefix + (path.group(1) if path else ""), name, _line(text, m.start()), "spring"))
    return out


def frontend_calls(files: Dict[str, str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    def lit(n: int) -> str:   # a quoted path; n is the number of the quote's group, for the back-reference
        return r"(['\"`])((?:https?://[^'\"`/]+)?(?:\$\{[^}]*\})?/[^'\"`]*)\%d(\s*\+)?" % n
    for name, text in files.items():
        if not name.endswith(FRONTEND_EXT):
            continue
        for m in re.finditer(r"\bfetch\(\s*" + lit(1), text):
            window = text[m.end():m.end() + 300]
            meth = re.match(r"[^)]*?method\s*:\s*['\"](\w+)['\"]", window, re.S)
            path = m.group(2) + ("/{}" if m.group(3) else "")
            out.append({"method": (meth.group(1) if meth else "GET").upper(), "path": normalize(path), "raw": m.group(2), "file": name, "line": _line(text, m.start()), "via": "fetch"})
        for m in re.finditer(r"\b(axios|api|client|http|request|instance|\$http|this\.http)\.(get|post|put|patch|delete)\s*(?:<[^>()]*>)?\(\s*" + lit(3), text):
            path = m.group(4) + ("/{}" if m.group(5) else "")
            out.append({"method": m.group(2).upper(), "path": normalize(path), "raw": m.group(4), "file": name, "line": _line(text, m.start()), "via": m.group(1)})
    return out


def _same(a: str, b: str) -> bool:
    sa, sb = a.strip("/").split("/"), b.strip("/").split("/")
    return len(sa) == len(sb) and all(x == y or "{}" in (x, y) for x, y in zip(sa, sb))


def _matches(call_path: str, ep_path: str) -> bool:
    # A backend route may be mounted under a prefix we can't see (include_router, app.use): allow a suffix match
    if _same(call_path, ep_path):
        return True
    sa, sb = call_path.strip("/").split("/"), ep_path.strip("/").split("/")
    return len(sb) >= 2 and len(sa) > len(sb) and _same("/".join(sa[-len(sb):]), ep_path)


def check(endpoints: List[Dict[str, Any]], calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    findings, matched = [], 0
    paths = sorted({e["path"] for e in endpoints})
    for c in calls:
        same_path = [e for e in endpoints if _matches(c["path"], e["path"])]
        if any(e["method"] in (c["method"], "ANY") for e in same_path):
            matched += 1
            continue
        where = f"{c['file']}:{c['line']}"
        if same_path:
            have = ", ".join(sorted({e["method"] for e in same_path}))
            findings.append({"kind": "method", "severity": "high", "call": c,
                             "message": f"{where} sends {c['method']} {c['path']}, but the backend only accepts {have} there."})
        else:
            near = difflib.get_close_matches(c["path"], paths, n=1, cutoff=0.6)
            findings.append({"kind": "missing", "severity": "high", "call": c, "suggestion": near[0] if near else "",
                             "message": f"{where} calls {c['method']} {c['path']}, but no backend endpoint has that path"
                                        + (f" (closest: {near[0]})." if near else ".")})
    return {"endpoints": len(endpoints), "calls": len(calls), "matched": matched, "findings": findings,
            "summary": (f"{len(calls)} frontend call(s) checked against {len(endpoints)} endpoint(s): {matched} match"
                        + (f", {len(findings)} drifted." if findings else ". No drift."))}


def drift(before: List[Dict[str, Any]], after: List[Dict[str, Any]], calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """What a backend change removes or adds, and which frontend calls it would break."""
    key = lambda e: (e["method"], e["path"])
    after_keys, before_keys = {key(e) for e in after}, {key(e) for e in before}
    removed = [e for e in before if key(e) not in after_keys]
    added = [e for e in after if key(e) not in before_keys]
    breaking = []
    for e in removed:
        users = [c for c in calls if c["method"] in (e["method"],) or e["method"] == "ANY"]
        users = [c for c in users if _matches(c["path"], e["path"])
                 and not any(_matches(c["path"], a["path"]) and a["method"] in (c["method"], "ANY") for a in after)]
        if users:
            where = ", ".join(f"{c['file']}:{c['line']}" for c in users[:3])
            breaking.append({"endpoint": e, "callers": users,
                             "message": f"This change removes {e['method']} {e['path']}, which {where} still call(s)."})
    return {"removed": removed, "added": added, "breaking": breaking,
            "summary": (f"Breaks {len(breaking)} frontend call(s)." if breaking else "No frontend call breaks.")
                       + (f" Removes {len(removed)} and adds {len(added)} endpoint(s)." if removed or added else "")}
