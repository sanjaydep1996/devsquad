# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Ways around the swarm's rules, found by running it on DevSquad's own code and by trying to break it.
Each of these worked in version 0.9.0."""

import contextlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import offline  # noqa: F401  (no real model)
from devsquad.core import claims as claims_module
from devsquad.core.claims import ClaimError, Claims, GitRefs, card_ref, file_ref
from devsquad.core.diff import DiffEngine
from devsquad.core.runner import scrubbed_environ
from devsquad.core.sandbox import Sandbox
from devsquad.core.staging import StagingDeck
from devsquad.llm.providers import TemplateProvider
from devsquad.runtime.relay import AutonomousRelay
from devsquad.runtime.team import Team
from devsquad.server.v5_api import V5Api
from test_claims import Shared, git
from test_proven_tdd import GOOD_CODE, Scripted
from test_team import SUITE, TEST
from test_team import Swarm as _Swarm

OLDER = "import unittest\n\nfrom calc import add\n\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(1, 2), 3)\n"
NEWER = "def add(a, b):\n    return a + b\n\n\nIMPORTANT = 1\n"


class Swarm(_Swarm):
    def add(self, *more, title="Add subtract", file="calc.py"):
        return self.swarm(self.ana, "add", title, "--file", file, *more)

    def share(self, who, files):
        """Someone changes the shared main branch."""
        for name, text in files.items():
            (who / name).parent.mkdir(parents=True, exist_ok=True)
            (who / name).write_text(text)
        git(who, "add", "-A")
        git(who, "commit", "-qm", "more")
        git(who, "push", "-q", "origin", "HEAD:main")

    def pushed(self):
        return [b for b in self.branches() if b.startswith("swarm/")]

    def there(self, branch):
        return git(self.hub, "ls-tree", "-r", "--name-only", branch).split()

    def text(self, branch, name):
        return git(self.hub, "show", f"{branch}:{name}") + "\n"

    def card(self):
        return Team(self.ana).cards()[0]

    def claim(self, card, files, **entry):
        """Puts a claim on the server the way another computer would: (its names, its version)."""
        refs = Claims(self.ana).refs
        sha = refs.write({"card": card, "files": files, "by": "Gone", "token": "x", "state": "working", "until": time.time() + 900, **entry})
        names = [card_ref(card), *map(file_ref, files)]
        self.assertEqual(refs.change([(n, sha, refs.all().get(n, "")) for n in names]), "")
        return names, sha

    def damage(self, *names):
        """Entries on the git server that nobody can read."""
        blob = subprocess.run(["git", "-C", str(self.ana), "hash-object", "-w", "--stdin"], input="not json", capture_output=True, text=True, check=True).stdout.strip()
        tree = subprocess.run(["git", "-C", str(self.ana), "mktree"], input=f"100644 blob {blob}\tentry.json\n", capture_output=True, text=True, check=True).stdout.strip()
        sha = git(self.ana, "commit-tree", tree, "-m", "x")
        self.assertEqual(Claims(self.ana).refs.change([(n, sha, "") for n in names]), "")


class OlderTests(Swarm):
    """A new card must never delete the tests that earlier work left behind."""

    def test_a_new_test_goes_beside_the_older_ones(self):
        self.share(self.ana, {"tests/test_calc.py": OLDER})
        git(self.ben, "pull", "-q")
        self.add()
        code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, len(self.pushed())), (0, 1), said)
        branch = self.pushed()[0]
        self.assertEqual(self.text(branch, "tests/test_calc.py"), OLDER)
        new = [n for n in self.there(branch) if n not in self.there("main")]
        self.assertEqual(len(new), 1, new)
        self.assertRegex(new[0], r"^tests/test_calc_\w{6}\.py$")

    def test_code_that_breaks_an_older_test_is_not_proven(self):
        self.share(self.ana, {"tests/test_calc.py": OLDER})
        git(self.ben, "pull", "-q")
        self.add()
        code, said = self.swarm(self.ben, "next", "--yes", provider=Scripted([TEST], ["def subtract(a, b):\n    return a - b\n"]))
        self.assertEqual((code, self.pushed()), (1, []), said)

    def test_the_same_for_every_run_not_only_in_the_swarm(self):
        (self.ana / "tests/test_calc.py").write_text(OLDER)
        relay = AutonomousRelay(provider=Scripted([TEST], [GOOD_CODE]), root=self.ana, test_command=SUITE)
        task = relay.run_task("Add subtract", target_file="calc.py", test_file="tests/test_calc.py")
        self.assertEqual((task.status, [d.file_path for d in task.diffs]), ("tested_green", ["calc.py", "tests/test_calc_2.py"]))

    def test_the_new_name_still_looks_like_a_test_to_every_test_program(self):
        with tempfile.TemporaryDirectory() as tmp:
            for old, new in {"tests/test_calc.py": "tests/test_calc_7f.py", "calc_test.go": "calc_7f_test.go", "tests/calc.test.tsx": "tests/calc_7f.test.tsx", "a/CalcTest.java": "a/Calc_7fTest.java", "tests/calc.rs": "tests/calc_7f.rs"}.items():
                path = pathlib.Path(tmp, old)
                self.assertEqual(claims_module.beside(tmp, old, "7f"), old, "nothing there yet")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("\n")
                self.assertEqual(claims_module.beside(tmp, old, "7f"), old, "an empty file has nothing to lose")
                path.write_text("x\n")
                self.assertEqual(claims_module.beside(tmp, old, "7f"), new)
                pathlib.Path(tmp, new).write_text("x\n")
                self.assertNotIn(claims_module.beside(tmp, old, "7f"), (old, new))


class CleanCopyTests(Swarm):
    """Work starts from what everybody has, and only from that."""

    def test_work_that_needs_a_file_only_you_have_is_not_proven(self):
        self.add()
        (self.ben / "helper.py").write_text("def minus(a, b):\n    return a - b\n")
        needs = "from helper import minus\n\n\ndef add(a, b):\n    return a + b\n\n\ndef subtract(a, b):\n    return minus(a, b)\n"
        code, said = self.swarm(self.ben, "next", "--yes", provider=Scripted([TEST], [needs]))
        self.assertEqual((code, self.pushed()), (1, []), said)

    def test_what_you_are_editing_elsewhere_stays_as_it_is_and_out_of_the_work(self):
        self.share(self.ana, {"other.py": "x = 1\n"})
        git(self.ben, "pull", "-q")
        (self.ben / "other.py").write_text("half done")
        self.add()
        code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, len(self.pushed())), (0, 1), said)
        self.assertEqual((self.text(self.pushed()[0], "other.py"), (self.ben / "other.py").read_text()), ("x = 1\n", "half done"))

    def test_a_commit_you_make_during_the_run_is_not_pushed_along(self):
        self.add()

        class Meanwhile(Scripted):
            def complete(model, *a, **k):
                if not (self.ben / "diary.txt").exists():
                    (self.ben / "diary.txt").write_text("private\n")
                    git(self.ben, "add", "diary.txt")
                    git(self.ben, "commit", "-qm", "my notes")
                return super().complete(*a, **k)
        code, said = self.swarm(self.ben, "next", "--yes", provider=Meanwhile([TEST], [GOOD_CODE]))
        self.assertEqual((code, len(self.pushed())), (0, 1), said)
        self.assertNotIn("diary.txt", self.there(self.pushed()[0]))

    def test_a_change_merged_a_moment_before_is_in_the_work(self):
        self.add()
        real = Team.take_next

        def late(team, **k):
            self.share(self.ana, {"calc.py": NEWER})
            return real(team, **k)
        with mock.patch.object(Team, "take_next", late):
            self.swarm(self.ben, "next", "--yes", provider=Scripted([TEST], [NEWER + "\n\ndef subtract(a, b):\n    return a - b\n"]))
        self.assertEqual(git(self.hub, "merge-base", self.pushed()[0], "main"), git(self.hub, "rev-parse", "main"))

    def test_work_never_builds_on_a_side_branch(self):
        git(self.ben, "checkout", "-qb", "side")
        (self.ben / "side.txt").write_text("unfinished\n")
        git(self.ben, "add", "-A")
        git(self.ben, "commit", "-qm", "side")
        git(self.ben, "push", "-qu", "origin", "side")
        self.share(self.ana, {"calc.py": NEWER})
        self.add()
        model = Scripted([TEST], [GOOD_CODE])
        code, said = self.swarm(self.ben, "next", "--yes", provider=model)
        self.assertEqual((code, len(self.pushed())), (0, 1), said)
        self.assertNotIn("side.txt", self.there(self.pushed()[0]))
        self.assertTrue(any("IMPORTANT = 1" in prompt for _, prompt in model.prompts), "the agents see the newest shared code")
        self.assertEqual(git(self.ben, "rev-parse", "--abbrev-ref", "HEAD"), "side")

    def test_your_installed_packages_and_the_record_of_the_run_are_still_there(self):
        self.share(self.ana, {".gitignore": "vendor/\n.env\n.devsquad/\n"})
        git(self.ben, "pull", "-q")
        (self.ben / "vendor").mkdir()
        (self.ben / "vendor/dep.py").write_text("def minus(a, b):\n    return a - b\n")
        (self.ben / ".env").write_text("MODE=quick\nAPI_KEY=hunter2-env\n")
        self.add()
        uses = "import pathlib\nimport sys\n\nsys.path.insert(0, 'vendor')\nfrom dep import minus\n\nassert 'MODE=quick' in pathlib.Path('.env').read_text()\n\n\ndef add(a, b):\n    return a + b\n\n\ndef subtract(a, b):\n    return minus(a, b)\n"
        code, said = self.swarm(self.ben, "next", "--yes", provider=Scripted([TEST], [uses]))
        self.assertEqual((code, len(self.pushed())), (0, 1), said)
        self.assertEqual((self.ben / "vendor/dep.py").read_text(), "def minus(a, b):\n    return a - b\n")
        self.assertEqual((self.ben / ".env").read_text(), "MODE=quick\nAPI_KEY=hunter2-env\n")
        self.assertEqual([t.status for t in StagingDeck(self.ben).list_tasks()], ["tested_green"])

    def test_nothing_is_left_behind_also_after_a_crash(self):
        for provider in (Scripted([TEST], [GOOD_CODE]), mock.Mock(is_available=lambda: True, complete=mock.Mock(side_effect=RuntimeError("the model stopped")))):
            self.add()
            temp = self.top / "temp"
            temp.mkdir(exist_ok=True)
            with mock.patch.object(tempfile, "tempdir", str(temp)):
                self.swarm(self.ben, "next", "--yes", provider=provider)
            self.assertEqual(len(git(self.ben, "worktree", "list").splitlines()), 1)
            self.assertEqual(os.listdir(temp), [])


class HandInTests(Swarm):
    """The branch and the claim change together or not at all."""

    def test_someone_who_takes_over_at_the_last_moment_wins(self):
        self.add()
        real = Claims.to_review

        def late(claims, claim, *a, **k):
            self.claim(claim.card, claim.files, by="Ana")
            return real(claims, claim, *a, **k)
        with mock.patch.object(Claims, "to_review", late):
            code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, self.pushed()), (1, []), said)
        self.assertIn("someone else", said)

    def test_a_computer_whose_clock_is_wrong_can_not_cause_two_branches(self):
        self.add()
        first = Team(self.ben, Claims(self.ben, clock=lambda: time.time() - 7200))      # two hours behind: to others its claims ran out

        def run(folder, card):
            self.swarm(self.ana, "next", "--yes")                                        # so meanwhile Ana takes the card, and hands it in
            return AutonomousRelay(provider=Scripted([TEST], [GOOD_CODE]), root=folder, test_command=SUITE).run_task("Add subtract", target_file=card["file"], test_file=card["test_file"])
        said = []
        self.assertFalse(first.work(run, lambda *a: True, said.append))
        self.assertEqual(len(self.pushed()), 1, said)

    def test_when_the_connection_breaks_at_the_hand_in_nothing_is_half_done(self):
        self.add()
        with mock.patch.object(Claims, "to_review", side_effect=ClaimError("The project's git server can't be reached: gone")):
            code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, self.pushed()), (1, []), said)
        self.assertEqual((self.card()["state"], self.card()["tries"]), ("free", 0))

    def test_your_own_check_before_a_push_still_runs(self):
        self.add()
        hook = self.ben / ".git/hooks/pre-push"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nif grep -q refs/heads/swarm; then echo 'my check says no' >&2; exit 1; fi\n")
        hook.chmod(0o755)
        code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, self.pushed(), self.card()["state"]), (1, [], "free"), said)

    def test_a_lost_answer_does_not_put_a_card_on_the_board_twice(self):
        real, lost = GitRefs.git, []

        def git_(refs, *args, **k):
            out = real(refs, *args, **k)
            if args[0] == "push" and not lost:
                lost.append(1)
                return subprocess.CompletedProcess(args, 128, "", "fatal: the remote end hung up unexpectedly")
            return out
        with mock.patch.object(GitRefs, "git", git_):
            code, said = self.add()
        self.assertEqual((code, len(Team(self.ana).cards())), (0, 1), said)

    def test_only_the_cards_own_files_are_pushed(self):
        self.add()
        real = AutonomousRelay.run_task

        def more(relay, *a, **k):
            task = real(relay, *a, **k)
            task.diffs.append(DiffEngine.create_diff("elsewhere.py", "", "x = 1\n"))
            return task
        with mock.patch.object(AutonomousRelay, "run_task", more):
            code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, self.pushed()), (1, []), said)
        self.assertIn("elsewhere.py", said)

    def question(self, answer):
        """Ben's run is proven, and then nobody answers for longer than a claim lasts."""
        self.add()
        quick = lambda who: Team(who, Claims(who, lease=0.8, grace=0.0))
        seen = []

        def asked(*_):
            time.sleep(1.2)
            seen.append(quick(self.ana).cards()[0]["state"])
            return answer(quick(self.ana))
        run = lambda folder, card: AutonomousRelay(provider=Scripted([TEST], [GOOD_CODE]), root=folder, test_command=SUITE).run_task("Add subtract", target_file=card["file"], test_file=card["test_file"])
        return seen, quick(self.ben).work(run, asked, lambda text: None)

    def test_a_question_nobody_answers_does_not_block_the_card(self):
        seen, pushed = self.question(lambda ana: False)
        self.assertEqual((seen, pushed), (["free"], False))

    def test_a_late_yes_counts_if_nobody_took_over(self):
        seen, pushed = self.question(lambda ana: True)
        self.assertEqual((pushed, len(self.pushed())), (True, 1))

    def test_a_late_yes_does_not_count_if_someone_did(self):
        seen, pushed = self.question(lambda ana: ana.take_next() and True)
        self.assertEqual((pushed, self.pushed()), (False, []))


