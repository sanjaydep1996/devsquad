# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""tools/swarm/real.py watches real runs in a browser and is started by hand. Here is only its judge: it must notice every way in which a run can play wrongly,
and every run that isn't the one it was made to be."""

import importlib.util
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location("real", pathlib.Path(__file__).resolve().parent.parent / "tools" / "swarm" / "real.py")
real = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(real)
CLEAN, REPAIR, UNPROVEN, CRASH, FAILS, DESK = (real.JOBS[name] for name in ("clean", "repair", "unproven", "crash", "fails", "desk"))
PLAIN = ["PLANNING", "TEST_DESIGN", "CODING", "VERIFYING", "FRESH_REVIEW", "GIT_PREP"]
FIXED = PLAIN[:4] + ["HEALING", "REVERIFYING"] + PLAIN[4:]


class Judge(unittest.TestCase):
    def judged(self, job=CLEAN, stages=PLAIN, change=lambda seen: None, status="", every=5.0, end=real.PROVEN, only=None, late=1.0, **how):
        """A run whose steps came `every` seconds, and a page that showed them five seconds each, all or only these, the first one so many seconds late."""
        steps = [{"timestamp": 0.0, "action": "ANALYSIS"}] + [{"timestamp": n * every, "action": a} for n, a in enumerate(stages)]
        steps += [{"timestamp": len(stages) * every, "action": "STAGED"}] if end else []
        lines = [line for n, (_, line) in enumerate(real.headlines(steps)) if only is None or n in only] + ([end] if end else [])
        there = {"note": "", "mine": f"Your task: {job.goal} {real.ACTS}", "touched": 0, "mode": "ready"}
        seen = [{**there, "at": -9.0, "line": "Before", "mine": ""}] + [{**there, "at": n * 5.0 + late, "line": line} for n, line in enumerate(lines)]
        change(seen)
        how.setdefault("said", real.CHAT[job.ends])
        shown, wrong = real.judge(job, steps, seen, {"status": status or job.ends}, seen[-1].get("at", 99) + 5, **how)
        return [line for line, *_ in shown], wrong

    def quick(self, **how):
        """The repair with answers at once: its work is over in four seconds."""
        return self.judged(REPAIR, FIXED, every=0.5, **{"late": 3, "only": [4, 7], **how})

    def test_runs_that_play_as_they_should(self):
        self.assertEqual(self.judged(), ([line for _, line in real.headlines([{"timestamp": 0, "action": a} for a in PLAIN])] + ["Proven. Your change is ready for you"], []))
        self.assertEqual(self.quick(), (["A test failed. Alpha fixes the code, try 1 of 3", "Delta packs it up for you", "Proven. Your change is ready for you"], []))
        self.assertEqual(self.judged(UNPROVEN, end=real.UNPROVEN)[1], [])

    def test_the_run_it_was_made_for(self):
        self.assertEqual(self.judged(REPAIR, every=0.5, late=3, only=[3, 5])[1], ["this run was made for 1 repair, but DevSquad recorded 0", "this run was made for 1 repair, but the page showed 0"])
        self.assertEqual(self.judged(stages=FIXED)[1], ["this run was made for 0 repairs, but DevSquad recorded 1", "this run was made for 0 repairs, but the page showed 1"])
        self.assertEqual(self.judged(UNPROVEN, status="tested_green")[1], ["on the Review Desk it is tested_green, but this run was made to be unproven"])
        self.assertEqual(self.judged(status="unproven", end=real.UNPROVEN)[1], ["on the Review Desk it is unproven, but this run was made to be tested_green"])
        self.assertEqual(self.judged(status="nowhere", end=real.UNPROVEN)[1], ["it isn't on the Review Desk"])

    def test_the_ending_is_the_review_desks(self):
        self.assertEqual(self.judged(end=real.UNPROVEN)[1], ['it ended with "Not proven", but on the Review Desk it is tested_green'])
        self.assertEqual(self.judged(end="")[1], ['it ended with "Delta packs it up for you", but on the Review Desk it is tested_green'])
        self.assertEqual(self.judged(end=real.STOPPED)[1], ['it ended with "The run stopped before its end", but on the Review Desk it is tested_green'])

    def test_only_a_show_that_catches_up_may_leave_out_steps_and_never_a_repair(self):
        self.assertEqual(self.quick(only=[3, 7])[1], ["this run was made for 1 repair, but the page showed 0"])
        self.assertEqual(self.judged(late=5, only=[0, 1, 2, 3, 5])[1], ['"Apex reads the change with fresh eyes" was left out'])

    def test_what_is_too_short_too_early_too_late_or_out_of_order(self):
        def later(seen, n=3, by=1.2):
            seen[n]["at"] += by
        self.assertEqual(self.judged(change=later)[1], ['"Alpha writes the code" stayed for only 3.80 s'])
        self.assertIn('"Alpha writes the code" came 1.0 s before it happened', self.judged(change=lambda seen: later(seen, by=-2))[1])
        minute = self.judged(late=61)[1]
        self.assertEqual((len(minute), minute[0], minute[-1]), (7, '"Apex plans your task" came 61.0 s after it happened', '"Proven. Your change is ready for you" came 61.0 s after it happened'))
        self.assertEqual(len(self.quick(late=60)[1]), 3)
        self.assertEqual(self.quick(late=16)[1], [])      # the ending comes 22 seconds after the last step
        self.assertEqual(self.quick(late=16.5)[1], ['"Proven. Your change is ready for you" came 22.5 s after it happened'])

        def swap(seen):
            seen[1]["line"], seen[2]["line"] = seen[2]["line"], seen[1]["line"]
        self.assertIn('"Apex plans your task" doesn\'t belong there', self.judged(change=swap)[1])
        self.assertIn('"Something else" doesn\'t belong there', self.judged(change=lambda seen: seen[3].update(line="Something else"))[1])

    def test_the_robots_are_there_and_nobody_helps(self):
        self.assertIn('was missing at "Alpha writes the code"', self.judged(change=lambda seen: seen[3].update(mine=f"Your task: {CLEAN.goal}"))[1][0])
        self.assertEqual(self.judged(change=lambda seen: seen[-1].update(touched=1))[1], ["somebody touched the page"])
        self.assertEqual(self.judged(change=lambda seen: [s.update(touched=4) for s in seen])[1], [], "that was at the end of the run before")
        self.assertEqual(self.judged(change=lambda seen: seen.append({"error": "x is undefined"}))[1], ["an error on the page: x is undefined"])
        self.assertEqual(self.judged(change=lambda seen: seen.__delitem__(slice(1, None)))[1], ["it was never shown"])
        plain = lambda seen: [s.update(mode="plain") for s in seen]
        self.assertEqual(self.judged(change=plain)[1], ["the page told it in words, without the robots"])
        self.assertEqual(self.judged(change=plain, words=True)[1], [])
        self.assertEqual(self.judged(words=True)[1], ["the page showed the robots, but this was about the words"])

    def test_the_chat_says_how_it_ended(self):
        self.assertEqual(self.judged(UNPROVEN, end=real.UNPROVEN, said="Done.")[1], ['the chat says "Done."'])
        self.assertEqual(self.judged(said=real.CHAT["unproven"])[1], [f'the chat says "{real.CHAT["unproven"]}"'])
        self.assertEqual(self.judged(said=None)[1], [])   # a run from the command line isn't in the chat

    def killed(self, line=real.STOPPED, note=real.KILLED, comes=18.5, back=16.0, change=lambda seen: None):
        """DevSquad is killed after 13 seconds, in the middle of the third step, and is back three seconds later."""
        def kill(seen):
            seen += [{**seen[-1], "at": 13.0, "line": real.AWAY}] + ([{**seen[-1], "at": comes, "line": line, "note": note}] if line else [])
            change(seen)
        return self.judged(CRASH, PLAIN[:3], every=4.5, end="", change=kill, back=back)

    def test_a_run_that_was_killed_is_stopped_once_devsquad_is_back(self):
        self.assertEqual(self.killed(), (["Apex plans your task", "Gamma writes a test that has to fail first", "Alpha writes the code", real.AWAY, "The run stopped before its end"], []))
        self.assertEqual(self.killed(note="No news since 14:32")[1], ['the page says why it stopped: "No news since 14:32"'])
        self.assertEqual(self.killed(line="Alpha writes the code")[1][0], 'it ended with "Alpha writes the code", but on the Review Desk it is staged')

    def test_a_run_that_fails_at_once_is_played_with_its_reason(self):
        def failed(note=real.BROKE, **how):
            return self.judged(FAILS, ["PLANNING"], every=0.2, end=real.STOPPED, late=3, change=lambda seen: seen[-1].update(note=note), **how)
        self.assertEqual(failed(), (["Apex plans your task", "The run stopped before its end"], []))
        self.assertEqual(failed(note="Something else")[1], ['the page says why it stopped: "Something else"'])
        self.assertEqual(failed(status="staged")[1], ["on the Review Desk it is staged, but this run was made to be failed"])
        self.assertEqual(self.judged(FAILS, ["PLANNING"], change=lambda seen: seen.__delitem__(slice(1, None)))[1], ["it was never shown"])

    def test_the_desk_has_to_show_the_run_that_was_on_show(self):
        right = {"text": f"{DESK.goal} Task ID: task-1 Status: tested_green", "marked": ["task-1"], "waiting": 2, "apply": True}
        said = lambda **how: real.judge_desk(DESK, "task-1", {**right, **how})
        self.assertEqual(said(), [])
        self.assertEqual(said(text="Fix the header Task ID: task-0 Status: tested_green")[0], 'the desk shows "Fix the header Task ID: task-0 Status: tested_green"')
        self.assertEqual(said(text=f"{DESK.goal} Task ID: task-1 Status: staged")[0], f'the desk shows "{DESK.goal} Task ID: task-1 Status: staged"')
        self.assertEqual((said(marked=[]), said(marked=["task-0"])), (["marked in the list is nothing"], ["marked in the list is task-0"]))
        self.assertEqual(said(waiting=1), ["there was no older change beside it, so this says nothing"])
        self.assertEqual(said(apply=False), ["there's no button to apply it"])

    def test_the_page_may_not_say_for_long_that_devsquad_is_away(self):
        self.assertEqual(self.killed(comes=26.0)[1], [])
        self.assertEqual(self.killed(comes=26.5)[1], ['"The run stopped before its end" came 10.5 s after DevSquad was back'])
        self.assertIn(f'it ended with "{real.AWAY}", but on the Review Desk it is staged', self.killed(line="")[1])
        self.assertEqual(self.judged(change=lambda seen: seen.insert(4, {**seen[3], "at": 14.0, "line": real.AWAY}))[1], ["the page said that DevSquad is away, but it was there"])


class Programs(unittest.TestCase):
    def test_pytest_beside_the_python_that_runs_this_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("pytest", "node"):
                (pathlib.Path(tmp) / name).write_text("#!/bin/sh\n")
                (pathlib.Path(tmp) / name).chmod(0o755)
            with mock.patch.object(sys, "executable", os.path.join(tmp, "python")), mock.patch.dict(os.environ, {"PATH": "/nowhere"}):
                self.assertEqual(real.missing(), [])
                self.assertEqual(real.DevSquad(pathlib.Path(tmp), "").env["PATH"], os.pathsep.join([tmp, "/nowhere"]))
            with mock.patch.object(sys, "executable", "/nowhere/python"), mock.patch.dict(os.environ, {"PATH": "/nowhere"}):
                self.assertEqual(real.missing(), ["Node.js, for the browser", "pytest, for the project's tests"])


if __name__ == "__main__":
    unittest.main()
