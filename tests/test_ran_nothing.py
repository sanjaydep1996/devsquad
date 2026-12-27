# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""A run without a single test is neither a pass nor a failure, in every language, and neither is one in which every test was skipped. The outputs are what the tools really print."""

import pathlib
import sys
import tempfile
import unittest

try:
    import offline  # noqa: F401  (never talk to a real local model)
except ImportError:
    from tests import offline  # noqa: F401
from devsquad.core.runner import TestRunResult, green, ran_nothing
from devsquad.llm.providers import TemplateProvider
from devsquad.runtime.relay import AutonomousRelay, red_outcome

NODE = "TAP version 13\n1..{0}\n# tests {0}\n# suites 0\n# pass {0}\n# fail 0\n# cancelled 0\n# skipped 0\n"
CARGO = "     Running unittests src/lib.rs (target/debug/deps/x-e6827785b015dd86)\n\nrunning {} tests\n\ntest result: ok. {} passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s\n\n"
DOC_TESTS = CARGO.replace("     Running unittests src/lib.rs (target/debug/deps/x-e6827785b015dd86)", "   Doc-tests x").format(0, 0)
NO_FILES = "?   \tshop/cmd\t[no test files]\n"
NPM = "\n> shop@1.0.0 test\n> {}\n\n"

