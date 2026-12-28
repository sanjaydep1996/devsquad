# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""v0.7.0: the Nexus features are reachable. Routes on both servers, the Review Desk, alerts on real events,
CLI commands and Studio tabs. The features themselves are tested in test_v7_features.py."""

import contextlib
import http.client
import io
import json
import os
import pathlib
import sys
import tempfile
import threading
import unittest
from unittest import mock

from devsquad import __version__
from devsquad.cli import main as cli
from devsquad.core.context import project_mark
from devsquad.core.diff import DiffEngine
from devsquad.core.staging import StagingDeck
from devsquad.core.uae_data_guard import make_emirates_id
from devsquad.llm.providers import TemplateProvider
from devsquad.runtime.relay import AutonomousRelay
from devsquad.server.server import start_studio_server

try:
    from test_proven_tdd import BAD_CODE, GOOD_CODE, TEST, Scripted
except ImportError:
    from tests.test_proven_tdd import BAD_CODE, GOOD_CODE, TEST, Scripted

ROOT = pathlib.Path(__file__).resolve().parent.parent
EID = make_emirates_id(1990, 1234567)
EVIL = "https://evil.example"


class TempProject(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        (self.root / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "1.0.0"\nlicense = "MIT"\ndependencies = []\n')

    def run_cli(self, *args):
        out, here = io.StringIO(), os.getcwd()
        os.chdir(self.root)
        try:
            with contextlib.redirect_stdout(out):
                code = cli(list(args))
        finally:
            os.chdir(here)
        return code, out.getvalue()


class StdlibServerServesV7(TempProject):
    def setUp(self):
        super().setUp()
        self.server = start_studio_server(self.root, port=0)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def call(self, path, method="GET", body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body=json.dumps(body) if body is not None else None,
                         headers={"Content-Type": "application/json", **(headers or {})})
            r = conn.getresponse()
            raw = r.read()
            try:
                return r.status, json.loads(raw)
            except ValueError:
                return r.status, {}                                   # refusals are plain error pages
        finally:
            conn.close()

    def test_licence_check_standup_and_sbom(self):
        status, body = self.call("/api/v7/deps")
        self.assertEqual(status, 200)
        self.assertIn("summary", body)
        self.assertEqual(self.call("/api/v7/standup")[0], 200)
        self.assertEqual(self.call("/api/v7/sbom")[1].get("bomFormat"), "CycloneDX")

    def test_uae_scan_of_pasted_text(self):
        status, body = self.call("/api/v7/uae/scan", "POST", {"text": f'eid = "{EID}"'})
        self.assertEqual((status, body["counts"].get("emirates_id")), (200, 1))
        self.assertNotIn(EID, json.dumps(body))                     # findings are masked

    def test_test_data_and_notification_settings(self):
        status, body = self.call("/api/v7/data/generate", "POST", {"schema": "CREATE TABLE users (id INT, email TEXT);", "rows": 3})
        self.assertEqual((status, len(body["data"]["users"])), (200, 3))
        self.assertEqual(self.call("/api/v7/notify")[0], 200)

    def test_other_websites_still_cannot_post(self):
        status, _ = self.call("/api/v7/uae/scan", "POST", {"text": "x"}, {"Origin": EVIL})
        self.assertEqual(status, 403)

    def test_unknown_route_is_404(self):
        self.assertEqual(self.call("/api/v7/nope")[0], 404)


class FastApiServesV7(unittest.TestCase):
    def test_routes_are_declared(self):
        src = (ROOT / "devsquad/server/fastapi_app.py").read_text(encoding="utf-8")
        self.assertIn("V7Api(", src)
        self.assertIn('"/api/v7/{route:path}"', src)

    def test_routes_answer(self):
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.skipTest("fastapi is not installed")
        from devsquad.server.fastapi_app import create_app
        with tempfile.TemporaryDirectory() as tmp:
            client = TestClient(create_app(pathlib.Path(tmp)), base_url="http://localhost:8080")
            self.assertEqual(client.get("/api/v7/deps").status_code, 200)
            r = client.post("/api/v7/uae/scan", json={"text": EID}, headers={"Origin": "http://localhost:8080"})
            self.assertEqual(r.json()["counts"].get("emirates_id"), 1)

    def test_the_status_is_the_same_from_both_servers(self):
        # The Studio asks for it to know whether DevSquad is there. This server answered 500
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.skipTest("fastapi is not installed")
        from devsquad.server.fastapi_app import create_app
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_app.py").write_text("import unittest\n", encoding="utf-8")
            server = start_studio_server(root, 0)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=20)
            self.addCleanup(conn.close)
            conn.request("GET", "/api/status")
            standard = json.loads(conn.getresponse().read())
            r = TestClient(create_app(root), base_url="http://localhost:8080", raise_server_exceptions=False).get("/api/status")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json(), standard)
            self.assertEqual((standard["status"], standard["languages"]), ("online", ["python"]))
            self.assertRegex(standard["project"], r"^[0-9a-f]{12}$")

    def test_the_mark_of_a_project_tells_two_of_the_same_name_apart_and_no_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            one, two = pathlib.Path(tmp) / "a" / "shop", pathlib.Path(tmp) / "b" / "shop"
            for root in (one, two):
                root.mkdir(parents=True)
            self.assertNotEqual(project_mark(one), project_mark(two))
            self.assertEqual(project_mark(one), project_mark(one / ".." / "shop"))      # the same folder, however it's written


class ReviewDeskShowsUaeData(TempProject):
    def relay(self):
        return AutonomousRelay(provider=TemplateProvider(), root=self.root)

    def staged(self, new_code):
        task = StagingDeck(self.root).create_task("task-uae", "Store the customer")
        task.diffs = [DiffEngine.create_diff("customer.py", "", new_code)]
        return task

    def test_a_change_that_adds_an_emirates_id_is_flagged(self):
        task = self.staged(f'def save(c):\n    print("saving {EID}")\n')
        self.relay().after_tests(task)
        uae = task.review["uae_data"]
        self.assertEqual(uae["counts"].get("emirates_id"), 1)
        self.assertEqual(uae["high"], 1)                             # printed, so it ends up in logs

    def test_a_clean_change_adds_no_panel(self):
        task = self.staged("def save(c):\n    return c\n")
        self.relay().after_tests(task)
        self.assertNotIn("uae_data", task.review)

    def test_cli_review_prints_it(self):
        deck = StagingDeck(self.root)
        task = self.staged(f'EID = "{EID}"\n')
        task.review["uae_data"] = {"summary": "Found 1 emirates id.", "findings": [
            {"file": "customer.py", "line": 1, "masked": "…567", "kind": "emirates_id", "severity": "medium", "hint": "h"}]}
        deck.save_task(task)
        code, out = self.run_cli("review", "task-uae")
        self.assertEqual(code, 0)
        self.assertIn("Found 1 emirates id.", out)
        self.assertIn("customer.py:1", out)


class AlertsFireOnRealEvents(TempProject):
    def test_applying_a_change_sends_review_approved(self):
        deck = StagingDeck(self.root)
        task = deck.create_task("task-a", "Add a file")
        task.status = "tested_green"
        task.diffs = [DiffEngine.create_diff("a.py", "", "x = 1\n")]
        deck.save_task(task)
        with mock.patch("devsquad.core.staging.notify_event") as sent:
            deck.apply_task("task-a")
        sent.assert_called_once()
        self.assertEqual(sent.call_args.args[1], "review_approved")
        self.assertIn("task-a", sent.call_args.args[2] + sent.call_args.args[3])

    def test_a_green_run_sends_task_staged_and_a_red_one_ci_broken(self):
        relay = AutonomousRelay(provider=TemplateProvider(), root=self.root)
        for status, event in (("tested_green", "task_staged"), ("unproven", "task_staged"), ("tested_red", "ci_broken")):
            task = StagingDeck(self.root).create_task(f"task-{status}", "Goal")
            task.status = status
            with mock.patch("devsquad.runtime.relay.notify_event") as sent:
                relay.stage(task)
            self.assertEqual(sent.call_args.args[1], event, status)
            self.assertIsNotNone(StagingDeck(self.root).load_task(f"task-{status}"))

    def test_a_real_relay_run_sends_one_alert(self):
        (self.root / "calc.py").write_text("def add(a, b):\n    return a + b\n")
        relay = AutonomousRelay(provider=Scripted([TEST], [BAD_CODE, GOOD_CODE]), root=self.root,
                                test_command=[sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"])
        with mock.patch("devsquad.runtime.relay.notify_event") as sent:
            task = relay.run_task("Add subtract to calc", target_file="calc.py", test_file="test_calc.py")
        self.assertEqual(task.status, "tested_green")
        self.assertEqual([c.args[1] for c in sent.call_args_list], ["task_staged"])


class AlertSecretsStayOutOfGit(TempProject):
    def test_saving_a_webhook_keeps_it_out_of_git(self):
        import subprocess
        from devsquad.core.notifications import Notifier
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        Notifier(self.root).save({"slack": "https://hooks.slack.com/services/T000/B000/abcdefghijklmnopqrstuvwx"})
        out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=self.root,
                             capture_output=True, text=True, check=True).stdout
        self.assertNotIn("notifications.json", out)
        self.assertIn("pyproject.toml", out)                         # the rest of the project is still seen


class CliCommands(TempProject):
    def test_deps_reports_and_writes_an_sbom(self):
        code, out = self.run_cli("deps", "--sbom", "sbom.json")
        self.assertEqual(code, 0, out)
        self.assertIn("No dependencies found.", out)
        self.assertEqual(json.loads((self.root / "sbom.json").read_text())["bomFormat"], "CycloneDX")

    def test_uae_scan_fails_when_it_finds_something(self):
        self.assertEqual(self.run_cli("uae-scan")[0], 0)
        (self.root / "seed.py").write_text(f'print("{EID}")\n')
        code, out = self.run_cli("uae-scan")
        self.assertEqual(code, 1)
        self.assertIn("seed.py:1", out)
        self.assertNotIn(EID, out)

    def test_standup_prints_each_agent(self):
        code, out = self.run_cli("standup")
        self.assertEqual(code, 0)
        for agent in ("Apex", "Alpha", "Beta", "Gamma"):
            self.assertIn(agent, out)

    def test_testdata_writes_seed_files(self):
        (self.root / "schema.sql").write_text("CREATE TABLE users (id INT PRIMARY KEY, email TEXT);")
        code, out = self.run_cli("testdata", "schema.sql", "--rows", "3")
        self.assertEqual(code, 0, out)
        data = json.loads((self.root / ".devsquad/synthetic/seed-42.json").read_text())
        self.assertEqual(len(data["users"]), 3)


class StudioPage(unittest.TestCase):
    PAGE = (ROOT / "devsquad/web/studio.html").read_text(encoding="utf-8")

    def test_workshop_has_the_v7_tabs(self):
        self.assertIn('fetch("/api/v7/"', self.PAGE)
        for tab in ("standup", "testdata", "deps", "uae", "alerts"):
            self.assertIn(f'data-tab="{tab}"', self.PAGE)
            self.assertIn(f'id="ws-{tab}"', self.PAGE)

    def test_review_desk_shows_uae_findings(self):
        self.assertIn("rv.uae_data", self.PAGE)


class Version(unittest.TestCase):
    def test_this_is_070_or_later(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertGreaterEqual(tuple(int(n) for n in __version__.split(".")[:2]), (0, 7), __version__)
        self.assertIn(f"## [{__version__}]", changelog)      # every version has its changelog entry
        self.assertIn("## [0.7.0]", changelog)


if __name__ == "__main__":
    unittest.main()
