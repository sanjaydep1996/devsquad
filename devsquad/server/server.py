# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Zero-dependency local HTTP server providing REST API and SSE event streaming for DevSquad Studio."""

import http.server
import io
import json
import os
import pathlib
import re
import sys
import threading
import time
import urllib.parse
from dataclasses import asdict
from typing import Callable, Dict, List, Optional
from .guard import is_local_host, origin_is_this_server
from . import swarm_page
from ..core.files import MAX_FILE_BYTES, FileRejected, ProjectFiles
from ..core.status import StatusBoard, StatusReporter
from ..core.artifacts import ArtifactsPublisher
from ..core.blast_radius import BlastRadiusAnalyzer
from ..core.chaos import ChaosLab
from ..core.context import RepoContextEngine, project_mark
from ..core.flaky_detector import FlakyTestDetector
from ..core.mcp_hub import MCPHub
from ..core.memory import MemoryLake
from ..core.merge_arena import MergeConflictArena
from ..core.roadmap import SpecRoadmapProjector
from ..core.security_vault import SecurityVault
from ..core.staging import StagingDeck, is_proven as proven, unfinished
from ..core.terminal import run_command as run_terminal_command
from ..core.visual_qa import VisualQAAuditor, audit_project_page
from ..core.worktree import WorktreeManager
from ..core.ai_discovery import AIDiscoveryEngine
from ..core.flight_recorder import FlightRecorder
from ..core.git_bisect import AutonomousBisect
from ..llm.factory import get_provider
from ..llm.hybrid_router import HybridModelRouter
from ..runtime.relay import AutonomousRelay
from ..runtime.swarm import BugSwarm
from .v5_api import PREFIX as V5_PREFIX, V5Api
from .v6_api import PREFIX as V6_PREFIX, V6Api
from .v7_api import PREFIX as V7_PREFIX, V7Api
from ..core.replay import build_replay
from ..core.export import Download


MODELS_DIR = pathlib.Path(__file__).resolve().parent.parent / "web" / "models" / "people"
# The office's furniture, floors and city, built in Blender (tools/blender/build_office_city.py)
LOOK_DIRS = {name: MODELS_DIR.parent / name for name in ("office", "city")}
LOOK_TYPES = {".glb": "model/gltf-binary", ".webp": "image/webp"}
# Fields read as text, checked before anything runs
TEXT_FIELDS = {"/api/spawn": ("task",), "/api/pipeline": ("feature",), "/api/dispatch": ("goal", "target_file", "test_file"),
               "/api/bug-swarm": ("title", "trace"), "/api/apply": ("task_id",), "/api/rollback": ("task_id",)}
MAX_JSON_BYTES = 2 * 1024 * 1024

# The studio page uses inline scripts, xterm/three.js from jsDelivr and Google Fonts, and talks to local servers.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "img-src 'self' data: blob:; "
    "frame-src 'self'; "
    "connect-src 'self' blob: https://cdn.jsdelivr.net http://localhost:* http://127.0.0.1:* ws://localhost:* ws://127.0.0.1:*; "
    "worker-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
SECURITY_HEADERS = (
    ("Content-Security-Policy", CONTENT_SECURITY_POLICY),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
)


