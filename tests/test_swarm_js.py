# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The Swarm page's modules that have no 3D in them, tested by Node's own test runner."""

import pathlib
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
        # Named one by one: Node 22 doesn't take a folder
        files = [str(HERE / "js" / f"{name}.test.mjs") for name in ("pace", "follow", "words")]
        done = subprocess.run(["node", "--test", *files], capture_output=True, encoding="utf-8", errors="replace", timeout=90)
        self.assertEqual(done.returncode, 0, "\n" + done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
