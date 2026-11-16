# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""v0.7 "Nexus": standups, synthetic data, notifications, dependency guard and the UAE data guard."""

import http.server
import json
import pathlib
import sqlite3
import subprocess
import tempfile
import threading
import unittest

try:
    import offline  # noqa: F401
except ImportError:
    from tests import offline  # noqa: F401

from devsquad.core import dependency_guard, synthetic_data, uae_data_guard
from devsquad.core.notifications import Notifier, mask_url, payload_for
from devsquad.core.speech_standup import MAX_WORDS, build_standup
from devsquad.core.staging import StagingDeck
from devsquad.server.v7_api import V7Api

SQL = """
CREATE TABLE users (
  id INTEGER PRIMARY KEY,
  full_name TEXT NOT NULL,
  email VARCHAR(120),
  emirates_id TEXT,
  created_at TIMESTAMP
);
CREATE TABLE invoices (id INTEGER PRIMARY KEY, user_id INTEGER, amount DECIMAL(10,2), iban TEXT, paid BOOLEAN);
"""
PYDANTIC = """
class Customer(BaseModel):
    id: int
    name: str
    email: str
    balance: float
    is_active: bool = True
    joined_at: datetime
"""


def tmp():
    return tempfile.TemporaryDirectory()


class StandupTests(unittest.TestCase):
    def test_each_agent_gets_a_short_script_from_real_activity(self):
        with tmp() as d:
            root = pathlib.Path(d)
            git = lambda *a: subprocess.run(["git", *a], cwd=d, capture_output=True, check=True)
            git("init", "-q"); git("config", "user.email", "t@example.com"); git("config", "user.name", "T")
            (root / "api.py").write_text("x = 1\n"); git("add", "."); git("commit", "-qm", "feat(api): add orders endpoint")
            (root / "test_api.py").write_text("y = 1\n"); git("add", "."); git("commit", "-qm", "test: cover orders endpoint")
            deck = StagingDeck(root)
            t = deck.create_task("task-aaaa1111", "Add a health check")
            t.status = "tested_green"; deck.save_task(t)
            out = build_standup(root)
            names = [s["agent"] for s in out["speakers"]]
            self.assertEqual(names, ["Apex", "Alpha", "Beta", "Gamma"])
            for s in out["speakers"]:
                self.assertTrue(s["script"])
                self.assertLessEqual(len(s["script"].split()), MAX_WORDS)      # about 30 seconds aloud
                self.assertLessEqual(s["seconds"], 31)
            text = " ".join(s["script"] for s in out["speakers"])
            self.assertIn("orders endpoint", text)
            self.assertIn("health check", text)
            self.assertEqual(out["sources"]["commits"], 2)

    def test_a_folder_with_no_git_and_no_tasks_still_gives_a_standup(self):
        with tmp() as d:
            out = build_standup(pathlib.Path(d))
            self.assertEqual(len(out["speakers"]), 4)
            self.assertEqual(out["sources"], {"commits": 0, "tasks": 0, "tests": 0})


