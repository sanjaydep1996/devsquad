# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""A run without a single test is neither a pass nor a failure, in every language, and neither is one in which every test was skipped. The outputs are what the tools really print."""

import pathlib
import sys
import tempfile
import time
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

CHROME = "\x1b[1A\x1b[2KChrome Headless 158.0.8127.88 (Linux 0.0.0): Executed "
CHECKS = NPM.format("mytool") + "all 3 checks are fine\n"      # a tool that nobody here knows
PRETTIER = "Checking formatting...\nAll matched files use Prettier code style!\n"
NO_VITEST = "\n RUN  v5.1.2 /shop\n\nNo test files found, exiting with code 0\n"
COVERAGE = "TOTAL           8      5    38%\nFAIL Required test coverage of 80% not reached. Total coverage: 37.50%\n"      # a limit that the project sets for itself
# cargo -v names the compiler and every program it starts
CARGO_V = "   Compiling x v0.1.0 (/x)\n     Running `/bin/rustc --crate-name x --edition=2021 src/lib.rs`\n     Running `/bin/rustc --crate-name x --edition=2021 src/lib.rs --test`\n    Finished `test` profile [unoptimized + debuginfo] target(s) in 0.37s\n"
CARGO_V += "     Running `/x/target/debug/deps/x-e6827785b015dd86`\n\nrunning {0} tests\n\ntest result: ok. {0} passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s\n\n"
CARGO_V += "   Doc-tests x\n     Running `/bin/rustdoc --edition=2021 --crate-type lib --crate-name x --test src/lib.rs`\n\nrunning 0 tests\n\ntest result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s\n\n"


def called(*named):
    """The scripts that `npm test` of one package calls one after another: (name, what it prints)."""
    return NPM.format(" && ".join(f"npm run {name}" for name, _ in named)) + "".join(f"\n> shop@1.0.0 {name}\n> ...\n\n{text}" for name, text in named)


