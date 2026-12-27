# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""A project gets the test command that finds its tests: Python also without a pytest config, and JavaScript also from a folder called test or tests."""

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


class LanguageTests(unittest.TestCase):
    def runners(self, *files):
        with tempfile.TemporaryDirectory() as tmp:
            for name in files:
                (pathlib.Path(tmp) / name).parent.mkdir(parents=True, exist_ok=True)
                (pathlib.Path(tmp) / name).write_text("{}" if name.endswith(".json") else "")
            with mock.patch("devsquad.core.context.importlib.util.find_spec", return_value=object()):   # as if pytest were installed
                return [r.name for r in RepoContextEngine(pathlib.Path(tmp)).analyze().test_runners]

    def test_a_javascript_project_runs_its_tests_with_npm(self):
        # pytest came first here, was used, and said NO TESTS RAN
        for folder in ("test", "tests"):
            self.assertEqual(self.runners("package.json", "src/cart.js", f"{folder}/cart.test.js"), ["npm-test"], folder)
        self.assertEqual(self.runners("package.json", "test/cart.spec.ts"), ["npm-test"])

    def test_other_languages_keep_their_own_too(self):
        self.assertEqual(self.runners("Cargo.toml", "src/lib.rs", "tests/cart.rs"), ["cargo-test"])

    def test_with_both_languages_python_stays_first(self):
        for folder in ("test", "tests"):
            self.assertEqual(self.runners("package.json", "src/cart.js", "app.py", f"{folder}/test_app.py"), ["pytest", "npm-test"], folder)

    def test_python_alone_is_as_before(self):
        self.assertEqual(self.runners("app.py", "tests/test_app.py"), ["pytest"])
        self.assertEqual(self.runners("app.py", "test/test_app.py"), ["pytest"])
        for config in ("pytest.ini", "pyproject.toml"):   # a project that has only just begun
            self.assertEqual(self.runners(config), ["pytest"])
            self.assertEqual(self.runners(config, "package.json", "tests/cart.test.js"), ["pytest", "npm-test"])


if __name__ == "__main__":
    unittest.main()
