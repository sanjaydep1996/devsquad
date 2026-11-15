# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Multi-repo workspace: one change across your frontend, backend and shared libraries.

List the repos in .devsquad/workspace.json:

    {"repos": [{"name": "web", "path": "../web", "role": "frontend"},
               {"name": "api", "path": "../api", "role": "backend"}]}

A workspace goal runs the agents in each repo (each repo gets its own staged change, tests and
review in its own .devsquad/staging), then the contract drift guard checks the backend changes
against the frontend repos. The group is reviewed and applied as one change: it is applied only
when every repo's tests are green.
"""

import json
import pathlib
import re
import subprocess
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from . import contracts
from .context import RepoContextEngine
from .staging import StagingDeck

ROLES = ("frontend", "backend", "library", "app")


@dataclass
class Repo:
    name: str
    path: pathlib.Path
    role: str


class Workspace:
    def __init__(self, root: pathlib.Path):
        self.root = pathlib.Path(root).resolve()
        self.file = self.root / ".devsquad" / "workspace.json"
        self.groups_dir = self.root / ".devsquad" / "workspace" / "groups"

    # ----- the repos -----
    def configured(self) -> bool:
        return self.file.is_file()

    def _resolve(self, entries: Any) -> List[Repo]:
        if not isinstance(entries, list) or not entries:
            raise ValueError("List at least one repo.")
        repos, seen = [], set()
        for e in entries[:12]:
            if not isinstance(e, dict):
                raise ValueError("Each repo needs a name and a path.")
            name, raw, role = str(e.get("name", "")).strip(), str(e.get("path", "")).strip(), str(e.get("role", "app")).strip() or "app"
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", name):
                raise ValueError(f"'{name}' isn't a usable repo name: letters, numbers, - and _ only.")
            if name in seen:
                raise ValueError(f"Two repos are called '{name}'.")
            if role not in ROLES:
                raise ValueError(f"The role of '{name}' must be one of: {', '.join(ROLES)}.")
            path = pathlib.Path(raw).expanduser()
            path = (path if path.is_absolute() else self.root / path).resolve()
            if not path.is_dir():
                raise ValueError(f"The folder for '{name}' doesn't exist: {raw}")
            seen.add(name)
            repos.append(Repo(name, path, role))
        return repos

    def repos(self) -> List[Repo]:
        if not self.configured():
            return [Repo(self.root.name, self.root, "app")]
        data = json.loads(self.file.read_text(encoding="utf-8"))
        return self._resolve(data.get("repos") if isinstance(data, dict) else None)

    def save(self, entries: Any) -> List[Repo]:
        repos = self._resolve(entries)
        self.file.parent.mkdir(parents=True, exist_ok=True)
        raw = {e["name"]: e["path"] for e in entries}
        self.file.write_text(json.dumps({"repos": [{"name": r.name, "path": raw[r.name], "role": r.role} for r in repos]}, indent=2), encoding="utf-8")
        return repos

    def status(self) -> List[Dict[str, Any]]:
        out = []
        for r in self.repos():
            meta = RepoContextEngine(r.path).analyze()
            git = lambda *a: subprocess.run(["git", *a], cwd=str(r.path), capture_output=True, text=True, timeout=20)
            branch = git("branch", "--show-current")
            dirty = git("status", "--porcelain")
            out.append({"name": r.name, "role": r.role, "path": str(r.path), "languages": meta.languages,
                        "test_command": " ".join(meta.test_runners[0].command) if meta.test_runners else "",
                        "branch": branch.stdout.strip() if branch.returncode == 0 else "",
                        "changed_files": len(dirty.stdout.splitlines()) if dirty.returncode == 0 else 0,
                        "staged_runs": len(StagingDeck(r.path).list_tasks())})
        return out

    # ----- contracts -----
    def _sides(self, overlays: Optional[Dict[str, Dict[str, str]]] = None):
        repos = self.repos()
        overlays = overlays or {}
        back = [r for r in repos if r.role in ("backend", "app", "library")]
        front = [r for r in repos if r.role in ("frontend", "app")]
        endpoints, calls = [], []
        for r in back:
            for e in contracts.backend_endpoints(contracts.read_tree(r.path, overlays.get(r.name), contracts.BACKEND_EXT + (".json",))):
                endpoints.append({**e, "repo": r.name})
        for r in front:
            for c in contracts.frontend_calls(contracts.read_tree(r.path, overlays.get(r.name), contracts.FRONTEND_EXT)):
                calls.append({**c, "repo": r.name, "file": f"{r.name}/{c['file']}" if len(repos) > 1 else c["file"]})
        return endpoints, calls

    def contracts(self) -> Dict[str, Any]:
        endpoints, calls = self._sides()
        return contracts.check(endpoints, calls)

    def contract_drift(self, overlays: Dict[str, Dict[str, str]]) -> Dict[str, Any]:
        """What staged changes (repo name -> {path: new text}) do to the frontend's calls."""
        before, calls = self._sides()
        after, after_calls = self._sides(overlays)
        out = contracts.drift(before, after, after_calls)
        out["check"] = contracts.check(after, after_calls)
        return out

    # ----- one change across repos -----
    def run(self, goal: str, provider: Any, repos: Optional[List[str]] = None, event_callback: Optional[Callable] = None, **relay_args: Any) -> Dict[str, Any]:
        from ..runtime.relay import AutonomousRelay   # the relay imports core modules; import here to avoid a cycle
        goal = re.sub(r"\s+", " ", goal or "").strip()
        if len(goal) < 4:
            raise ValueError("Describe the change you want across the repos.")
        all_repos = self.repos()
        chosen = [r for r in all_repos if not repos or r.name in repos]
        if not chosen:
            raise ValueError("None of those repos are in the workspace.")
        gid = f"group-{uuid.uuid4().hex[:8]}"
        group = {"id": gid, "goal": goal, "created": time.time(), "members": []}
        run_kwargs = {k: relay_args.pop(k) for k in ("target_file", "test_file") if k in relay_args}
        overlays: Dict[str, Dict[str, str]] = {}
        for r in chosen:
            others = ", ".join(f"the {o.role} repo '{o.name}'" for o in all_repos if o.name != r.name) or "none"
            reference = (f"WORKSPACE: this goal spans several repos. You are changing the {r.role} repo '{r.name}'. "
                         f"The other repos in this change: {others}. Keep the API between them in step.")
            relay = AutonomousRelay(provider=provider, root=r.path, event_callback=event_callback, **relay_args)
            task = relay.run_task(goal, reference=reference, task_id=f"{gid}-{r.name}", **run_kwargs)
            overlays[r.name] = {d.file_path: d.modified_content for d in task.diffs if not d.is_deleted}
            group["members"].append({"repo": r.name, "path": str(r.path), "task_id": task.task_id, "status": task.status})
        group["contracts"] = self.contract_drift(overlays)
        self._save(group)
        return group

    def _save(self, group: Dict[str, Any]) -> None:
        self.groups_dir.mkdir(parents=True, exist_ok=True)
        (self.groups_dir / f"{group['id']}.json").write_text(json.dumps(group, indent=2, default=str), encoding="utf-8")

    def groups(self) -> List[Dict[str, Any]]:
        if not self.groups_dir.is_dir():
            return []
        items = []
        for p in sorted(self.groups_dir.glob("group-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
            try:
                items.append(self.group(p.stem))
            except ValueError:
                continue
        return items

    def group(self, gid: str) -> Dict[str, Any]:
        if not re.fullmatch(r"group-[a-f0-9]{8}", gid or ""):
            raise ValueError("That workspace change doesn't exist.")
        path = self.groups_dir / f"{gid}.json"
        if not path.is_file():
            raise ValueError("That workspace change doesn't exist.")
        group = json.loads(path.read_text(encoding="utf-8"))
        for m in group["members"]:
            task = StagingDeck(pathlib.Path(m["path"])).load_task(m["task_id"])
            m["status"] = task.status if task else "missing"
            if task:
                m["files"] = [d.file_path for d in task.diffs]
                m["tdd"] = task.tdd.get("verdict", "")
        return group

    def apply_group(self, gid: str, force: bool = False) -> Dict[str, Any]:
        group = self.group(gid)
        not_green = [m["repo"] for m in group["members"] if m["status"] != "tested_green"]
        if not_green and not force:
            raise ValueError(f"Not applied: tests aren't green in {', '.join(not_green)}. Every repo must pass before the change goes in.")
        breaking = (group.get("contracts") or {}).get("breaking") or []
        if breaking and not force:
            raise ValueError("Not applied: " + breaking[0]["message"])
        results = {}
        for m in group["members"]:
            if m["status"] == "applied":
                continue
            results[m["repo"]] = StagingDeck(pathlib.Path(m["path"])).apply_task(m["task_id"], force=force)
        return {"ok": True, "applied": results, "group": self.group(gid)}
