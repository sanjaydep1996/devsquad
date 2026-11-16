# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Dependency guard: license conflicts and a CycloneDX software bill of materials (SBOM).

It reads your Python (requirements*.txt, pyproject.toml) and npm (package.json) dependencies, finds
each one's license from what is installed locally (site-packages metadata, node_modules), and sorts
licenses into families: permissive (MIT, Apache, BSD…), weak copyleft (LGPL, MPL…) and strong
copyleft (GPL, AGPL…). A strong-copyleft dependency inside a permissive project is flagged, because
shipping it can oblige you to release your own code under the same license.

The SBOM is CycloneDX 1.5 JSON, the format banks, regulators and enterprise customers increasingly
ask suppliers for. Everything is read locally: no package registry is contacted. This points at
likely license problems; it isn't legal advice.
"""

import json
import pathlib
import re
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

try:
    from importlib import metadata as _md
except ImportError:  # pragma: no cover
    _md = None

PERMISSIVE = ("mit", "apache", "bsd", "isc", "unlicense", "zlib", "0bsd", "wtfpl", "cc0", "python-2.0", "psf",
              "artistic", "boost", "bsl-1.0", "x11", "postgresql", "public domain", "ncsa", "upl",
              "python software foundation", "historical permission")
WEAK = ("lgpl", "lesser general public", "library general public", "mpl", "mozilla public", "epl", "eclipse public",
        "cddl", "cpl", "osl", "ms-rl")
STRONG = ("agpl", "affero", "gpl", "general public license", "sspl", "server side public", "eupl", "cc-by-sa", "rpl")
REQ_LINE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:(==|>=|~=|<=|>|<|!=)\s*([^\s;,#]+))?")
SPDX_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]*$")


def classify(license: str) -> str:
    low = (license or "").strip().lower()
    if not low or low in ("unknown", "none", "unlicensed", "see license"):
        return "unknown"
    if any(w in low for w in WEAK):
        return "weak-copyleft"
    if any(w in low for w in STRONG):
        return "strong-copyleft"
    if any(w in low for w in PERMISSIVE):
        return "permissive"
    return "unknown"


def _license_from_text(text: str) -> str:
    head = text[:600].lower()
    for needle, name in (("mit license", "MIT"), ("permission is hereby granted, free of charge", "MIT"),
                         ("apache license", "Apache-2.0"), ("gnu affero", "AGPL-3.0"), ("gnu lesser", "LGPL-3.0"),
                         ("gnu general public license", "GPL-3.0"), ("mozilla public license", "MPL-2.0"),
                         ("redistribution and use in source and binary forms", "BSD-3-Clause"), ("isc license", "ISC"),
                         ("unlicense", "Unlicense")):
        if needle in head:
            return name
    return ""


def _read_json(path: pathlib.Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _npm_license(meta: Dict[str, Any]) -> str:
    lic = meta.get("license")
    if isinstance(lic, dict):
        lic = lic.get("type")
    if not lic and isinstance(meta.get("licenses"), list) and meta["licenses"]:
        first = meta["licenses"][0]
        lic = first.get("type") if isinstance(first, dict) else first
    return str(lic or "")


def _pyproject(root: pathlib.Path) -> Tuple[str, str, str, List[str]]:
    try:
        text = (root / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        return "", "", "", []
    name = re.search(r'(?m)^name\s*=\s*"([^"]+)"', text)
    version = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    lic = re.search(r'(?m)^license\s*=\s*(?:\{\s*text\s*=\s*)?"([^"]+)"', text)
    deps_block = re.search(r"(?ms)^dependencies\s*=\s*\[(.*?)\]", text)
    deps = re.findall(r'"([^"]+)"', deps_block.group(1)) if deps_block else []
    return (name.group(1) if name else "", version.group(1) if version else "", lic.group(1) if lic else "", deps)


def _python_license(name: str) -> Tuple[str, str]:
    """(installed version, license) from local site-packages metadata, or ("", "") if it isn't installed."""
    if _md is None:
        return "", ""
    try:
        meta = _md.metadata(name)
        version = _md.version(name)
    except Exception:          # not installed here: report it with an unknown license instead of failing
        return "", ""
    lic = meta.get("License-Expression") or ""
    raw = (meta.get("License") or "").strip()
    if not lic and raw and len(raw) < 80 and "\n" not in raw:
        lic = raw
    if not lic:
        for c in meta.get_all("Classifier") or []:
            if c.startswith("License :: OSI Approved :: "):
                lic = c.split("::")[-1].strip()
                break
    return version, lic


