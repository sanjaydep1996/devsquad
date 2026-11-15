# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""#1 multi-repo workspace and #2 contract drift guard."""

import json
import pathlib
import sys
import tempfile
import unittest

from devsquad.core.contracts import backend_endpoints, check, drift, frontend_calls, normalize, read_tree
from devsquad.core.workspace import Workspace
from devsquad.server.v6_api import V6Api
try:
    from test_proven_tdd import GOOD_CODE, TEST, Scripted
except ImportError:
    from tests.test_proven_tdd import GOOD_CODE, TEST, Scripted

FASTAPI = '''from fastapi import APIRouter, FastAPI
app = FastAPI()
router = APIRouter(prefix="/api/orders")

@app.get("/api/users/{user_id}")
def get_user(user_id: int): ...

@app.post("/api/users")
def create_user(): ...

@router.delete("/{order_id}")
def cancel(order_id: int): ...
'''
EXPRESS = "const r = express.Router();\nr.get('/api/items/:id', h);\napp.post(\"/api/items\", h);\n"
SPRING = '''@RestController
@RequestMapping("/api/invoices")
public class InvoiceController {
    @GetMapping("/{id}")
    public Invoice one(@PathVariable Long id) { return null; }
    @PostMapping
    public Invoice make() { return null; }
}
'''
FRONT = '''export const getUser = (id) => fetch(`${API}/api/users/${id}`);
export const addUser = (u) => fetch("/api/users", { method: "POST", body: JSON.stringify(u) });
export const cancel = (id) => axios.delete("/api/orders/" + id);
export const items = () => api.get('/api/items/7?full=1');
export const gone = () => fetch("/api/legacy/report");
export const wrong = () => axios.put("/api/users/3");
'''