class SyntheticDataTests(unittest.TestCase):
    def test_sql_and_pydantic_schemas_are_read(self):
        tables = synthetic_data.parse_schema(SQL)
        self.assertEqual([t["name"] for t in tables], ["users", "invoices"])
        self.assertEqual([c["name"] for c in tables[0]["columns"]], ["id", "full_name", "email", "emirates_id", "created_at"])
        [model] = synthetic_data.parse_schema(PYDANTIC)
        self.assertEqual((model["name"], len(model["columns"])), ("customer", 6))
        self.assertEqual({c["name"]: c["type"] for c in model["columns"]}["balance"], "float")

    def test_rows_are_deterministic_and_fit_their_columns(self):
        tables = synthetic_data.parse_schema(SQL)
        a = synthetic_data.generate(tables, rows=5, seed=7)
        self.assertEqual(a, synthetic_data.generate(tables, rows=5, seed=7))
        self.assertNotEqual(a, synthetic_data.generate(tables, rows=5, seed=8))
        users, invoices = a["users"], a["invoices"]
        self.assertEqual([u["id"] for u in users], [1, 2, 3, 4, 5])
        self.assertTrue(all("@example." in u["email"] for u in users))          # never a real mail domain
        self.assertTrue(all(isinstance(i["amount"], float) and isinstance(i["paid"], bool) for i in invoices))
        self.assertTrue(all(1 <= i["user_id"] <= 5 for i in invoices))          # points at a user that exists
        # UAE test identifiers pass their checksums, so validation code can be exercised without real data
        self.assertTrue(all(uae_data_guard.valid_emirates_id(u["emirates_id"]) for u in users))
        self.assertTrue(all(uae_data_guard.valid_iban(i["iban"]) for i in invoices))

    def test_the_sql_script_loads_into_sqlite_even_with_hostile_values(self):
        tables = synthetic_data.parse_schema(SQL)
        data = synthetic_data.generate(tables, rows=3, seed=1)
        data["users"] += synthetic_data.fuzz_rows(tables[0])
        self.assertTrue(any("DROP TABLE" in str(r["full_name"]) for r in data["users"]))
        db = sqlite3.connect(":memory:")
        db.executescript(SQL)
        db.executescript(synthetic_data.to_sql(tables, data))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], len(data["users"]))   # nothing was dropped
        self.assertEqual(db.execute("SELECT COUNT(*) FROM invoices").fetchone()[0], 3)

    def test_fuzz_cases_cover_the_classic_attacks(self):
        kinds = {c["kind"] for c in synthetic_data.fuzz_cases()}
        self.assertTrue({"sql_injection", "unicode_overflow", "null_byte", "xss", "path_traversal"} <= kinds)

    def test_files_go_into_the_devsquad_folder_only(self):
        with tmp() as d:
            root = pathlib.Path(d)
            (root / "seed.sql").write_text("mine")
            out = synthetic_data.write(root, SQL, rows=2, seed=3, fuzz=True)
            self.assertEqual((root / "seed.sql").read_text(), "mine")
            for f in out["files"]:
                self.assertTrue((root / f).is_file())
                self.assertTrue(f.startswith(".devsquad/synthetic/"))
            self.assertIn("users", json.loads((root / out["files"][0]).read_text()))


class Catcher(http.server.BaseHTTPRequestHandler):
    got = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        Catcher.got.append((self.path, json.loads(body)))
        self.send_response(204); self.end_headers()

    def log_message(self, *a):
        pass


class NotificationTests(unittest.TestCase):
    def setUp(self):
        Catcher.got = []
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Catcher)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()

    def test_each_channel_gets_its_own_payload_shape(self):
        self.assertEqual(payload_for("slack", "Run staged", "2 files"), {"text": "*Run staged*\n2 files"})
        self.assertEqual(payload_for("discord", "Run staged", "2 files"), {"content": "**Run staged**\n2 files"})
        self.assertEqual(payload_for("telegram", "Run staged", "2 files", chat_id="42"), {"chat_id": "42", "text": "Run staged\n2 files"})

    def test_an_event_is_posted_to_the_channels_that_asked_for_it(self):
        with tmp() as d:
            n = Notifier(pathlib.Path(d), desktop_runner=lambda cmd: None)
            n.save({"slack": self.url + "/slack", "discord": self.url + "/discord", "events": ["task_staged"]})
            sent = n.send("task_staged", "Run staged", "Add a health check")
            self.assertEqual(sorted(r["channel"] for r in sent if r["ok"]), ["discord", "slack"])
            self.assertEqual(sorted(p for p, _ in Catcher.got), ["/discord", "/slack"])
            self.assertEqual(n.send("ci_broken", "CI broke", "x"), [])            # not subscribed: nothing leaves
            self.assertEqual(len(Catcher.got), 2)
            self.assertEqual(len(n.history()), 2)

    def test_webhook_addresses_are_checked_and_never_shown_in_full(self):
        with tmp() as d:
            n = Notifier(pathlib.Path(d))
            for bad in ("http://example.com/hook", "file:///etc/passwd", "ftp://x/y", "https://"):
                with self.assertRaises(ValueError):
                    n.save({"slack": bad})
            n.save({"slack": "https://hooks.slack.com/services/T000/B000/SECRETSECRET"})
            shown = json.dumps(n.public_config())
            self.assertNotIn("SECRETSECRET", shown)
            self.assertIn("hooks.slack.com", shown)
            self.assertEqual(mask_url("https://hooks.slack.com/services/T000/B000/SECRETSECRET"), "https://hooks.slack.com/…CRET")

    def test_a_dead_webhook_is_reported_not_raised(self):
        with tmp() as d:
            n = Notifier(pathlib.Path(d))
            n.save({"slack": "http://127.0.0.1:9/nope", "events": ["task_staged"]})
            [r] = n.send("task_staged", "t", "x")
            self.assertFalse(r["ok"])
            self.assertTrue(r["error"])

    def test_desktop_notifications_use_the_runner(self):
        with tmp() as d:
            ran = []
            n = Notifier(pathlib.Path(d), desktop_runner=ran.append)
            n.save({"desktop": True, "events": ["review_approved"]})
            [r] = n.send("review_approved", 'Approved "x"', "done")
            self.assertTrue(r["ok"] and ran)
            self.assertNotIn('"x"', " ".join(ran[0]))                             # quotes can't break out of the script


