# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Example usage data is never labelled "Your data". The public demo serves the repository's data/usage.json, which is
mock data ("mock": true), and it used to show with a "Your data" badge because the page only looked for "_sample"."""

import json
import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = (ROOT / "devsquad" / "web" / "studio.html").read_text(encoding="utf-8")


def is_sample(data):
    """Runs the page's own isSampleUsage() in Node on `data`."""
    fn = re.search(r"function isSampleUsage\(data\) \{.*?\}\n", PAGE).group(0)
    script = fn + f"process.stdout.write(JSON.stringify(isSampleUsage({json.dumps(data)})));"
    return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to run the page's JavaScript")
class SampleDataLabel(unittest.TestCase):
    def test_mock_and_sample_files_are_example_data(self):
        self.assertTrue(is_sample({"mock": True, "totals": {}}))
        self.assertTrue(is_sample({"_sample": True}))

    def test_real_exports_are_your_data(self):
        self.assertFalse(is_sample({"mock": False, "totals": {}}))    # what ai-devcity's usage export writes
        self.assertFalse(is_sample({"totals": {}}))
        self.assertFalse(is_sample(None))

    def test_the_demo_file_in_the_repository_shows_as_sample(self):
        demo = json.loads((ROOT / "data" / "usage.json").read_text(encoding="utf-8"))
        self.assertTrue(is_sample(demo))


class LoaderUsesTheCheck(unittest.TestCase):
    def test_the_loader_labels_with_the_check(self):
        self.assertIn("officeMetrics.isSampleData = isSampleUsage(data);", PAGE)
        self.assertNotIn("officeMetrics.isSampleData = !!data._sample;", PAGE)


if __name__ == "__main__":
    unittest.main()
