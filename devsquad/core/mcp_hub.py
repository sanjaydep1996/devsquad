# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Multi-Agent MCP Desk Hub: Model Context Protocol (MCP) server & tool router for agent desks."""

import json
import pathlib
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .. import __version__


@dataclass
class MCPToolDefinition:
    """Standard MCP tool schema."""
    name: str
    description: str
    parameters: Dict[str, Any]
    desk_assignment: str = "all"  # 'apex', 'alpha_be', 'beta_fe', 'gamma_qa', 'delta_devops', 'zeta_docs', 'all'


class MCPHub:
    """Manages MCP tool definitions, desk bindings, and JSON-RPC dispatch."""

    def __init__(self, repo_root: Optional[pathlib.Path] = None):
        self.repo_root = (repo_root or pathlib.Path.cwd()).resolve()
        self.tools: Dict[str, MCPToolDefinition] = {}
        self.tool_handlers: Dict[str, Callable] = {}
        self.desk_bindings: Dict[str, Dict[str, Any]] = {
            "apex": {"provider": "ollama", "role": "Architect", "assigned_tools": ["ast_blast_radius", "synthesize_adr"]},
            "alpha_be": {"provider": "ollama", "role": "Backend Coder", "assigned_tools": ["database_schema_check", "git_worktree"]},
            "beta_fe": {"provider": "ollama", "role": "Frontend UI", "assigned_tools": ["visual_a11y_audit", "component_render"]},
            "gamma_qa": {"provider": "subprocess", "role": "Test Runner", "assigned_tools": ["run_test_suite", "flaky_stress_runner"]},
            "delta_devops": {"provider": "git_cli", "role": "DevOps", "assigned_tools": ["git_worktree", "ci_validation"]},
            "zeta_docs": {"provider": "template", "role": "Technical Writer", "assigned_tools": ["synthesize_adr", "security_audit"]},
        }
        self._register_default_tools()

    def _register_default_tools(self):
        """Registers built-in tools compatible with the Model Context Protocol. Every tool does the real work
        on this project and reports what it found; none of them returns a stored or made-up result."""
        self.register_tool(
            MCPToolDefinition(
                name="run_test_suite",
                description="Runs the project's own test command (checked by the command guard) and reports whether any tests ran and passed.",
                parameters={"type": "object", "properties": {"test_pattern": {"type": "string", "description": "pytest only: a file or test id to narrow the run"}}},
                desk_assignment="gamma_qa",
            ),
            handler=self._run_test_suite,
        )
        self.register_tool(
            MCPToolDefinition(
                name="ast_blast_radius",
                description="Traces Python imports to find the files that depend on the given files (default: the files changed in git).",
                parameters={"type": "object", "properties": {"files": {"type": "array", "items": {"type": "string"}}}},
                desk_assignment="apex",
            ),
            handler=self._blast_radius,
        )
        self.register_tool(
            MCPToolDefinition(
                name="flaky_stress_runner",
                description="Runs a test command several times for real and reports whether its result changes between runs.",
                parameters={"type": "object", "properties": {
                    "command": {"type": "string", "description": "default: the project's test command"},
                    "iterations": {"type": "integer", "description": "2 to 20 runs, default 5"}}},
                desk_assignment="gamma_qa",
            ),
            handler=self._flaky_runs,
        )
        self.register_tool(
            MCPToolDefinition(
                name="security_audit",
                description="Pattern scan of the project's files for hardcoded secrets, unsafe DOM sinks and injection risks (not a penetration test).",
                parameters={"type": "object", "properties": {}},
                desk_assignment="zeta_docs",
            ),
            handler=self._security_audit,
        )

    def _test_command(self) -> List[str]:
        from .context import RepoContextEngine
        runners = RepoContextEngine(self.repo_root).analyze().test_runners
        return list(runners[0].command) if runners else []

    def _run_test_suite(self, args: Dict[str, Any]) -> Dict[str, Any]:
        from .runner import SandboxRunner, green, ran_nothing
        cmd = self._test_command()
        if not cmd:
            return {"ran": False, "passed": False, "reason": "No test runner was found in this project, so nothing ran."}
        pattern = str((args or {}).get("test_pattern") or "").strip()
        note = ""
        if pattern:
            if "pytest" in " ".join(cmd):
                cmd = cmd + [pattern]
            else:
                note = "test_pattern is only used with pytest; the whole suite ran."
        res = SandboxRunner(self.repo_root).run_tests(cmd)
        return {"ran": not ran_nothing(res), "passed": green(res), "exit_code": res.exit_code, "command": res.command,
                "duration_s": res.duration_s, "output_tail": (res.output or "")[-2000:], "note": note}

    def _blast_radius(self, args: Dict[str, Any]) -> Dict[str, Any]:
        from .blast_radius import BlastRadiusAnalyzer
        analyzer = BlastRadiusAnalyzer(self.repo_root)
        files = [str(f) for f in ((args or {}).get("files") or []) if f]
        return analyzer.analyze(files or analyzer.changed_files())

    def _flaky_runs(self, args: Dict[str, Any]) -> Dict[str, Any]:
        from .flaky_detector import FlakyTestDetector
        args = args or {}
        command = str(args.get("command") or " ".join(self._test_command())).strip()
        if not command:
            return {"status": "error", "error": "No test command given and none was found in this project, so nothing ran."}
        try:
            runs = max(2, min(int(args.get("iterations", 5)), 20))
        except (TypeError, ValueError):
            runs = 5
        return FlakyTestDetector(self.repo_root).run_real(command, runs=runs)

    def _security_audit(self, args: Dict[str, Any]) -> Dict[str, Any]:
        from dataclasses import asdict
        from .security_vault import SecurityVault
        return asdict(SecurityVault(self.repo_root).scan_repo())

    def register_tool(self, tool_def: MCPToolDefinition, handler: Optional[Callable] = None):
        """Registers a tool definition and handler."""
        self.tools[tool_def.name] = tool_def
        if handler:
            self.tool_handlers[tool_def.name] = handler

    def list_tools_for_desk(self, desk_id: str) -> List[Dict[str, Any]]:
        """Returns tools available to a specific desk or all tools."""
        res = []
        for name, t in self.tools.items():
            if desk_id == "all" or t.desk_assignment in (desk_id, "all"):
                res.append({
                    "name": t.name,
                    "description": t.description,
                    "inputSchema": t.parameters,
                    "desk_assignment": t.desk_assignment,
                })
        return res

    def handle_jsonrpc(self, request_payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handles standard JSON-RPC 2.0 MCP requests."""
        req_id = request_payload.get("id", 1)
        method = request_payload.get("method", "")
        params = request_payload.get("params", {})

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "DevSquad MCP Desk Hub", "version": __version__},
                    "capabilities": {"tools": {}},
                },
            }
        elif method == "tools/list":
            desk = params.get("desk", "all")
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": self.list_tools_for_desk(desk)},
            }
        elif method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments", {})
            if tool_name not in self.tool_handlers:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Tool '{tool_name}' not found"},
                }
            try:
                output = self.tool_handlers[tool_name](arguments)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": json.dumps(output)}]},
                }
            except Exception as e:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32000, "message": str(e)},
                }
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method '{method}' not implemented"},
            }
