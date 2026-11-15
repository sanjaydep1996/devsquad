# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The v0.6 routes under /api/v6/, shared by the standard server and the FastAPI server.

Both servers refuse requests from other sites before they get here, so this module only routes and
validates. It returns (HTTP status, JSON body).
"""

import pathlib
from typing import Any, Callable, Dict, Optional, Tuple

from ..core.command_guard import CommandGuard

PREFIX = "/api/v6/"
Result = Tuple[int, Any]


class V6Api:
    def __init__(self, root: pathlib.Path, provider: Callable[[], Any], **services: Any):
        self.root = root
        self.provider = provider
        self.services = services
        self.guard = CommandGuard(root)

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
        return 404, {"ok": False, "error": "Not found"}