class StuckTests(Swarm):
    """Nothing on the server may block the board for ever."""

    def test_a_damaged_entry_stops_only_its_own_card_and_can_be_cleared(self):
        for names in ([file_ref("calc.py")], None):
            self.add()
            card = self.card()
            self.damage(*(names or [card_ref(card["id"]), file_ref("calc.py"), file_ref("tests/test_calc.py")]))
            self.add(title="Second", file="other.py")
            self.assertEqual(self.card()["state"], "damaged")
            self.assertIn("damaged", self.swarm(self.ana, "status")[1])
            code, said = self.swarm(self.ben, "next", "--yes", provider=Scripted([TEST.replace("calc", "other")], [GOOD_CODE]))
            self.assertEqual(code, 0, said)
            code, said = self.swarm(self.ana, "done", card["id"])
            self.assertEqual((code, file_ref("calc.py") in Claims(self.ana).refs.all()), (0, False), said)
            for left in Team(self.ana).cards():
                self.swarm(self.ana, "done", left["id"], "--force")

    def test_a_claim_without_a_sensible_time_can_be_cleared(self):
        for until in (None, float("nan"), "tomorrow", float("inf")):
            self.add()
            card = self.card()
            self.claim(card["id"], ["calc.py", "tests/test_calc.py"], until=until)
            self.assertEqual(self.swarm(self.ana, "status")[0], 0)
            code, said = self.swarm(self.ana, "done", card["id"])
            self.assertEqual((code, self.refs()), (0, []), (until, said))

    def test_a_computer_that_is_gone_for_good_can_be_overruled_by_a_person(self):
        self.add()
        card = self.card()
        self.claim(card["id"], ["calc.py", "tests/test_calc.py"], until=time.time() + 3e7)       # its clock is a year ahead
        code, said = self.swarm(self.ana, "done", card["id"])
        self.assertEqual(code, 1)
        self.assertIn("--force", said)
        self.assertNotRegex(said, r"until \d\d:\d\d\b")
        code, said = self.swarm(self.ana, "done", card["id"], "--force")
        self.assertEqual((code, self.refs()), (0, []), said)

    def test_overruling_someone_who_is_still_working_never_ends_in_two_branches(self):
        self.add()
        real = AutonomousRelay.run_task

        def overruled(relay, *a, **k):
            self.swarm(self.ana, "done", self.card()["id"], "--force")
            return real(relay, *a, **k)
        with mock.patch.object(AutonomousRelay, "run_task", overruled):
            code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, self.pushed()), (1, []), said)

    def test_a_computer_without_an_ai_model_takes_no_card(self):
        self.add()
        code, said = self.swarm(self.ben, "next", "--yes", provider=TemplateProvider())
        self.assertEqual((code, self.card()["state"], self.card()["tries"]), (1, "free", 0), said)
        self.assertIn("AI model", said)

    def test_a_test_program_that_is_missing_here_is_not_held_against_the_card(self):
        self.add()
        with mock.patch("test_team.SUITE", ["no-such-test-program"]):
            code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, self.card()["tries"], self.pushed()), (1, 0, []), said)

    def test_tests_that_failed_before_the_change_are_named_and_not_held_against_the_card(self):
        self.share(self.ana, {"tests/test_broken.py": "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_old(self):\n        self.fail('broken for weeks')\n"})
        self.add()
        code, said = self.swarm(self.ben, "next", "--yes")
        self.assertEqual((code, self.pushed(), self.card()["tries"]), (1, [], 0), said)
        self.assertIn("already failed before", self.card()["note"])


