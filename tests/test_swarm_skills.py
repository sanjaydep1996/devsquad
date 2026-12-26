# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The skills for Claude: they can be installed, they match the real commands, and a plan that would make
DevSquads collide is refused before anything reaches the shared board."""

import contextlib
import importlib.util
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import unittest

from devsquad import cli
from devsquad.core.claims import ClaimError, clean_files, test_for
from devsquad.runtime.team import Team
from test_claims import Shared, git

test_for.__test__ = False       # DevSquad's helper, not a test
ROOT = pathlib.Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "swarm-skills"
SCRIPT = PLUGIN / "skills" / "split-into-cards" / "scripts" / "check_cards.py"


def load():
    spec = importlib.util.spec_from_file_location("check_cards", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def card(file, title="Do it", body="Returns 1.", **more):
    return {"title": title, "file": file, "body": body, **more}


class PlanTests(Shared):
    def setUp(self):
        super().setUp()
        self.cards = load()

    def problems(self, *waves):
        return self.cards.check({"waves": [list(w) for w in waves]}, self.ana)[0]

    def warnings(self, *waves):
        return self.cards.check({"waves": [list(w) for w in waves]}, self.ana)[1]

    def test_cards_on_different_files_are_fine(self):
        self.assertEqual(self.problems([card("cart.py"), card("prices.py")]), [])

    def test_two_cards_on_one_file_in_a_wave_are_refused_and_both_named(self):
        said = self.problems([card("calc.py", "Add tax"), card("./Calc.py", "Add tips")])
        self.assertEqual(len(said), 1)
        self.assertTrue("Add tax" in said[0] and "Add tips" in said[0], said)

    def test_the_same_file_in_a_later_wave_is_fine(self):
        self.assertEqual(self.problems([card("calc.py", "First")], [card("calc.py", "Then")]), [])

    def test_two_files_whose_tests_would_be_the_same_file_are_refused(self):
        said = self.problems([card("shop/utils.py", "A"), card("admin/utils.py", "B")])
        self.assertTrue(said and "tests/test_utils.py" in said[0] and "test_file" in said[0], said)
        self.assertEqual(self.problems([card("shop/utils.py", "A"), card("admin/utils.py", "B", test_file="tests/test_admin_utils.py")]), [])

    def test_a_card_on_another_cards_test_is_refused(self):
        self.assertTrue(self.problems([card("cart.py", "A"), card("tests/test_cart.py", "B", test_file="tests/test_other.py")]))

    def test_a_card_that_uses_another_cards_file_gets_a_warning_in_the_same_wave_only(self):
        (self.ana / "shop").mkdir()
        (self.ana / "shop" / "cart.py").write_text("from calc import add\n")
        (self.ana / "shop" / "view.js").write_text("import { total } from './total.js'\n")
        both = [card("shop/cart.py", "Cart"), card("calc.py", "Calc")]
        self.assertTrue(any("shop/cart.py" in w and "calc.py" in w for w in self.warnings(both)))
        self.assertTrue(any("total.js" in w for w in self.warnings([card("shop/view.js", "V"), card("shop/total.js", "T")])))
        self.assertEqual(self.warnings([both[1]], [both[0]]), [])

    def test_text_that_looks_like_a_password_never_reaches_the_board(self):
        for body in ("Use API_KEY=sk-12345678 for it.", "password: hunter2-long", "Bearer abcdefghijklmnop123"):
            self.assertTrue(self.problems([card("a.py", body=body)]), body)
        self.assertEqual(self.problems([card("a.py", body="Reject a password shorter than 8 characters. Never log the token.")]), [])

    def test_missing_and_oversized_parts_are_refused(self):
        self.assertTrue(self.problems([card("a.py", title="")]))
        self.assertTrue(self.problems([card("a.py", title="x" * 141)]))
        self.assertTrue(self.problems([card("a.py", body="x" * 4001)]))
        self.assertTrue(self.problems([{"title": "No file", "body": "x"}]))
        self.assertTrue(self.problems([card("a.py", files=["b.py"])]), "a card can't quietly name a second file")
        self.assertTrue(self.cards.check({"waves": []}, self.ana)[0])

    def test_it_agrees_with_devsquad_on_every_path(self):
        for path in ("calc.py", "src/a b.ts", "./x//y.py", "../x.py", "/etc/passwd", ".env", ".env.local", ".git/config", "a/.devsquad/x.py", "C:/x.py", "notes.md", "Makefile", "a" * 160 + ".py", "x.jsx", "x.go", ""):
            try:
                file = clean_files([path])[0]
                real = clean_files([test_for(file)])[0]
            except ClaimError:
                real = None
            self.assertEqual(not self.problems([card(path)]), real is not None, path)

    # ----- putting a wave on the board -----
    def run_script(self, plan, *args):
        (self.top / "plan.json").write_text(json.dumps(plan))
        return subprocess.run([sys.executable, str(SCRIPT), str(self.top / "plan.json"), *args], cwd=self.ana, capture_output=True, text=True,
                              env={**os.environ, "PYTHONPATH": str(ROOT), "PATH": os.path.dirname(sys.executable) + os.pathsep + "/usr/bin:/bin"})

    PLAN = {"waves": [[card("calc.py", "Add it's tax"), card("cart.py", "Cart; rm -rf /")], [card("mail.py", "Later")]]}

    def test_without_add_nothing_reaches_the_board(self):
        r = self.run_script(self.PLAN)
        self.assertEqual((r.returncode, self.refs()), (0, []), r.stderr)
        self.assertIn("Later", r.stdout)

    def test_add_puts_exactly_one_wave_on_the_board(self):
        r = self.run_script(self.PLAN, "--add", "1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sorted((c["title"], c["file"], c["body"]) for c in Team(self.ben).cards()), [("Add it's tax", "calc.py", "Returns 1."), ("Cart; rm -rf /", "cart.py", "Returns 1.")])

    def test_a_bad_plan_is_never_added_not_even_its_good_wave(self):
        r = self.run_script({"waves": [[card("calc.py")], [card("a.py"), card("a.py")]]}, "--add", "1")
        self.assertEqual((r.returncode, self.refs()), (1, []))

    def test_a_wave_already_on_the_board_is_not_added_twice(self):
        self.run_script(self.PLAN, "--add", "1")
        r = self.run_script(self.PLAN, "--add", "1")
        self.assertEqual(len(Team(self.ben).cards()), 2, r.stdout)
        self.assertIn("already", r.stdout)

    def test_a_later_wave_waits_until_the_earlier_one_is_done(self):
        self.run_script(self.PLAN, "--add", "1")
        r = self.run_script(self.PLAN, "--add", "2")
        self.assertEqual((r.returncode, len(Team(self.ben).cards())), (1, 2), r.stdout)
        for c in Team(self.ana).cards():
            Team(self.ana).done(c["id"])
        self.assertEqual(self.run_script(self.PLAN, "--add", "2").returncode, 0)
        self.assertEqual([c["title"] for c in Team(self.ben).cards()], ["Later"])


class InstallTests(unittest.TestCase):
    def test_the_manifests_point_to_what_is_there(self):
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        for plugin in market["plugins"]:
            folder = (ROOT / plugin["source"]).resolve()
            self.assertEqual(json.loads((folder / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["name"], plugin["name"])

    def test_every_skill_has_a_name_and_says_when_to_use_it(self):
        found = sorted((PLUGIN / "skills").glob("*/SKILL.md"))
        self.assertTrue(found)
        for path in found:
            head = re.match(r"---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S).group(1)
            fields = dict(re.findall(r"^(\w+): (.*)$", head, re.M))
            self.assertEqual(fields["name"], path.parent.name)
            self.assertTrue(40 < len(fields["description"]) <= 1024, path)

    def test_every_command_a_skill_mentions_exists(self):
        for path in PLUGIN.rglob("*.md"):
            for command in set(re.findall(r"devsquad swarm (\w+)", path.read_text(encoding="utf-8"))):
                with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as stop:
                    cli.main(["swarm", command, "--help"])
                self.assertEqual(stop.exception.code, 0, f"{path.name}: devsquad swarm {command}")

    def test_every_file_a_skill_mentions_is_there(self):
        for path in (PLUGIN / "skills").glob("*/SKILL.md"):
            for name in re.findall(r"(?:scripts|references)/[\w.-]+", path.read_text(encoding="utf-8")):
                self.assertTrue((path.parent / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