NOTHING = {   # tool: (exit code, output)
    "node": (0, NPM.format("node --test") + NODE.format(0)),
    "node, for people": (0, "ℹ tests 0\nℹ suites 0\nℹ pass 0\nℹ fail 0\n"),
    "node, in colour": (0, "\x1b[34mℹ tests 0\x1b[39m\n\x1b[34mℹ suites 0\x1b[39m\n"),
    "node, on Windows": (0, NODE.format(0).replace("\n", "\r\n")),
    "jest": (1, "No tests found, exiting with code 1\nRun with `--passWithNoTests` to exit with code 0\nIn /shop\n  1 file checked.\n"),
    "jest --passWithNoTests": (0, NPM.format("jest --passWithNoTests") + "No tests found, exiting with code 0\n"),
    "vitest": (1, "\n RUN  v5.1.2 /shop\n\nNo test files found, exiting with code 1\n\ninclude: **/*.{test,spec}.?(c|m)[jt]s?(x)\n"),
    "vitest --passWithNoTests": (0, "\n RUN  v5.1.2 /shop\n\nNo test files found, exiting with code 0\n"),
    "mocha without a file": (1, '\nError: No test files found: "test"\n'),
    "mocha without a test": (0, "\n\n  0 passing (0ms)\n\n"),
    "mocha with a plan only": (0, "\n\n  cart\n    - adds\n\n\n  0 passing (2ms)\n  1 pending\n\n"),
    "go": (0, "?   \tshop\t[no test files]\n" + NO_FILES),
    "go, a test file without a test": (0, "ok  \tshop\t0.002s [no tests to run]\n" + NO_FILES),
    "cargo": (0, CARGO.format(0, 0) + DOC_TESTS),
    "npm without a script": (1, 'npm error Missing script: "test"\nnpm error\nnpm error To see a list of scripts, run:\nnpm error   npm run\n'),
    "npm 8 without a script": (1, 'npm ERR! Missing script: "test"\nnpm ERR! \n'),
    "npm 6 without a script": (1, "npm ERR! missing script: test\n"),
    "yarn without a script": (1, 'yarn run v1.22.22\nerror Command "test" not found.\ninfo Visit https://yarnpkg.com/en/docs/cli/run\n'),
    "pnpm without a script": (1, 'Error: ERR_PNPM_NO_SCRIPT\n\n  × Missing script: test\n  help: Command "test" not found.\n'),
    "npm's own example": (1, NPM.format('echo "Error: no test specified" && exit 1') + "Error: no test specified\n"),
    "npm's own example on Windows": (1, NPM.format('echo "Error: no test specified" && exit 1') + '"Error: no test specified" \r\n'),
}
BAR = "-" * 70
SKIPPED = {   # there are tests, and not one of them ran
    "pytest": "============================= test session starts ==============================\ncollected 3 items\n\ntest_all.py::test_a SKIPPED (x)     [ 33%]\n\n============================== 3 skipped in 0.01s ==============================\n",
    "pytest -q": "sss                                                                      [100%]\n3 skipped in 0.00s\n",
    "pytest, with a warning": "=================== 1 skipped, 2 deselected, 1 warning in 0.03s ===================\n",
    "unittest": f"ss\n{BAR}\nRan 2 tests in 0.000s\n\nOK (skipped=2)\n",
    "unittest, one": f"s\n{BAR}\nRan 1 test in 0.000s\n\nOK (skipped=1)\n",
    "unittest -v": f"test_a (t.A.test_a) ... skipped 'x'\ntest_b (t.A.test_b) ... skipped 'y'\n\n{BAR}\nRan 2 tests in 0.000s\n\nOK (skipped=2)\n",
    "unittest, every part of one test": f"sss\n{BAR}\nRan 1 test in 0.000s\n\nOK (skipped=3)\n",
    "node": "TAP version 13\n1..3\n# tests 3\n# suites 0\n# pass 0\n# fail 0\n# cancelled 0\n# skipped 3\n# todo 0\n",
    "node, only plans": "ℹ tests 2\nℹ suites 0\nℹ pass 0\nℹ fail 0\nℹ cancelled 0\nℹ skipped 0\nℹ todo 2\n",
    "jest": "Test Suites: 1 skipped, 0 of 1 total\nTests:       1 skipped, 1 total\nSnapshots:   0 total\n",
    "jest, with a plan": "Test Suites: 1 passed, 1 total\nTests:       1 skipped, 1 todo, 2 total\nSnapshots:   0 total\n",
    "vitest": " Test Files  1 skipped (1)\n      Tests  1 skipped (1)\n",
    "vitest, with a plan": " Test Files  1 skipped (1)\n      Tests  1 skipped | 1 todo (2)\n",
    "mocha": "\n\n  - a\n  - b\n\n  0 passing (2ms)\n  2 pending\n\n",
    "cargo": "\nrunning 1 test\ntest t ... ignored\n\ntest result: ok. 0 passed; 0 failed; 1 ignored; 0 measured; 0 filtered out; finished in 0.00s\n\n" + DOC_TESTS,
    "go -v": "=== RUN   TestA\n    x_test.go:3: no\n--- SKIP: TestA (0.00s)\nPASS\nok  \tx\t0.004s\n",
}
SOMETHING_PASSED = {
    "node": NODE.format(3),
    "node, for people": "✔ adds (0.4ms)\nℹ tests 1\nℹ suites 0\nℹ pass 1\n",
    "a package without tests beside one with": "# tests 0\n" + NODE.format(12),
    "jest that prints another tool's words": "  console.log\n    No tests found, exiting with code 0\n\nTests:       10 passed, 10 total\nTest Suites: 1 passed, 1 total\n",
    "vitest": "No test files found, exiting with code 0\n Test Files  1 passed (1)\n      Tests  1 passed (1)\n",
    "mocha": "  0 passing (0ms)\n\n  cart\n    ✔ adds\n\n\n  10 passing (2ms)\n",
    "go": "ok  \tshop\t0.002s\n" + NO_FILES,
    "go, from its memory": NO_FILES + "ok  \tshop\t(cached)\n",
    "go, with one empty test file": "ok  \tshop\t0.002s\tcoverage: 50.0% of statements\nok  \tshop/cmd\t0.002s [no tests to run]\n",
    "go -v": "=== RUN   TestAdd\n--- PASS: TestAdd (0.00s)\nPASS\nok  \tshop\t0.002s\n" + NO_FILES,
    "cargo": CARGO.format(0, 0) + CARGO.format(2, 2) + DOC_TESTS,
    "cargo, one": CARGO.format(1, 1).replace("1 tests", "1 test") + DOC_TESTS,
    "node and pytest": "# tests 0\n============ 3 passed in 0.02s ============\n",
    "pytest, one of three": "================== 1 passed, 2 skipped in 0.01s ==================\n",
    "pytest, one that fails as it should": "=================== 1 skipped, 1 xfailed in 0.02s ===================\n",
    "pytest, one that passes against its plan": "sX                                         [100%]\n1 skipped, 1 xpassed in 0.01s\n",
    "pytest, only its parts": "============= 1 skipped, 3 subtests passed in 0.01s =============\n",
    "unittest, one of three": f"ss.\n{BAR}\nRan 3 tests in 0.000s\n\nOK (skipped=2)\n",
    "unittest, one beside a skipped class": f"s.\n{BAR}\nRan 1 test in 0.000s\n\nOK (skipped=1)\n",
    "unittest -v, one beside a skipped class": f"setUpClass (t.B) ... skipped 'c'\ntest_e (t.C.test_e) ... ok\n\n{BAR}\nRan 1 test in 0.000s\n\nOK (skipped=1)\n",
    "unittest, one that fails as it should": f"ssx\n{BAR}\nRan 3 tests in 0.001s\n\nOK (skipped=2, expected failures=1)\n",
    "unittest, two suites": f"ss\n{BAR}\nRan 2 tests in 0.000s\n\nOK (skipped=2)\n..\n{BAR}\nRan 2 tests in 0.000s\n\nOK\n",
    "node, one of two": "# tests 2\n# suites 0\n# pass 1\n# fail 0\n# cancelled 0\n# skipped 1\n# todo 0\n",
    "tape": "# tests 3\n# pass  2\n# skip  1\n",
    "jest, one of two": "Test Suites: 1 skipped, 1 passed, 1 of 2 total\nTests:       1 skipped, 1 passed, 2 total\n",
    "vitest, one of two": " Test Files  1 passed (1)\n      Tests  1 passed | 1 skipped (2)\n",
    "mocha, one of two": "  1 passing (2ms)\n  1 pending\n",
    "cargo, one of two": "running 2 tests\ntest t ... ignored\ntest u ... ok\n\ntest result: ok. 1 passed; 0 failed; 1 ignored; 0 measured; 0 filtered out\n",
    "go -v, one of two": "=== RUN   TestA\n--- SKIP: TestA (0.00s)\n=== RUN   TestB\n--- PASS: TestB (0.00s)\nPASS\nok  \tx\t0.003s\n",
}
SOMETHING_FAILED = {   # these are the proof that a new test failed before the change
    "node": "TAP version 13\nnot ok 1 - adds\n1..1\n# tests 1\n# suites 0\n# pass 0\n# fail 1\n",
    "jest": "FAIL ./cart.test.js\n  ● adds\n\nTest Suites: 1 failed, 1 total\nTests:       1 failed, 1 total\n",
    "jest, the code isn't there yet": "FAIL ./cart.test.js\n  ● Test suite failed to run\n\n    Cannot find module './cart' from 'cart.test.js'\n\nTest Suites: 1 failed, 1 total\nTests:       0 total\n",
    "mocha, before its first test": '  cart\n    1) "before all" hook for "adds"\n\n\n  0 passing (3ms)\n  1 failing\n',
    "go, the code isn't there yet": "# shop [shop.test]\n./cart_test.go:3:27: undefined: Add\nFAIL\tshop [build failed]\n" + NO_FILES + "FAIL\n",
    "go": "--- FAIL: TestAdd (0.00s)\n    cart_test.go:4: 3\nFAIL\nFAIL\tshop\t0.002s\n" + NO_FILES + "FAIL\n",
    "cargo": CARGO.format(0, 0) + "running 1 test\ntest adds ... FAILED\n\ntest result: FAILED. 0 passed; 1 failed; 0 ignored\n",
    "cargo, the code isn't there yet": "error[E0425]: cannot find function `add` in this scope\nerror: could not compile `x` (lib test) due to 1 previous error\n",
    "pytest, one that can't start": "ERROR test_err.py::test_b - RuntimeError: no\n========================= 1 skipped, 1 error in 0.02s ==========================\n",
    "unittest beside skipped ones": f"sF\n{BAR}\nRan 2 tests in 0.000s\n\nFAILED (failures=1, skipped=1)\n",
    "node beside a skipped one": "# tests 2\n# suites 0\n# pass 0\n# fail 1\n# cancelled 0\n# skipped 1\n# todo 0\n",
    "node, one that took too long": "# tests 2\n# suites 0\n# pass 0\n# fail 0\n# cancelled 1\n# skipped 1\n# todo 0\n",
    "jest, the code isn't there yet, beside a skipped one": "FAIL ./b.test.js\n  ● Test suite failed to run\n\nTest Suites: 1 failed, 1 skipped, 1 of 2 total\nTests:       1 skipped, 1 total\n",
    "vitest, the code isn't there yet, beside a skipped one": " FAIL  b.test.js [ b.test.js ]\nError: Cannot find module './gone'\n\n Test Files  1 failed | 1 skipped (2)\n      Tests  1 skipped (1)\n",
    "cargo beside an ignored one": "running 2 tests\ntest t ... ignored\ntest u ... FAILED\n\ntest result: FAILED. 0 passed; 1 failed; 1 ignored; 0 measured; 0 filtered out\n\nerror: test failed, to rerun pass `--lib`\n",
    "cargo, a test that takes the program down": CARGO.format(0, 0) + "running 1 test\nerror: test failed, to rerun pass `--lib`\n\nCaused by:\n  process didn't exit successfully (signal: 6, SIGABRT: process abort signal)\n",
    "go -v beside a skipped one": "=== RUN   TestA\n--- SKIP: TestA (0.00s)\n=== RUN   TestB\n--- FAIL: TestB (0.00s)\nFAIL\nFAIL\tx\t0.003s\nFAIL\n",
    "a program that isn't a test tool": "Traceback (most recent call last):\nValueError: 3\n",
}


