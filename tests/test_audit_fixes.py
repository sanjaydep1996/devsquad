# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Regression tests for the bugs found in the v0.7.0 audit."""

import http.client
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from devsquad import __version__
from devsquad.core.context import RepoContextEngine
from devsquad.core.diff import DiffEngine
from devsquad.core.flaky_detector import FlakyTestDetector
from devsquad.core.git_bisect import AutonomousBisect
from devsquad.core.runner import SandboxRunner
from devsquad.server.guard import is_local_host
from devsquad.server.server import MAX_JSON_BYTES, start_studio_server


class TestFileTreeCap(unittest.TestCase):
    def test_more_files_than_the_cap_says_how_many_are_left(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for i in range(10):
                (root / f"f{i}.txt").write_text("x")
            tree = RepoContextEngine(root).get_file_tree(max_files=3)
            self.assertIn("(7 more files)", tree)


class TestApplyFileChangeStaysInRoot(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = pathlib.Path(tmp.name).resolve()
        self.root = self.base / "repo"
        self.root.mkdir()

    def test_sibling_folder_with_same_prefix_is_refused(self):
        (self.base / "repo_evil").mkdir()
        ok, msg = DiffEngine.apply_file_change(self.root, "../repo_evil/x.py", "pwned")
        self.assertFalse(ok, msg)
        self.assertFalse((self.base / "repo_evil" / "x.py").exists())

    def test_git_folder_is_refused(self):
        (self.root / ".git").mkdir()
        for path in (".git/config", ".git/hooks/pre-commit", "sub/../.git/HEAD", ".GIT/config"):
            ok, msg = DiffEngine.apply_file_change(self.root, path, "x")
            self.assertFalse(ok, path)

    def test_symlink_pointing_outside_is_refused(self):
        outside = self.base / "outside"
        outside.mkdir()
        (self.root / "link").symlink_to(outside, target_is_directory=True)
        ok, msg = DiffEngine.apply_file_change(self.root, "link/x.py", "pwned")
        self.assertFalse(ok, msg)
        self.assertFalse((outside / "x.py").exists())

    def test_normal_file_still_works(self):
        ok, msg = DiffEngine.apply_file_change(self.root, "src/a.py", "print(1)\n")
        self.assertTrue(ok, msg)
        self.assertEqual((self.root / "src/a.py").read_text(), "print(1)\n")


class TestNoBytecodeInChildRuns(unittest.TestCase):
    def test_bisect_runs_tests_without_writing_bytecode(self):
        calls = []

        def fake_run(argv, **kw):
            calls.append((argv, kw))
            return subprocess.CompletedProcess(argv, 0)

        with mock.patch("devsquad.core.git_bisect.subprocess.run", side_effect=fake_run):
            AutonomousBisect(pathlib.Path("."))._run_in_worktree(pathlib.Path("."), "abc", ["python3", "t.py"])
        test_call = calls[-1][1]
        self.assertEqual(test_call.get("env", {}).get("PYTHONDONTWRITEBYTECODE"), "1")

    def test_flaky_detector_runs_without_writing_bytecode(self):
        seen = []

        def fake_run(argv, **kw):
            seen.append(kw.get("env") or {})
            return subprocess.CompletedProcess(argv, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            FlakyTestDetector(pathlib.Path(tmp)).run_real(f"{sys.executable} -c pass", runs=2, run=fake_run)
        self.assertTrue(seen)
        self.assertTrue(all(e.get("PYTHONDONTWRITEBYTECODE") == "1" for e in seen))


class TestRunnerScrubsSecrets(unittest.TestCase):
    def test_secrets_are_not_passed_to_test_code(self):
        secrets = {"OPENAI_API_KEY": "k", "AWS_SECRET_ACCESS_KEY": "s", "GH_TOKEN": "t",
                   "DB_PASSWORD": "p", "my_api_key": "lower"}
        script = "import os, json; print(json.dumps(sorted(os.environ)))"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, secrets):
            result = SandboxRunner(pathlib.Path(tmp), env={"EXTRA_OK": "1"}).run_tests([sys.executable, "-c", script])
        self.assertTrue(result.passed, result.output)
        names = json.loads(result.output.strip().splitlines()[-1])
        for name in secrets:
            self.assertNotIn(name, names)
        self.assertIn("PATH", names)
        self.assertIn("EXTRA_OK", names)


class TestGuardFailsClosed(unittest.TestCase):
    def test_missing_host_is_not_local(self):
        self.assertFalse(is_local_host(None))
        self.assertFalse(is_local_host(""))

    def test_local_hosts_still_pass(self):
        for h in ("localhost", "127.0.0.1:8080", "[::1]:9"):
            self.assertTrue(is_local_host(h), h)


class TestServerHardening(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.server = start_studio_server(pathlib.Path(tmp.name), port=0)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def raw(self, request: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
            s.sendall(request)
            chunks = []
            while True:
                try:
                    data = s.recv(65536)
                except (ConnectionResetError, socket.timeout):
                    break
                if not data:
                    break
                chunks.append(data)
            return b"".join(chunks)

    def call(self, path, method="GET", headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
        finally:
            conn.close()

    def test_security_headers_on_pages_and_json(self):
        for path in ("/", "/api/status"):
            _, h, _ = self.call(path)
            self.assertIn("default-src", h.get("content-security-policy", ""), path)
            self.assertEqual(h.get("x-content-type-options"), "nosniff", path)
            self.assertEqual(h.get("x-frame-options"), "DENY", path)
            self.assertEqual(h.get("referrer-policy"), "no-referrer", path)

    def test_request_without_host_is_refused(self):
        resp = self.raw(b"GET / HTTP/1.0\r\n\r\n")
        self.assertTrue(resp.startswith(b"HTTP/1.0 403") or resp.startswith(b"HTTP/1.1 403"), resp[:40])

    def test_bad_content_length_is_400(self):
        for value in (b"abc", b"-5"):
            resp = self.raw(b"POST /api/ask HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: " + value
                            + b"\r\nConnection: close\r\n\r\n{}")
            self.assertIn(b" 400 ", resp.split(b"\r\n", 1)[0], value)

    def test_json_body_over_limit_is_413(self):
        self.assertEqual(MAX_JSON_BYTES, 2 * 1024 * 1024)
        resp = self.raw(b"POST /api/ask HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: "
                        + str(MAX_JSON_BYTES + 1).encode() + b"\r\nConnection: close\r\n\r\n{}")
        self.assertIn(b" 413 ", resp.split(b"\r\n", 1)[0])


class TestOneVersion(unittest.TestCase):
    def test_fastapi_app_has_no_hardcoded_versions(self):
        src = (pathlib.Path(__file__).parent.parent / "devsquad/server/fastapi_app.py").read_text(encoding="utf-8")
        for old in ("0.5.1", "0.2.0"):
            self.assertNotIn(old, src)
        self.assertIn("__version__", src)

    def test_mcp_hub_reports_package_version(self):
        from devsquad.core.mcp_hub import MCPHub
        with tempfile.TemporaryDirectory() as tmp:
            reply = MCPHub(pathlib.Path(tmp)).handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(reply["result"]["serverInfo"]["version"], __version__)

    def test_fastapi_app_reports_package_version(self):
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.skipTest("fastapi is not installed")
        from devsquad.server.fastapi_app import create_app
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(pathlib.Path(tmp))
            self.assertEqual(app.version, __version__)


if __name__ == "__main__":
    unittest.main()
