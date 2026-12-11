# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""UAE data guard: finds UAE personal and financial identifiers in code before they ship.

UAE teams handle Emirates IDs, IBANs, mobile numbers and VAT registration numbers every day, and the
UAE's Personal Data Protection Law (Federal Decree-Law No. 45 of 2021) expects them to be protected.
This scanner looks for those identifiers in source files and in staged diffs, so a real customer's
Emirates ID in a seed file, or an IBAN written to a log, is caught in review instead of in production.

Matches are checked, not just pattern-matched: an Emirates ID must pass its Luhn check digit and an
IBAN must pass ISO 13616 mod-97, so order numbers and timestamps that merely look similar are
ignored. Reports never repeat the value they found: they show its kind, where it is, and a masked
tail. This is a review aid that points at likely problems; it isn't legal advice or a compliance
certificate.
"""

import os
import pathlib
import re
from typing import Any, Dict, Iterable, List, Optional

LAW = "UAE PDPL (Federal Decree-Law No. 45 of 2021)"
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", ".devsquad",
             "vendor", ".mypy_cache", ".pytest_cache", ".tox", "target", ".idea", ".next", "coverage"}
MAX_BYTES = 1_000_000

EMIRATES_ID = re.compile(r"(?<![\w-])784-?\d{4}-?\d{7}-?\d(?![\w-])")
IBAN = re.compile(r"(?<![A-Za-z0-9])AE\d{2}(?: ?\d){19}(?![A-Za-z0-9])", re.IGNORECASE)
MOBILE = re.compile(r"(?<![\w+])(?:\+971|00971|0)[ -]?5[024568][ -]?\d{3}[ -]?\d{4}(?!\d)")
TRN = re.compile(r"(?<!\d)100\d{12}(?!\d)")
LOG_CALL = re.compile(r"\b(log(?:ger)?\.\w+|logging\.\w+|console\.(log|info|warn|error|debug)|print\(|printf|System\.out|"
                      r"log\.(info|debug|warn|error)|LOG\.\w+|puts\b|fmt\.Print)", re.IGNORECASE)

HINTS = {
    "emirates_id": "An Emirates ID is personal data. Load test IDs from fixtures made by `devsquad testdata`, and never commit a real one.",
    "iban": "A UAE IBAN identifies a person's bank account. Mask it (keep the last 4) anywhere it is stored, shown or logged.",
    "uae_mobile": "A UAE mobile number is personal data. Use clearly fake numbers in code and tests.",
    "trn": "A Tax Registration Number identifies a business or person for VAT. Keep real ones out of source code.",
}


def luhn_digit(digits: str) -> int:
    """The check digit that makes `digits` + it pass the Luhn check."""
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 0:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return (10 - total % 10) % 10


def valid_emirates_id(value: str) -> bool:
    digits = re.sub(r"\D", "", value or "")
    return len(digits) == 15 and digits.startswith("784") and luhn_digit(digits[:-1]) == int(digits[-1])


def make_emirates_id(year: int, serial: int) -> str:
    """A correctly formed, made-up Emirates ID for tests: 784-YYYY-NNNNNNN-C."""
    body = f"784{int(year):04d}{int(serial) % 10_000_000:07d}"
    return f"784-{body[3:7]}-{body[7:14]}-{luhn_digit(body)}"


def _iban_number(text: str) -> int:
    return int("".join(str(int(c, 36)) for c in text))


def valid_iban(value: str) -> bool:
    s = re.sub(r"\s", "", value or "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", s) or (s.startswith("AE") and len(s) != 23):
        return False
    return _iban_number(s[4:] + s[:4]) % 97 == 1


def make_iban(bank: str, account: str) -> str:
    """A correctly formed, made-up UAE IBAN for tests: AE + check digits + 3-digit bank + 16-digit account."""
    bban = f"{int(bank) % 1000:03d}{int(account) % 10**16:016d}"
    check = 98 - _iban_number(bban + "AE00") % 97
    return f"AE{check:02d}{bban}"


def valid_trn(value: str) -> bool:
    return bool(re.fullmatch(r"100\d{12}", re.sub(r"\D", "", value or "")))


def mask(value: str, keep: int = 3) -> str:
    v = value.strip()
    return "•" * max(len(v) - keep, 4) + v[-keep:]


def scan_text(text: str, file: str = "") -> List[Dict[str, Any]]:
    """Every checked UAE identifier in `text`, with its line and a masked tail (never the value)."""
    out: List[Dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        logged = bool(LOG_CALL.search(line))
        hits = []
        for m in EMIRATES_ID.finditer(line):
            if valid_emirates_id(m.group()):
                hits.append(("emirates_id", m))
        for m in IBAN.finditer(line):
            if valid_iban(m.group()):
                hits.append(("iban", m))
        for m in MOBILE.finditer(line):
            hits.append(("uae_mobile", m))
        for m in TRN.finditer(line):
            if "trn" in line.lower() or "tax" in line.lower() or "vat" in line.lower():
                hits.append(("trn", m))
        for kind, m in sorted(hits, key=lambda h: h[1].start()):
            out.append({"kind": kind, "file": file, "line": lineno, "column": m.start() + 1,
                        "masked": mask(m.group()), "severity": "high" if logged else "medium",
                        "logged": logged, "hint": HINTS[kind]})
    return out


def _files(root: pathlib.Path) -> Iterable[pathlib.Path]:
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            yield pathlib.Path(folder) / name


def _read_text(path: pathlib.Path) -> Optional[str]:
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:4096]:
        return None                       # a binary file
    return raw.decode("utf-8", errors="replace")


def summarize(findings: List[Dict[str, Any]]) -> Dict[str, Any]:
    counts: Dict[str, int] = {}
    for f in findings:
        counts[f["kind"]] = counts.get(f["kind"], 0) + 1
    high = sum(1 for f in findings if f["severity"] == "high")
    if not findings:
        summary = "No UAE personal or financial identifiers found."
    else:
        parts = ", ".join(f"{n} {k.replace('_', ' ')}{'s' if n > 1 else ''}" for k, n in counts.items())
        summary = f"Found {parts}" + (f"; {high} written to a log or printed." if high else ".")
    return {"ok": not findings, "counts": counts, "high": high, "summary": summary, "law": LAW, "findings": findings}


def scan_tree(root: pathlib.Path) -> Dict[str, Any]:
    """Scans a project's own source files (not its dependencies, builds or binaries)."""
    root = pathlib.Path(root)
    findings: List[Dict[str, Any]] = []
    scanned = 0
    for path in _files(root):
        text = _read_text(path)
        if text is None:
            continue
        scanned += 1
        findings.extend(scan_text(text, path.relative_to(root).as_posix()))
    report = summarize(findings)
    report["files_scanned"] = scanned
    return report


def scan_diffs(diffs: Iterable[Any]) -> Dict[str, Any]:
    """Scans the new content of staged changes, so review shows what a change would add."""
    findings: List[Dict[str, Any]] = []
    for d in diffs:
        if getattr(d, "is_deleted", False):
            continue
        findings.extend(scan_text(getattr(d, "modified_content", "") or "", getattr(d, "file_path", "")))
    return summarize(findings)
