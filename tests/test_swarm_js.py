# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The Swarm page's modules that have no 3D in them, tested by Node's own test runner."""

import pathlib
import re
import shutil
import subprocess
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def why_not():
    """Why the JavaScript tests can't run here, or an empty string."""
    node = shutil.which("node")
    if not node:
        return "Node isn't installed"
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    major = version.lstrip("v").split(".")[0]
    return "" if major.isdigit() and int(major) >= 20 else f"Node 20 or newer is needed, this is {version or 'unknown'}"


class SwarmJsTests(unittest.TestCase):
    def test_the_modules_pass_their_tests(self):
        reason = why_not()
        if reason:
            print(f"Skipping the JavaScript tests: {reason}", file=sys.stderr)   # a quiet skip would hide failures
            self.skipTest(reason)
        # Every test file, named one by one: Node 22 doesn't take a folder
        files = sorted(str(p) for p in (HERE / "js").glob("*.test.mjs"))
        self.assertTrue(files, "no *.test.mjs in tests/js")   # without names, Node would look elsewhere and pass
        for file in files:
            with self.subTest(pathlib.Path(file).name):
                done = subprocess.run(["node", "--test", "--test-reporter=tap", file], capture_output=True, encoding="utf-8", errors="replace", timeout=90)
                output = "\n" + done.stdout + done.stderr
                self.assertEqual(done.returncode, 0, output)
                ran = re.search(r"^# tests (\d+)", done.stdout, re.M)
                self.assertTrue(ran and int(ran[1]) > 1, "Node found no test in it" + output)   # it counts a file without tests as one that passed


if __name__ == "__main__":
    unittest.main()
