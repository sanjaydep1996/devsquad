# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""FastAPI application with WebSockets for DevSquad Studio."""

import asyncio
import json
import os
import pathlib
import re
import urllib.parse
from dataclasses import asdict
from typing import Any, Dict, List, Optional

try:
    from fastapi import FastAPI, Request, Response, WebSocket, WebSocketDisconnect, HTTPException
    from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False

from .. import __version__
from .guard import is_local_host, origin_matches_host
from . import swarm_page
from .server import SECURITY_HEADERS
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
from ..core.staging import StagingDeck
from ..core.export import Download
from ..core.visual_qa import VisualQAAuditor, audit_project_page
from ..core.terminal import CLEAR as TERMINAL_CLEAR, run_command as run_terminal_command
from ..core.worktree import WorktreeManager
from ..core.ai_discovery import AIDiscoveryEngine
from ..core.flight_recorder import FlightRecorder
from ..core.git_bisect import AutonomousBisect
from ..llm.factory import get_provider
from ..llm.hybrid_router import HybridModelRouter
from ..runtime.relay import AutonomousRelay
from .v5_api import V5Api
from .v6_api import V6Api
from .v7_api import V7Api
from ..core.replay import build_replay


# What a key in the terminal sends that isn't a letter: arrows, Home, Delete, Alt with a letter
KEY_CODES = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|O.|[^\[O])?", re.DOTALL)


class HeadLikeGet:
    """HEAD gets the answer to GET, as from the standard server. FastAPI alone would say 405. The server underneath leaves the body out."""
    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: Dict[str, Any], receive: Any, send: Any) -> None:
        await self.app({**scope, "method": "GET"} if scope["type"] == "http" and scope["method"] == "HEAD" else scope, receive, send)


