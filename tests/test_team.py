# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Several DevSquads on one project: a shared board, and each one takes a card nobody else has."""

import contextlib
import functools
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import types
import unittest
from unittest import mock

import offline  # noqa: F401  (no real model)
from devsquad import cli
from devsquad.core.claims import Claims, ClaimError, Taken
from devsquad.runtime.relay import AutonomousRelay
from devsquad.runtime.team import Team
from devsquad.server.v5_api import V5Api
from test_claims import Shared, git
from test_proven_tdd import GOOD_CODE, WEAK_TEST, Scripted

TEST = "import unittest\n\nfrom calc import subtract\n\n\nclass T(unittest.TestCase):\n    def test_subtract(self):\n        self.assertEqual(subtract(5, 3), 2)\n"


SUITE = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."]      # so these tests don't need pytest


@contextlib.contextmanager
def inside(folder):
    before = os.getcwd()
    os.chdir(folder)
    try:
        yield
    finally:
        os.chdir(before)


class Swarm(Shared):
    def swarm(self, folder, *args, provider=None, answer="n"):
        """Runs `devsquad swarm ...` in someone's copy: (exit code, everything it printed)."""
        out = io.StringIO()
        with inside(folder), mock.patch("devsquad.cli.get_provider", return_value=provider or Scripted([TEST], [GOOD_CODE])), mock.patch("devsquad.cli.AutonomousRelay", functools.partial(AutonomousRelay, test_command=SUITE)), mock.patch("builtins.input", return_value=answer), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(["swarm", *args])
        return code, out.getvalue()

    def branches(self):
        return sorted(line.split("refs/heads/")[1] for line in git(self.top, "ls-remote", "--heads", str(self.hub)).splitlines())


class BoardTests(Swarm):
    def test_a_card_added_by_one_is_seen_by_the_other(self):
        self.assertEqual(self.swarm(self.ana, "add", "Add subtract", "--file", "calc.py")[0], 0)
        cards = Team(self.ben).cards()
        self.assertEqual([(c["title"], c["file"], c["test_file"], c["state"]) for c in cards], [("Add subtract", "calc.py", "tests/test_calc.py", "free")])

    def test_two_people_get_two_different_cards(self):
        team = Team(self.ana)
        team.add("One", "one.py")
        team.add("Two", "two.py")
        a, b, c = Team(self.ana).take_next(), Team(self.ben).take_next(), Team(self.ben).take_next()
        self.assertEqual(sorted([a[0]["title"], b[0]["title"]]), ["One", "Two"])
        self.assertIsNone(c)

    def test_a_card_on_a_busy_file_waits_and_a_later_card_goes_first(self):
        team = Team(self.ana)
        team.add("First change", "calc.py")
        team.add("Second change", "calc.py")
        team.add("Elsewhere", "other.py")
        self.assertEqual(Team(self.ana).take_next()[0]["title"], "First change")
        self.assertEqual({c["title"]: c["state"] for c in Team(self.ben).cards()}, {"First change": "working", "Second change": "waiting", "Elsewhere": "free"})
        self.assertEqual(Team(self.ben).take_next()[0]["title"], "Elsewhere")

    def test_a_card_that_failed_three_times_waits_for_a_person(self):
        team = Team(self.ana)
        team.add("Hard", "calc.py")
        for _ in range(3):
            card, claim = team.take_next()
            team.put_back(card, claim, "the test never failed")
        self.assertIsNone(Team(self.ben).take_next())
        card = Team(self.ben).cards()[0]
        self.assertEqual((card["state"], card["tries"], card["note"]), ("stuck", 3, "the test never failed"))

    def test_a_card_someone_is_working_on_cannot_be_marked_done(self):
        team = Team(self.ana)
        card_id = team.add("One", "one.py")["id"]
        team.take_next()
        with self.assertRaisesRegex(Taken, "Ana"):
            Team(self.ben).done(card_id)

    def test_a_damaged_or_unsafe_card_is_never_worked_on(self):
        team = Team(self.ana)
        refs = team.claims.refs
        refs.change([("refs/devsquad/cards/bad-1", refs.write({"id": "bad-1", "title": "x", "file": "../../etc/passwd", "test_file": "tests/t.py", "created": 1}), "")])
        refs.change([("refs/devsquad/cards/bad-2", refs.write({"nothing": 1}), "")])
        team.add("Good", "calc.py")
        self.assertEqual(sorted(c["state"] for c in Team(self.ben).cards()), ["free", "unreadable", "unreadable"])
        self.assertEqual(Team(self.ben).take_next()[0]["title"], "Good")


