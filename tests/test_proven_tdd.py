# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""E1: the relay writes the test first, proves it fails, then makes it pass, all in a sandbox copy."""

import os
import pathlib
import sys
import tempfile
import unittest

from devsquad.core.sandbox import Sandbox
from devsquad.core.staging import StagingDeck
from devsquad.llm.base import BaseProvider, LLMResponse, LLMUsage
from devsquad.runtime.relay import AutonomousRelay

PY = sys.executable
TEST = "import unittest\nfrom calc import subtract\n\nclass T(unittest.TestCase):\n    def test_subtract(self):\n        self.assertEqual(subtract(5, 3), 2)\n"
WEAK_TEST = "import unittest\n\nclass T(unittest.TestCase):\n    def test_nothing(self):\n        self.assertTrue(True)\n"
GOOD_CODE = "def add(a, b):\n    return a + b\n\n\ndef subtract(a, b):\n    return a - b\n"
BAD_CODE = "def add(a, b):\n    return a + b\n\n\ndef subtract(a, b):\n    return a + b\n"


class Scripted(BaseProvider):
    """A provider whose answers are scripted per agent, so the relay's decisions can be checked."""

    def __init__(self, tests, code):
        super().__init__("scripted")
        self.tests, self.code, self.prompts = list(tests), list(code), []

    @property
    def provider_name(self):
        return "scripted"

    def is_available(self):
        return True

    def complete(self, prompt, system=None, max_tokens=2000, temperature=0.2):
        self.prompts.append((system or "", prompt))
        s = system or ""
        if "You are Gamma" in s:
            text = "```python\n" + (self.tests.pop(0) if len(self.tests) > 1 else self.tests[0]) + "```"
        elif "You are Alpha" in s:
            text = "```python\n" + (self.code.pop(0) if len(self.code) > 1 else self.code[0]) + "```"
        elif "You are Delta" in s:
            text = "branch: feat/subtract\ncommit: feat(calc): add subtract"
        elif "fresh pair of eyes" in s:
            text = '{"verdict": "pass", "findings": []}'
        else:
            text = "## Spec\nAdd subtract(a, b) to calc.py."
        return LLMResponse(text=text, usage=LLMUsage(), latency_ms=1, model="scripted", provider="scripted")


class ProvenTddTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / "calc.py").write_text("def add(a, b):\n    return a + b\n")
        (self.root / "notes.txt").write_text("untouched\n")

    def run_relay(self, provider):
        relay = AutonomousRelay(provider=provider, root=self.root, test_command=[PY, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"])
        return relay.run_task("Add subtract to calc", target_file="calc.py", test_file="test_calc.py")

    def test_red_then_green_is_proven_and_recorded(self):
        p = Scripted([TEST], [BAD_CODE, GOOD_CODE])
        task = self.run_relay(p)
        self.assertEqual(task.status, "tested_green")
        self.assertTrue(task.tdd["proven"])
        self.assertFalse(task.tdd["red"]["passed"])
        self.assertIn("subtract", task.tdd["red"]["summary"])
        self.assertTrue(task.tdd["green"]["passed"])
        self.assertEqual(task.tdd["heals"], 1)
        # Gamma wrote the test before Alpha wrote any code, and Alpha saw the test
        order = [s.split(",")[0] for s, _ in p.prompts if "You are" in s]
        self.assertLess(order.index("You are Gamma"), order.index("You are Alpha"))
        self.assertTrue(any("test_subtract" in prompt for s, prompt in p.prompts if "You are Alpha" in s))
        # The real project was never touched: tests ran in a sandbox copy
        self.assertEqual((self.root / "calc.py").read_text(), "def add(a, b):\n    return a + b\n")
        self.assertFalse((self.root / "test_calc.py").exists())
        reloaded = StagingDeck(self.root).load_task(task.task_id)
        self.assertTrue(reloaded.tdd["proven"])

    def test_a_test_that_never_fails_is_rewritten_once_then_refused(self):
        p = Scripted([WEAK_TEST], [GOOD_CODE])
        task = self.run_relay(p)
        self.assertEqual(task.status, "unproven")
        self.assertFalse(task.tdd["proven"])
        self.assertEqual(task.tdd["rewrites"], 1)
        self.assertIn("never failed", task.tdd["verdict"])
        with self.assertRaises(ValueError):
            StagingDeck(self.root).apply_task(task.task_id)
        self.assertFalse((self.root / "test_calc.py").exists())
        StagingDeck(self.root).apply_task(task.task_id, force=True)   # you can still apply it on purpose
        self.assertTrue((self.root / "test_calc.py").exists())

    def test_a_rewritten_test_that_fails_counts_as_proven(self):
        p = Scripted([WEAK_TEST, TEST], [GOOD_CODE])
        task = self.run_relay(p)
        self.assertEqual((task.status, task.tdd["rewrites"], task.tdd["proven"]), ("tested_green", 1, True))


class SandboxTests(unittest.TestCase):
    def test_a_rewritten_file_of_the_same_size_runs_as_rewritten(self):
        # Python caches compiled modules by modification time (whole seconds) and size. A fix of the
        # same length written in the same second must still be the code that runs.
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "calc.py").write_text("x = 1\n")
            check = [PY, "-c", "import calc, sys; sys.exit(0 if calc.x == 2 else 1)"]
            with Sandbox(root) as box:
                box.write("calc.py", "x = 3\n")
                self.assertFalse(box.run(check).passed)
                stamp = (box.path / "calc.py").stat().st_mtime
                box.write("calc.py", "x = 2\n")
                os.utime(box.path / "calc.py", (stamp, stamp))
                self.assertTrue(box.run(check).passed)

    def test_the_sandbox_is_a_throwaway_copy_with_dependencies_copied(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "app.py").write_text("x = 1\n")
            (root / "node_modules" / "lib").mkdir(parents=True)
            (root / ".git").mkdir()
            with Sandbox(root) as box:
                box.write("app.py", "x = 2\n")
                box.write("tests/test_app.py", "ok\n")
                self.assertEqual((box.path / "app.py").read_text(), "x = 2\n")
                self.assertTrue((box.path / "node_modules" / "lib").is_dir())
                self.assertFalse((box.path / "node_modules").is_symlink())
                self.assertFalse((box.path / ".git").exists())
                with self.assertRaises(ValueError):
                    box.write("../escape.py", "x")
                where = box.path
            self.assertFalse(where.exists())
            self.assertEqual((root / "app.py").read_text(), "x = 1\n")


if __name__ == "__main__":
    unittest.main()
