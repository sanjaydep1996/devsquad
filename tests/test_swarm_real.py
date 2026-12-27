# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""tools/swarm/real.py watches real runs in a browser and is started by hand. Here is only its judge: it must notice every way in which a run can play wrongly."""

import importlib.util
import pathlib
import unittest

SPEC = importlib.util.spec_from_file_location("real", pathlib.Path(__file__).resolve().parent.parent / "tools" / "swarm" / "real.py")
real = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(real)
SLOW, QUICK, KILLED = real.JOBS["clean"], real.JOBS["repair"], real.JOBS["crash"]
STAGES = ["PLANNING", "TEST_DESIGN", "CODING", "VERIFYING", "HEALING", "REVERIFYING", "FRESH_REVIEW", "GIT_PREP"]


class Judge(unittest.TestCase):
    def judged(self, job=SLOW, stages=STAGES, change=lambda seen: None, status="tested_green", every=5.0, end=real.PROVEN, only=None, late=1.0):
        """A run whose steps came `every` seconds, and a page that showed them five seconds each, all or only these, the first one so many seconds late."""
        steps = [{"timestamp": 0.0, "action": "ANALYSIS"}] + [{"timestamp": n * every, "action": a} for n, a in enumerate(stages)]
        lines = [line for n, (_, line) in enumerate(real.headlines(steps)) if only is None or n in only] + ([end] if end else [])
        seen = [{"at": -9.0, "line": "Before", "note": "", "mine": "", "touched": 0}]
        seen += [{"at": n * 5.0 + late, "line": line, "note": "", "mine": f"Your task: {job.goal} {real.ACTS}", "touched": 0} for n, line in enumerate(lines)]
        change(seen)
        shown, wrong = real.judge(job, steps, seen, {"status": status}, seen[-1].get("at", 99) + 5)
        return [line for line, _ in shown], wrong

    def test_a_run_that_plays_as_it_should(self):
        shown, wrong = self.judged()
        self.assertEqual(wrong, [])
        self.assertEqual((shown[0], shown[4], shown[-1]), ("Apex plans your task", "A test failed. Alpha fixes the code, try 1 of 3", "Proven. Your change is ready for you"))

    def test_a_show_that_catches_up_may_leave_out_steps_but_never_a_repair(self):
        self.assertEqual(self.judged(QUICK, every=0.5, late=3, only=[4, 7])[1], [])
        self.assertEqual(self.judged(QUICK, every=0.5, late=3, only=[3, 7])[1], ['"A test failed. Alpha fixes the code, try 1 of 3" was left out'])
        self.assertEqual(self.judged(SLOW, late=6, only=[0, 1, 2, 3, 4, 5, 7])[1], ['"Apex reads the change with fresh eyes" was left out'])

    def test_what_is_too_short_too_early_or_out_of_order(self):
        def later(seen, n=3, by=1.2):
            seen[n]["at"] += by
        self.assertEqual(self.judged(change=later)[1], ['"Alpha writes the code" stayed for only 3.80 s'])
        self.assertIn('"Alpha writes the code" came 1.0 s before it happened', self.judged(change=lambda seen: later(seen, by=-2))[1])

        def swap(seen):
            seen[1]["line"], seen[2]["line"] = seen[2]["line"], seen[1]["line"]
        self.assertIn('"Apex plans your task" doesn\'t belong there', self.judged(change=swap)[1])
        self.assertIn('"Something else" doesn\'t belong there', self.judged(change=lambda seen: seen[3].update(line="Something else"))[1])

    def test_the_ending_is_the_review_desks(self):
        self.assertEqual(self.judged(status="tested_red")[1], ['it ended with "Proven. Your change is ready for you", but on the Review Desk it is tested_red'])
        self.assertEqual(self.judged(status="unproven", end=real.UNPROVEN)[1], [])
        self.assertIn("but on the Review Desk it is tested_green", " ".join(self.judged(end="")[1]))
        self.assertIn("but on the Review Desk it is tested_green", " ".join(self.judged(end="The run stopped before its end")[1]))

    def test_the_line_about_the_320_robots_is_there_all_the_time_and_nobody_helps(self):
        self.assertIn('was missing at "Alpha writes the code"', self.judged(change=lambda seen: seen[3].update(mine=f"Your task: {SLOW.goal}"))[1][0])
        self.assertEqual(self.judged(change=lambda seen: seen[-1].update(touched=1))[1], ["somebody touched the page"])
        self.assertEqual(self.judged(change=lambda seen: seen.append({"error": "x is undefined"}))[1], ["an error on the page: x is undefined"])
        self.assertEqual(self.judged(change=lambda seen: seen.__delitem__(slice(1, None)))[1], ["it was never shown"])

    def test_a_run_that_was_killed_has_no_ending(self):
        def killed(seen, note="No news since 14:32"):
            mine = seen[-1]["mine"]
            seen[-1]["at"] -= 3   # it had only just come up
            seen += [{"at": 13.0, "line": real.AWAY, "note": "", "mine": mine, "touched": 0}, {"at": 20.0, "line": real.LINES["CODING"], "note": note, "mine": mine, "touched": 0}]
        how = {"job": KILLED, "stages": STAGES[:3], "status": "staged", "end": "", "every": 3.0}
        self.assertEqual(self.judged(change=killed, **how), (["Apex plans your task", "Gamma writes a test that has to fail first", "Alpha writes the code", real.AWAY, "Alpha writes the code"],
                                                              ['"Gamma writes a test that has to fail first" stayed for only 2.00 s']))
        self.assertIn('after a run without an ending the page says "Still going"', self.judged(change=lambda seen: killed(seen, "Still going"), **how)[1])


if __name__ == "__main__":
    unittest.main()