def project_info(root: pathlib.Path) -> Dict[str, str]:
    root = pathlib.Path(root)
    pkg = _read_json(root / "package.json")
    py_name, py_version, py_license, _ = _pyproject(root)
    lic = ""
    for f in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"):
        try:
            lic = _license_from_text((root / f).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if lic:
            break
    lic = lic or _npm_license(pkg) or py_license
    return {"name": pkg.get("name") or py_name or root.name, "version": str(pkg.get("version") or py_version or ""), "license": lic}


def dependencies(root: pathlib.Path) -> List[Dict[str, Any]]:
    root = pathlib.Path(root)
    found: Dict[Tuple[str, str], Dict[str, Any]] = {}
    py_specs: List[str] = []
    for req in sorted(root.glob("requirements*.txt")):
        try:
            py_specs += req.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
    py_specs += _pyproject(root)[3]
    for line in py_specs:
        line = line.split("#")[0].strip()
        if not line or line.startswith(("-", "git+", "http")):
            continue
        m = REQ_LINE.match(line)
        if not m:
            continue
        name = m.group(1)
        installed, lic = _python_license(name)
        version = m.group(3) if m.group(2) == "==" else installed
        found[("pypi", name.lower())] = {"ecosystem": "pypi", "name": name, "version": version or "", "license": lic}
    pkg = _read_json(root / "package.json")
    for section in ("dependencies", "devDependencies", "optionalDependencies"):
        for name, spec in (pkg.get(section) or {}).items():
            meta = _read_json(root / "node_modules" / name / "package.json")
            version = str(meta.get("version") or re.sub(r"^[\^~>=<\s]+", "", str(spec)))
            found[("npm", name)] = {"ecosystem": "npm", "name": name, "version": version, "license": _npm_license(meta),
                                    "dev": section == "devDependencies"}
    out = []
    for dep in found.values():
        dep["family"] = classify(dep["license"])
        dep["purl"] = f"pkg:{dep['ecosystem']}/{dep['name'].lower() if dep['ecosystem'] == 'pypi' else dep['name']}" + (f"@{dep['version']}" if dep["version"] else "")
        out.append(dep)
    return sorted(out, key=lambda d: (d["ecosystem"], d["name"].lower()))


def check(root: pathlib.Path) -> Dict[str, Any]:
    info = project_info(root)
    deps = dependencies(root)
    family = classify(info["license"])
    issues = []
    for d in deps:
        if d["family"] == "strong-copyleft" and family in ("permissive", "unknown", "weak-copyleft"):
            issues.append({"severity": "high", "name": d["name"], "license": d["license"],
                           "message": f"{d['name']} is {d['license']} (strong copyleft). Shipping it in a {info['license'] or 'non-copyleft'} project "
                                      "can require releasing your code under the same license. Replace it or get legal advice."})
        elif d["family"] == "weak-copyleft" and family == "permissive":
            issues.append({"severity": "medium", "name": d["name"], "license": d["license"],
                           "message": f"{d['name']} is {d['license']} (weak copyleft). Fine to use as a library, but changes to it must stay open."})
        elif d["family"] == "unknown":
            issues.append({"severity": "low", "name": d["name"], "license": d["license"] or "not found",
                           "message": f"{d['name']}'s license couldn't be found locally{'' if d['version'] else ' (is it installed?)'}."})
    high = sum(1 for i in issues if i["severity"] == "high")
    counts: Dict[str, int] = {}
    for d in deps:
        counts[d["family"]] = counts.get(d["family"], 0) + 1
    return {"ok": high == 0, "project": info["name"], "project_license": info["license"], "project_family": family,
            "dependencies": deps, "issues": sorted(issues, key=lambda i: ("high", "medium", "low").index(i["severity"])),
            "counts": counts,
            "summary": (f"{len(deps)} dependencies; {high} license conflict{'s' if high != 1 else ''}." if deps else "No dependencies found.")}


def sbom(root: pathlib.Path) -> Dict[str, Any]:
    """A CycloneDX 1.5 JSON SBOM for the project's direct dependencies."""
    from .. import __version__
    info = project_info(root)
    components = []
    for d in dependencies(root):
        lic = d["license"]
        licenses = ([{"license": {"id": lic}}] if SPDX_ID.match(lic) else [{"license": {"name": lic}}]) if lic else []
        comp = {"type": "library", "bom-ref": d["purl"], "name": d["name"], "purl": d["purl"], "licenses": licenses}
        if d["version"]:
            comp["version"] = d["version"]
        if d.get("dev"):
            comp["scope"] = "optional"
        components.append(comp)
    project = {"type": "application", "bom-ref": "project", "name": info["name"]}
    if info["version"]:
        project["version"] = info["version"]
    if info["license"]:
        project["licenses"] = [{"license": {"id": info["license"]}}] if SPDX_ID.match(info["license"]) else [{"license": {"name": info["license"]}}]
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "serialNumber": f"urn:uuid:{uuid.uuid4()}", "version": 1,
            "metadata": {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                         "tools": {"components": [{"type": "application", "name": "DevSquad", "version": __version__}]},
                         "component": project},
            "components": components,
            "dependencies": [{"ref": "project", "dependsOn": [c["bom-ref"] for c in components]}]}


def write_sbom(root: pathlib.Path, out: Optional[pathlib.Path] = None) -> pathlib.Path:
    path = pathlib.Path(out) if out else pathlib.Path(root) / ".devsquad" / "sbom.cdx.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sbom(root), indent=2), encoding="utf-8")
    return path