class NextTests(Swarm):
    def add(self, *more):
        return self.swarm(self.ana, "add", "Add subtract", "--file", "calc.py", *more)

    def test_proven_work_is_pushed_on_its_own_branch_and_the_card_waits_for_review(self):
        self.add()
        code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual(code, 0, said)
        branch = [b for b in self.branches() if b != "main"]
        self.assertEqual(len(branch), 1, said)
        self.assertTrue(branch[0].startswith("swarm/add-subtract-"), branch)
        self.assertEqual(git(self.hub, "show", f"{branch[0]}:calc.py") + "\n", GOOD_CODE)
        self.assertEqual(git(self.hub, "diff", "--name-only", "main", branch[0]).split(), ["calc.py", "tests/test_calc.py"])
        self.assertEqual(Team(self.ana).cards()[0]["state"], "review")
        self.assertEqual((git(self.ben, "status", "--porcelain", "--", "calc.py", "tests"), git(self.ben, "rev-parse", "--abbrev-ref", "HEAD")), ("", "main"))

    def test_a_no_pushes_nothing_and_frees_the_card(self):
        self.add()
        code, said = self.swarm(self.ben, "next", answer="n")
        self.assertEqual((code, self.branches()), (1, ["main"]), said)
        card = Team(self.ana).cards()[0]
        self.assertEqual((card["state"], card["tries"]), ("free", 0))

    def test_a_yes_pushes(self):
        self.add()
        code, said = self.swarm(self.ben, "next", answer="y")
        self.assertEqual((code, len(self.branches())), (0, 2), said)

    def test_work_that_is_not_proven_is_never_pushed(self):
        self.add()
        code, said = self.swarm(self.ben, "next", "--yes", provider=Scripted([WEAK_TEST], [GOOD_CODE]))
        self.assertEqual((code, self.branches()), (1, ["main"]), said)
        card = Team(self.ana).cards()[0]
        self.assertEqual((card["state"], card["tries"]), ("free", 1))
        self.assertTrue(card["note"])

    def test_a_run_that_crashes_frees_the_card_with_the_reason(self):
        self.add()
        broken = Scripted([TEST], [GOOD_CODE])
        broken.complete = mock.Mock(side_effect=RuntimeError("the model stopped"))
        code, said = self.swarm(self.ben, "next", "--yes", provider=broken)
        self.assertEqual((code, self.branches()), (1, ["main"]), said)
        self.assertEqual(Team(self.ana).cards()[0]["state"], "free")

    def test_work_is_not_pushed_when_someone_else_took_over(self):
        self.add()
        card = Team(self.ana).cards()[0]

        class Slow(Scripted):
            def complete(slow, *a, **k):                    # while the model thinks, the claim is lost to someone else
                refs = Claims(self.ana).refs
                for name, sha in refs.all().items():
                    if "/cards/" not in name and sha not in slow.__dict__.setdefault("mine", set()):
                        other = refs.write({"card": card["id"], "files": ["calc.py", "tests/test_calc.py"], "by": "Ana", "token": "x", "state": "working", "until": 9e9})
                        slow.mine.add(other)
                        refs.change([(name, other, sha)])
                return super().complete(*a, **k)
        code, said = self.swarm(self.ben, "next", "--yes", provider=Slow([TEST], [GOOD_CODE]))
        self.assertEqual((code, self.branches()), (1, ["main"]), said)
        self.assertIn("someone else", said)

    def test_an_old_copy_is_no_problem_the_work_starts_from_the_newest_version(self):
        self.add()
        newer = "def add(a, b):\n    return b + a\n"
        (self.ana / "calc.py").write_text(newer)
        git(self.ana, "commit", "-qam", "newer")
        git(self.ana, "push", "-q")
        model = Scripted([TEST], [GOOD_CODE])
        code, said = self.swarm(self.ben, "next", "--yes", provider=model)
        self.assertEqual((code, len(self.branches())), (0, 2), said)
        branch = [b for b in self.branches() if b != "main"][0]
        self.assertEqual(git(self.hub, "merge-base", branch, "main"), git(self.hub, "rev-parse", "main"))
        self.assertTrue(any(newer in prompt for _, prompt in model.prompts))
        self.assertNotEqual((self.ben / "calc.py").read_text(), newer, "Ben's own copy stays as it was")

    def test_commits_that_were_never_shared_are_not_pushed_along(self):
        self.add()
        (self.ben / "diary.txt").write_text("private\n")
        git(self.ben, "add", "-A")
        git(self.ben, "commit", "-qm", "my own notes")
        code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, len(self.branches())), (0, 2), said)
        self.assertNotIn("diary.txt", git(self.hub, "log", "--all", "--name-only", "--format=%s"))

    def test_a_card_on_a_file_you_are_editing_is_left_for_others(self):
        self.add()
        (self.ben / "calc.py").write_text("half done")
        code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, self.branches()), (1, ["main"]))
        self.assertIn("calc.py", said)
        self.assertEqual((self.ben / "calc.py").read_text(), "half done")
        self.assertEqual(Team(self.ana).cards()[0]["state"], "free")

    def test_without_a_connection_there_is_no_work_and_a_clear_message(self):
        self.add()
        shutil.move(str(self.hub), str(self.top / "gone"))
        model = Scripted([TEST], [GOOD_CODE])
        code, said = self.swarm(self.ben, "next", "--yes", provider=model)
        self.assertEqual((code, model.prompts), (1, []))
        self.assertIn("can't be reached", said)

    def test_outside_a_shared_project_it_says_what_is_missing(self):
        alone = self.top / "alone"
        alone.mkdir()
        self.assertEqual(self.swarm(alone, "status")[0], 1)
        git(alone, "init", "-q")
        code, said = self.swarm(alone, "status")
        self.assertEqual(code, 1)
        self.assertIn("origin", said)

    def hand_in(self, **patches):
        """Runs one proven card with a very short renewal, so that a renewal at the wrong moment shows."""
        Team(self.ana).add("Add subtract", "calc.py")
        said, team = [], Team(self.ben, Claims(self.ben, lease=2, grace=0))
        run = lambda folder, card: AutonomousRelay(provider=Scripted([TEST], [GOOD_CODE]), root=folder, test_command=SUITE).run_task("Add subtract", target_file=card["file"], test_file=card["test_file"])
        with mock.patch.multiple(Claims, **patches):
            try:
                team.work(run, lambda *a: True, said.append)
            except ClaimError as e:
                said.append(str(e))
        return " ".join(said)

    def test_a_late_renewal_does_not_undo_the_hand_in(self):
        original = Claims.to_review

        def slow(claims, *a, **k):
            original(claims, *a, **k)
            time.sleep(1.2)
        self.hand_in(to_review=slow)
        time.sleep(1)
        self.assertEqual(Team(self.ana, Claims(self.ana, grace=0)).cards()[0]["state"], "review")

    def test_a_connection_lost_during_the_work_pushes_nothing_and_says_what_happens_next(self):
        self.add()

        class Cut(Scripted):
            def complete(cut, *a, **k):
                if self.hub.exists():
                    shutil.move(str(self.hub), str(self.top / "gone"))
                return super().complete(*a, **k)
        code, said = self.swarm(self.ben, "next", "--yes", provider=Cut([TEST], [GOOD_CODE]))
        self.assertEqual(code, 1)
        self.assertIn("frees itself", said)
        shutil.move(str(self.top / "gone"), str(self.hub))
        self.assertEqual(self.branches(), ["main"])

    def test_done_clears_the_card_and_frees_its_files(self):
        self.add()
        self.swarm(self.ben, "next", "--yes")
        card = Team(self.ana).cards()[0]
        code, said = self.swarm(self.ana, "done", card["id"], "--force")
        self.assertEqual((code, self.refs()), (0, []), said)

    def test_status_shows_who_has_what(self):
        self.add()
        Team(self.ben).take_next()
        code, said = self.swarm(self.ana, "status")
        self.assertEqual(code, 0)
        self.assertIn("Add subtract", said)
        self.assertIn("Ben", said)

    def test_status_for_programs(self):
        self.add()
        code, said = self.swarm(self.ben, "status", "--json")
        card = json.loads(said)[0]
        self.assertEqual((code, card["title"], card["file"], card["state"]), (0, "Add subtract", "calc.py", "free"))

    def test_nothing_private_is_ever_pushed(self):
        (self.ana / ".gitignore").write_text(".env\n")
        git(self.ana, "add", "-A")
        git(self.ana, "commit", "-qm", "ignore .env")
        git(self.ana, "push", "-q")
        git(self.ben, "pull", "-q")
        secrets = {".env": "API_KEY=hunter2-env", ".devsquad/notifications.json": '{"token": "hunter2-alert"}', ".devsquad/guard/allowed.json": '["hunter2-command"]', "notes.txt": "hunter2-notes"}
        for name, text in secrets.items():
            (self.ben / name).parent.mkdir(parents=True, exist_ok=True)
            (self.ben / name).write_text(text)
        self.add()
        code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, len(self.branches())), (0, 2), said)
        everything = b""
        for line in git(self.hub, "rev-list", "--all", "--objects").splitlines():
            everything += subprocess.run(["git", "-C", str(self.hub), "cat-file", "-p", line.split()[0]], check=True, capture_output=True).stdout
        self.assertIn(b"def subtract", everything, "the check really reads what was pushed")
        self.assertNotIn(b"hunter2", everything)
        for name, sha in Claims(self.ana).refs.all().items():
            self.assertNotIn("private@example", git(self.hub, "cat-file", "-p", sha), name)
        shipped = git(self.hub, "ls-tree", "-r", "--name-only", [b for b in self.branches() if b != "main"][0]).split()
        self.assertEqual(sorted(shipped), [".gitignore", "calc.py", "tests/__init__.py", "tests/test_calc.py"])