class ContractTests(unittest.TestCase):
    def test_paths_normalize_the_same_way_on_both_sides(self):
        for raw in ("/api/users/{user_id}", "/api/users/:id", "/api/users/<int:pk>/", "${API}/api/users/${id}", "http://localhost:8000/api/users/9?x=1"):
            self.assertEqual(normalize(raw), "/api/users/{}", raw)

    def test_backends_in_three_frameworks_are_read(self):
        eps = backend_endpoints({"app/main.py": FASTAPI, "server.js": EXPRESS, "src/InvoiceController.java": SPRING})
        found = {(e["method"], e["path"]) for e in eps}
        self.assertTrue({("GET", "/api/users/{}"), ("POST", "/api/users"), ("DELETE", "/api/orders/{}"), ("GET", "/api/items/{}"),
                         ("POST", "/api/items"), ("GET", "/api/invoices/{}"), ("POST", "/api/invoices")} <= found, found)
        spec = {"openapi": "3.0.0", "paths": {"/api/pets/{petId}": {"get": {}, "delete": {}}}}
        self.assertIn(("DELETE", "/api/pets/{}"), {(e["method"], e["path"]) for e in backend_endpoints({"openapi.json": json.dumps(spec)})})

    def test_frontend_calls_are_matched_and_drift_is_reported(self):
        calls = frontend_calls({"src/api.js": FRONT})
        self.assertIn(("POST", "/api/users"), {(c["method"], c["path"]) for c in calls})
        report = check(backend_endpoints({"app/main.py": FASTAPI, "server.js": EXPRESS}), calls)
        kinds = {(f["kind"], f["call"]["path"]) for f in report["findings"]}
        self.assertIn(("missing", "/api/legacy/report"), kinds)
        self.assertIn(("method", "/api/users/{}"), kinds)            # PUT, but the backend only has GET
        self.assertEqual(report["matched"], 4)
        self.assertEqual(report["findings"][0]["call"]["file"], "src/api.js")

    def test_a_backend_change_that_breaks_a_frontend_call_is_caught(self):
        calls = frontend_calls({"src/api.js": FRONT})
        before = backend_endpoints({"app/main.py": FASTAPI})
        after = backend_endpoints({"app/main.py": FASTAPI.replace('@app.get("/api/users/{user_id}")', '@app.get("/api/people/{user_id}")')})
        out = drift(before, after, calls)
        self.assertEqual(len(out["breaking"]), 1)
        self.assertEqual(out["breaking"][0]["endpoint"]["path"], "/api/users/{}")
        self.assertIn("src/api.js", out["breaking"][0]["message"])
        self.assertEqual(out["added"][0]["path"], "/api/people/{}")


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = pathlib.Path(tmp.name)
        self.root, self.api_repo, self.web = base / "hub", base / "api", base / "web"
        for d in (self.root, self.api_repo, self.web):
            d.mkdir()
        (self.api_repo / "main.py").write_text(FASTAPI)
        (self.api_repo / "calc.py").write_text("def add(a, b):\n    return a + b\n")
        (self.web / "src").mkdir()
        (self.web / "src" / "api.js").write_text(FRONT)
        (self.web / "calc.py").write_text("def add(a, b):\n    return a + b\n")

    def save(self):
        Workspace(self.root).save([{"name": "api", "path": "../api", "role": "backend"}, {"name": "web", "path": str(self.web), "role": "frontend"}])

    def test_repos_are_validated_and_listed(self):
        ws = Workspace(self.root)
        self.assertEqual([r.name for r in ws.repos()], ["hub"])          # no file: just this project
        self.save()
        self.assertEqual([(r.name, r.role, r.path) for r in ws.repos()], [("api", "backend", self.api_repo.resolve()), ("web", "frontend", self.web.resolve())])
        with self.assertRaises(ValueError):
            ws.save([{"name": "x", "path": "../nope", "role": "backend"}])
        with self.assertRaises(ValueError):
            ws.save([{"name": "a", "path": "../api", "role": "backend"}, {"name": "a", "path": "../web", "role": "frontend"}])
        self.assertIn("/api/legacy/report", {f["call"]["path"] for f in ws.contracts()["findings"]})

    def test_one_goal_runs_in_each_repo_and_is_reviewed_as_one_change(self):
        self.save()
        p = Scripted([TEST], ["def add(a, b):\n    return a + b\n\n\ndef subtract(a, b):\n    return a + b\n", GOOD_CODE])
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"]
        ws = Workspace(self.root)
        group = ws.run("Add subtract to calc", provider=p, target_file="calc.py", test_file="test_calc.py", test_command=cmd)
        self.assertEqual([m["repo"] for m in group["members"]], ["api", "web"])
        self.assertEqual(group["contracts"]["breaking"], [])
        self.assertTrue(all(m["status"] == "tested_green" for m in group["members"]), group["members"])
        self.assertTrue((self.api_repo / ".devsquad" / "staging" / group["members"][0]["task_id"]).is_dir())
        self.assertTrue(any("frontend repo 'web'" in prompt for _, prompt in p.prompts if "backend repo 'api'" in prompt))
        loaded = ws.group(group["id"])
        self.assertEqual(loaded["goal"], "Add subtract to calc")
        ws.apply_group(group["id"])
        self.assertIn("subtract", (self.api_repo / "calc.py").read_text())
        self.assertIn("subtract", (self.web / "calc.py").read_text())
        self.assertTrue(all(m["status"] == "applied" for m in ws.group(group["id"])["members"]))

    def test_a_group_with_a_red_member_is_not_applied(self):
        self.save()
        p = Scripted([TEST], ["def add(a, b):\n    return a + b\n\n\ndef subtract(a, b):\n    return 0\n"])
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"]
        ws = Workspace(self.root)
        group = ws.run("Add subtract", provider=p, target_file="calc.py", test_file="test_calc.py", test_command=cmd, repos=["api"])
        self.assertEqual([m["status"] for m in group["members"]], ["tested_red"])
        with self.assertRaisesRegex(ValueError, "api"):
            ws.apply_group(group["id"])
        self.assertNotIn("subtract", (self.api_repo / "calc.py").read_text())

    def test_the_api(self):
        api = V6Api(self.root, provider=lambda: None)
        self.assertEqual(api.handle("GET", "/api/v6/workspace")[1]["configured"], False)
        status, body = api.handle("POST", "/api/v6/workspace", {"repos": [{"name": "api", "path": "../api", "role": "backend"}, {"name": "web", "path": "../web", "role": "frontend"}]})
        self.assertEqual(status, 200, body)
        repos = api.handle("GET", "/api/v6/workspace")[1]["repos"]
        self.assertEqual([r["name"] for r in repos], ["api", "web"])
        self.assertIn("python", repos[0]["languages"])
        report = api.handle("GET", "/api/v6/contracts")[1]
        self.assertGreaterEqual(report["matched"], 3)
        self.assertEqual(api.handle("POST", "/api/v6/workspace", {"repos": [{"name": "bad name!", "path": "../api"}]})[0], 400)


if __name__ == "__main__":
    unittest.main()
