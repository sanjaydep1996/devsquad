# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The Swarm view: a run's record told as a story."""

import pathlib
import tempfile
import time
import unittest
from unittest import mock

from devsquad.core.flight_recorder import FlightRecorder
from devsquad.core.runner import TestRunResult
from devsquad.core.show import SILENT_AFTER, runs, story
from devsquad.core.staging import StagingDeck, is_proven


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
        self.assertEqual(sorted(found[0]), ["at", "goal", "id", "seconds", "state"])
        self.assertEqual(len(runs(self.root, limit=3)), 3)


if __name__ == "__main__":
    unittest.main()
