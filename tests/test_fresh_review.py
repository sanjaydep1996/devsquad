# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""E3: a second reviewer sees only the goal and the diff, never the coder's reasoning."""

import pathlib
import sys
import tempfile
import unittest

from devsquad.core.diff import DiffEngine
from devsquad.core.fresh_review import FreshReviewer
from devsquad.llm.providers import TemplateProvider
from devsquad.server.v6_api import V6Api
try:
    from test_proven_tdd import BAD_CODE, GOOD_CODE, TEST, Scripted
except ImportError:
    from tests.test_proven_tdd import BAD_CODE, GOOD_CODE, TEST, Scripted
from devsquad.runtime.relay import AutonomousRelay


class Reviewer(Scripted):
    def __init__(self, reply):
        super().__init__([TEST], [BAD_CODE, GOOD_CODE])
        self.reply = reply

    def complete(self, prompt, system=None, **kw):
        if system and "fresh pair of eyes" in system:
            self.prompts.append((system, prompt))
            from devsquad.llm.base import LLMResponse, LLMUsage
            return LLMResponse(text=self.reply, usage=LLMUsage(), latency_ms=1, model="m", provider="scripted")
        return super().complete(prompt, system=system, **kw)


DIFF = [DiffEngine.create_diff("calc.py", "def add(a, b):\n    return a + b\n", "def add(a, b):\n    return a + b\n\n\ndef div(a, b):\n    return a / b\n")]


class FreshReviewTests(unittest.TestCase):
    def test_it_sees_only_the_goal_and_the_diff_and_reports_findings(self):
        p = Reviewer('Sure! {"verdict": "concerns", "findings": [{"file": "calc.py", "line": 5, "severity": "high", "message": "div(1, 0) raises ZeroDivisionError"}]}')
        out = FreshReviewer(p).review("Add div to calc", DIFF)
        self.assertEqual(out["verdict"], "concerns")
        self.assertEqual(out["findings"][0]["severity"], "high")
        system, prompt = p.prompts[-1]
        self.assertIn("def div(a, b)", prompt)
        self.assertIn("Add div to calc", prompt)
        self.assertNotIn("SPECIFICATION", prompt)

    def test_a_reply_it_cant_read_is_reported_honestly(self):
        out = FreshReviewer(Reviewer("I think it's fine")).review("Add div", DIFF)
        self.assertEqual(out["verdict"], "unreadable")
        self.assertEqual(out["findings"], [])

    def test_templates_skip_it_instead_of_pretending(self):
        out = FreshReviewer(TemplateProvider()).review("Add div", DIFF)
        self.assertEqual(out["verdict"], "skipped")
        self.assertIn("local model", out["note"])

    def test_the_relay_records_both_reviews(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "calc.py").write_text("def add(a, b):\n    return a + b\n")
            p = Reviewer('{"verdict": "pass", "findings": []}')
            relay = AutonomousRelay(provider=p, root=root, test_command=[sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"])
            task = relay.run_task("Add subtract to calc", target_file="calc.py", test_file="test_calc.py")
            self.assertEqual(task.review["fresh"]["verdict"], "pass")
            self.assertIn("findings", task.review["patterns"])
            status, body = V6Api(root, provider=lambda: p).handle("POST", f"/api/v6/review/{task.task_id}/fresh")
            self.assertEqual((status, body["fresh"]["verdict"]), (200, "pass"))


if __name__ == "__main__":
    unittest.main()