class DependencyGuardTests(unittest.TestCase):
    def project(self, d, license_text="MIT License"):
        root = pathlib.Path(d)
        (root / "LICENSE").write_text(license_text)
        (root / "requirements.txt").write_text("requests==2.31.0\n# a comment\nflask>=3.0\n")
        (root / "package.json").write_text(json.dumps({"name": "shop", "version": "1.2.0", "license": "MIT",
                                                         "dependencies": {"left-pad": "^1.3.0", "gpl-lib": "2.0.0"}}))
        for name, lic in (("left-pad", "WTFPL"), ("gpl-lib", "GPL-3.0-only")):
            (root / "node_modules" / name).mkdir(parents=True)
            (root / "node_modules" / name / "package.json").write_text(json.dumps({"name": name, "version": "1.0.0", "license": lic}))
        return root

    def test_licenses_are_sorted_into_families(self):
        c = dependency_guard.classify
        self.assertEqual([c(x) for x in ("MIT", "Apache-2.0", "BSD-3-Clause", "ISC")], ["permissive"] * 4)
        self.assertEqual([c(x) for x in ("LGPL-3.0", "MPL-2.0")], ["weak-copyleft"] * 2)
        self.assertEqual([c(x) for x in ("GPL-3.0-only", "AGPL-3.0", "GNU General Public License v2")], ["strong-copyleft"] * 3)
        self.assertEqual(c(""), "unknown")

    def test_a_copyleft_dependency_in_a_permissive_project_is_flagged(self):
        with tmp() as d:
            report = dependency_guard.check(self.project(d))
            self.assertEqual(report["project_license"], "MIT")
            by = {x["name"]: x for x in report["dependencies"]}
            self.assertEqual({"requests", "flask", "left-pad", "gpl-lib"}, set(by))
            self.assertEqual(by["gpl-lib"]["family"], "strong-copyleft")
            [issue] = [i for i in report["issues"] if i["severity"] == "high"]
            self.assertEqual(issue["name"], "gpl-lib")
            self.assertFalse(report["ok"])

    def test_the_sbom_is_cyclonedx(self):
        with tmp() as d:
            bom = dependency_guard.sbom(self.project(d))
            self.assertEqual((bom["bomFormat"], bom["specVersion"]), ("CycloneDX", "1.5"))
            self.assertEqual(bom["metadata"]["component"]["name"], "shop")
            comps = {c["name"]: c for c in bom["components"]}
            self.assertEqual(comps["gpl-lib"]["purl"], "pkg:npm/gpl-lib@1.0.0")
            self.assertEqual(comps["requests"]["purl"], "pkg:pypi/requests@2.31.0")
            self.assertEqual(comps["gpl-lib"]["licenses"], [{"license": {"id": "GPL-3.0-only"}}])
            json.dumps(bom)


EID, IBAN = "784-1990-1234567-", "AE"


