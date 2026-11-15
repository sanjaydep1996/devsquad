# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""A Python project with test files but no pytest config still gets a test command that finds its tests."""

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

from devsquad.core.context import RepoContextEngine


class DetectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / "calc.py").write_text("def add(a, b):\n    return a + b\n")
        (self.root / "test_calc.py").write_text("from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n")

    def test_pytest_style_tests_use_pytest_when_it_is_installed(self):
        with mock.patch("devsquad.core.context.importlib.util.find_spec", return_value=object()):
            cmd = RepoContextEngine(self.root).analyze().test_runners[0].command
        self.assertEqual(cmd, [sys.executable, "-m", "pytest", "-q"])

    def test_without_pytest_unittest_runs_with_this_python(self):
        with mock.patch("devsquad.core.context.importlib.util.find_spec", return_value=None), mock.patch("devsquad.core.context.shutil.which", return_value=None):
            cmd = RepoContextEngine(self.root).analyze().test_runners[0].command
        self.assertEqual(cmd, [sys.executable, "-m", "unittest", "discover"])

    def test_a_folder_without_python_tests_gets_no_python_runner(self):
        (self.root / "test_calc.py").unlink()
        self.assertEqual(RepoContextEngine(self.root).analyze().test_runners, [])


if __name__ == "__main__":
    unittest.main()