class DoneTests(Swarm):
    """`done` frees the files, so it must not come before the merge by mistake."""

    def handed_in(self):
        self.add()
        self.assertEqual(self.swarm(self.ben, "next", "--yes")[0], 0)
        return self.card()["id"], self.pushed()[0]

    def test_work_that_is_not_merged_keeps_its_files(self):
        card, branch = self.handed_in()
        code, said = self.swarm(self.ana, "done", card)
        self.assertEqual((code, self.card()["state"]), (1, "review"))
        self.assertIn("isn't merged", said)
        self.assertEqual(self.swarm(self.ana, "done", card, "--force")[0], 0, "not wanted any more")
        self.assertEqual(self.refs(), [])

    def test_after_a_merge_of_any_kind_it_is_done(self):
        for how in (["merge", "-q", "--no-ff", "-m", "merge"], ["merge", "-q", "--squash"]):
            card, branch = self.handed_in()
            git(self.ana, "pull", "-q")
            git(self.ana, *how, f"origin/{branch}")
            if "--squash" in how:
                git(self.ana, "commit", "-qm", "squashed")
            git(self.ana, "push", "-q")
            code, said = self.swarm(self.ben, "done", card)
            self.assertEqual((code, self.refs()), (0, []), said)
            git(self.ana, "rm", "-q", "tests/test_calc.py")                             # as before, for the second round
            self.share(self.ana, {"calc.py": "def add(a, b):\n    return a + b\n"})
            git(self.ana, "push", "-q", "origin", "--delete", branch)

    def test_when_the_branch_was_deleted_it_is_done(self):
        card, branch = self.handed_in()
        git(self.ana, "push", "-q", "origin", "--delete", branch)
        self.assertEqual(self.swarm(self.ana, "done", card)[0], 0)


