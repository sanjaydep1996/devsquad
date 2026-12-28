# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""A run whose DevSquad was killed is stopped at once, and one that is only slow isn't. The processes here are real, and so is the kill."""

import errno
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

try:
    import offline  # noqa: F401  (never talk to a real local model)
except ImportError:
    from tests import offline  # noqa: F401
from devsquad.core import alive, show
from devsquad.core.flight_recorder import FlightRecorder
from devsquad.core.show import runs, story
from devsquad.core.staging import StagingDeck
from devsquad.llm.providers import TemplateProvider
from devsquad.runtime.relay import AutonomousRelay
from devsquad.runtime.swarm import BugSwarm

ROOT = pathlib.Path(__file__).resolve().parent.parent
STOPPED = ("stopped", "DevSquad was stopped in the middle of this run.")
# Another DevSquad on the same project. Its model never answers, or its test takes a while
OTHER = """
import pathlib, sys, time
from devsquad.llm.providers import TemplateProvider
from devsquad.runtime.relay import AutonomousRelay
class Slow(TemplateProvider):
    def complete(self, *args, **kwargs):
        time.sleep(60)
AutonomousRelay((Slow if sys.argv[2] == "model" else TemplateProvider)(), pathlib.Path.cwd(), test_command=[sys.executable, "takes_long.py"]).run_task("Add login", task_id=sys.argv[1])
"""


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()

    def wait(self, true, what):
        until = time.monotonic() + 20
        while not true():
            self.assertLess(time.monotonic(), until, what)
            time.sleep(0.05)

    def other(self, run_id, waits_for="model", until="PLANNING"):
        (self.root / "takes_long.py").write_text("import time\ntime.sleep(6)\n")
        p = subprocess.Popen([sys.executable, "-c", OTHER, run_id, waits_for], cwd=self.root, env={**os.environ, "PYTHONPATH": str(ROOT)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.wait(lambda: any(e["action"] == until for e in FlightRecorder(self.root).get_timeline(run_id)), f"{run_id} never came to {until}")
        return p

    def kill(self, process):
        process.send_signal(signal.SIGKILL)
        process.wait(timeout=10)

    def told(self, run_id):
        s = story(self.root, run_id)
        self.assertEqual(next(r["state"] for r in runs(self.root) if r["id"] == run_id), s["state"], "the list and the story agree")
        return s["state"], s["reason"]

    def file(self, run_id):
        return FlightRecorder(self.root).logs_dir / f"{run_id}.lock"


@unittest.skipIf(sys.platform == "win32", "there's no SIGKILL on Windows")
class Killed(Project):
    def test_a_killed_run_is_stopped_at_once_and_for_good(self):
        p = self.other("task-1")
        self.assertEqual(self.told("task-1"), ("running", ""))
        self.kill(p)
        self.assertEqual(self.told("task-1"), STOPPED)
        self.assertLess(story(self.root, "task-1")["seconds"], 5)
        with mock.patch.object(show, "_summary", side_effect=AssertionError("read again")):
            self.assertEqual(runs(self.root)[0]["state"], "stopped")

    def test_it_stays_stopped_whatever_somebody_decides_about_it_later(self):
        """There's nothing in it to apply or to reject, but the Review Desk takes either. It never ran to its end all the same."""
        self.kill(self.other("task-1"))
        deck = StagingDeck(self.root)
        for status in ("rejected", "applied"):
            with self.subTest(status):
                task = deck.load_task("task-1")
                task.status = status
                deck.save_task(task)
                self.assertEqual(self.told("task-1"), STOPPED)
                self.assertEqual(story(self.root, "task-1")["decision"], status)

    def test_a_run_that_goes_on_is_not_stopped_when_somebody_rejects_it(self):
        p = self.other("task-1")
        deck = StagingDeck(self.root)
        for status in ("rejected", "applied"):          # nobody can apply it any more, but an older DevSquad on the same project could
            task = deck.load_task("task-1")
            task.status = status
            deck.save_task(task)
            self.assertEqual(self.told("task-1")[0], "running", status)
            with mock.patch("devsquad.core.show.time.time", return_value=time.time() + 301):    # a slow model
                self.assertEqual(self.told("task-1")[0], "silent", status)
        self.kill(p)
        self.assertEqual(self.told("task-1"), STOPPED)

    def test_a_test_that_outlives_devsquad_does_not_keep_the_run_alive(self):
        p = self.other("task-1", waits_for="test", until="RED_CHECK")
        time.sleep(1)       # the test runs by now, in a session of its own
        self.kill(p)
        self.assertEqual(self.told("task-1"), STOPPED)

    def test_two_devsquads_in_one_project_are_told_apart(self):
        first, second = self.other("task-1"), self.other("task-2")
        self.kill(first)
        self.assertEqual((self.told("task-1"), self.told("task-2")), (STOPPED, ("running", "")))
        self.kill(second)
        self.assertEqual(self.told("task-2"), STOPPED)


class Held(Project):
    def test_every_kind_of_run_is_held_until_its_outcome_is_saved(self):
        (self.root / "calc.py").write_text("def add(a, b):\n    return a - b\n")
        (self.root / "test_calc.py").write_text("import unittest\nfrom calc import add\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(1, 2), 3)\n")
        linked = pathlib.Path(tempfile.mkdtemp(dir=self.root.parent)) / "copy"      # as `swarm next` works: a clean copy with the project's records linked in
        linked.mkdir()
        self.addCleanup(shutil.rmtree, linked.parent, True)
        (self.root / ".devsquad").mkdir()
        (linked / ".devsquad").symlink_to(self.root / ".devsquad")
        command = [sys.executable, "-m", "unittest"]
        for name, start in {"relay": lambda cb: AutonomousRelay(TemplateProvider(), self.root, cb).run_task("Add a health check"),
                            "fix": lambda cb: AutonomousRelay(TemplateProvider(), self.root, cb, test_command=command).fix_failing(),
                            "swarm next": lambda cb: AutonomousRelay(TemplateProvider(), linked, cb).run_task("Add a health check"),
                            "bug fixer": lambda cb: BugSwarm(TemplateProvider(), self.root, cb).run_swarm("It breaks", "")}.items():
            with self.subTest(name):
                during = set()
                task = start(lambda agent, event, data: during.add((alive.held(self.file(data["task_id"])), story(self.root, data["task_id"])["state"])))
                self.assertEqual(during, {(True, "running")})
                self.assertFalse(self.file(task.task_id).exists())
                self.assertEqual(self.told(task.task_id)[0], "unproven")

    def test_a_run_that_fails_keeps_its_own_reason(self):
        class Broken(TemplateProvider):
            def complete(self, *args, **kwargs):
                raise RuntimeError("the model is gone")
        with self.assertRaises(RuntimeError):
            AutonomousRelay(Broken(), self.root).run_task("Add login", task_id="task-1")
        self.assertEqual(self.told("task-1"), ("stopped", "The run failed before it finished: the model is gone"))
        self.assertFalse(self.file("task-1").exists())

    def test_two_runs_of_one_process_are_told_apart(self):
        done, let_go = [], threading.Event()

        class Waits(TemplateProvider):
            def complete(self, *args, **kwargs):
                let_go.wait(20)
                return super().complete(*args, **kwargs)
        there = threading.Thread(target=lambda: done.append(AutonomousRelay(Waits(), self.root).run_task("Add login", task_id="task-1")))
        there.start()
        self.addCleanup(let_go.set)
        self.wait(lambda: self.file("task-1").exists(), "it never began")
        with tempfile.TemporaryDirectory() as other:
            AutonomousRelay(TemplateProvider(), pathlib.Path(other)).run_task("Add login", task_id="task-1")    # the same name in another project
        self.assertEqual(self.told("task-1"), ("running", ""))
        let_go.set()
        there.join(30)
        self.assertEqual((len(done), self.told("task-1")[0]), (1, "unproven"))

    def record(self, run_id, ago):
        with mock.patch("devsquad.core.flight_recorder.time.time", return_value=time.time() - ago):
            FlightRecorder(self.root).record_event(run_id, 1, "Apex", "PLANNING", payload={"goal": "Add login"})

    def test_a_slow_run_is_silent_and_not_stopped(self):
        self.record("task-1", ago=400)
        self.addCleanup(alive.hold(self.file("task-1")))
        self.assertEqual(self.told("task-1"), ("silent", ""))

    def test_without_the_file_five_minutes_decide(self):
        self.record("task-1", ago=100)
        self.record("task-2", ago=400)
        self.assertEqual((self.told("task-1")[0], self.told("task-2")[0]), ("running", "silent"))

    def test_a_file_from_another_computer_says_nothing(self):
        # A project in a folder that is synchronised: the run goes on over there, and here nobody holds its lock
        self.record("task-1", ago=100)
        for text in ("someone-elses-mac", ""):
            self.file("task-1").write_text(text)
            self.assertEqual(self.told("task-1"), ("running", ""))

    def test_a_run_that_ends_while_somebody_looks_is_never_stopped(self):
        """Its outcome is saved before it lets go, so who sees that nobody holds the lock has to read the outcome after that."""
        for order in ("the story", "the list"):
            with self.subTest(order):
                run_id = f"task-{len(order)}"
                relay = AutonomousRelay(TemplateProvider(), self.root)
                self.record(run_id, ago=1)
                self.file(run_id).write_text(alive.HERE)
                held = alive.held

                def ends_now(path):
                    relay.run_task("Add login", task_id=run_id)
                    self.file(run_id).write_text(alive.HERE)     # as if it were still there for whoever had it open already
                    return held(path)
                with mock.patch.object(show, "alive", mock.Mock(held=ends_now)):
                    state = story(self.root, run_id)["state"] if order == "the story" else next(r["state"] for r in runs(self.root) if r["id"] == run_id)
                self.assertEqual(state, "unproven")


class TheLock(Project):
    def test_github_tries_it_on_a_mac_too(self):
        """A Mac's own flock is another one than Linux's, and nobody here can try it."""
        jobs = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8").split("\n  lock-on-mac:\n")
        self.assertIn('-p "test_killed_runs.py"', jobs[1])

    def test_many_may_ask_at_once(self):
        path = self.root / "a.lock"
        path.write_text(alive.HERE)
        found = []
        asking = [threading.Thread(target=lambda: found.extend(alive.held(path) for _ in range(200))) for _ in range(8)]
        [t.start() for t in asking]
        [t.join() for t in asking]
        self.assertEqual(set(found), {False})

    def test_a_disk_that_keeps_no_locks_leaves_no_file(self):
        def refuses(fd, how):
            raise OSError(errno.ENOLCK, "no locks here")
        for name, flock in (("refuses", refuses), ("only says yes", lambda fd, how: None)):
            with self.subTest(name), mock.patch.object(alive, "fcntl", mock.Mock(flock=flock, LOCK_EX=2, LOCK_SH=1, LOCK_NB=4)):
                let_go = alive.hold(self.root / "a.lock")
                self.assertFalse((self.root / "a.lock").exists())
                let_go()

    def test_a_folder_that_cannot_be_written_stops_no_run(self):
        alive.hold(self.root / "nowhere" / "a.lock")()
        self.assertIsNone(alive.held(self.root / "nowhere" / "a.lock"))

    @unittest.skipIf(alive.fcntl is None, "Windows has the real one")
    def test_the_way_windows_locks(self):
        """msvcrt.locking takes one byte for one handle, and refuses with EACCES. Nobody else can read a byte that's taken."""
        real, taken, freed = alive.fcntl, [], []

        def locking(fd, how, count):
            (freed if how == 0 else taken).append((os.lseek(fd, 0, 1), count))
            try:
                real.flock(fd, real.LOCK_UN if how == 0 else real.LOCK_EX | real.LOCK_NB)
            except BlockingIOError:
                raise OSError(errno.EACCES, "Permission denied") from None
        with mock.patch.object(alive, "fcntl", None), mock.patch.object(alive, "msvcrt", mock.Mock(locking=locking, LK_NBLCK=2, LK_UNLCK=0), create=True):
            path = self.root / "a.lock"
            let_go = alive.hold(path)
            self.assertEqual(alive.held(path), True)
            self.assertEqual(path.read_text(), alive.HERE)
            let_go()
            self.assertIsNone(alive.held(path))
            path.write_text(alive.HERE)
            self.assertEqual(alive.held(path), False)
            # Another DevSquad asks in the same moment. It takes the lock for that, and isn't the run
            with open(path) as asking:
                real.flock(asking, real.LOCK_EX)
                threading.Timer(0.01, lambda: real.flock(asking, real.LOCK_UN)).start()
                self.assertEqual(alive.held(path), False)
        self.assertEqual(len(set(taken) | set(freed)), 1, "always the same byte")
        self.assertGreaterEqual(len(freed), 4, "it's freed before the file is closed: Windows may take its time otherwise")
        self.assertGreater(taken[0][0], len(alive.HERE.encode()))


if __name__ == "__main__":
    unittest.main()
