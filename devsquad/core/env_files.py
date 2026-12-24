# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Secrets in .env files: kept out of the throwaway copy and out of captured test output.

A generated test can read any file in the copy, and what a failing test prints goes to the model and into the
saved task. So the copy gets the same settings with each secret value replaced, and real values are blanked out
of the output. A value counts as secret when its name says so, when it's a password or key inside a URL, or when
it looks random. That's a rule of thumb: a short secret under a harmless name is missed.
"""

import os
import pathlib
import re
from typing import Dict, Iterable, List, Tuple

PLACEHOLDER = "devsquad-placeholder"
EXAMPLES = ("example", "sample", "template", "dist")
SECRET_NAMES = ("KEY", "SECRET", "TOKEN", "PASS", "PWD", "CREDENTIAL", "PRIVATE", "AUTH", "DSN", "WEBHOOK", "SALT", "SIGNING", "CERT")
PLAIN = {"true", "false", "yes", "no", "on", "off", "null", "none"}
# Local-development passwords that are also ordinary words: replaced in the copy, but not blanked out of the output
COMMON = {"postgres", "password", "changeme", "localhost", "development", "production"}
_SETTING = re.compile(r"""^([ \t]*(?:export[ \t]+)?([A-Za-z_][\w.-]*)[ \t]*=[ \t]*)("(?:\\.|[^"\\])*"|'[^']*'|`[^`]*`|[^\n]*)""", re.MULTILINE)
# What can be secret inside a link: user:PASSWORD@host, ?api_key=VALUE, and a long random piece of the path
_IN_URL = [re.compile(p, re.IGNORECASE) for p in (
    r"(://[^/\s:@]*:)([^/\s@]+)(?=@)",
    r"([?&][\w-]*(?:key|token|secret|sig|password)[\w-]*=)([^&#\s]+)",
    r"(/)((?=[\w-]*[a-z])(?=[\w-]*\d)[\w-]{20,})(?=[/?#]|$)")]
_RANDOM = re.compile(r"(?=[^\s]*[A-Za-z])(?=[^\s]*\d)[\w+/=.-]{20,}")


def is_env_file(name: str) -> bool:
    n = name.lower()
    return ((n == ".envrc" or n == ".env" or n.startswith(".env.") or n.endswith(".env"))
            and not any(part in EXAMPLES for part in n.split(".")))


def use_real_values() -> bool:
    """DEVSQUAD_REAL_ENV=1: the copy gets the real .env files, for projects whose tests need them."""
    return os.getenv("DEVSQUAD_REAL_ENV", "").strip().lower() in ("1", "true", "yes", "on")


def hide(text: str) -> Tuple[str, Dict[str, str]]:
    """The same settings with secret values replaced, and the values that were: {value: name}."""
    found: Dict[str, str] = {}

    def swap(match: "re.Match") -> str:
        start, name, raw = match.groups()
        quote = raw[0] if raw[:1] in ("'", '"', "`") and raw[-1:] == raw[:1] and len(raw) > 1 else ""
        value = raw[1:-1] if quote else re.split(r"\s#", raw, maxsplit=1)[0].strip()
        if not value or value.lower() in PLAIN:
            return match.group(0)
        if "://" in value and not any(w in name.upper() for w in SECRET_NAMES):
            def part(m: "re.Match") -> str:
                if m.group(2) != PLACEHOLDER:
                    found.setdefault(m.group(2), name)
                return m.group(1) + PLACEHOLDER
            for pattern in _IN_URL:
                value = pattern.sub(part, value)
            return start + quote + value + quote
        if any(w in name.upper() for w in SECRET_NAMES) or _RANDOM.fullmatch(value):
            found.setdefault(value, name)
            return start + quote + PLACEHOLDER + quote
        return match.group(0)

    return _SETTING.sub(swap, text), found


def read(path: pathlib.Path) -> str:
    return path.read_bytes().decode("utf-8", "surrogateescape")


def secrets_in(paths: Iterable[pathlib.Path]) -> Dict[str, str]:
    """{value: name} for every secret in these files. Files that can't be read are skipped."""
    out: Dict[str, str] = {}
    for path in paths:
        try:
            for value, name in hide(read(path))[1].items():
                out.setdefault(value, name)
        except OSError:
            continue
    return out


def at_root(root: pathlib.Path) -> List[pathlib.Path]:
    try:
        return sorted(p for p in root.iterdir() if is_env_file(p.name) and p.is_file())
    except OSError:
        return []


def mask(text: str, secrets: Dict[str, str]) -> str:
    """`text` with each secret value replaced by [hidden: NAME]. Values under 8 characters and common words are left:
    blanking them would garble ordinary output."""
    pieces: Dict[str, str] = {}
    for value, name in secrets.items():
        for line in value.splitlines():   # a key printed over several lines
            line = line.strip()
            if len(line) >= 8 and line.lower() not in COMMON and not line.startswith("-----"):
                pieces.setdefault(line, name)
    for piece in sorted(pieces, key=len, reverse=True):
        text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(piece)}(?![A-Za-z0-9])", f"[hidden: {pieces[piece]}]", text)
    return text
