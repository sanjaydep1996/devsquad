# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The Swarm view: a run's record told as a story, and the page that plays it."""

import http.client
import json
import pathlib
import re
import tempfile
import threading
import time
import unittest
from unittest import mock

from devsquad.core.flight_recorder import FlightRecorder
from devsquad.core.runner import TestRunResult
from devsquad.core.show import SILENT_AFTER, _clean, runs, story
from devsquad.core.staging import StagingDeck, is_proven
from devsquad.server import swarm_page
from devsquad.server.server import SECURITY_HEADERS, start_studio_server

try:
    from fastapi.testclient import TestClient
    from devsquad.server.fastapi_app import create_app
except (ImportError, RuntimeError):  # FastAPI is optional
    TestClient = None

try:
    import tomllib   # Python 3.11+
except ImportError:  # 3.10 has no TOML reader in the standard library
    tomllib = None

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = ROOT / "devsquad" / "web" / "swarm"
# What each kind of the page's files must be served as
FILES = {"": "text/html; charset=utf-8", "app.js": "text/javascript", "scene.js": "text/javascript", "style.css": "text/css", "robot.json": "application/json",
         "pano.webp": "image/webp", "preview.jpg": "image/jpeg", "archivo.woff2": "font/woff2", "credits.txt": "text/plain", "three/three.module.min.js": "text/javascript"}


def brought():
    """Every file that came with the page, without what running the scripts leaves behind."""
    return [p for folder in (PAGE, ROOT / "tools" / "swarm") for p in folder.rglob("*") if p.is_file() and not {"__pycache__", "work"} & set(p.relative_to(ROOT).parts)]


class StoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def record(self, run_id, *actions, ago=0, goal="Add login", message=None):
        """One event per action, a second apart, the last one `ago` seconds old."""
        rec = FlightRecorder(self.root)
        start = time.time() - ago - len(actions) + 1
        for i, action in enumerate(actions):
            with mock.patch("devsquad.core.flight_recorder.time.time", return_value=start + i):
                rec.record_event(run_id, i + 1, "Apex", action, payload={"message": f"{action} happened" if message is None else message, "goal": goal})

    def outcome(self, run_id, status, proven=True, passed=True, output="Ran 3 tests\n\nOK", verdict="The verdict.", **tdd):
        deck = StagingDeck(self.root)
        task = deck.create_task(run_id, "Add login")
        task.status, task.tdd = status, {"verdict": verdict, "proven": proven, **tdd}
        task.test_result = TestRunResult(passed=passed, exit_code=0 if passed else 1, duration_s=1.0, command="python3 -m unittest", output=output)
        deck.save_task(task)

    def state(self, run_id):
        return story(self.root, run_id)["state"]

    def test_a_run_becomes_stages_in_the_order_they_happened(self):
        self.record("task-1", "PLANNING", "TEST_DESIGN", "CODING", "VERIFYING", "HEALING", "REVERIFYING")
        s = story(self.root, "task-1")
        self.assertEqual([(x["stage"], x["try"]) for x in s["stages"]], [("plan", 0), ("test", 0), ("code", 0), ("check", 0), ("fix", 1), ("check", 1)])
        self.assertEqual(s["state"], "running")
        self.assertEqual([round(x["at"]) for x in s["stages"]], [0, 1, 2, 3, 4, 5])
        self.assertEqual([(x["agent"], x["text"], round(x["at"])) for x in s["steps"]][:2], [("Apex", "PLANNING happened", 0), ("Apex", "TEST_DESIGN happened", 1)])
        self.assertEqual((s["id"], s["goal"], s["reason"]), ("task-1", "Add login", ""))
        self.assertAlmostEqual(s["at"], time.time() - 5, delta=2)
        self.assertAlmostEqual(s["seconds"], 5, delta=2)

    def test_review_and_packing_are_stages_and_other_steps_are_not(self):
        self.record("task-1", "ANALYSIS", "FRESH_REVIEW", "FRESH_REVIEW_DONE", "GIT_PREP", "STAGED")
        s = story(self.root, "task-1")
        self.assertEqual([x["stage"] for x in s["stages"]], ["review", "pack"])
        self.assertEqual(len(s["steps"]), 5)

    def test_the_outcome_comes_from_the_review_desk(self):
        for status, state in (("tested_green", "proven"), ("applied", "proven"), ("tested_red", "unproven"), ("unproven", "unproven")):
            with self.subTest(status):
                self.record(f"task-{status}", "PLANNING", "STAGED", ago=600)
                self.outcome(f"task-{status}", status, **({"applied_from": "tested_green"} if status == "applied" else {}))
                s = story(self.root, f"task-{status}")
                self.assertEqual((s["state"], s["reason"]), (state, "The verdict."))
                self.assertAlmostEqual(s["seconds"], 1, delta=0.1)   # a finished run stops counting

    def test_what_was_decided_about_the_change_is_told_in_the_list_and_in_the_story(self):
        self.record("task-1", "PLANNING", "STAGED")
        for status, decision in (("tested_green", ""), ("applied", "applied"), ("rejected", "rejected"), ("unproven", ""), ("tested_red", ""), ("failed", ""), (["odd"], "")):
            with self.subTest(status):   # one after another: the list remembers finished runs, and a decision changes them
                self.outcome("task-1", status)
                self.assertEqual((story(self.root, "task-1")["decision"], runs(self.root)[0]["decision"]), (decision, decision))

    def test_a_change_that_was_rolled_back_counts_as_rejected(self):
        self.record("task-1", "PLANNING", "STAGED")
        self.outcome("task-1", "applied", applied_from="tested_green")
        StagingDeck(self.root).rollback_task("task-1")
        s = story(self.root, "task-1")
        self.assertEqual((s["state"], s["decision"]), ("proven", "rejected"))

    def test_a_forced_change_that_was_rolled_back_proves_nothing(self):
        self.record("task-1", "PLANNING", "STAGED")
        self.outcome("task-1", "tested_red", passed=False)
        deck = StagingDeck(self.root)
        deck.apply_task("task-1", force=True)
        deck.rollback_task("task-1")
        s = story(self.root, "task-1")
        self.assertEqual((s["state"], s["decision"], s["reason"]), ("unproven", "rejected", "The verdict."))

    def test_a_run_saved_as_failed_is_stopped_also_when_its_last_step_was_lost(self):
        self.record("task-1", "PLANNING", "CODING", ago=600)      # a full disk: RUN_FAILED was never recorded
        self.outcome("task-1", "failed", verdict="The run failed before it finished: no space left")
        s = story(self.root, "task-1")
        self.assertEqual((s["state"], s["reason"], runs(self.root)[0]["state"]), ("stopped", "The run failed before it finished: no space left", "stopped"))
        self.assertAlmostEqual(s["seconds"], 1, delta=0.1)

    def test_nothing_is_decided_while_a_run_is_going_on_or_after_a_crash(self):
        self.record("task-1", "PLANNING")
        self.record("task-2", "PLANNING", "RUN_FAILED")
        self.assertEqual([r["decision"] for r in runs(self.root)], ["", ""])

    def test_forcing_a_run_onto_the_project_proves_nothing(self):
        cases = {"red": dict(passed=False, applied_from="tested_red"), "never-failed": dict(proven=False, applied_from="unproven"),
                 "no-tests": dict(output="Ran 0 tests\n\nOK", applied_from="unproven"), "changed-packages": dict(applied_from="unproven"),
                 "no-record": dict(proven=None)}
        for name, record in cases.items():
            for status in ("applied", "rejected"):
                with self.subTest(name=name, status=status):
                    self.record(f"{name}-{status}", "PLANNING", "STAGED")
                    self.outcome(f"{name}-{status}", status, **record)
                    self.assertEqual(self.state(f"{name}-{status}"), "unproven")

    def test_applied_means_proven_only_where_the_review_desk_says_so(self):
        self.record("task-1", "PLANNING", "STAGED")
        self.outcome("task-1", "applied")   # no record of what it was applied from
        self.assertFalse(is_proven(StagingDeck(self.root).load_task("task-1")))
        self.assertEqual(self.state("task-1"), "unproven")

    def test_a_run_rejected_after_installed_packages_changed_is_unproven(self):
        self.record("task-1", "PLANNING", "DEPENDENCIES_CHANGED", "STAGED")
        self.outcome("task-1", "rejected")
        self.assertEqual(self.state("task-1"), "unproven")

    def test_a_proven_run_stays_proven_when_rolled_back_or_rejected(self):
        self.record("task-1", "PLANNING", "STAGED")
        self.outcome("task-1", "rejected")
        self.assertEqual(self.state("task-1"), "proven")

    def test_a_finished_record_counts_as_running_until_its_outcome_is_saved(self):
        self.record("task-1", "PLANNING", "STAGED")
        self.assertEqual(self.state("task-1"), "running")
        StagingDeck(self.root).create_task("task-1", "Add login")   # on disk, still "staged"
        self.assertEqual(self.state("task-1"), "running")
        self.assertEqual(runs(self.root)[0]["state"], "running")
        self.outcome("task-1", "tested_green")
        self.assertEqual(runs(self.root)[0]["state"], "proven")

    def test_a_crash_is_stopped_with_its_reason(self):
        self.record("task-1", "PLANNING", "RUN_FAILED", ago=600)
        s = story(self.root, "task-1")
        self.assertEqual((s["state"], s["reason"]), ("stopped", "RUN_FAILED happened"))
        self.assertAlmostEqual(s["seconds"], 1, delta=0.1)
        self.outcome("task-1", "failed")
        self.assertEqual(story(self.root, "task-1")["reason"], "RUN_FAILED happened")

    def test_a_silent_run_stops_counting_at_its_last_news(self):
        self.record("task-1", "PLANNING", "CODING", "VERIFYING", ago=4000)
        self.assertAlmostEqual(story(self.root, "task-1")["seconds"], 2, delta=0.1)
        self.assertAlmostEqual(runs(self.root)[0]["seconds"], 2, delta=0.1)

    def test_five_minutes_without_news_is_silent(self):
        self.assertEqual(SILENT_AFTER, 300.0)
        self.record("task-1", "PLANNING", ago=301)
        self.record("task-2", "PLANNING", ago=290)
        self.assertEqual((self.state("task-1"), self.state("task-2")), ("silent", "running"))

    def test_a_half_written_line_and_a_foreign_file_are_skipped(self):
        self.record("task-1", "PLANNING")
        logs = FlightRecorder(self.root).logs_dir
        with open(logs / "task-1.jsonl", "ab") as f:
            f.write(b'[1]\n"text"\n{"action": "CODING"}\n{"action": "CODING", "timestamp": "soon"}\n{"action": "CODING", "timestamp": NaN}\n'
                    b'{"action": 7, "timestamp": 1}\n' + b'{"action": "CODING", "timestamp": 1' + b"0" * 400 + b'}\n' + b"[" * 100000 + b'\n\xff\xfe\n{"step": 2, "action": "COD\xc3')
        (logs / "notes.txt").write_text("hello", encoding="utf-8")
        (logs / "junk.jsonl").write_bytes(b"not json\n{}\n")
        (logs / "empty.jsonl").write_bytes(b"")
        (logs / "folder.jsonl").mkdir()
        (logs / "a b.jsonl").write_bytes((logs / "task-1.jsonl").read_bytes())
        self.assertEqual([r["id"] for r in runs(self.root)], ["task-1"])
        self.assertEqual(len(story(self.root, "task-1")["steps"]), 1)
        self.assertIsNone(story(self.root, "junk"))
        self.assertIsNone(story(self.root, "folder"))
        self.assertIsNone(story(self.root, "nobody"))

    def test_a_record_that_holds_nonsense_breaks_nothing(self):
        logs = FlightRecorder(self.root).logs_dir
        (logs / "task-1.jsonl").write_text('{"action": "PLANNING", "timestamp": 1, "agent": null, "payload": [1]}\n', encoding="utf-8")
        deck = StagingDeck(self.root)
        task = deck.create_task("task-1", "From the desk")
        task.status, task.tdd = "applied", ["nonsense"]
        deck.save_task(task)
        s = story(self.root, "task-1")
        self.assertEqual((s["goal"], s["state"], s["reason"], s["steps"][0]["text"]), ("From the desk", "unproven", "", ""))

    def test_terminal_codes_and_control_characters_are_taken_out(self):
        nasty = "one\r\n\x1b[31mtwo\x1b[0m\x1b]0;title\x07\x00\x0bthree\u2028four\x9b\ud800 <b>five</b>"
        self.record("task-1", "PLANNING", "RUN_FAILED", goal=nasty, message=nasty)
        s = story(self.root, "task-1")
        for text in (s["goal"], s["steps"][0]["text"], s["reason"], runs(self.root)[0]["goal"]):
            self.assertEqual(text, "one two three four <b>five</b>")

    def test_a_terminal_code_without_its_end_swallows_nothing(self):
        for text, clean in {"Before \x1b]0;title and the rest": "Before 0;title and the rest", "Before \x1b]0;title\x1b[31m red": "Before 0;title red", "Before \x1b[31": "Before 31",
                            "Before \x1b]0;title\x07 after": "Before after", "Before \x1b]8;;https://example.com\x1b\\link\x1b]8;;\x1b\\ after": "Before link after", "Before \x1b": "Before"}.items():
            with self.subTest(text):
                self.assertEqual(_clean(text, 400), clean)

    def test_a_long_goal_is_cut_at_140_characters(self):
        self.record("task-1", "PLANNING", goal="g" * 5000, message="m" * 5000)
        s = story(self.root, "task-1")
        self.assertEqual((s["goal"], s["steps"][0]["text"]), ("g" * 140, "m" * 400))
        self.assertEqual(runs(self.root)[0]["goal"], "g" * 140)

    def test_an_unsafe_id_is_none(self):
        self.record("x", "PLANNING")
        for bad in ("../x", "", "a" * 300, "x\n", "x/", None):
            with self.subTest(bad=bad):
                self.assertIsNone(story(self.root, bad))

    def test_no_runs_yet_is_an_empty_list(self):
        self.assertEqual(runs(self.root), [])

    def test_five_hundred_runs_answer_in_half_a_second_with_the_newest_hundred(self):
        for i in range(500):
            self.record(f"task-{i:03}", "PLANNING", "CODING", "STAGED", ago=10000 - i * 10)
            self.outcome(f"task-{i:03}", "tested_green")
        for _ in range(2):   # the first time and again
            began = time.perf_counter()
            found = runs(self.root)
            self.assertLess(time.perf_counter() - began, 0.5)
            self.assertEqual([r["id"] for r in found], [f"task-{i:03}" for i in range(499, 399, -1)])
        self.assertEqual(sorted(found[0]), ["at", "decision", "goal", "id", "seconds", "state"])
        self.assertEqual(len(runs(self.root, limit=3)), 3)


