# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""A project gets the test command that finds its tests: Python also without a pytest config, and JavaScript also from a folder called test or tests."""

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

try:
    import offline  # noqa: F401  (never talk to a real local model)
except ImportError:
    from tests import offline  # noqa: F401
from devsquad.core.context import RepoContextEngine
from devsquad.llm.providers import TemplateProvider
from devsquad.runtime.relay import AutonomousRelay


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


NPM = '{"scripts": {"test": "node --test"}}'       # package.json of a project with tests to run
TOOLS = '{"devDependencies": {"prettier": "3"}}'    # and of one that only has tools
DEFAULT = '{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}'


class LanguageTests(unittest.TestCase):
    def runners(self, *files, **texts):
        """`texts` are files with something in them, their dot written as two underscores."""
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in {**{name: NPM if name.endswith("package.json") else "" for name in files}, **{name.replace("__", "."): text for name, text in texts.items()}}.items():
                (pathlib.Path(tmp) / name).parent.mkdir(parents=True, exist_ok=True)
                (pathlib.Path(tmp) / name).write_text(text)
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
        self.assertEqual(self.runners("app.py", "tests/readme.txt"), ["pytest"])

    def test_a_single_python_file_does_not_make_it_a_python_project(self):
        # pytest came first and found nothing
        for folder in ("test", "tests"):
            self.assertEqual(self.runners("package.json", "src/cart.js", "scripts/build.py", f"{folder}/cart.test.js"), ["npm-test", "pytest"], folder)
        self.assertEqual(self.runners("Cargo.toml", "src/lib.rs", "build.py", "tests/cart.rs"), ["cargo-test", "pytest"])
        self.assertEqual(self.runners("go.mod", "main.go", "gen.py", "test/data.json"), ["go-test", "pytest"])
        self.assertEqual(self.runners("package.json", "app.py", "tests/cart.test.js", "node_modules/node-gyp/test_gyp.py", "vendor/x/x_test.py", "env/lib/test_a.py"), ["npm-test", "pytest"],
                         "the tests of installed packages aren't the project's")

    def test_a_package_json_without_tests_changes_nothing_for_a_python_project(self):
        # Prettier or Tailwind in a Python web project. It got `npm test`, which has no script, and files in JavaScript
        for text in (TOOLS, DEFAULT, '{"scripts": {"test": ""}}', '{"scripts": {"test": 7}}', '{"scripts": []}', "[1]", "not json", ""):
            with self.subTest(text):
                self.assertEqual(self.runners("pyproject.toml", "app/main.py", "tests/__init__.py", package__json=text), ["pytest"])
                self.assertEqual(self.runners("app/main.py", "tests/__init__.py", "tailwind.config.js", package__json=text), ["pytest"])
                self.assertEqual(self.runners("app/main.py", package__json=text), [], "unittest looks for them then, as without a package.json")
                self.assertEqual(self.runners("Cargo.toml", "src/lib.rs", package__json=text), ["cargo-test"])

    def test_a_javascript_project_without_a_test_script_is_still_one(self):
        for text in (TOOLS, DEFAULT):
            self.assertEqual(self.runners("src/cart.js", "tests/cart.test.js", package__json=text), ["npm-test"])
            self.assertEqual(self.runners("src/cart.js", "pyproject.toml", package__json=text), ["npm-test", "pytest"])     # a linter's settings, and not one file in Python

    def test_python_tests_or_a_pytest_config_put_it_first(self):
        js = ("package.json", "src/cart.js", "tests/cart.test.js")
        for test in ("tests/test_app.py", "server/api/app_test.py", "test_app.py"):
            self.assertEqual(self.runners(*js, "app.py", test), ["pytest", "npm-test"], test)
        self.assertEqual(self.runners(*js, "pytest.ini"), ["pytest", "npm-test"])
        for name, text in {"pyproject__toml": "[tool.pytest.ini_options]\ntestpaths = ['checks']\n", "setup__cfg": "[metadata]\nname = x\n[tool:pytest]\n", "tox__ini": "[tox]\n\n[pytest]\naddopts = -q\n"}.items():
            self.assertEqual(self.runners(*js, "app.py", **{name: text}), ["pytest", "npm-test"], name)
        for name, text in {"pyproject__toml": "[tool.black]\n# [tool.pytest]\n", "setup__cfg": "[flake8]\n", "tox__ini": "[testenv]\ncommands = pytest\n"}.items():
            self.assertEqual(self.runners(*js, "app.py", **{name: text}), ["npm-test", "pytest"], name)


class DefaultFileTests(unittest.TestCase):
    def test_a_task_without_a_file_goes_where_the_tests_run(self):
        """npm never runs a test in Python, so in a JavaScript project the new file is JavaScript, also beside a Python script."""
        js, py = ("src/feature.js", "tests/feature.test.js"), ("src/feature.py", "tests/test_feature.py")
        both = {"src/cart.js": "", "scripts/build.py": "", "tests/cart.test.js": ""}
        for name, files, (file, test) in (("JavaScript with a script in Python", {"package.json": NPM, **both}, js), ("both, with Python tests", {"package.json": NPM, **both, "tests/test_build.py": ""}, py),
                                          ("Python with prettier", {"package.json": TOOLS, "pyproject.toml": "", "app/main.py": "", "tests/__init__.py": ""}, py),
                                          ("Python with prettier, no tests yet", {"package.json": TOOLS, "app/main.py": ""}, py),
                                          ("Python, and npm starts its tests", {"package.json": '{"scripts": {"test": "python -m pytest"}}', "app/main.py": ""}, py),
                                          ("JavaScript without a test script", {"package.json": TOOLS, "src/cart.js": ""}, js)):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                for name, text in files.items():
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / name).write_text(text)
                task = AutonomousRelay(TemplateProvider(), root).run_task("Add a cart")
                self.assertEqual([d.file_path for d in task.diffs], [file, test])


if __name__ == "__main__":
    unittest.main()