class NameTests(Swarm):
    """One file, one name."""

    def setUp(self):
        super().setUp()
        (self.top / "outside.py").write_text("mine\n")
        os.symlink("calc.py", self.ana / "alias.py")
        os.symlink(str(self.top / "outside.py"), self.ana / "out.py")
        os.symlink("tests", self.ana / "checks")
        self.share(self.ana, {"docs/readme.md": "x\n"})
        git(self.ben, "pull", "-q")

    def test_a_link_or_a_folder_can_not_be_a_cards_file(self):
        for file, test in (("alias.py", "tests/a.py"), ("out.py", "tests/a.py"), ("calc.py", "checks/a.py"), ("docs", "tests/a.py")):
            code, said = self.add("--test-file", test, file=file)
            self.assertEqual((code, Team(self.ana).cards()), (1, []), (file, test, said))

    def test_nor_when_the_card_comes_from_another_computer(self):
        refs = Claims(self.ana).refs
        for number, (file, test) in enumerate((("alias.py", "tests/a.py"), ("out.py", "tests/b.py"))):
            refs.change([(f"refs/devsquad/cards/link-{number}", refs.write({"id": f"link-{number}", "title": "x", "file": file, "test_file": test, "created": 1}), "")])
        model = Scripted([TEST], [GOOD_CODE])
        for _ in range(8):
            self.swarm(self.ben, "next", "--yes", provider=model)
        self.assertEqual((self.pushed(), model.prompts, (self.top / "outside.py").read_text()), ([], [], "mine\n"))
        self.assertEqual({c["state"] for c in Team(self.ana).cards()}, {"stuck"})

    def test_a_card_can_not_use_one_file_as_code_and_as_its_own_test(self):
        for test in ("calc.py", "./calc.py", "Calc.py"):
            code, said = self.add("--test-file", test)
            self.assertEqual((code, Team(self.ana).cards()), (1, []), (test, said))
        refs = Claims(self.ana).refs
        refs.change([("refs/devsquad/cards/same-1", refs.write({"id": "same-1", "title": "x", "file": "calc.py", "test_file": "calc.py", "created": 1}), "")])
        self.assertEqual(self.card()["state"], "unreadable")


