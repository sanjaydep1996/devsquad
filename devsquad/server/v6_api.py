# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The v0.6 routes under /api/v6/, shared by the standard server and the FastAPI server.

Both servers refuse requests from other sites before they get here, so this module only routes and
validates. It returns (HTTP status, JSON body).
"""

import pathlib
from typing import Any, Callable, Dict, Optional, Tuple

import re
import shlex

from ..core.command_guard import CommandGuard
from ..core.fresh_review import FreshReviewer
from ..core.staging import StagingDeck
from ..core.workspace import Workspace

PREFIX = "/api/v6/"
Result = Tuple[int, Any]


class V6Api:
    def __init__(self, root: pathlib.Path, provider: Callable[[], Any], **services: Any):
        self.root = root
        self.provider = provider
        self.services = services
        self.guard = CommandGuard(root)
        self.staging = services.get("staging") or StagingDeck(root)

    def handle(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Result:
        payload = payload if isinstance(payload, dict) else {}
        route = path[len(PREFIX):].strip("/")
        try:
            return self._route(method, route, payload)
        except ValueError as e:
            return 400, {"ok": False, "error": str(e)}

    def _route(self, method: str, route: str, p: Dict[str, Any]) -> Result:
        # ----- E2: command guard -----
        if route == "guard" and method == "GET":
            return 200, {"blocked": self.guard.blocked(), "allowed": self.guard.allowed()}
        if route == "guard/check" and method == "POST":
            return 200, self.guard.check(str(p.get("command") or "")).as_dict()
        if route in ("guard/allow", "guard/forget") and method == "POST":
            command = str(p.get("command") or "").strip()
            if not command:
                raise ValueError("Give the exact command.")
            if route == "guard/allow":
                self.guard.allow(command)
            else:
                self.guard.forget(command)
            return 200, {"ok": True, "allowed": self.guard.allowed()}
        # ----- #1 + #2: multi-repo workspace and contract drift guard -----
        ws = Workspace(self.root)
        if route == "workspace" and method == "GET":
            return 200, {"configured": ws.configured(), "repos": ws.status()}
        if route == "workspace" and method == "POST":
            ws.save(p.get("repos"))
            return 200, {"ok": True, "configured": True, "repos": ws.status()}
        if route == "contracts" and method == "GET":
            return 200, ws.contracts()
        if route == "workspace/groups" and method == "GET":
            return 200, {"groups": ws.groups()}
        if route == "workspace/run" and method == "POST":
            names = p.get("repos") if isinstance(p.get("repos"), list) else None
            try:
                group = ws.run(str(p.get("goal") or ""), provider=self.provider(), repos=[str(n) for n in names] if names else None,
                               event_callback=self.services.get("events"), choose=self.services.get("choose"))
            finally:
                if self.services.get("finish"):
                    self.services["finish"]()
            return 200, group
        m = re.fullmatch(r"workspace/groups/(group-[a-f0-9]{8})(?:/(apply))?", route)
        if m and method == "GET" and not m.group(2):
            return 200, ws.group(m.group(1))
        if m and method == "POST" and m.group(2):
            return 200, ws.apply_group(m.group(1), force=bool(p.get("force")))

        # ----- #3: fix my failing test -----
        if route == "fix" and method == "POST":
            relay = self.services.get("relay")
            r = relay() if relay else None
            if r is None:
                return 503, {"ok": False, "error": "The agent relay isn't running."}
            command = shlex.split(str(p.get("command") or "")) or None
            try:
                task = r.fix_failing(command=command)
            finally:
                if self.services.get("finish"):
                    self.services["finish"]()
            return 200, {"ok": True, "task_id": task.task_id, "status": task.status, "goal": task.goal,
                         "files": [d.file_path for d in task.diffs], "tdd": task.tdd}

        # ----- E3: fresh-eyes review of a staged run -----
        m = re.fullmatch(r"review/([A-Za-z0-9_-]{1,80})/fresh", route)
        if m and method == "POST":
            task = self.staging.load_task(m.group(1))
            if not task:
                return 404, {"ok": False, "error": "That run doesn't exist."}
            task.review["fresh"] = FreshReviewer(self.provider()).review(task.goal, task.diffs)
            self.staging.save_task(task)
            return 200, {"ok": True, "fresh": task.review["fresh"]}
        return 404, {"ok": False, "error": "Not found"}
