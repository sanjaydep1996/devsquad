# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The DevSquad Swarm page under /swarm/, shared by the standard server and the FastAPI server: its files and its own headers."""

import pathlib
import re
from typing import Tuple

WEB = pathlib.Path(__file__).resolve().parent.parent / "web" / "swarm"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".webp": "image/webp",
         ".jpg": "image/jpeg", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8"}
# Only these names are answered. The list is made from the folder once, so no clever path leads out of it
FILES = {p.relative_to(WEB).as_posix(): p for p in WEB.rglob("*") if p.is_file() and p.suffix in TYPES}
# Stricter than the Studio's: nothing from the internet. Only the Studio itself may show the page in a frame
HEADERS = (
    ("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; "
                                "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"),
    ("X-Frame-Options", "SAMEORIGIN"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("Cache-Control", "no-cache"),
)
# The page and its news. Both servers also refuse to read these for another website, not only to change things
_OWN_ONLY = re.compile(r"/(swarm|api/v7/+swarm)(/|$)")


def is_swarm(path: str) -> bool:
    return bool(_OWN_ONLY.match(path))


def page(path: str) -> Tuple[int, bytes, str]:
    """(status, body, content type) for a path under /swarm/."""
    name = (path[len("/swarm/"):] or "index.html") if path.startswith("/swarm/") else ""
    found = FILES.get(name)
    if found is None:
        return 404, b"Not found", "text/plain; charset=utf-8"
    body = found.read_bytes()
    if name == "index.html":
        body = body.replace(b"<body ", b"<body data-own ", 1)   # DevSquad is behind the page, so it may ask for runs
    return 200, body, TYPES[found.suffix]
