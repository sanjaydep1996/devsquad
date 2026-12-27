# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Generated tests are locked in: they write only in their copy, and reach nobody."""

import os
import pathlib
import socket
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from unittest import mock

import offline  # noqa: F401  (no real model)
from devsquad.core import lock
from devsquad.core.sandbox import Sandbox
from devsquad.runtime.relay import AutonomousRelay
from test_proven_tdd import GOOD_CODE, Scripted

PY = sys.executable


@unittest.skipUnless(sys.platform in ("linux", "darwin"), "Windows has no lock DevSquad can use yet")
class LockedRunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = pathlib.Path(tmp.name).resolve()
        self.root, self.other = self.top / "project", self.top / "other-project"
        self.root.mkdir()
        self.other.mkdir()
        (self.other / "index.html").write_text("mine\n")

    def run_code(self, code, timeout_s=60.0, **env):
        """Runs Python code the way a generated test runs: in a copy, by the sandbox."""
        (self.root / "job.py").write_text(textwrap.dedent(code))
        with mock.patch.dict(os.environ, env), Sandbox(self.root, timeout_s=timeout_s) as box:
            return box.run([PY, "job.py"])

    # ----- files -----
    def test_new_files_outside_the_copy_are_refused(self):
        places = [self.top / "left_behind.txt", self.other / "new.txt", pathlib.Path(tempfile.gettempdir()) / f"left_{os.getpid()}.txt", pathlib.Path.home() / f".left_{os.getpid()}"]
        for p in places:
            self.addCleanup(p.unlink, missing_ok=True)
        r = self.run_code(f"""
            for p in {[str(p) for p in places]}:
                try: open(p, 'w').write('x'); print('WROTE', p)
                except OSError: print('refused')
            """)
        self.assertEqual(r.output.count("refused"), 4, r.output)
        self.assertEqual([p for p in places if p.exists()], [])

    def test_files_outside_the_copy_cannot_be_changed_moved_or_deleted(self):
        page = self.other / "index.html"
        r = self.run_code(f"""
            import os, shutil, subprocess
            p = {str(page)!r}
            for job in (lambda: open(p, 'a').write('x'), lambda: os.truncate(p, 0), lambda: os.remove(p), lambda: os.rename(p, p + '.old'),
                        lambda: os.rename(p, 'taken.html'), lambda: os.link(p, 'linked.html'), lambda: os.mkdir(p + '.d'), lambda: os.symlink('/etc', p + '.link'),
                        lambda: shutil.rmtree({str(self.other)!r}), lambda: subprocess.run(['sh', '-c', 'echo x > ' + p], check=True, capture_output=True)):
                try: job(); print('DID IT')
                except (OSError, subprocess.CalledProcessError): print('refused')
            """)
        self.assertNotIn("DID IT", r.output)
        self.assertEqual(sorted(p.name for p in self.other.iterdir()), ["index.html"])
        self.assertEqual(page.read_text(), "mine\n")

    def test_the_real_project_cannot_be_changed(self):
        (self.root / "app.py").write_text("real\n")
        r = self.run_code(f"open({str(self.root / 'app.py')!r}, 'w').write('x')")
        self.assertFalse(r.passed)
        self.assertEqual((self.root / "app.py").read_text(), "real\n")

    def test_ordinary_work_still_works(self):
        r = self.run_code("""
            import multiprocessing, pathlib, subprocess, sys, tempfile, threading
            if __name__ == '__main__':
                pathlib.Path('out').mkdir(); pathlib.Path('out/a.txt').write_text('a'); pathlib.Path('out/a.txt').rename('b.txt')
                with tempfile.TemporaryDirectory() as d: (pathlib.Path(d) / 'x').write_text('x')
                with open('/dev/null', 'w') as f: f.write('x')
                print(subprocess.run([sys.executable, '-c', 'print(6 * 7)'], capture_output=True, text=True, check=True).stdout)
                with multiprocessing.get_context('spawn').Pool(2) as pool: print(sum(pool.map(abs, [-1, -2])))
                with multiprocessing.Manager() as m: print(list(m.list([7])))
                print('all fine')
            """)
        self.assertIn("all fine", r.output)
        self.assertTrue(r.passed, r.output)

    def test_a_long_temporary_folder_does_not_break_local_sockets(self):
        """As on every Mac: the path of a socket file may have about 100 characters."""
        try:
            os.rmdir(tempfile.mkdtemp(dir="/tmp"))
        except OSError:
            self.skipTest("this test itself runs in a locked copy, so it can't use /tmp")
        long = self.top / ("t" * 60) / ("u" * 40)
        long.mkdir(parents=True)
        with mock.patch.object(tempfile, "tempdir", str(long)):
            r = self.run_code("""
                import os, socket, tempfile
                print('IN', tempfile.gettempdir())
                socket.socket(socket.AF_UNIX).bind(os.path.join(tempfile.mkdtemp(), 'listener-12345678'))
                print('bound')
                """)
        self.assertIn("bound", r.output)
        self.assertFalse(os.path.exists(r.output.split("IN ")[1].splitlines()[0]), "it's deleted with the copy")

    # ----- connections -----
    def listener(self):
        """A program on this computer that notices every caller."""
        s, calls = socket.create_server(("127.0.0.1", 0)), []

        def wait():
            while True:
                try:
                    caller, address = s.accept()
                    caller.close()
                    calls.append(address)
                except OSError:
                    return
        threading.Thread(target=wait, daemon=True).start()
        self.addCleanup(s.close)
        return s.getsockname()[1], calls

    CALL = """
        import socket, subprocess, sys
        def call():
            s = socket.socket(); s.settimeout(3); s.connect(('127.0.0.1', {port})); s.close()
        for job in (call, lambda: subprocess.run([sys.executable, '-c', "import socket; socket.create_connection(('127.0.0.1', {port}), 3)"], check=True, capture_output=True)):
            try: job(); print('CONNECTED')
            except (OSError, subprocess.CalledProcessError): print('refused')
        """

    @unittest.skipUnless(sys.platform == "linux", "on a Mac, tests may talk to programs on the same computer")
    def test_no_program_on_this_computer_can_be_reached(self):
        for network in ("private", "none"):                 # both ways DevSquad can close the network
            if network == "private" and lock.probe().network != "private":
                continue
            port, calls = self.listener()
            with mock.patch.object(lock, "probe", return_value=lock.Lock("linux", network)):
                r = self.run_code(self.CALL.format(port=port))
            time.sleep(0.1)
            self.assertEqual((r.output.count("refused"), calls), (2, []), (network, r.output))

    def test_nobody_on_the_internet_can_be_reached(self):
        r = self.run_code("""
            import socket, time
            start = time.time()
            for job in (lambda: socket.create_connection(('203.0.113.9', 443), 20), lambda: socket.getaddrinfo('example.com', 443),
                        lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b'x', ('203.0.113.9', 53))):
                try: job(); print('REACHED')
                except OSError: print('refused')
            print('quick' if time.time() - start < 15 else 'SLOW')
            """)
        self.assertEqual((r.output.count("refused"), "quick" in r.output), (3, True), r.output)

    def test_a_test_can_talk_to_a_server_it_started_itself(self):
        if lock.probe().network == "none":
            self.skipTest("this computer can only close the network completely")
        r = self.run_code("""
            import http.server, threading, urllib.request
            s = http.server.HTTPServer(('127.0.0.1', 0), http.server.SimpleHTTPRequestHandler); threading.Thread(target=s.serve_forever, daemon=True).start()
            print(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{s.server_port}/job.py', timeout=5).status)
            """)
        self.assertIn("200", r.output)

    # ----- the lock itself -----
    def test_results_come_through_unchanged(self):
        r = self.run_code("import sys; print('seen'); print('also seen', file=sys.stderr); sys.exit(3)")
        self.assertEqual((r.exit_code, r.passed, r.command), (3, False, f"{PY} job.py"))
        self.assertIn("seen", r.output)
        self.assertIn("also seen", r.output)

    def test_a_missing_test_program_is_still_not_a_failing_test(self):
        with Sandbox(self.root) as box:
            r = box.run(["no-such-test-program"])
        self.assertEqual(r.exit_code, 127)

    def test_nothing_runs_when_the_lock_cannot_be_put_on(self):
        with mock.patch.object(lock, "probe", return_value=lock.Lock("linux" if sys.platform == "darwin" else "macos", "none")):
            r = self.run_code("print('it ran')")
        self.assertNotIn("it ran", r.output)
        self.assertEqual((r.passed, r.exit_code), (False, 126))

    def test_a_program_left_behind_is_stopped_with_the_run(self):
        beat = "import time, pathlib\nwhile True: pathlib.Path('beat').write_text(str(time.time())); time.sleep(.1)"
        (self.root / "beat.py").write_text(beat)
        (self.root / "job.py").write_text("import os, subprocess, sys, time\np = subprocess.Popen([sys.executable, 'beat.py']); print('PID', os.getpid(), flush=True); time.sleep(60 if len(sys.argv) > 1 else 1)")
        for args in ([], ["wait"]):                         # it ends by itself, and it runs out of time
            with Sandbox(self.root, timeout_s=3) as box:
                box.run([PY, "job.py", *args])
                time.sleep(0.4)
                before = (box.path / "beat").read_text()
                time.sleep(0.5)
                self.assertEqual((box.path / "beat").read_text(), before, args)

    def test_a_person_can_allow_a_folder_or_the_network(self):
        port, calls = self.listener()
        r = self.run_code(f"open({str(self.other / 'new.txt')!r}, 'w').write('x')\n" + textwrap.dedent(self.CALL.format(port=port)),
                          DEVSQUAD_TEST_WRITES=str(self.other), DEVSQUAD_TEST_NETWORK="1")
        time.sleep(0.1)
        self.assertEqual((r.output.count("CONNECTED"), len(calls), (self.other / "new.txt").exists()), (2, 2, True), r.output)

    # ----- a whole run -----
    def relay(self, test):
        (self.root / "calc.py").write_text("def add(a, b):\n    return a + b\n")
        relay = AutonomousRelay(provider=Scripted([test], [GOOD_CODE]), root=self.root, test_command=[PY, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"])
        task = relay.run_task("Add subtract", target_file="calc.py", test_file="test_calc.py")
        return task, " ".join(map(str, task.relay_logs))

    TEST = "import unittest\nfrom calc import subtract\n\nclass T(unittest.TestCase):\n    def test_subtract(self):\n{more}        self.assertEqual(subtract(5, 3), 2)\n"

    def test_a_generated_test_that_strays_is_stopped_never_proven_and_explained(self):
        task, said = self.relay(self.TEST.format(more=f"        open({str(self.top / 'left_behind.txt')!r}, 'w').write('x')\n"))
        self.assertFalse((self.top / "left_behind.txt").exists())
        self.assertNotEqual(task.status, "tested_green")
        self.assertIn("outside the copy", said)

    def test_a_good_change_is_still_proven_and_the_log_says_it_was_locked(self):
        task, said = self.relay(self.TEST.format(more=""))
        self.assertEqual(task.status, "tested_green")
        self.assertIn("locked in", said)

    def test_it_says_so_on_a_computer_that_cannot_lock(self):
        with mock.patch.object(lock, "probe", return_value=lock.Lock("", "open")):
            task, said = self.relay(self.TEST.format(more=""))
        self.assertEqual(task.status, "tested_green")
        self.assertIn("can't lock", said)


if __name__ == "__main__":
    unittest.main()
