# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""#3: a failing test suite is fixed in the code (never by editing the tests), proven red then green."""

import pathlib
import sys
import tempfile
import unittest

from devsquad.core.fixer import suspects
from devsquad.runtime.relay import AutonomousRelay
from devsquad.server.v6_api import V6Api
try:
    from test_proven_tdd import BAD_CODE, GOOD_CODE, TEST, Scripted
except ImportError:
    from tests.test_proven_tdd import BAD_CODE, GOOD_CODE, TEST, Scripted

CMD = [sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"]


class FixTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / "calc.py").write_text(BAD_CODE)
        (self.root / "test_calc.py").write_text(TEST)

    def relay(self, provider):
        return AutonomousRelay(provider=provider, root=self.root, test_command=CMD)

    def test_the_code_is_fixed_and_the_tests_are_left_alone(self):
        task = self.relay(Scripted([TEST], [GOOD_CODE])).fix_failing()
        self.assertEqual(task.status, "tested_green")
        self.assertEqual([d.file_path for d in task.diffs], ["calc.py"])
        self.assertIn("return a - b", task.diffs[0].modified_content)
        self.assertFalse(task.tdd["red"]["passed"])
        self.assertTrue(task.tdd["green"]["passed"])
        self.assertTrue(task.tdd["proven"])
        self.assertIn("Fix failing tests", task.goal)
        self.assertEqual((self.root / "calc.py").read_text(), BAD_CODE)   # staged, not applied

    def test_nothing_to_fix_when_the_tests_pass(self):
        (self.root / "calc.py").write_text(GOOD_CODE)
        with self.assertRaisesRegex(ValueError, "already pass"):
            self.relay(Scripted([TEST], [GOOD_CODE])).fix_failing()

    def test_a_blocked_command_is_refused(self):
        with self.assertRaisesRegex(ValueError, "command guard"):
            self.relay(Scripted([TEST], [GOOD_CODE])).fix_failing(command=["git", "reset", "--hard"])

    def test_suspects_come_from_the_traceback_then_from_the_test_imports(self):
        out = f'  File "{self.root}/test_calc.py", line 6, in test_subtract\n  File "{self.root}/calc.py", line 6, in subtract\nAssertionError: 8 != 2\n'
        self.assertEqual(suspects(self.root, out), ["calc.py"])
        only_test = f'  File "{self.root}/test_calc.py", line 6, in test_subtract\nAssertionError: 8 != 2\n'
        self.assertEqual(suspects(self.root, only_test), ["calc.py"])
        self.assertEqual(suspects(self.root, 'File "/usr/lib/python3/os.py", line 1'), [])

    def test_the_api_fixes_and_reports(self):
        p = Scripted([TEST], [GOOD_CODE])
        api = V6Api(self.root, provider=lambda: p, relay=lambda: self.relay(p))
        status, body = api.handle("POST", "/api/v6/fix", {})
        self.assertEqual(status, 200, body)
        self.assertEqual((body["status"], body["files"]), ("tested_green", ["calc.py"]))
        (self.root / "calc.py").write_text(GOOD_CODE)
        self.assertEqual(api.handle("POST", "/api/v6/fix", {})[0], 400)


if __name__ == "__main__":
    unittest.main()
