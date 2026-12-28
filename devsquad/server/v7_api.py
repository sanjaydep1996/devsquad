# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The v0.7 "Nexus" routes under /api/v7/, shared by the standard server and the FastAPI server.

Both servers refuse requests from other sites (Host and Origin checks) before they get here, so this
module only routes and validates. It returns (HTTP status, JSON body).
"""

import pathlib
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..core import dependency_guard, show, synthetic_data, uae_data_guard
from ..core.notifications import EVENTS, Notifier
from ..core.speech_standup import build_standup

PREFIX = "/api/v7/"
Result = Tuple[int, Any]
MAX_SCHEMA = 200_000
MAX_TEXT = 500_000


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


class V7Api:
    def __init__(self, root: pathlib.Path, desktop_runner: Optional[Callable[[List[str]], Any]] = None, **services: Any):
        self.root = pathlib.Path(root)
        self.services = services
        self.notifier = Notifier(self.root, desktop_runner=desktop_runner)

    def handle(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Result:
        payload = payload if isinstance(payload, dict) else {}
        route = path[len(PREFIX):].strip("/") if path.startswith(PREFIX) else path.strip("/")
        try:
            return self._route(method, route, payload)
        except ValueError as e:
            return 400, {"ok": False, "error": str(e)}

    def _route(self, method: str, route: str, p: Dict[str, Any]) -> Result:
        if route == "swarm/runs" and method == "GET":
            return 200, {"runs": show.runs(self.root), "now": time.time()}   # the page's own clock stands still while a computer sleeps
        if route.startswith("swarm/runs/") and method == "GET":
            story = show.story(self.root, route[len("swarm/runs/"):])
            return (200, story) if story else (404, {"ok": False, "error": "No recorded run with that id."})

        if route == "standup" and method == "GET":
            return 200, build_standup(self.root)

        if route == "data/generate" and method == "POST":
            schema = str(p.get("schema") or "")
            if len(schema) > MAX_SCHEMA:
                raise ValueError("That schema is too large (200 KB at most).")
            tables = synthetic_data.parse_schema(schema)
            if not tables:
                raise ValueError("No tables found. Paste SQL CREATE TABLE statements or Pydantic / dataclass models.")
            rows, seed, fuzz = _int(p.get("rows"), 10, 1, synthetic_data.MAX_ROWS), _int(p.get("seed"), 42, 0, 2**31), bool(p.get("fuzz"))
            data = synthetic_data.generate(tables, rows=rows, seed=seed)
            if fuzz:
                for t in tables:
                    data[t["name"]] = data[t["name"]] + synthetic_data.fuzz_rows(t, seed)
            out = {"ok": True, "tables": tables, "data": data, "sql": synthetic_data.to_sql(tables, data)}
            if p.get("save"):
                out["files"] = synthetic_data.write(self.root, schema, rows=rows, seed=seed, fuzz=fuzz)["files"]
            return 200, out

        if route == "notify" and method == "GET":
            return 200, {"config": self.notifier.public_config(), "events": EVENTS, "history": self.notifier.history(20)}
        if route == "notify" and method == "POST":
            return 200, {"ok": True, "config": self.notifier.save(p)}
        if route == "notify/test" and method == "POST":
            if not self.notifier.configured():
                raise ValueError("Add a channel first: a Slack, Discord or Telegram webhook, or desktop notifications.")
            return 200, {"ok": True, "sent": self.notifier.send("test", "DevSquad test notification", "Notifications are working.", force=True)}

        if route == "deps" and method == "GET":
            return 200, dependency_guard.check(self.root)
        if route == "sbom" and method == "GET":
            return 200, dependency_guard.sbom(self.root)
        if route == "sbom/save" and method == "POST":
            path = dependency_guard.write_sbom(self.root)
            return 200, {"ok": True, "file": path.relative_to(self.root).as_posix()}

        if route == "uae/scan" and method == "GET":
            return 200, uae_data_guard.scan_tree(self.root)
        if route == "uae/scan" and method == "POST":
            text = str(p.get("text") or "")
            if len(text) > MAX_TEXT:
                raise ValueError("That text is too large (500 KB at most).")
            return 200, uae_data_guard.summarize(uae_data_guard.scan_text(text, str(p.get("file") or "pasted text")))
        return 404, {"ok": False, "error": "Not found"}