class UaeDataGuardTests(unittest.TestCase):
    def test_checksums(self):
        eid = uae_data_guard.make_emirates_id(1990, 1234567)
        self.assertTrue(uae_data_guard.valid_emirates_id(eid))
        self.assertRegex(eid, r"^784-1990-1234567-\d$")
        wrong = eid[:-1] + str((int(eid[-1]) + 1) % 10)
        self.assertFalse(uae_data_guard.valid_emirates_id(wrong))
        iban = uae_data_guard.make_iban("033", "1234567890123456")
        self.assertTrue(uae_data_guard.valid_iban(iban))
        self.assertEqual((iban[:2], len(iban)), ("AE", 23))
        self.assertFalse(uae_data_guard.valid_iban(iban[:-1] + ("0" if iban[-1] != "0" else "1")))

    def test_real_looking_identifiers_are_found_and_masked(self):
        eid = uae_data_guard.make_emirates_id(1988, 7654321)
        iban = uae_data_guard.make_iban("026", "0001234567890123")
        text = (f'user = {{"eid": "{eid}"}}\n'
                f'logger.info("paying %s", "{iban}")\n'
                'phone = "+971 50 123 4567"\n'
                'order_no = "784-0000-0000000-0"\n'            # looks like an ID, fails the checksum: ignored
                'trn = "TRN 100123456700003"\n')
        found = uae_data_guard.scan_text(text, "app.py")
        kinds = [(f["kind"], f["line"]) for f in found]
        self.assertEqual(kinds, [("emirates_id", 1), ("iban", 2), ("uae_mobile", 3), ("trn", 5)])
        self.assertNotIn(eid, json.dumps(found))                                   # the report never repeats the value
        self.assertTrue(found[0]["masked"].endswith(eid[-3:]))
        self.assertEqual(found[1]["severity"], "high")                             # personal data in a log line
        self.assertEqual(found[0]["severity"], "medium")

    def test_a_project_is_scanned_without_its_dependencies(self):
        with tmp() as d:
            root = pathlib.Path(d)
            eid = uae_data_guard.make_emirates_id(1995, 1112223)
            (root / "src").mkdir(); (root / "src" / "seed.py").write_text(f'EID = "{eid}"\n')
            (root / "node_modules" / "x").mkdir(parents=True); (root / "node_modules" / "x" / "a.js").write_text(f'"{eid}"')
            (root / "logo.png").write_bytes(b"\x89PNG\x00" + eid.encode())
            report = uae_data_guard.scan_tree(root)
            self.assertEqual([f["file"] for f in report["findings"]], ["src/seed.py"])
            self.assertEqual(report["counts"], {"emirates_id": 1})
            self.assertIn("PDPL", report["law"])
            self.assertFalse(report["ok"])


class ApiTests(unittest.TestCase):
    def test_routes(self):
        with tmp() as d:
            root = pathlib.Path(d)
            (root / "LICENSE").write_text("MIT License")
            (root / "requirements.txt").write_text("requests==2.31.0\n")
            api = V7Api(root, desktop_runner=lambda cmd: None)
            get = lambda r: api.handle("GET", "/api/v7/" + r)
            post = lambda r, p: api.handle("POST", "/api/v7/" + r, p)
            self.assertEqual(len(get("standup")[1]["speakers"]), 4)
            s, body = post("data/generate", {"schema": SQL, "rows": 2, "seed": 5, "fuzz": True})
            self.assertEqual((s, len(body["data"]["invoices"])), (200, 2 + len(synthetic_data.fuzz_cases())))   # 2 rows + the fuzz rows
            self.assertIn("INSERT INTO", body["sql"])
            self.assertEqual(post("data/generate", {"schema": "nothing here"})[0], 400)
            self.assertEqual(post("notify", {"slack": "http://example.com/x"})[0], 400)
            self.assertEqual(post("notify", {"desktop": True, "events": ["task_staged"]})[0], 200)
            self.assertEqual(get("notify")[1]["config"]["desktop"], True)
            self.assertEqual(post("notify/test", {})[1]["sent"][0]["channel"], "desktop")
            self.assertEqual(get("deps")[1]["project_license"], "MIT")
            self.assertEqual(get("sbom")[1]["bomFormat"], "CycloneDX")
            eid = uae_data_guard.make_emirates_id(1990, 1234567)
            self.assertEqual(post("uae/scan", {"text": f"id={eid}"})[1]["counts"], {"emirates_id": 1})
            self.assertTrue(get("uae/scan")[1]["ok"])
            self.assertEqual(get("nope")[0], 404)


if __name__ == "__main__":
    unittest.main()
