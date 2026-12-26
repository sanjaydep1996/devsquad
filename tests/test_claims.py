# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Claims: several DevSquads share one project, and no two ever work on the same card or the same file."""

import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from devsquad.core.claims import Claims, ClaimError, Lost, Taken

REPO = pathlib.Path(__file__).resolve().parents[1]


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


class Shared(unittest.TestCase):
    """A project on a git server, and two people who each have their own copy of it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = pathlib.Path(tmp.name)
        first = self.top / "first"
        first.mkdir()
        git(first, "init", "-q", "-b", "main")
        self.sign(first, "Start")
        (first / "calc.py").write_text("def add(a, b):\n    return a + b\n")
        (first / "tests").mkdir()
        (first / "tests" / "__init__.py").write_text("")
        git(first, "add", "-A")
        git(first, "commit", "-qm", "start")
        self.hub = self.top / "hub.git"
        git(self.top, "clone", "-q", "--bare", str(first), str(self.hub))
        self.ana, self.ben = self.copy("Ana"), self.copy("Ben")

    @staticmethod
    def sign(folder, name):
        git(folder, "config", "user.name", name)
        git(folder, "config", "user.email", f"{name.lower()}-private@example.test")

    def copy(self, name):
        folder = self.top / name.lower()
        git(self.top, "clone", "-q", str(self.hub), str(folder))
        self.sign(folder, name)
        return folder

    def refs(self):
        return [line.split()[1] for line in git(self.top, "ls-remote", str(self.hub), "refs/devsquad/*").splitlines()]


class ClaimTests(Shared):
    def test_a_claimed_card_cannot_be_claimed_again(self):
        Claims(self.ana).take("card-1", ["calc.py"])
        with self.assertRaises(Taken) as caught:
            Claims(self.ben).take("card-1", ["calc.py"])
        self.assertIn("Ana", str(caught.exception))

    def test_two_at_the_same_moment_always_give_one_winner(self):
        people = [Claims(self.ana), Claims(self.ben)]
        for n in range(50):
            won, start = [], threading.Barrier(2)

            def go(who):
                start.wait()
                try:
                    won.append(who.take(f"card-{n}", [f"file-{n}.py"]))
                except Taken:
                    pass

            threads = [threading.Thread(target=go, args=(p,)) for p in people]
            [t.start() for t in threads]
            [t.join() for t in threads]
            self.assertEqual(len(won), 1, f"round {n}")

    def test_two_cards_on_one_file_wait_for_each_other(self):
        first = Claims(self.ana).take("card-1", ["src/calc.py", "tests/test_calc.py"])
        with self.assertRaises(Taken) as caught:
            Claims(self.ben).take("card-2", ["./src//calc.py"])
        self.assertIn("src/calc.py", str(caught.exception))
        Claims(self.ben).take("card-3", ["src/other.py"])
        Claims(self.ana).give_back(first)
        Claims(self.ben).take("card-2", ["src/calc.py"])

    def test_two_cards_on_one_file_at_the_same_moment_give_one_winner(self):
        for n in range(15):
            won, start = [], threading.Barrier(2)

            def go(folder, card):
                start.wait()
                try:
                    won.append(Claims(folder).take(card, [f"same-{n}.py", f"{card}.py"]))
                except Taken:
                    pass

            threads = [threading.Thread(target=go, args=a) for a in ((self.ana, f"a-{n}"), (self.ben, f"b-{n}"))]
            [t.start() for t in threads]
            [t.join() for t in threads]
            self.assertEqual(len(won), 1, f"round {n}")

    def at(self, folder, **more):
        """Claims whose clock is moved by hand, so a slow computer can't change the outcome."""
        return Claims(folder, lease=600, grace=60, clock=lambda: self.now, **more)

    def test_a_claim_that_ran_out_can_be_taken_over(self):
        self.now = 1000.0
        old = self.at(self.ana).take("card-1", ["calc.py"])
        for self.now in (1599.0, 1659.0):                   # still in time, then within the allowance for clocks that differ
            with self.assertRaises(Taken):
                self.at(self.ben).take("card-1", ["calc.py"])
        self.now = 1661.0
        self.at(self.ben).take("card-1", ["calc.py"])
        with self.assertRaises(Lost):
            self.at(self.ana).renew(old)

    def test_a_file_of_a_claim_that_ran_out_is_free_for_another_card(self):
        self.now = 1000.0
        old = self.at(self.ana).take("card-1", ["calc.py", "tests/test_calc.py"])
        self.now = 1661.0
        self.at(self.ben).take("card-2", ["calc.py"])
        with self.assertRaises(Lost):
            self.at(self.ana).renew(old)
        self.at(self.ana).take("card-3", ["tests/test_calc.py"])

    def test_the_owner_stops_before_others_may_start(self):
        self.now = 1000.0
        mine = self.at(self.ana)
        claim = mine.take("card-1", ["calc.py"])
        self.now = 1599.0
        self.assertTrue(mine.holds(claim))
        self.now = 1601.0
        self.assertFalse(mine.holds(claim))
        with self.assertRaises(Taken):
            self.at(self.ben).take("card-1", ["calc.py"])

    def test_a_renewed_claim_stays_taken(self):
        self.now = 1000.0
        mine = self.at(self.ana)
        claim = mine.take("card-1", ["calc.py"])
        self.now = 1500.0
        mine.renew(claim)
        self.now = 1700.0
        with self.assertRaises(Taken):
            self.at(self.ben).take("card-1", ["calc.py"])

    def test_work_waiting_for_review_never_runs_out(self):
        self.now = 1000.0
        mine = self.at(self.ana)
        mine.to_review(mine.take("card-1", ["calc.py"]), "swarm/card-1")
        self.now = 1e9
        with self.assertRaises(Taken) as caught:
            self.at(self.ben).take("card-2", ["calc.py"])
        self.assertIn("review", str(caught.exception))

    def test_a_claim_is_kept_alive_while_the_work_goes_on(self):
        mine = Claims(self.ana, lease=4, grace=0)
        with mine.kept(mine.take("card-1", ["calc.py"])) as claim:
            time.sleep(6)
            with self.assertRaises(Taken):
                Claims(self.ben, grace=0).take("card-1", ["calc.py"])
            self.assertTrue(mine.holds(claim))

    def test_a_program_that_is_killed_frees_its_card_after_the_time_limit(self):
        code = ("import sys, time; from devsquad.core.claims import Claims; c = Claims(sys.argv[1], lease=4, grace=0)\n"
                "with c.kept(c.take('card-1', ['calc.py'])): print('working', flush=True); time.sleep(60)")
        p = subprocess.Popen([sys.executable, "-c", code, str(self.ana)], cwd=REPO, stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.assertEqual(p.stdout.readline().strip(), "working")
        time.sleep(6)                                       # longer than the limit: it is alive, so it is still taken
        with self.assertRaises(Taken):
            Claims(self.ben, grace=0).take("card-1", ["calc.py"])
        p.kill()
        p.wait()
        time.sleep(4.3)
        Claims(self.ben, grace=0).take("card-1", ["calc.py"])

    def test_without_the_server_nothing_is_claimed(self):
        shutil.move(str(self.hub), str(self.top / "gone"))
        with self.assertRaises(ClaimError) as caught:
            Claims(self.ana).take("card-1", ["calc.py"])
        self.assertNotIsInstance(caught.exception, Taken)
        self.assertIn("Nothing was claimed", str(caught.exception))

    def test_a_claim_cannot_be_trusted_once_the_server_has_been_away_too_long(self):
        mine = Claims(self.ana, lease=1.2, grace=0)
        with mine.kept(mine.take("card-1", ["calc.py"])) as claim:
            shutil.move(str(self.hub), str(self.top / "gone"))
            time.sleep(1.6)
            self.assertFalse(mine.holds(claim))

    def test_unsafe_names_and_paths_are_refused(self):
        for card, files in (("../x", ["a.py"]), ("card one", ["a.py"]), ("card-1", ["/etc/passwd"]), ("card-1", ["../a.py"]), ("card-1", [".git/config"]), ("card-1", ["src/.GIT/x"]), ("card-1", [".devsquad/guard/allowed.json"]), ("card-1", [""]), ("card-1", [".env"]), ("card-1", ["a\nb.py"])):
            with self.assertRaises(ClaimError, msg=(card, files)):
                Claims(self.ana).take(card, files)
        self.assertEqual(self.refs(), [])

    def test_two_programs_on_one_computer_use_the_projects_own_git(self):
        first, second = Claims(self.ana, remote="."), Claims(self.ana, remote=".")
        first.take("card-1", ["calc.py"])
        with self.assertRaises(Taken):
            second.take("card-1", ["calc.py"])
        self.assertEqual(self.refs(), [], "nothing left the computer")

    def test_claims_leave_no_trace_in_the_project(self):
        claims = Claims(self.ana)
        before = (git(self.ana, "status", "--porcelain"), git(self.ana, "branch", "-a"), git(self.ana, "rev-parse", "HEAD"))
        claims.give_back(claims.take("card-1", ["calc.py"]))
        self.assertEqual((git(self.ana, "status", "--porcelain"), git(self.ana, "branch", "-a"), git(self.ana, "rev-parse", "HEAD")), before)
        self.assertEqual(self.refs(), [])


if __name__ == "__main__":
    unittest.main()