def result(code, output):
    return TestRunResult(passed=code == 0, exit_code=code, duration_s=0.0, command="npm test", output=output)


class RanNothing(unittest.TestCase):
    def test_a_run_without_a_test_is_neither_a_pass_nor_a_failure(self):
        for tool, (code, output) in NOTHING.items():
            with self.subTest(tool):
                self.assertTrue(ran_nothing(result(code, output)))
                self.assertFalse(green(result(code, output)))
                self.assertEqual(red_outcome(result(code, output)), "not_run")

    def test_a_run_in_which_every_test_was_skipped_proves_nothing_either(self):
        for tool, output in SKIPPED.items():
            with self.subTest(tool):
                self.assertTrue(ran_nothing(result(0, output)))
                self.assertFalse(green(result(0, output)))
                self.assertEqual(red_outcome(result(0, output)), "not_run")

    def test_one_test_is_enough_whatever_else_is_printed(self):
        for tool, output in SOMETHING_PASSED.items():
            with self.subTest(tool):
                self.assertTrue(green(result(0, output)))
                self.assertEqual(red_outcome(result(0, output)), "passed")

    def test_a_real_failure_stays_one(self):
        for tool, output in SOMETHING_FAILED.items():
            with self.subTest(tool):
                self.assertEqual(red_outcome(result(1, output)), "failed")


