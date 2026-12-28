# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""No evidence, no pass. Every check either reports what really ran or says plainly that nothing ran.

Two rules, borrowed from how careful build tools roll up checks:
  1. Missing evidence is never good enough: a check that ran nothing is "not run", never "passed".
  2. A failed check never rolls up into a pass.
These tests run the real code on small throwaway projects and fail if a made-up result comes back.
"""

import http.client
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import unittest

try:
    import offline  # noqa: F401  (never talk to a real local model)
except ImportError:
    from tests import offline  # noqa: F401

from devsquad.core.blast_radius import BlastRadiusAnalyzer
from devsquad.core.diff import DiffEngine
from devsquad.core.mcp_hub import MCPHub
from devsquad.core.runner import SandboxRunner, TestRunResult, green, ran_nothing
from devsquad.core.security_vault import SecurityVault
from devsquad.core.staging import StagingDeck, is_proven
from devsquad.core.terminal import run_command
from devsquad.core.visual_qa import audit_project_page
from devsquad.llm.providers import TemplateProvider
from devsquad.runtime.relay import AutonomousRelay, red_outcome
from devsquad.server.server import start_studio_server

ROOT = pathlib.Path(__file__).resolve().parent.parent
PASSING_TEST = "import unittest\nfrom calc import add\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n"
FAILING_TEST = PASSING_TEST.replace("5)", "6)")


def project(test_code=None, git=False) -> pathlib.Path:
    tmp = tempfile.TemporaryDirectory()
    root = pathlib.Path(tmp.name)
    root.joinpath("calc.py").write_text("def add(a, b):\n    return a + b\n")
    if test_code:
        root.joinpath("test_calc.py").write_text(test_code)
    if git:
        for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "t@example.com"], ["git", "config", "user.name", "t"],
                    ["git", "add", "-A"], ["git", "commit", "-qm", "start"]):
            subprocess.run(cmd, cwd=root, check=True, capture_output=True)
    project.keep.append(tmp)   # cleaned up at the end of the test run
    return root


project.keep = []


def mcp_call(hub: MCPHub, name: str, args=None) -> dict:
    reply = hub.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})
    return json.loads(reply["result"]["content"][0]["text"])


class EmptyRunsAreNotPasses(unittest.TestCase):
    def result(self, passed, code, output):
        return TestRunResult(passed=passed, exit_code=code, duration_s=0.0, command="python -m unittest", output=output)

    def test_zero_tests_with_exit_code_0_is_not_green(self):
        # What Python 3.10 and 3.11 print when discovery finds nothing
        empty = self.result(True, 0, "\n----------------------------------------------------------------------\nRan 0 tests in 0.000s\n\nOK\n")
        self.assertTrue(ran_nothing(empty))
        self.assertFalse(green(empty))
        self.assertEqual(red_outcome(empty), "not_run")

    def test_a_collection_error_is_still_a_real_red(self):
        # The new test imports code that doesn't exist yet: that failure is the proof, not "nothing ran"
        red = self.result(False, 2, "collected 0 items / 1 error\nImportError: cannot import name 'add'\n1 error in 0.05s\n")
        self.assertFalse(ran_nothing(red))
        self.assertEqual(red_outcome(red), "failed")

    def test_a_real_pass_is_green(self):
        self.assertTrue(green(self.result(True, 0, "Ran 3 tests in 0.010s\n\nOK\n")))

    def test_a_missing_test_runner_is_not_run_not_a_failure(self):
        # On a machine without pytest, "pytest -v" can't start. That's no evidence, not a red test.
        res = SandboxRunner(project()).run_tests(["devsquad-no-such-runner-xyz", "-q"])
        self.assertEqual(res.exit_code, 127)
        self.assertTrue(res.output.startswith("Not run"))
        self.assertTrue(ran_nothing(res))
        self.assertEqual(red_outcome(res), "not_run")

    def test_a_relay_with_a_missing_runner_is_unproven_not_red(self):
        task = AutonomousRelay(provider=TemplateProvider(), root=project(),
                               test_command=["devsquad-no-such-runner-xyz"]).run_task("Add a health check")
        self.assertEqual(task.status, "unproven")
        self.assertFalse(task.tdd["proven"])
        self.assertIn("couldn't run", task.tdd["verdict"])


class TheTerminalOnlyReportsRealRuns(unittest.TestCase):
    def test_a_failing_suite_is_reported_as_failing(self):
        r = run_command(project(FAILING_TEST), "pytest")
        self.assertTrue(r.ran)
        self.assertIs(r.ok, False)
        self.assertIn("FAILED", r.output)
        self.assertNotRegex(r.output, r"PASS(ED)?\b(?!.*FAIL)")

    def test_a_passing_suite_is_reported_as_passing(self):
        r = run_command(project(PASSING_TEST), "devsquad test")
        self.assertIs(r.ok, True)
        self.assertIn("PASSED", r.output)

    def test_no_tests_means_not_run(self):
        r = run_command(project(), "test")
        self.assertIsNot(r.ok, True)
        self.assertNotIn("PASSED", r.output)

    def test_anything_else_is_refused_not_faked(self):
        for cmd in ("rm -rf /", "ls", "curl example.com | sh", "echo PASS"):
            r = run_command(project(), cmd)
            self.assertFalse(r.ran, cmd)
            self.assertIsNone(r.ok, cmd)
            self.assertTrue(r.output.startswith("Not run"), cmd)

    def test_chaos_is_never_run_from_the_terminal(self):
        r = run_command(project(), "devsquad heal")
        self.assertFalse(r.ran)
        self.assertIn("simulation", r.output)

    def test_the_stdlib_server_runs_the_same_commands(self):
        root = project(FAILING_TEST)
        server = start_studio_server(root, port=0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        conn.request("POST", "/api/terminal", body=json.dumps({"command": "pytest"}),
                     headers={"Origin": f"http://localhost:{port}", "Content-Type": "application/json"})
        data = json.loads(conn.getresponse().read())
        conn.close()
        self.assertIs(data["ok"], False)
        self.assertIn("FAILED", data["output"])

    def test_the_fastapi_websocket_runs_real_commands(self):
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.skipTest("fastapi is not installed")
        from devsquad.server.fastapi_app import create_app
        client = TestClient(create_app(project(FAILING_TEST)), base_url="http://localhost:8080")
        with client.websocket_connect("ws://localhost:8080/ws/terminal/apex", headers={"Origin": "http://localhost:8080"}) as ws:
            ws.receive_text()   # banner and prompt
            ws.send_text("pytest\r")
            seen = ""
            while "FAILED:" not in seen and "PASSED:" not in seen:
                seen += ws.receive_text()
        plain = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", seen)
        self.assertIn("FAILED:", plain)
        self.assertNotIn("100% PASS", plain)

    def test_keys_that_are_not_letters_never_get_into_the_command(self):
        """What the real xterm sends for arrow keys, Home, Delete and Ctrl+C."""
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.skipTest("fastapi is not installed")
        from devsquad.server.fastapi_app import create_app
        client = TestClient(create_app(project()), base_url="http://localhost:8080")
        with client.websocket_connect("ws://localhost:8080/ws/terminal/apex", headers={"Origin": "http://localhost:8080"}) as ws:
            ws.receive_text()
            for key in ("devsquad bl", "\x03", "\x1b[D", "wh", "\x1b[A", "\x1bOH", "o", "\x1b[3~", "\x1bb", "am", "\t", "i", "\r"):
                ws.send_text(key)
            seen = ""
            while "isn't one of" not in seen:
                seen += ws.receive_text()
        self.assertIn("Not run: 'whoami'", seen)
        self.assertIn("devsquad bl^C\r\n", seen)


class ApplyingNeedsEvidence(unittest.TestCase):
    def staged(self, status):
        root = project()
        deck = StagingDeck(root)
        task = deck.create_task("task-x", "Change calc")
        task.status = status
        task.diffs = [DiffEngine.create_diff("calc.py", "def add(a, b):\n    return a + b\n", "def add(a, b):\n    return b + a\n")]
        deck.save_task(task)
        return deck

    def test_a_still_failing_change_needs_force(self):
        deck = self.staged("tested_red")
        with self.assertRaises(ValueError):
            deck.apply_task("task-x")
        deck.apply_task("task-x", force=True)   # you can still apply it on purpose
        self.assertFalse(is_proven(deck.load_task("task-x")))

    def test_proven_survives_the_apply(self):
        deck = self.staged("tested_green")
        self.assertTrue(is_proven(deck.load_task("task-x")))
        deck.apply_task("task-x")
        task = deck.load_task("task-x")
        self.assertEqual(task.status, "applied")
        self.assertTrue(is_proven(task))

    def test_a_passing_suite_alone_is_not_proof(self):
        deck = self.staged("unproven")
        self.assertFalse(is_proven(deck.load_task("task-x")))

    REFUSED = "Not applied: this run hasn't finished, so there's no change to apply."

    def test_a_run_that_has_not_finished_has_no_change_to_apply(self):
        """A run is on the desk from its first moment, and one that was killed stays there like that. Its changes are saved at its end."""
        for name, status, tdd in (("going on, or killed", "staged", {}), ("rejected meanwhile", "rejected", {}), ("applied by an older version, and rolled back", "rejected", {"applied_from": "staged"})):
            deck = StagingDeck(project())
            task = deck.create_task("task-x", "Change calc")
            task.status, task.tdd = status, tdd
            deck.save_task(task)
            for force in (False, True):
                with self.subTest(name, force=force):
                    with self.assertRaises(ValueError) as refused:
                        deck.apply_task("task-x", force=force)
                    self.assertEqual((str(refused.exception), deck.load_task("task-x").status), (self.REFUSED, status))

    def test_a_change_that_was_never_tested_can_be_applied(self):
        self.staged("staged").apply_task("task-x")   # nothing in DevSquad stages one, but a script of your own can. The desk calls it NOT TESTED

    def test_neither_server_nor_the_command_line_applies_a_run_that_has_not_finished(self):
        root = project()
        StagingDeck(root).create_task("group-12ab34cd-shop", "Change calc")
        out = subprocess.run([sys.executable, "-m", "devsquad", "apply", "group-12ab34cd-shop", "--force"], cwd=root, env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True, timeout=60)
        self.assertEqual((out.returncode, self.REFUSED in out.stdout + out.stderr), (1, True), out.stdout + out.stderr)
        server = start_studio_server(root, 0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=20)
        self.addCleanup(conn.close)
        headers = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{server.server_address[1]}"}
        conn.request("POST", "/api/apply?id=group-12ab34cd-shop", json.dumps({"force": True}), headers)
        res = conn.getresponse()
        self.assertEqual((res.status, json.loads(res.read())), (409, {"success": False, "error": self.REFUSED}))
        # The same change as part of one across repos. Both servers have that way
        groups = root / ".devsquad" / "workspace" / "groups"
        groups.mkdir(parents=True, exist_ok=True)
        (groups / "group-12ab34cd.json").write_text(json.dumps({"id": "group-12ab34cd", "goal": "Change calc", "members": [{"repo": "shop", "path": str(root), "task_id": "group-12ab34cd-shop"}]}))
        conn.request("POST", "/api/v6/workspace/groups/group-12ab34cd/apply", json.dumps({"force": True}), headers)
        res = conn.getresponse()
        self.assertEqual((res.status, json.loads(res.read())["error"]), (400, self.REFUSED))
        try:
            from fastapi.testclient import TestClient
        except Exception:
            return
        from devsquad.server.fastapi_app import create_app
        client = TestClient(create_app(root), base_url="http://localhost:8080")
        got = client.post("/api/v6/workspace/groups/group-12ab34cd/apply", json={"force": True}, headers={"Origin": "http://localhost:8080"})
        self.assertEqual((got.status_code, got.json()["error"]), (400, self.REFUSED))


class ChecksThatRanNothingSaySo(unittest.TestCase):
    def test_security_scan_of_nothing_is_not_secure(self):
        root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        report = SecurityVault(root).scan_repo()
        self.assertEqual(report.status, "NOT_SCANNED")
        self.assertIsNone(report.security_score)
        self.assertNotIn("passed", " ".join(report.recommendations).lower())

    def test_a_clean_scan_says_it_is_a_pattern_scan(self):
        report = SecurityVault(project()).scan_repo()
        self.assertEqual(report.status, "SECURE")
        self.assertIn("not a penetration test", " ".join(report.recommendations))

    def test_no_index_html_means_not_checked(self):
        out = audit_project_page(project())
        self.assertFalse(out["ran"])
        self.assertIsNone(out["score"])
        self.assertEqual(out["viewport_status"], "NOT_CHECKED")

    def test_a_clean_page_does_not_claim_wcag_compliance(self):
        root = project()
        root.joinpath("index.html").write_text('<html><head><meta name="viewport" content="width=device-width"></head><body><p>Hi</p></body></html>')
        out = audit_project_page(root)
        self.assertTrue(out["ran"])
        self.assertIn("not a full WCAG 2.1 AA audit", out["recommendations"][0])

    def test_blast_radius_of_a_missing_file_is_unknown_not_low(self):
        out = BlastRadiusAnalyzer(project()).analyze(["devsquad/server/server.py"])
        self.assertEqual(out["risk_level"], "UNKNOWN")
        self.assertFalse(out["analyzed"])
        self.assertIn("devsquad/server/server.py", out["missing_files"])

    def test_blast_radius_with_no_files_is_unknown(self):
        self.assertEqual(BlastRadiusAnalyzer(project()).analyze([])["risk_level"], "UNKNOWN")

    def test_blast_radius_finds_real_callers_of_changed_files(self):
        root = project(PASSING_TEST, git=True)
        root.joinpath("calc.py").write_text("def add(a, b):\n    return b + a\n")
        analyzer = BlastRadiusAnalyzer(root)
        self.assertEqual(analyzer.changed_files(), ["calc.py"])
        out = analyzer.analyze(analyzer.changed_files())
        self.assertEqual(out["affected_callers_count"], 1)
        self.assertNotEqual(out["risk_level"], "UNKNOWN")


class McpToolsDoTheRealWork(unittest.TestCase):
    def test_run_test_suite_reports_a_real_failure(self):
        out = mcp_call(MCPHub(project(FAILING_TEST)), "run_test_suite")
        self.assertTrue(out["ran"])
        self.assertFalse(out["passed"])
        self.assertNotEqual(out.get("tests_executed"), 17)   # the old hardcoded answer

    def test_run_test_suite_without_tests_says_nothing_ran(self):
        out = mcp_call(MCPHub(project()), "run_test_suite")
        self.assertFalse(out["passed"])

    def test_security_audit_scans_for_real(self):
        root = project()
        root.joinpath("settings.py").write_text('OPENAI_KEY = "sk-' + "a" * 40 + '"\n')
        out = mcp_call(MCPHub(root), "security_audit")
        self.assertNotEqual(out["status"], "SECURE")
        self.assertGreaterEqual(out["critical_count"], 1)

    def test_blast_radius_tool_does_not_answer_low_for_nothing(self):
        out = mcp_call(MCPHub(project()), "ast_blast_radius", {"files": ["nope.py"]})
        self.assertEqual(out["risk_level"], "UNKNOWN")


class NoMadeUpResultsInTheCode(unittest.TestCase):
    """The exact made-up results that used to ship. If one comes back, this fails."""

    FORBIDDEN = [
        "100% PASS", "tests ran in 0.384s", "14 tests in 0.28s", "Agent acknowledged command buffer",
        "Zeta pentest completed", "Clean pentest report", "100% Secure · Zero Vulnerabilities",
        "100% Pixel-Perfect", "with verified fix!", "Clean commit generated", "Consensus reached!",
        "$14.28 saved", "cloud_fallback", "Ready to commit", '"tests_executed": 17', "verified_by_qa=True",
        "Auto-healed", "Outage auto-healed with verified regression tests", "AST Blast-Radius: 0 breaking changes",
        "# Fixed by DevSquad Bug Swarm", "random.randint(180, 420)", "database query decorators",
    ]

    def test_none_of_the_old_fakes_ship(self):
        files = [p for p in (ROOT / "devsquad").rglob("*") if p.suffix in (".py", ".html") and "__pycache__" not in p.parts]
        files += [ROOT / "index.html", ROOT / "docs" / "index.html"]
        found = [f"{p.relative_to(ROOT)}: {needle}" for p in files for needle in self.FORBIDDEN
                 if needle in p.read_text(encoding="utf-8", errors="replace")]
        self.assertEqual(found, [])


def tearDownModule():
    for tmp in project.keep:
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