class PageTests(unittest.TestCase):
    """The standard server."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.serve()

    def serve(self):
        server = start_studio_server(root=self.root, port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def get(self, path, method="GET", **headers):
        """(status, headers, body) for the path exactly as written. A header sent twice comes back with both values."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        names = {name for name, _ in response.getheaders()}
        return response.status, {name.lower(): ", ".join(response.headers.get_all(name)) for name in names}, response.read()

    def test_the_page_and_its_files_are_served(self):
        # Every file there is, so one of a kind the server doesn't know yet can't be forgotten
        names = [p.relative_to(PAGE).as_posix() for p in PAGE.rglob("*") if p.is_file() and not p.name.startswith(".")]
        self.assertEqual([n for n in FILES if n and n not in names], [])
        for name in ["", *names]:
            with self.subTest(name):
                status, headers, body = self.get("/swarm/" + name)
                self.assertEqual(status, 200)
                self.assertTrue(headers["content-type"].startswith(FILES.get(name, "")) and headers["content-type"], headers["content-type"])
                self.assertEqual(headers["cache-control"], "no-cache")
                if name in ("", "index.html"):
                    body = body.replace(b" data-own", b"", 1)
                self.assertEqual(body, (PAGE / (name or "index.html")).read_bytes())
        status, _, body = self.get("/swarm/?run=task-1")
        self.assertEqual(status, 200)
        self.assertIn(b"<body data-own ", body)   # DevSquad is behind it
        self.assertNotIn(b"<body data-own", (PAGE / "index.html").read_bytes())   # the file, which the public site serves, doesn't say so
        status, headers, _ = self.get("/swarm")
        self.assertEqual((status, headers["location"]), (301, "/swarm/"))

    def test_only_the_pages_own_files_are_served(self):
        for path in ("/swarm/../studio.html", "/swarm/%2e%2e/", "/swarm/%2e%2e/studio.html", "/swarm/%2e%2e%2fstudio.html",
                     "/swarm/nothing.js", "/swarm/three", "/swarm/three/", "/swarm//index.html"):
            with self.subTest(path):
                status, _, body = self.get(path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"DevSquad Studio", body)
        for path in ("/swarm/../studio.html", "/swarm/three/../index.html", "/swarm/" + str(PAGE / "app.js"), "/swarm/..", "/other/app.js"):
            self.assertEqual(swarm_page.page(path)[0], 404, path)

    def test_the_studio_may_frame_it_and_nobody_else(self):
        for name in ("", "app.js"):
            _, headers, _ = self.get("/swarm/" + name)
            policy = headers["content-security-policy"]
            self.assertEqual(policy, "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                                     "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
            self.assertIn("frame-ancestors 'self'", policy)
            self.assertEqual((headers["x-frame-options"], headers["x-content-type-options"], headers["referrer-policy"]), ("SAMEORIGIN", "nosniff", "no-referrer"))
        for studio in ("/", "/studio"):      # and nobody may frame that one
            headers = self.get(studio)[1]
            self.assertEqual({name: headers.get(name.lower()) for name, _ in SECURITY_HEADERS}, dict(SECURITY_HEADERS))
            self.assertEqual(headers["x-frame-options"], "DENY")
            self.assertIn("frame-ancestors 'none'", headers["content-security-policy"])

    def test_the_news_of_a_run(self):
        status, _, body = self.get("/api/v7/swarm/runs")
        self.assertEqual((status, json.loads(body)["runs"]), (200, []))
        self.assertAlmostEqual(json.loads(body)["now"], time.time(), delta=30)   # DevSquad's own time: the page's clock may stand still while a computer sleeps
        rec = FlightRecorder(self.root)
        for i, action in enumerate(("PLANNING", "CODING")):
            rec.record_event("task-1", i + 1, "Apex", action, payload={"message": f"{action} happened", "goal": "Add <login>"})
        status, _, body = self.get("/api/v7/swarm/runs")
        self.assertEqual(status, 200)
        self.assertEqual([(r["id"], r["goal"], r["state"]) for r in json.loads(body)["runs"]], [("task-1", "Add <login>", "running")])
        status, _, body = self.get("/api/v7/swarm/runs/task-1")
        self.assertEqual(status, 200)
        found = json.loads(body)
        self.assertEqual(([s["stage"] for s in found["stages"]], [s["text"] for s in found["steps"]]), (["plan", "code"], ["PLANNING happened", "CODING happened"]))
        for bad in ("task-2", "..", "a%2Fb", "task-1/more", "x" * 81):
            with self.subTest(bad):
                self.assertEqual(self.get("/api/v7/swarm/runs/" + bad)[0], 404)

    def test_head_does_not_wait_for_the_stream_of_steps(self):
        self.assertEqual(self.get("/api/events", "HEAD")[0], 200 if type(self) is PageTests else 404)     # the FastAPI server has no such stream

    def test_other_websites_get_nothing(self):
        paths = ("/swarm", "/swarm/", "/swarm/app.js", "/api/v7/swarm/runs", "/api/v7/swarm/runs/task-1", "/api/v7//swarm/runs")
        for path in paths:
            for headers in ({"Origin": "https://example.com"}, {"Origin": "null"}, {"Host": "example.com"}):
                for method in ("GET", "HEAD"):
                    with self.subTest(method=method, path=path, **headers):
                        self.assertEqual(self.get(path, method, **headers)[0], 403)
        own = {"Origin": f"http://127.0.0.1:{self.port}"}   # browsers name the origin for a page's own modules and fonts
        self.assertEqual([self.get(p, **own)[0] for p in ("/swarm/app.js", "/api/v7/swarm/runs")], [200, 200])

    @mock.patch("devsquad.server.v7_api.time.time", return_value=1700000000.5)   # the list says what time it is, and two questions shouldn't differ in that
    def test_head_is_answered_like_get_without_the_body(self, _):
        own = {"Origin": f"http://127.0.0.1:{self.port}"}
        for path, status in {"/": 200, "/studio": 200, "/swarm": 301, "/swarm/": 200, "/swarm/app.js": 200, "/swarm/no.js": 404, "/api/status": 200,
                             "/api/v7/swarm/runs": 200, "/api/v7/swarm/runs/none": 404, "/nothing": 404}.items():
            with self.subTest(path):
                (got, got_headers, body), (head, headers, nothing) = self.get(path, **own), self.get(path, "HEAD", **own)
                self.assertEqual((got, head, nothing), (status, status, b""))
                same = ("content-type", "content-length", "location", "content-security-policy")
                self.assertEqual([headers.get(n) for n in same], [got_headers.get(n) for n in same])

    def test_the_page_asks_no_other_website_for_anything(self):
        """Its own policy would block it, so an address may only be a link a person clicks or a note about the page for others."""
        for path in PAGE.rglob("*"):
            if path.suffix not in (".html", ".css", ".js") or path.parent.name == "three":
                continue
            text = path.read_text(encoding="utf-8")
            text = re.sub(r'<a\b[^>]*>|<meta property="og:[^>]*>', "", text)
            self.assertEqual(re.findall(r"(?i)(?:https?:|wss?:|(?<=[\"'(=]))//[a-z0-9-]+\.[a-z]{2,}[^\"' )<]*", text), [], path.name)
        for path in PAGE.rglob("*.js"):
            if path.name == "three.module.min.js":   # loads nothing; its own text only looks like it in places
                continue
            for wanted in re.findall(r"""(?:\bfrom|\bimport)\s*\(?\s*["']([^"']+)["']""", path.read_text(encoding="utf-8")):
                self.assertTrue(wanted.startswith("."), f"{path.name} loads {wanted}")

    def test_the_files_name_no_assistant_no_scratch_folder_and_no_session(self):
        names = re.compile(("cla" "ude|anthro" "pic|scratch" "pad|session_[0-9a-z]{12,}").encode(), re.I)
        found = brought()
        self.assertGreater(len(found), 30)
        for path in found:
            self.assertIsNone(names.search(path.read_bytes()), path.relative_to(ROOT).as_posix())

    def test_the_files_carry_the_projects_header(self):
        for path in brought():
            if path.suffix in (".py", ".js", ".css", ".html") and path.parent.name != "three":
                top = path.read_text(encoding="utf-8")[:400]
                self.assertIn("Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.", top, path.name)

    @unittest.skipIf(tomllib is None, "needs Python 3.11+ to read pyproject.toml")
    def test_the_package_brings_the_page_along(self):
        package = ROOT / "devsquad"
        patterns = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["package-data"]["devsquad"]
        shipped = {p for pattern in patterns for p in package.glob(pattern)}
        files = [p for p in PAGE.rglob("*") if p.is_file()]
        self.assertIn(PAGE / "three" / "three.module.min.js", files)
        self.assertEqual([p.name for p in files if p not in shipped], [])


@unittest.skipIf(TestClient is None, "FastAPI isn't installed")
class FastApiPageTests(PageTests):
    """The same, on the optional FastAPI server."""

    def serve(self):
        self.client, self.port = TestClient(create_app(self.root), base_url="http://localhost:8080"), 8080

    def get(self, path, method="GET", **headers):
        r = self.client.request(method, path, headers=headers, follow_redirects=False)
        return r.status_code, {name.lower(): ", ".join(r.headers.get_list(name)) for name in r.headers}, r.content


if __name__ == "__main__":
    unittest.main()