class Runs(unittest.TestCase):
    """The same in a whole run. The test command prints what a tool would print."""

    def relay(self, says):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        (root / "cart.js").write_text("module.exports = {};\n")
        (root / "says.py").write_text(f"import sys\ncode, text = {says!r}\nsys.stdout.reconfigure(encoding='utf-8')\nprint(text)\nsys.exit(code)\n")
        return AutonomousRelay(TemplateProvider(), root, test_command=[sys.executable, "says.py"])

    def test_a_project_without_a_test_script_proves_nothing_and_nothing_is_repaired(self):
        relay = self.relay(NOTHING["npm without a script"])
        task = relay.run_task("Add a cart")
        self.assertEqual((task.status, task.tdd["proven"], task.tdd["heals"]), ("unproven", False, 0))
        self.assertIn("The test couldn't run", task.tdd["verdict"])
        self.assertIn('Missing script: "test"', task.tdd["verdict"])

    def test_a_change_whose_tests_are_all_skipped_is_not_proven(self):
        task = self.relay((0, SKIPPED["pytest -q"])).run_task("Add a cart")
        self.assertEqual((task.status, task.tdd["proven"], task.tdd["rewrites"], task.tdd["heals"]), ("unproven", False, 0, 0))
        self.assertIn("nothing was proven", task.tdd["verdict"])

    def test_there_is_nothing_to_fix_when_no_test_ran(self):
        for tool in ("node", "npm without a script"):
            with self.subTest(tool), self.assertRaisesRegex(ValueError, "The tests couldn't run"):
                self.relay(NOTHING[tool]).fix_failing()


if __name__ == "__main__":
    unittest.main()