class ShipTests(Swarm):
    """The Studio's Ship button takes part in the rules, too."""

    def ship(self):
        task = StagingDeck(self.ana).create_task("task-1", "My change")
        task.diffs, task.status = [DiffEngine.create_diff("calc.py", "", GOOD_CODE)], "tested_green"
        StagingDeck(self.ana).save_task(task)
        return V5Api(self.ana, lambda: None, lambda *a, **k: None).handle("POST", "/api/v5/ship/task-1", {"confirm": True})

    def test_a_file_that_someone_else_is_changing_is_not_shipped(self):
        self.add()
        Team(self.ben).take_next()
        status, answer = self.ship()
        self.assertEqual((status, self.branches()), (400, ["main"]), answer)
        self.assertIn("Ben", answer["error"])

    def test_a_free_file_is_shipped_and_so_is_everything_in_a_project_without_a_swarm(self):
        self.assertEqual(self.ship()[0], 200)
        git(self.ana, "branch", "-D", "-q", "devsquad/task-1")
        git(self.ana, "push", "-q", "origin", "--delete", "devsquad/task-1")
        self.add()
        self.assertEqual(self.ship()[0], 200)

    def test_a_link_never_leads_a_shipped_change_outside_the_project(self):
        (self.top / "outside.py").write_text("mine\n")
        os.symlink(str(self.top / "outside.py"), self.ana / "calc2.py")
        (self.ana / "calc.py").unlink()
        os.symlink(str(self.top / "outside.py"), self.ana / "calc.py")
        self.share(self.ana, {})
        self.assertEqual(self.ship()[0], 400)
        self.assertEqual((self.top / "outside.py").read_text(), "mine\n")