class StudioTests(Swarm):
    """The Studio's own task board takes part, too."""

    def api(self, folder, run=None):
        self.runs = []
        return V5Api(folder, lambda: None, run or (lambda goal, ref, **files: self.runs.append(files) or types.SimpleNamespace(task_id="task-1", status="tested_green")))

    def assign(self, api, card):
        return api.handle("POST", f"/api/v5/board/{card['id']}/assign", {})

    def test_the_run_gets_the_file_the_card_names(self):
        api = self.api(self.ana)
        status, card = api.handle("POST", "/api/v5/board", {"title": "Add subtract", "file": "calc.py"})
        self.assertEqual((status, card["file"], card["test_file"]), (201, "calc.py", "tests/test_calc.py"))
        self.assertEqual(self.assign(api, card)[0], 200)
        self.assertEqual(self.runs, [{"target_file": "calc.py", "test_file": "tests/test_calc.py"}])

    def test_an_unsafe_file_is_refused(self):
        for bad in ("../x.py", "/etc/passwd", ".git/config", ".env", "a" * 190 + ".py"):
            status, answer = self.api(self.ana).handle("POST", "/api/v5/board", {"title": "X", "file": bad})
            self.assertEqual(status, 400, (bad, answer))

    def test_two_studios_on_one_project_never_run_the_same_card(self):
        second = []

        def run(goal, ref, **files):                        # while the first Studio works, the second one tries
            second.append(self.assign(self.api(self.ana), card))
            return types.SimpleNamespace(task_id="task-1", status="tested_green")
        api = self.api(self.ana, run)
        card = api.board.create("Same card")
        self.assertEqual(self.assign(api, card)[0], 200)
        self.assertEqual(second[0][0], 400)
        self.assertIn("taken", second[0][1]["error"])

    def test_two_cards_on_one_file_do_not_run_at_the_same_time(self):
        second = []

        def run(goal, ref, **files):
            second.append(self.assign(self.api(self.ana), other))
            return types.SimpleNamespace(task_id="task-1", status="tested_green")
        api = self.api(self.ana, run)
        card, other = api.board.create("One", file="calc.py"), api.board.create("Two", file="calc.py")
        self.assertEqual(self.assign(api, card)[0], 200)
        self.assertEqual((second[0][0], api.board.get(other["id"])["status"]), (400, "backlog"))
        self.assertEqual(self.assign(self.api(self.ana), other)[0], 200, "it can run afterwards")

    def test_it_respects_files_claimed_by_others_once_the_project_is_shared(self):
        self.swarm(self.ana, "add", "Shared work", "--file", "calc.py")
        Team(self.ben).take_next()
        api = self.api(self.ana)
        status, answer = self.assign(api, api.board.create("Mine", file="calc.py"))
        self.assertEqual((status, self.runs), (400, []))
        self.assertIn("Ben", answer["error"])

    def test_a_crash_frees_the_file(self):
        api = self.api(self.ana, mock.Mock(side_effect=RuntimeError("model crashed")))
        self.assertEqual(self.assign(api, api.board.create("One", file="calc.py"))[0], 500)
        self.assertEqual(self.assign(self.api(self.ana), api.board.create("Two", file="calc.py"))[0], 200)


if __name__ == "__main__":
    unittest.main()