def create_app(root_dir: Optional[pathlib.Path] = None) -> Any:
    """Factory creating the FastAPI instance for DevSquad Studio."""
    if not FASTAPI_AVAILABLE:
        raise RuntimeError(
            "FastAPI is not installed. Run `pip install fastapi uvicorn websockets` or use the standard server."
        )

    root = (root_dir or pathlib.Path.cwd()).resolve()
    app = FastAPI(
        title="DevSquad Studio API",
        version=__version__,
        description="Local-first autonomous AI engineering studio and multi-agent development team.",
    )

    # No CORS headers at all: the studio page is served from this same origin, and no other site should read or drive it.
    @app.middleware("http")
    async def refuse_outsiders(request, call_next):
        ok = is_local_host(request.headers.get("host"))
        if ok and (request.method != "GET" or swarm_page.is_swarm(request.url.path)):
            ok = origin_matches_host(request.headers.get("origin"), request.headers.get("host"))
        if not ok:
            return JSONResponse({"detail": "DevSquad Studio only answers to its own local page"}, status_code=403)
        return await call_next(request)

    app.add_middleware(HeadLikeGet)

    # Initialize studio engines
    chaos_lab = ChaosLab()
    security_vault = SecurityVault(root)
    merge_arena = MergeConflictArena(root)
    model_router = HybridModelRouter()
    staging = StagingDeck(root)
    memory_lake = MemoryLake(root)
    worktree_mgr = WorktreeManager(root)
    mcp_hub = MCPHub(root)
    roadmap_projector = SpecRoadmapProjector()
    flaky_detector = FlakyTestDetector()
    visual_auditor = VisualQAAuditor(root)
    artifacts_publisher = ArtifactsPublisher(root)

    # Connected WebSockets
    terminal_sockets: Dict[str, List[WebSocket]] = {}
    office_sockets: List[WebSocket] = []

    @app.get("/", response_class=HTMLResponse)
    @app.get("/studio", response_class=HTMLResponse)
    async def get_studio():
        studio_path = pathlib.Path(__file__).parent.parent / "web" / "studio.html"
        if not studio_path.exists():
            studio_path = root / "index.html"
        return HTMLResponse(content=studio_path.read_text(encoding="utf-8"), headers=dict(SECURITY_HEADERS))   # nobody else may put it in a frame

    @app.get("/api/status")
    def get_status():      # not async: asking Ollama may take a moment, and the server would answer nobody meanwhile
        # The same answer as the standard server's: the page is the same too
        ctx, provider = RepoContextEngine(root).analyze(), relay.current()
        return {
            "status": "online",
            "repo_name": root.name,
            "project": project_mark(root),
            "languages": ctx.languages,
            "test_runners": [tr.name for tr in ctx.test_runners],
            "provider": provider.provider_name,
            "model": provider.model,
            "note": provider.note,
        }

    # --- Conflict Arena Endpoints ---
    @app.post("/api/v1/conflicts/resolve")
    async def resolve_conflict(payload: Dict[str, Any]):
        file_path = payload.get("file_path", "example.py")
        base_code = payload.get("base_code", "def greet(name):\n    return f'Hello {name}'\n")
        agent_a_code = payload.get(
            "agent_a_code",
            "import logging\n\ndef greet(name):\n    logging.info('greet called')\n    return f'Hello {name}'\n",
        )
        agent_b_code = payload.get(
            "agent_b_code",
            "def greet(name, title=''):\n    prefix = f'{title} ' if title else ''\n    return f'Hello {prefix}{name}'\n",
        )
        res = merge_arena.negotiate_resolution(file_path, base_code, agent_a_code, agent_b_code)
        return {
            "session_id": res.session_id,
            "file_path": res.file_path,
            "status": res.status,
            "conflicts_detected": res.conflicts_detected,
            "conflicts_resolved": res.conflicts_resolved,
            "dialogue": res.dialogue,
            "resolved_code": res.resolved_code,
            "ast_valid": res.ast_valid,
            "compromise_summary": res.compromise_summary,
        }

    # --- Chaos Lab Endpoints ---
    @app.get("/api/v1/chaos/presets")
    async def get_chaos_presets():
        return {"presets": chaos_lab.list_presets()}

    @app.post("/api/v1/chaos/inject")
    async def inject_chaos(payload: Dict[str, Any]):
        fault_type = payload.get("fault_type", "FLAKY_ENDPOINT")
        service = payload.get("service_name", "DevSquad Core Relay")
        incident = chaos_lab.inject_fault(fault_type, service)
        return {
            "incident_id": incident.incident_id,
            "fault_type": incident.fault_type,
            "service_name": incident.service_name,
            "severity": incident.severity,
            "status": incident.status,
            "error_message": incident.error_message,
            "impact_description": incident.impact_description,
        }

    @app.post("/api/v1/chaos/heal")
    async def heal_chaos(payload: Dict[str, Any]):
        incident_id = payload.get("incident_id")
        if not incident_id:
            raise HTTPException(status_code=400, detail="Missing incident_id")
        plan = chaos_lab.trigger_self_healing(incident_id)
        return {
            "incident_id": plan.incident_id,
            "root_cause": plan.root_cause,
            "resilience_pattern": plan.resilience_pattern,
            "verified_by_qa": plan.verified_by_qa,
            "recovery_time_ms": plan.recovery_time_ms,
            "summary": plan.summary,
            "patch_code": plan.patch_code,
            "regression_test_code": plan.regression_test_code,
        }

    # --- Security Vault Endpoints ---
    @app.get("/api/v1/security/audit")
    async def audit_security():
        report = security_vault.scan_repo()
        return {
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
        }

    # --- Hybrid Model Router Endpoints ---
    @app.get("/api/v1/models/local")
    async def get_local_models():
        return model_router.get_router_status()

    # --- MCP Desk Hub Endpoints ---
    @app.get("/api/v1/mcp/desks")
    async def get_mcp_desks():
        return {
            "desks": mcp_hub.desk_bindings,
            "all_tools": mcp_hub.list_tools_for_desk("all"),
        }

    @app.post("/api/v1/mcp/rpc")
    async def mcp_rpc(payload: Dict[str, Any]):
        return mcp_hub.handle_jsonrpc(payload)

    # --- Artifacts & ADR Endpoints ---
    @app.get("/api/v1/artifacts/adrs")
    async def list_adrs():
        adr_dir = root / "docs" / "adr"
        adrs = []
        if adr_dir.exists():
            for p in sorted(adr_dir.glob("*.md")):
                adrs.append({"filename": p.name, "content": p.read_text(encoding="utf-8")})
        return {"adrs": adrs}

    @app.post("/api/v1/artifacts/adr")
    async def create_adr(payload: Dict[str, Any]):
        adr = artifacts_publisher.generate_adr(
            title=payload.get("title", "New Architecture Decision"),
            context=payload.get("context", "Need clean-room modular architecture."),
            decision=payload.get("decision", "Adopted micro-core modular engine."),
            consequences=payload.get("consequences", "Zero external dependencies."),
            status=payload.get("status", "Accepted"),
        )
        return {
            "number": adr.number,
            "title": adr.title,
            "status": adr.status,
            "date": adr.date,
            "markdown": adr.markdown_content,
        }

    # --- Spec-to-Code Roadmap Endpoints ---
    @app.post("/api/v1/roadmap/parse")
    async def parse_roadmap(payload: Dict[str, Any]):
        prd_text = payload.get("prd_text", "# Feature: Real-Time Sync\n\n## Objectives\n- Zero latency\n- 100% tests")
        plan = roadmap_projector.parse_prd(prd_text)
        return {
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
        }

    # --- Flaky Test Isolation Endpoints ---
    @app.post("/api/v1/flaky/stress-test")
    def stress_test_flaky(payload: Dict[str, Any]):
        # Kept for older pages: runs the real command now, the same as POST /api/v5/flaky
        payload.setdefault("command", payload.get("test_name", ""))
        status, body = v5.handle("POST", "/api/v5/flaky", payload)
        return JSONResponse(body, status_code=status)

    # --- Visual QA & Accessibility Endpoints ---
    @app.post("/api/terminal")
    async def terminal_command(payload: Dict[str, Any]):
        result = await asyncio.to_thread(run_terminal_command, root, str(payload.get("command", "")))
        return result.as_dict()

    @app.get("/api/v1/visual/audit")
    async def visual_audit():
        return audit_project_page(root, visual_auditor)

    # --- Status answers ("What is Delta working on?") ---
    status_board = StatusBoard()

    # --- v0.5: setup, task board, plans, DevOps desk, new apps, real flaky runs ---
    relay = AutonomousRelay(provider=get_provider(), root=root, choose=get_provider, event_callback=lambda agent, event, data: status_board.record(agent, event, data))

    def run_task(goal: str, reference: str, **files: str):
        try:
            return relay.run_task(goal, reference=reference, **files)
        finally:
            status_board.finish()

    def status_reporter():
        provider = relay.current()
        return StatusReporter(staging, status_board, provider_name=provider.provider_name, model=provider.model, note=provider.note)

    v5 = V5Api(root, relay.current, run_task, staging=staging, status=status_reporter)
    v6 = V6Api(root, relay.current, choose=get_provider, relay=lambda: relay, staging=staging, finish=status_board.finish)

    def v5_response(status: int, body: Any):
        if isinstance(body, Download):
            return Response(content=body.data, media_type=body.content_type, headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(body.filename)}",
                "X-Content-Type-Options": "nosniff"})
        return JSONResponse(body, status_code=status)

    @app.get("/swarm")
    def swarm_redirect():
        return RedirectResponse("/swarm/", status_code=301)

    @app.get("/swarm/{name:path}")
    def swarm_file(request: Request):
        status, body, kind = swarm_page.page(request.url.path)
        return Response(content=body, status_code=status, media_type=kind, headers=dict(swarm_page.HEADERS) if status == 200 else None)

    models_dir = pathlib.Path(__file__).resolve().parent.parent / "web" / "models" / "people"

    @app.get("/models/people/{name}")
    def person_model(name: str):
        """The 3D office's people: only the .glb files that ship in web/models/people."""
        own = root / ".devsquad" / "people" / name   # a customised person, kept out of git
        path = own if own.is_file() else models_dir / name
        if not re.fullmatch(r"[A-Za-z0-9_]{1,40}\.glb", name) or not path.is_file():
            return JSONResponse({"error": "Not found"}, status_code=404)
        return Response(content=path.read_bytes(), media_type="model/gltf-binary", headers={"Cache-Control": "max-age=86400"})

    look_types = {".glb": "model/gltf-binary", ".webp": "image/webp"}

    @app.get("/models/{folder}/{name}")
    def look_asset(folder: str, name: str):
        """The office's Blender look: only the .glb and .webp files that ship in web/models/office and web/models/city."""
        path = models_dir.parent / folder / name
        if folder not in ("office", "city") or not re.fullmatch(r"[a-z0-9_]{1,40}\.(glb|webp)", name) or not path.is_file():
            return JSONResponse({"error": "Not found"}, status_code=404)
        return Response(content=path.read_bytes(), media_type=look_types[path.suffix], headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/replay")
    def get_replay(session_id: str = ""):
        provider = relay.current()
        replay = build_replay(root, session_id, staging, provider.provider_name, provider.model)
        return replay if replay else JSONResponse({"error": "No recorded run with that id."}, status_code=404)

    # Plain `def` so long runs (agents, test reruns, model downloads) go to a worker thread
    @app.get("/api/v5/{route:path}")
    def v5_get(route: str):
        return v5_response(*v5.handle("GET", "/api/v5/" + route))

    @app.post("/api/v5/{route:path}")
    def v5_post(route: str, payload: Optional[Dict[str, Any]] = None):
        return v5_response(*v5.handle("POST", "/api/v5/" + route, payload or {}))

    @app.delete("/api/v5/{route:path}")
    def v5_delete(route: str):
        status, body = v5.handle("DELETE", "/api/v5/" + route)
        return JSONResponse(body, status_code=status)

    @app.get("/api/v6/{route:path}")
    def v6_get(route: str):
        status, body = v6.handle("GET", "/api/v6/" + route)
        return JSONResponse(body, status_code=status)

    @app.post("/api/v6/{route:path}")
    def v6_post(route: str, payload: Optional[Dict[str, Any]] = None):
        status, body = v6.handle("POST", "/api/v6/" + route, payload or {})
        return JSONResponse(body, status_code=status)

    v7 = V7Api(root)

    @app.get("/api/v7/{route:path}")
    def v7_get(route: str):
        status, body = v7.handle("GET", "/api/v7/" + route)
        return JSONResponse(body, status_code=status)

    @app.post("/api/v7/{route:path}")
    def v7_post(route: str, payload: Optional[Dict[str, Any]] = None):
        status, body = v7.handle("POST", "/api/v7/" + route, payload or {})
        return JSONResponse(body, status_code=status)

    @app.post("/api/ask")
    def ask(payload: Dict[str, Any]):
        names = payload.get("names") if isinstance(payload.get("names"), dict) else {}
        report = status_reporter().answer(str(payload.get("question", "")), selected=payload.get("selected"), names={k: str(v) for k, v in names.items()})
        return report or {"answered": False}

    # --- Project files: planning material people upload for the team ---
    project_files = ProjectFiles(root)

    @app.get("/api/files")
    async def list_files():
        return {"files": project_files.list()}

    @app.post("/api/files")
    async def upload_file(request: Request, name: str = ""):
        if int(request.headers.get("content-length") or 0) > MAX_FILE_BYTES:
            return JSONResponse({"error": f"That file is over the {MAX_FILE_BYTES // (1024 * 1024)} MB limit."}, status_code=413)
        try:
            return {"success": True, "file": project_files.save(name, await request.body())}
        except FileRejected as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    @app.get("/api/files/{name}")
    async def download_file(name: str):
        data = project_files.read(name)
        if data is None:
            raise HTTPException(status_code=404, detail="Not Found")
        # Always a download, never a page: an uploaded .html file must not run on the studio's own address
        return Response(data, media_type="application/octet-stream", headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(ProjectFiles.safe_name(name))}",
        })

    @app.delete("/api/files/{name}")
    async def delete_file(name: str):
        if not project_files.delete(name):
            raise HTTPException(status_code=404, detail="Not Found")
        return {"success": True}

    @app.get("/api/v1/ai/discovery")
    async def ai_discovery():
        return AIDiscoveryEngine(root).full_inventory()

    @app.get("/api/v1/flight-recorder/timeline")
    async def flight_recorder_timeline(session_id: str = "default"):
        recorder = FlightRecorder(root)
        return {"session_id": session_id, "timeline": recorder.get_timeline(session_id)}

    @app.post("/api/v1/flight-recorder/event")
    async def flight_recorder_event(request: Request):
        payload = await request.json()
        recorder = FlightRecorder(root)
        ev = recorder.record_event(
            session_id=payload.get("session_id", "default"),
            step=int(payload.get("step", 1)),
            agent=payload.get("agent", "apex"),
            action=payload.get("action", "test"),
            status=payload.get("status", "ok"),
            payload=payload.get("payload"),
            diff=payload.get("diff", ""),
            file_path=payload.get("file_path"),
        )
        return {"status": "recorded", "event": asdict(ev)}

    @app.post("/api/v1/flight-recorder/scrub")
    async def flight_recorder_scrub(request: Request):
        payload = await request.json()
        recorder = FlightRecorder(root)
        return recorder.scrub_state(payload.get("session_id", "default"), int(payload.get("step", 1)))

    @app.post("/api/v1/flight-recorder/post-mortem")
    async def flight_recorder_post_mortem(request: Request):
        payload = await request.json()
        recorder = FlightRecorder(root)
        return recorder.generate_post_mortem(
            session_id=payload.get("session_id", "default"),
            failure_step=int(payload.get("failure_step", 1)),
            failure_summary=payload.get("summary", "Uncaught regression in test suite"),
        )

    @app.post("/api/v1/bisect/run")
    async def bisect_run(request: Request):
        payload = await request.json()
        bisect = AutonomousBisect(root)
        return bisect.bisect_with_test_command(
            test_command=payload.get("test_command", "python3 -m unittest"),
            lookback=int(payload.get("lookback", 10)),
        )

    # --- WebSocket for Retro CRT Terminal (xterm.js) ---
    @app.websocket("/ws/terminal/{agent_id}")
    async def terminal_websocket(websocket: WebSocket, agent_id: str):
        # Browsers don't apply the same-origin policy to WebSockets, so check it here.
        if not (is_local_host(websocket.headers.get("host"))
                and origin_matches_host(websocket.headers.get("origin"), websocket.headers.get("host"))):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        agent_name = agent_id.upper()
        if agent_id not in terminal_sockets:
            terminal_sockets[agent_id] = []
        terminal_sockets[agent_id].append(websocket)

        # The same short list of real commands as POST /api/terminal (devsquad/core/terminal.py)
        prompt = f"\x1b[1;33m{agent_id}@devsquad\x1b[0m:\x1b[1;34m{root.name}\x1b[0m$ "
        await websocket.send_text(
            f"\r\n\x1b[1;36m  DEVSQUAD TERMINAL v{__version__}  ─  {agent_name}\x1b[0m\r\n"
            f"\x1b[90mRuns a few real commands on this project (type 'help'). It is not a shell.\x1b[0m\r\n\r\n" + prompt
        )

        async def run_line(command: str) -> None:
            if command.strip():
                result = await asyncio.to_thread(run_terminal_command, root, command)
                if result.output == TERMINAL_CLEAR:
                    await websocket.send_text("\x1b[2J\x1b[H")
                elif result.output:
                    colour = {True: "\x1b[32m", False: "\x1b[31m"}.get(result.ok, "")
                    await websocket.send_text(colour + result.output.replace("\n", "\r\n") + ("\x1b[0m" if colour else "") + "\r\n")
            await websocket.send_text(prompt)

        line, after_cr = "", False
        try:
            while True:
                data = KEY_CODES.sub("", await websocket.receive_text())
                for ch in data:
                    if ch == "\x03":                # Ctrl+C
                        line = ""
                        await websocket.send_text("^C\r\n" + prompt)
                        continue
                    if ch == "\n" and after_cr:     # \r\n is one Enter
                        after_cr = False
                        continue
                    after_cr = ch == "\r"
                    if ch in ("\r", "\n"):
                        await websocket.send_text("\r\n")
                        command, line = line, ""
                        await run_line(command)
                    elif ch in ("\x7f", "\b"):
                        if line:
                            line = line[:-1]
                            await websocket.send_text("\b \b")
                    elif ch >= " " and len(line) < 500:
                        line += ch
                        await websocket.send_text(ch)
        except WebSocketDisconnect:
            terminal_sockets[agent_id].remove(websocket)

    return app