def scripts(*outputs):
    """Several packages of one project, as `npm test --workspaces` runs them one after another."""
    return NPM.format("npm test --workspaces") + "".join(NPM.format("...").replace("shop@", f"part{i}@") + text for i, text in enumerate(outputs))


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
    "node, a folder that isn't there": (1, "Could not find 'nothing/'\n"),
    "ava without a file": (1, "  × Couldn’t find any files to test\n"),
    "ava without a test": (1, '  × No tests found in test.js, make sure to import "ava" at the top of your test file\n\n  ─\n'),
    # the sign depends on the terminal: this is what nearly every one gets, the older ones in colour too
    "ava without a file, in a normal terminal": (1, "\n  ✘ Couldn’t find any files to test\n\n"),
    "ava without a test, in a normal terminal": (1, "\n  ✘ No tests found in test.js\n  ─\n\n"),
    "ava, in colour": (1, "\n  \x1b[31m✘ Couldn’t find any files to test\x1b[39m\n\n"),
    "ava, an older one": (1, "\n  ✖ No tests found in test.js\n  ─\n\n"),
    "jasmine": (2, "Randomized with seed 77094\nStarted\n\n\nNo specs found\nFinished in 0.001 seconds\nIncomplete: No specs found\n"),
    "tap": (1, "No test files found\n"),
    "karma": (1, f"{CHROME}0 of 0\x1b[32m SUCCESS\x1b[39m (0 secs / 0 secs)\nTOTAL: 0 SUCCESS\n"),
    "npm, two packages without a test": (0, scripts(NODE.format(0), "No tests found, exiting with code 0\n")),
    "npm, one without a test and one without a script": (1, scripts(NODE.format(0) + 'npm error workspace b@1.0.0\nnpm error Missing script: "test"\n')),
    "npm, tests after a build that talks": (0, NPM.format("npm run build && node --test") + "\n> shop@1.0.0 build\n> vite build\n\n12 modules transformed.\n" + NODE.format(0)),
    "npm, beside a script for the look of the code": (0, called(("test:unit", NO_VITEST), ("test:format", PRETTIER))),
    "npm, after one for the types and one for the style": (0, called(("test:types", "types are fine\n"), ("test:lint", "12 files are fine\n"), ("test:unit", NO_VITEST), ("test:e2e", "No tests found, exiting with code 0\n"))),
    "npm, a fmt script and no test in a package beside": (0, scripts(NODE.format(0)) + called(("test:fmt", PRETTIER), ("test:unit", NO_VITEST))),
    "npm, a build that is a script of its own": (0, called(("build", "12 modules transformed.\n"), ("test:unit", NO_VITEST))),
    "npm, the tests themselves after a script for the look": (0, NPM.format("npm run test:format && vitest --passWithNoTests") + "\n> shop@1.0.0 test:format\n> prettier --check .\n\n" + PRETTIER + NO_VITEST),
    "cargo -v": (0, CARGO_V.format(0)),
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
    "pytest, with a limit for the coverage": COVERAGE + "============================== 1 skipped in 0.03s ==============================\n",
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
    "ava": "  - [skip] b\n  - [todo] c\n  ─\n\n  1 test skipped\n  1 test todo\n",
    "jasmine": "*\n\nPending:\n\n1) c\n  Temporarily disabled with xit\n\n1 spec, 0 failures, 1 pending spec\n",
    "tap": "TAP version 14\n1..1\n# Subtest: test/a.js\n    ok 1 - a # SKIP\n    1..1\nok 1 - test/a.js # time=5.022ms\n\n# { total: 1, pass: 0, skip: 1 }\n",
    "karma": f"{CHROME}0 of 1 SUCCESS (0 secs / 0 secs)\n{CHROME}0 of 1 (skipped 1) SUCCESS (0.003 secs / 0 secs)\nTOTAL: 0 SUCCESS\n",
    "npm, one skipped and one without a test": scripts("Tests:       1 skipped, 1 total\n", NODE.format(0)),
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
    "ava": "  √ a\n  ─\n\n  1 test passed\n  1 test skipped\n",
    "ava, one that fails as it should": "  √ [expected fail] a\n  ─\n\n  1 known failure\n  1 test todo\n",
    "jasmine": ".*\n\n2 specs, 0 failures, 1 pending spec\n",
    "tap": "ok 1 - test/a.js # time=11.778ms\n\n# { total: 2, pass: 1, skip: 1 }\n",
    "karma": f"{CHROME}0 of 2 SUCCESS (0 secs / 0 secs)\n{CHROME}1 of 2 (skipped 1) SUCCESS (0.004 secs / 0.002 secs)\nTOTAL: 1 SUCCESS\n",
    "npm, node without a test beside ava": scripts(NODE.format(0), "\n  √ a\n  ─\n\n  1 test passed\n"),
    "npm, node without a test beside a tool that nobody knows": scripts(NODE.format(0)) + CHECKS,
    "npm, the other way round": scripts("all 3 checks are fine\n", NODE.format(0)),
    "npm, Python without a test beside node": scripts("Ran 0 tests in 0.000s\n\nOK\n", NODE.format(3)),
    "npm, commands that look like the names of scripts": (NPM.format("npm run lint && vitest") + "12 files are fine\n" + CHECKS.replace("mytool", "node --test")).replace("shop@1.0.0 ", ""),
    "npm, two scripts of one package": NPM.format("npm run test:unit && npm run test:own") + "\n> shop@1.0.0 test:unit\n> node --test\n\n" + NODE.format(0) + "\n> shop@1.0.0 test:own\n> mytool\n\nall 3 checks are fine\n",
    "cargo, a harness of its own": CARGO.format(0, 0) + "     Running tests/own.rs (target/debug/deps/own-992faeb6f6ff36dd)\n1 scenario (1 passed)\n" + DOC_TESTS,
    "cargo -v": CARGO_V.format(2),
    "npm, a real test beside a script for the look": called(("test:format", PRETTIER), ("test:unit", "Tests:       10 passed, 10 total\n")),
    "npm, the tests themselves after one": NPM.format("npm run test:format && vitest") + "\n> shop@1.0.0 test:format\n> prettier --check .\n\n" + PRETTIER + " Test Files  1 passed (1)\n      Tests  1 passed (1)\n",
    "npm, nothing but a script for the look": called(("test:format", PRETTIER)),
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
    "cargo, a harness of its own": CARGO.format(0, 0) + "     Running tests/own.rs (target/debug/deps/own-992faeb6f6ff36dd)\n1 scenario (1 failed)\nerror: test failed, to rerun pass `--test own`\n",
    "ava": "  ─\n\n  1 test failed\n  1 test skipped\n  1 test todo\n",
    "ava, the code isn't there yet, beside a skipped one": "  × test.js exited with a non-zero exit code: 1\n  ─\n\n  1 test skipped\n  1 uncaught exception\n",
    "jasmine": "3 specs, 1 failure, 1 pending spec\n",
    "jasmine, the code isn't there yet": "Randomized with seed 67052\nStarted\n\n\n\nSuite error: cart\n  Message:\n    TypeError: m.makeCart is not a function\n  Stack:\n        at <Jasmine>\nNo specs found\nFinished in 0.002 seconds\n",
    "pytest, beside a limit for the coverage": COVERAGE + "=================== 1 failed, 1 skipped in 0.05s ===================\n",
    "a test program of the project's own that finds something missing": "Could not find 'delivery' in src/cart.js\n",
    "npm, a script for the look that isn't satisfied": called(("test:format", "Checking formatting...\n[warn] cart.js\n[warn] Code style issues found in the above file.\n")),
    "tap": "# { total: 2, pass: 0, fail: 1, skip: 1 }\n",
    "karma": f"{CHROME}2 of 3 (1 FAILED) (skipped 1) (0.005 secs / 0.002 secs)\nTOTAL: 1 FAILED, 1 SUCCESS\n",
    "karma, the code isn't there yet": f"Chrome Headless 158.0.8127.88 (Linux 0.0.0) ERROR\n  Uncaught ReferenceError: add is not defined\n{CHROME}0 of 0 ERROR (0 secs / 0 secs)\n",
    "npm, a tool that nobody knows fails beside node without a test": scripts(NODE.format(0)) + CHECKS.replace("all 3 checks are fine", "2 of 3 checks are fine") + "npm error Lifecycle script `test` failed with error:\nnpm error code 1\n",
    "npm, a script that fails without a word": scripts(NODE.format(0), "npm error Lifecycle script `test` failed with error:\nnpm error code 1\n"),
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

    def test_a_long_row_of_dots_takes_no_time(self):
        began = time.perf_counter()
        for row in ("." * 200_000 + "F", "s" * 200_000 + "F", "." * 200_000):
            ran_nothing(result(1, f"{row}\n1 failed in 3.00s\n"))
        self.assertLess(time.perf_counter() - began, 5)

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
        for says in (NOTHING["node"], (0, SKIPPED["pytest"]), (5, "============================ no tests ran in 0.01s =============================\n")):
            with self.subTest(says), self.assertRaises(ValueError) as e:
                self.relay(says).fix_failing()
            self.assertEqual(str(e.exception), "No test ran, so there's nothing to fix. The project has no tests yet, or every one of them is skipped. "
                                               "Write a test that shows what's broken, then try again.")
        with self.assertRaisesRegex(ValueError, "The tests couldn't run: npm error Missing script"):
            self.relay(NOTHING["npm without a script"]).fix_failing()


if __name__ == "__main__":
    unittest.main()