class EnvironmentTests(unittest.TestCase):
    def test_git_still_works_in_a_test_run_when_its_settings_come_from_the_environment(self):
        """As in cloud workspaces. Hiding only the names with KEY in them left git with half a setting, and it refused to run."""
        settings = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraheader", "GIT_CONFIG_VALUE_0": "Authorization: hunter2"}
        with mock.patch.dict(os.environ, settings):
            left = scrubbed_environ()
        self.assertEqual({k: v for k, v in left.items() if k.startswith("GIT_CONFIG_")}, {})
        self.assertEqual(subprocess.run(["git", "--version"], env=left, capture_output=True).returncode, 0)

    def test_tests_can_commit_also_for_people_who_sign_their_commits(self):
        """A test run can't reach the signing key, so git gave up on every commit in it."""
        with tempfile.TemporaryDirectory() as tmp:
            top = pathlib.Path(tmp).resolve()
            (top / "gitconfig").write_text("[user]\n\tname = T\n\temail = t@example.test\n[commit]\n\tgpgsign = true\n[tag]\n\tgpgsign = true\n[gpg]\n\tprogram = false\n")
            (top / "project").mkdir()
            (top / "project/job.sh").write_text("git init -q repo && cd repo && echo x > x && git add x && git commit -qm x && git tag -a -m x v1 && echo committed\n")
            with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(top / "gitconfig")}), Sandbox(top / "project") as box:
                self.assertIn("committed", box.run(["sh", "job.sh"]).output)

    def test_a_linked_env_file_is_a_real_copy_in_the_test_run(self):
        """Else a test that writes to it would change yours, on a computer that can't lock test runs in."""
        with tempfile.TemporaryDirectory() as tmp:
            top = pathlib.Path(tmp).resolve()
            (top / "project").mkdir()
            (top / "mine.env").write_text("A=1\n")
            (top / "project/.env").symlink_to(top / "mine.env")
            for real in ("", "1"):
                with mock.patch.dict(os.environ, {"DEVSQUAD_REAL_ENV": real}), Sandbox(top / "project") as box:
                    self.assertEqual(((box.path / ".env").is_symlink(), (box.path / ".env").read_text()), (False, "A=1\n"), real)

    def test_a_project_with_slow_tests_can_have_more_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            for value, seconds in (("1", 1.0), ("900", 900.0), ("soon", 120.0), ("0", 120.0), ("nan", 120.0), ("", 120.0)):
                with mock.patch.dict(os.environ, {"DEVSQUAD_TEST_TIMEOUT": value}):
                    self.assertEqual(Sandbox(pathlib.Path(tmp)).timeout_s, seconds, value)
            with mock.patch.dict(os.environ, {"DEVSQUAD_TEST_TIMEOUT": "1"}), Sandbox(pathlib.Path(tmp)) as box:
                r = box.run([sys.executable, "-c", "import time; time.sleep(20)"])
            self.assertEqual(r.exit_code, 124)
            self.assertIn("DEVSQUAD_TEST_TIMEOUT", r.failure_summary)


if __name__ == "__main__":
    unittest.main()