class StudioHandler(http.server.BaseHTTPRequestHandler):
    """Handles REST API requests and SSE streams for DevSquad Studio."""

    root: pathlib.Path = pathlib.Path.cwd()
    clients: List = []
    clients_lock: threading.Lock = threading.Lock()
    relay: Optional[AutonomousRelay] = None
    staging: Optional[StagingDeck] = None
    board: StatusBoard = StatusBoard()
    chaos_lab: ChaosLab = ChaosLab()
    model_router: HybridModelRouter = HybridModelRouter()
    mcp_hub: MCPHub = MCPHub()
    roadmap_projector: SpecRoadmapProjector = SpecRoadmapProjector()
    flaky_detector: FlakyTestDetector = FlakyTestDetector()
    visual_auditor: VisualQAAuditor = VisualQAAuditor()
    artifacts_publisher: ArtifactsPublisher = ArtifactsPublisher()
    v5: Optional[V5Api] = None
    v6: Optional[V6Api] = None
    v7: Optional[V7Api] = None
    security_headers = SECURITY_HEADERS   # the Swarm page brings its own

    def end_headers(self):
        for name, value in self.security_headers:
            self.send_header(name, value)
        super().end_headers()
        if self.command == "HEAD":
            self.wfile = io.BytesIO()   # what comes after the headers is the body

    def log_message(self, format, *args):
        # Mute default server access logs to keep terminal clean
        pass

    def do_HEAD(self):
        """The answer to GET, without its body."""
        connection = self.wfile
        try:
            self.do_GET()
        finally:
            self.wfile = connection

    def _refuse_outsiders(self, check_origin: bool) -> bool:
        """Sends a 403 and returns True unless the request comes from the studio's own page or a local tool."""
        ok = is_local_host(self.headers.get("Host"))
        if ok and check_origin:
            ok = origin_is_this_server(self.headers.get("Origin"), self.server.server_address[1])
        if not ok:
            self.send_error(403, "DevSquad Studio only answers to its own local page")
        return not ok

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if self._refuse_outsiders(check_origin=swarm_page.is_swarm(path)):
            return
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/swarm":
            self.send_response(301)
            self.send_header("Location", "/swarm/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif path.startswith("/swarm/"):
            self._serve_swarm(path)
        elif path.startswith(V5_PREFIX):
            self._v5("GET", path, {})
        elif path.startswith(V6_PREFIX):
            self._v6("GET", path, {})
        elif path.startswith(V7_PREFIX):
            self._v7("GET", path, {})
        elif path == "/api/files":
            self._serve_json({"files": ProjectFiles(self.root).list()})
        elif path.startswith("/api/files/"):
            self._download_file(urllib.parse.unquote(path[len("/api/files/"):]))
        elif path.startswith("/models/people/"):
            self._serve_model(path[len("/models/people/"):])
        elif path.startswith(("/models/office/", "/models/city/")):
            folder, _, name = path[len("/models/"):].partition("/")
            self._serve_look(folder, name)
        elif path in ("/", "/index.html", "/studio", "/office"):
            self._serve_studio_html()
        elif path == "/data/usage.json":
            usage_file = self.root / "data" / "usage.json"
            if usage_file.exists():
                self._serve_json_file(usage_file)
            else:
                self.send_error(404, "Not Found")
        elif path == "/api/status":
            ctx = RepoContextEngine(self.root).analyze()
            provider = self._provider()
            self._serve_json({
                "status": "online",
                "repo_name": self.root.name,
                "project": project_mark(self.root),
                "languages": ctx.languages,
                "test_runners": [tr.name for tr in ctx.test_runners],
                "provider": provider.provider_name,
                "model": provider.model,
                "note": provider.note,
            })
        elif path == "/api/sessions":
            tasks = self.staging.list_tasks() if self.staging else []
            sessions = [
                {
                    "session_id": t.task_id,
                    "step_count": len(t.relay_logs),
                    "total_cost": 0.0,
                    "providers": "local",
                }
                for t in tasks
            ]
            self._serve_json({"sessions": sessions})
        elif path == "/api/replay":
            provider = self._provider()
            replay = build_replay(self.root, query.get("session_id", [""])[0], self.staging, provider.provider_name, provider.model)
            if replay:
                self._serve_json(replay)
            else:
                self._serve_json({"error": "No recorded run with that id."}, status=404)
        elif path == "/api/tasks":
            tasks = self.staging.list_tasks() if self.staging else []
            self._serve_json([
                {
                    "task_id": t.task_id,
                    "goal": t.goal,
                    "status": t.status,
                    "created_at": t.created_at,
                    "diff_count": len(t.diffs),
                    "git_branch": t.git_branch,
                    "tests_passed": t.test_result.passed if t.test_result else False,
                    # Proven means red before the change and green after; a passing suite alone isn't proof
                    "proven": proven(t),
                }
                for t in tasks
            ])
        elif path == "/api/task":
            tid = query.get("id", [""])[0]
            task = self.staging.load_task(tid) if self.staging else None
            if not task:
                self.send_error(404, "Task not found")
                return
            self._serve_json({
                "task_id": task.task_id,
                "goal": task.goal,
                "status": task.status,
                "unfinished": unfinished(task),
                "created_at": task.created_at,
                "git_branch": task.git_branch,
                "artifacts": task.artifacts,
                "relay_logs": task.relay_logs,
                "test_result": {
                    "passed": task.test_result.passed,
                    "command": task.test_result.command,
                    "duration_s": task.test_result.duration_s,
                    "output": task.test_result.output,
                } if task.test_result else None,
                "diffs": [
                    {
                        "file_path": d.file_path,
                        "patch_text": d.patch_text,
                        "additions": d.additions,
                        "deletions": d.deletions,
                        "is_new": d.is_new,
                    }
                    for d in task.diffs
                ],
                "tdd": task.tdd,
                "review": task.review,
            })
        elif path == "/api/worktrees":
            mgr = WorktreeManager(self.root)
            self._serve_json(mgr.list_worktrees())
        elif path == "/api/memory":
            lake = MemoryLake(self.root)
            self._serve_json(lake.data)
        elif path == "/api/blast-radius":
            tid = query.get("task_id", [""])[0]
            files = [f.strip() for f in query.get("files", [""])[0].split(",") if f.strip()]
            if tid and self.staging:
                t = self.staging.load_task(tid)
                if t:
                    files = [d.file_path for d in t.diffs]
            analyzer = BlastRadiusAnalyzer(self.root)
            if not files:
                files = analyzer.changed_files()   # what you've changed; never a made-up default
            self._serve_json(analyzer.analyze(files))
        elif path == "/api/v1/chaos/presets":
            self._serve_json({"presets": self.chaos_lab.list_presets()})
        elif path == "/api/v1/security/audit":
            report = SecurityVault(self.root).scan_repo()
            self._serve_json({
                "status": report.status,
                "security_score": report.security_score,
                "files_scanned": report.files_scanned,
                "total_vulnerabilities": report.total_vulnerabilities,
                "critical_count": report.critical_count,
                "high_count": report.high_count,
                "medium_count": report.medium_count,
                "low_count": report.low_count,
                "vulnerabilities": report.vulnerabilities,
                "recommendations": report.recommendations,
            })
        elif path == "/api/v1/models/local":
            self._serve_json(self.model_router.get_router_status())
        elif path == "/api/v1/mcp/desks":
            self._serve_json({
                "desks": self.mcp_hub.desk_bindings,
                "all_tools": self.mcp_hub.list_tools_for_desk("all"),
            })
        elif path == "/api/v1/artifacts/adrs":
            adr_dir = self.root / "docs" / "adr"
            adrs = []
            if adr_dir.exists():
                for p in sorted(adr_dir.glob("*.md")):
                    adrs.append({"filename": p.name, "content": p.read_text(encoding="utf-8")})
            self._serve_json({"adrs": adrs})
        elif path == "/api/v1/visual/audit":
            self._serve_json(audit_project_page(self.root, self.visual_auditor))
        elif path == "/api/v1/ai/discovery":
            self._serve_json(AIDiscoveryEngine(self.root).full_inventory())
        elif path == "/api/v1/flight-recorder/timeline":
            session_id = query.get("session_id", ["default"])[0]
            recorder = FlightRecorder(self.root)
            self._serve_json({"session_id": session_id, "timeline": recorder.get_timeline(session_id)})
        elif path in ("/api/events", "/api/stream"):
            self._handle_sse()
        else:
            self.send_error(404, "Not Found")

    def do_POST(self):
        if self._refuse_outsiders(check_origin=True):
            return
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        try:
            content_length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            content_length = -1
        if content_length < 0:
            self.close_connection = True
            self._serve_json({"error": "Bad Content-Length header."}, status=400)
            return
        if path == "/api/files":
            # Uploads are raw bytes, so they're handled before the body is read as JSON
            self._upload_file((query.get("name") or [""])[0], content_length)
            return
        if content_length > MAX_JSON_BYTES:
            self.close_connection = True
            self._serve_json({"error": f"Request body is over the {MAX_JSON_BYTES // (1024 * 1024)} MB limit."}, status=413)
            return
        body = self.rfile.read(content_length).decode("utf-8", errors="replace") if content_length > 0 else "{}"
        try:
            payload = json.loads(body) if body.strip() else {}
        except ValueError:
            self._serve_json({"success": False, "error": "The request body isn't valid JSON."}, status=400)
            return
        if not isinstance(payload, dict):
            self._serve_json({"success": False, "error": "The request body must be a JSON object."}, status=400)
            return
        payload = {k: v for k, v in payload.items() if v is not None}   # null is the same as leaving a field out
        wrong = [f for f in TEXT_FIELDS.get(path, ()) if not isinstance(payload.get(f, ""), str)]
        if wrong:
            self._serve_json({"success": False, "error": f"\"{wrong[0]}\" must be text."}, status=400)
            return

        if path.startswith(V5_PREFIX):
            self._v5("POST", path, payload)
            return
        if path.startswith(V6_PREFIX):
            self._v6("POST", path, payload)
            return
        if path.startswith(V7_PREFIX):
            self._v7("POST", path, payload)
            return

        if path == "/api/terminal":
            # A short list of real commands on this project; anything else is refused, never faked
            self._serve_json(run_terminal_command(self.root, str(payload.get("command", ""))).as_dict())
            return

        if path == "/api/ask":
            # A status question gets an answer from recorded facts; anything else comes back as not answered
            provider = self._provider()
            reporter = StatusReporter(self.staging or StagingDeck(self.root), self.board, provider_name=provider.provider_name, model=provider.model, note=provider.note)
            names = payload.get("names") if isinstance(payload.get("names"), dict) else {}
            report = reporter.answer(str(payload.get("question", "")), selected=payload.get("selected"), names={k: str(v) for k, v in names.items()})
            self._serve_json(report or {"answered": False})
            return

        if path == "/api/spawn":
            if not self.relay:
                self._serve_json({"success": False, "error": "Relay engine is not initialized"}, status=503)
                return
            agent_id = payload.get("agent", "apex")
            task_text = payload.get("task", "").strip()
            if not task_text:
                self._serve_json({"success": False, "error": "Task description is required"}, status=400)
                return

            try:
                reference = self._api().reference(payload.get("files") or [])
                try:
                    task = self.relay.run_task(task_text, reference=reference)
                finally:
                    self.board.finish()   # also when the run fails, so nobody is left "working" forever
                self._serve_json({
                    "success": True,
                    "agent": agent_id,
                    "task": task_text,
                    "task_id": task.task_id,
                    "status": task.status,
                    "artifacts": task.artifacts,
                    **task.ai,
                    "tests_passed": proven(task),
                    "proven": proven(task),
                    "run_note": f"{len(task.diffs)} files staged for review. " + ((task.tdd or {}).get("verdict") or "No tests ran for this change."),
                })
            except Exception as e:
                self._serve_json({"success": False, "error": str(e)}, status=500)

        elif path == "/api/pipeline":
            if not self.relay:
                self._serve_json({"success": False, "error": "Relay engine is not initialized"}, status=503)
                return
            feat = payload.get("feature", "").strip() or "Feature Relay"
            try:
                task = self.relay.run_task(feat)
                self._serve_json({
                    "success": True,
                    "task_id": task.task_id,
                    "status": task.status,
                    "artifacts": task.artifacts,
                })
            except Exception as e:
                self._serve_json({"success": False, "error": str(e)}, status=500)

        elif path == "/api/dispatch":
            if not self.relay:
                self._serve_json({"error": "Relay engine is not initialized"}, status=503)
                return
            goal = payload.get("goal", "").strip()
            if not goal:
                self._serve_json({"error": "Goal cannot be empty"}, status=400)
                return

            target_file = payload.get("target_file")
            test_file = payload.get("test_file")

            # Run relay in worker thread
            def worker():
                try:
                    if self.relay:
                        self.relay.run_task(goal, target_file=target_file, test_file=test_file)
                except Exception as e:
                    self._broadcast("System", "ERROR", {"error": str(e)})

            threading.Thread(target=worker, daemon=True).start()
            self._serve_json({"status": "dispatched", "goal": goal})

        elif path == "/api/apply":
            tid = query.get("id", [""])[0] or payload.get("task_id", "")
            if not tid or not self.staging:
                self._serve_json({"error": "Task ID required"}, status=400)
                return
            try:
                results = self.staging.apply_task(tid, force=bool(payload.get("force")))
                self._serve_json({"success": True, "results": results})
            except ValueError as e:   # refused, with the reason: nothing was written
                self._serve_json({"success": False, "error": str(e)}, status=409)
            except Exception as e:
                self._serve_json({"success": False, "error": str(e)}, status=500)

        elif path == "/api/rollback":
            tid = query.get("id", [""])[0] or payload.get("task_id", "")
            if not tid or not self.staging:
                self._serve_json({"error": "Task ID required"}, status=400)
                return
            try:
                results = self.staging.rollback_task(tid)
                self._serve_json({"success": True, "results": results})
            except ValueError as e:
                self._serve_json({"success": False, "error": str(e)}, status=409)
            except Exception as e:
                self._serve_json({"success": False, "error": str(e)}, status=500)

        elif path == "/api/memory/ingest":
            lake = MemoryLake(self.root)
            results = lake.ingest_all()
            self._serve_json({"success": True, "results": results, "data": lake.data})

        elif path == "/api/bug-swarm":
            title = payload.get("title", "").strip() or "Reported Issue"
            trace = payload.get("trace", "").strip()
            tf = payload.get("target_file")
            swarm = BugSwarm(self._provider(), self.root, choose=get_provider)
            try:
                task = swarm.run_swarm(title, trace, target_file=tf)
                self._serve_json({
                    "success": True,
                    "task_id": task.task_id,
                    "status": task.status,
                    "artifacts": task.artifacts,
                    "diff_count": len(task.diffs),
                    "tests_passed": proven(task),
                    "proven": proven(task),
                    "verdict": (task.tdd or {}).get("verdict", ""),
                })
            except Exception as e:
                self._serve_json({"success": False, "error": str(e)}, status=500)

        elif path == "/api/v1/conflicts/resolve":
            arena = MergeConflictArena(self.root)
            fp = payload.get("file_path", "example.py")
            base = payload.get("base_code", "def greet(name):\n    return f'Hello {name}'\n")
            a_code = payload.get("agent_a_code", "import logging\n\ndef greet(name):\n    logging.info('greet called')\n    return f'Hello {name}'\n")
            b_code = payload.get("agent_b_code", "def greet(name, title=''):\n    prefix = f'{title} ' if title else ''\n    return f'Hello {prefix}{name}'\n")
            res = arena.negotiate_resolution(fp, base, a_code, b_code)
            self._serve_json({
                "session_id": res.session_id,
                "file_path": res.file_path,
                "status": res.status,
                "conflicts_detected": res.conflicts_detected,
                "conflicts_resolved": res.conflicts_resolved,
                "dialogue": res.dialogue,
                "resolved_code": res.resolved_code,
                "ast_valid": res.ast_valid,
                "compromise_summary": res.compromise_summary,
            })

        elif path == "/api/v1/chaos/inject":
            fault = payload.get("fault_type", "FLAKY_ENDPOINT")
            service = payload.get("service_name", "DevSquad Core Relay")
            incident = self.chaos_lab.inject_fault(fault, service)
            self._serve_json({
                "incident_id": incident.incident_id,
                "fault_type": incident.fault_type,
                "service_name": incident.service_name,
                "severity": incident.severity,
                "status": incident.status,
                "error_message": incident.error_message,
                "impact_description": incident.impact_description,
            })

        elif path == "/api/v1/chaos/heal":
            inc_id = payload.get("incident_id", "")
            try:
                plan = self.chaos_lab.trigger_self_healing(inc_id)
                self._serve_json({
                    "incident_id": plan.incident_id,
                    "root_cause": plan.root_cause,
                    "resilience_pattern": plan.resilience_pattern,
                    "verified_by_qa": plan.verified_by_qa,
                    "recovery_time_ms": plan.recovery_time_ms,
                    "summary": plan.summary,
                    "patch_code": plan.patch_code,
                    "regression_test_code": plan.regression_test_code,
                })
            except Exception as e:
                self._serve_json({"error": str(e)}, status=400)

        elif path == "/api/v1/artifacts/adr":
            title = payload.get("title", "New Architecture Decision")
            ctx = payload.get("context", "Need clean-room modular architecture.")
            dec = payload.get("decision", "Adopted micro-core modular engine.")
            cons = payload.get("consequences", "Zero external dependencies.")
            status = payload.get("status", "Accepted")
            adr = self.artifacts_publisher.generate_adr(title, ctx, dec, cons, status=status)
            self._serve_json({
                "number": adr.number,
                "title": adr.title,
                "status": adr.status,
                "date": adr.date,
                "markdown": adr.markdown_content,
            })

        elif path == "/api/v1/mcp/rpc":
            res = self.mcp_hub.handle_jsonrpc(payload)
            self._serve_json(res)

        elif path == "/api/v1/roadmap/parse":
            prd_text = payload.get("prd_text", "# Feature: Real-Time Sync\n\n## Objectives\n- Zero latency\n- 100% tests")
            plan = self.roadmap_projector.parse_prd(prd_text)
            self._serve_json({
                "project_title": plan.project_title,
                "objectives": plan.objectives,
                "tasks": [
                    {
                        "task_id": t.task_id,
                        "title": t.title,
                        "assigned_agent": t.assigned_agent,
                        "role_description": t.role_description,
                        "dependencies": t.dependencies,
                        "estimated_tokens": t.estimated_tokens,
                        "status": t.status,
                    }
                    for t in plan.tasks
                ],
                "mermaid_dag": plan.mermaid_dag,
                "execution_order": plan.execution_order,
                "total_estimated_tokens": plan.total_estimated_tokens,
            })

        elif path == "/api/v1/flaky/stress-test":
            # Kept for older pages: runs the real command now, the same as POST /api/v5/flaky
            payload.setdefault("command", payload.get("test_name", ""))
            self._v5("POST", V5_PREFIX + "flaky", payload)
        elif path == "/api/v1/flight-recorder/event":
            session_id = payload.get("session_id", "default")
            step = int(payload.get("step", 1))
            agent = payload.get("agent", "apex")
            action = payload.get("action", "test")
            status = payload.get("status", "ok")
            diff = payload.get("diff", "")
            file_path = payload.get("file_path")
            recorder = FlightRecorder(self.root)
            ev = recorder.record_event(session_id, step, agent, action, status, payload.get("payload"), diff, file_path)
            self._serve_json({"status": "recorded", "event": asdict(ev)})
        elif path == "/api/v1/flight-recorder/scrub":
            session_id = payload.get("session_id", "default")
            step = int(payload.get("step", 1))
            recorder = FlightRecorder(self.root)
            self._serve_json(recorder.scrub_state(session_id, step))
        elif path == "/api/v1/flight-recorder/post-mortem":
            session_id = payload.get("session_id", "default")
            step = int(payload.get("failure_step", 1))
            summary = payload.get("summary", "Uncaught regression in test suite")
            recorder = FlightRecorder(self.root)
            self._serve_json(recorder.generate_post_mortem(session_id, step, summary))
        elif path == "/api/v1/bisect/run":
            cmd = payload.get("test_command", "python3 -m unittest")
            lookback = int(payload.get("lookback", 10))
            bisect = AutonomousBisect(self.root)
            self._serve_json(bisect.bisect_with_test_command(cmd, lookback))
        else:
            self.send_error(404, "Not Found")

    def do_DELETE(self):
        if self._refuse_outsiders(check_origin=True):
            return
        path = urllib.parse.urlparse(self.path).path
        if path.startswith(V5_PREFIX):
            self._v5("DELETE", path, {})
        elif path.startswith("/api/files/") and ProjectFiles(self.root).delete(urllib.parse.unquote(path[len("/api/files/"):])):
            self._serve_json({"success": True})
        else:
            self.send_error(404, "Not Found")

    def _provider(self):
        """The AI for whatever starts now, or the one of the run that is going on."""
        return self.relay.current() if self.relay else get_provider()

    def _api(self) -> V5Api:
        if StudioHandler.v5 is None or StudioHandler.v5.root != self.root:
            StudioHandler.v5 = _make_v5(self.root, lambda: StudioHandler.relay)
        return StudioHandler.v5

    def _v6(self, method: str, path: str, payload: Dict):
        if StudioHandler.v6 is None or StudioHandler.v6.root != self.root:
            StudioHandler.v6 = _make_v6(self.root, lambda: StudioHandler.relay)
        status, body = StudioHandler.v6.handle(method, path, payload)
        self._serve_json(body, status=status)

    def _v7(self, method: str, path: str, payload: Dict):
        if StudioHandler.v7 is None or StudioHandler.v7.root != self.root:
            StudioHandler.v7 = V7Api(self.root)
        status, body = StudioHandler.v7.handle(method, path, payload)
        self._serve_json(body, status=status)

    def _v5(self, method: str, path: str, payload: Dict):
        status, body = self._api().handle(method, path, payload)
        if isinstance(body, Download):
            self._send_download(body)
        else:
            self._serve_json(body, status=status)

    def _send_download(self, file: Download):
        self.send_response(200)
        self.send_header("Content-Type", file.content_type)
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{urllib.parse.quote(file.filename)}")
        self.send_header("Content-Length", str(len(file.data)))
        self.end_headers()
        self.wfile.write(file.data)

    def _upload_file(self, name: str, content_length: int):
        if content_length > MAX_FILE_BYTES:
            self._serve_json({"error": f"That file is over the {MAX_FILE_BYTES // (1024 * 1024)} MB limit."}, status=413)
            return
        try:
            info = ProjectFiles(self.root).save(name, self.rfile.read(content_length))
        except FileRejected as e:
            self._serve_json({"error": str(e)}, status=400)
            return
        self._serve_json({"success": True, "file": info})

    def _download_file(self, name: str):
        data = ProjectFiles(self.root).read(name)
        if data is None:
            self.send_error(404, "Not Found")
            return
        safe = ProjectFiles.safe_name(name)
        self.send_response(200)
        # Always a download, never a page: an uploaded .html file must not run on the studio's own address
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{urllib.parse.quote(safe)}")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_swarm(self, path: str):
        status, body, kind = swarm_page.page(path)
        if status != 200:
            self.send_error(status, "Not Found")
            return
        self.security_headers = swarm_page.HEADERS
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        del self.security_headers   # back to the Studio's for whatever this connection asks next
        self.wfile.write(body)

    def _serve_look(self, folder: str, name: str):
        """The office's Blender look: only the .glb and .webp files that ship in web/models/office and web/models/city."""
        path = LOOK_DIRS[folder] / name
        if not re.fullmatch(r"[a-z0-9_]{1,40}\.(glb|webp)", name) or not path.is_file():
            self.send_error(404, "Not Found")
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", LOOK_TYPES[path.suffix])
        self.send_header("Cache-Control", "max-age=86400")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_model(self, name: str):
        """The 3D office's people: only the .glb files that ship in web/models/people."""
        # A person you've customised (in .devsquad/people/, kept out of git) wins over the shipped one
        own = self.root / ".devsquad" / "people" / name
        path = own if own.is_file() else MODELS_DIR / name
        if not re.fullmatch(r"[A-Za-z0-9_]{1,40}\.glb", name) or not path.is_file():
            self.send_error(404, "Not Found")
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "model/gltf-binary")
        self.send_header("Cache-Control", "max-age=86400")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_json_file(self, file_path: pathlib.Path):
        try:
            content = file_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except Exception as e:
            self.send_error(500, str(e))

    def _serve_json(self, data, status: int = 200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_studio_html(self):
        html_path = pathlib.Path(__file__).parent.parent / "web" / "studio.html"
        if not html_path.exists():
            body = b"<h1>DevSquad Studio</h1><p>Web UI template missing.</p>"
        else:
            body = html_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle_sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        if self.command == "HEAD":
            return

        with StudioHandler.clients_lock:
            StudioHandler.clients.append(self.wfile)
        try:
            while True:
                time.sleep(1.0)
                self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except Exception:
            with StudioHandler.clients_lock:
                if self.wfile in StudioHandler.clients:
                    StudioHandler.clients.remove(self.wfile)

    @classmethod
    def _broadcast(cls, agent: str, event: str, data: Dict):
        # The model comes along, because every run may use another one
        ai = {"model": cls.relay.provider.model, "note": cls.relay.provider.note} if cls.relay else {}
        payload = f"data: {json.dumps({'agent': agent, 'event': event, 'data': data, **ai})}\n\n".encode("utf-8")
        with cls.clients_lock:
            clients_copy = list(cls.clients)
        dead = []
        for client in clients_copy:
            try:
                client.write(payload)
                client.flush()
            except Exception:
                dead.append(client)
        if dead:
            with cls.clients_lock:
                for d in dead:
                    if d in cls.clients:
                        cls.clients.remove(d)


def _make_v5(root: pathlib.Path, relay: "Callable[[], Optional[AutonomousRelay]]") -> V5Api:
    """The v0.5 routes, running tasks through the same relay and status board as the chat."""
    def provider():
        r = relay()
        return r.current() if r else get_provider()

    def run_task(goal: str, reference: str, **files: str):
        r = relay()
        if r is None:
            raise RuntimeError("the agent relay isn't running")
        try:
            return r.run_task(goal, reference=reference, **files)
        finally:
            StudioHandler.board.finish()

    def status():
        p = provider()
        return StatusReporter(StudioHandler.staging or StagingDeck(root), StudioHandler.board,
                              provider_name=p.provider_name, model=p.model, note=p.note)

    return V5Api(root, provider, run_task, staging=StudioHandler.staging, status=status)


def _make_v6(root: pathlib.Path, relay: "Callable[[], Optional[AutonomousRelay]]") -> V6Api:
    """The v0.6 routes, running work through the same relay and status board as the chat."""
    def provider():
        r = relay()
        return r.current() if r else get_provider()

    return V6Api(root, provider, choose=get_provider, relay=relay, staging=StudioHandler.staging or StagingDeck(root),
                 finish=lambda: StudioHandler.board.finish())


class StudioServer(http.server.ThreadingHTTPServer):
    """The Studio's HTTP server. A browser dropping a connection (a reload, a closed tab, a spare
    connection it never used) is normal, so it is ignored instead of printed as a traceback."""

    DISCONNECTS = (ConnectionResetError, BrokenPipeError, ConnectionAbortedError)

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], self.DISCONNECTS):
            return
        super().handle_error(request, client_address)


def start_studio_server(root: Optional[pathlib.Path] = None, port: int = 8080) -> http.server.ThreadingHTTPServer:
    """Launches the DevSquad Studio server."""
    r = (root or pathlib.Path.cwd()).resolve()
    StudioHandler.root = r
    StudioHandler.staging = StagingDeck(r)

    StudioHandler.board = StatusBoard()

    def on_event(agent, event, data):
        if event == "STAGED":
            StudioHandler.board.finish()
        else:
            StudioHandler.board.record(agent, event, data)
        StudioHandler._broadcast(agent, event, data)

    StudioHandler.relay = AutonomousRelay(provider=get_provider(), root=r, event_callback=on_event, choose=get_provider)

    server = StudioServer(("127.0.0.1", port), StudioHandler)
    return server
