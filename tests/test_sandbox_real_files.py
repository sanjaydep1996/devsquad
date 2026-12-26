# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Generated tests run in a throwaway copy. They can't change your installed packages through it, and your .env
secrets don't reach the model or the saved task. Both happened before: dependency folders were links to the real
ones, and the copy held the real .env."""

import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

from devsquad.core import lock
from devsquad.core import sandbox as sandbox_module
from devsquad.core.runner import SandboxRunner
from devsquad.core.sandbox import Sandbox
from devsquad.llm.base import BaseProvider, LLMResponse, LLMUsage
from devsquad.runtime.relay import AutonomousRelay

PY = sys.executable
SECRET = "Harbour-Lantern-4471"
CODE = "def subtract(a, b):\n    return a - b\n"
WRONG = "def subtract(a, b):\n    return a + b\n"


def test_file(extra):
    """A generated test that does `extra` first, then checks the goal."""
    return ("import pathlib\nimport unittest\nfrom calc import subtract\n\nclass T(unittest.TestCase):\n"
            f"    def test_subtract(self):\n        {extra}\n        self.assertEqual(subtract(5, 3), 2)\n")


test_file.__test__ = False   # a helper, not a pytest test
# A computer that can't lock test runs in, such as Windows: there, damage to real packages has to be noticed
without_lock = mock.patch.object(lock, "probe", return_value=lock.Lock("", "open"))


class Scripted(BaseProvider):
    def __init__(self, test, code):
        super().__init__("scripted")
        self.test, self.code, self.prompts = test, list(code), []

    @property
    def provider_name(self):
        return "scripted"

    def is_available(self):
        return True

    def complete(self, prompt, system=None, max_tokens=2000, temperature=0.2):
        self.prompts.append(prompt)
        if "You are Gamma" in (system or ""):
            text = f"```python\n{self.test}```"
        elif "You are Alpha" in (system or ""):
            text = f"```python\n{self.code.pop(0) if len(self.code) > 1 else self.code[0]}```"
        else:
            text = "fine"
        return LLMResponse(text=text, usage=LLMUsage(input_tokens=1, output_tokens=1), latency_ms=1.0, model="scripted", provider="scripted")


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve() / "shop"
        self.root.mkdir()
        self.write("calc.py", "def add(a, b):\n    return a + b\n")

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def relay(self, extra, code=(CODE,)):
        """Runs the real relay with a scripted model. Returns the task, every prompt, the log and every saved file."""
        provider, events = Scripted(test_file(extra), code), []
        relay = AutonomousRelay(provider, self.root, lambda agent, event, data: events.append((event, data["message"])),
                                test_command=[PY, "-m", "unittest", "discover"])
        task = relay.run_task("Add subtract", "calc.py", "test_calc.py")
        saved = "".join(p.read_text(encoding="utf-8", errors="replace") for p in (self.root / ".devsquad").rglob("*") if p.is_file())
        return task, "\n".join(provider.prompts), events, saved


class DependencyFolders(Project):
    def test_a_write_in_the_copy_leaves_the_real_package_alone(self):
        for folder in ("venv", ".venv", "env", "node_modules", "vendor", "packages/web/node_modules"):
            with self.subTest(folder=folder):
                real = self.write(f"{folder}/lib/helper.py", "VALUE = 1\n")
                with Sandbox(self.root) as box:
                    inside = box.path / folder / "lib" / "helper.py"
                    self.assertEqual(inside.read_text(), "VALUE = 1\n")   # tests still find their packages
                    inside.write_text("VALUE = 2\n")
                    (box.path / folder / "left_behind").write_text("x")
                self.assertEqual(real.read_text(), "VALUE = 1\n")
                self.assertFalse((self.root / folder / "left_behind").exists())

    def test_a_dependency_folder_that_is_itself_a_link_is_copied_too(self):
        shared = self.root.parent / "shared_modules"
        (shared / "lib").mkdir(parents=True)
        (shared / "lib" / "a.js").write_text("1")
        (self.root / "node_modules").symlink_to(pathlib.Path("..") / "shared_modules", target_is_directory=True)
        with Sandbox(self.root) as box:
            (box.path / "node_modules" / "lib" / "a.js").write_text("2")
        self.assertEqual((shared / "lib" / "a.js").read_text(), "1")

    def test_links_inside_a_dependency_folder_still_work(self):
        self.write("node_modules/tool/cli.js", "run")
        (self.root / "node_modules" / ".bin").mkdir()
        (self.root / "node_modules" / ".bin" / "tool").symlink_to(pathlib.Path("..") / "tool" / "cli.js")
        with Sandbox(self.root) as box:
            self.assertTrue((box.path / "node_modules" / ".bin" / "tool").is_symlink())
            self.assertEqual((box.path / "node_modules" / ".bin" / "tool").read_text(), "run")

    def test_the_relay_proves_a_change_whose_test_writes_to_a_package_and_the_package_stays(self):
        real = self.write("venv/lib/helper.py", "VALUE = 1\n")
        task, _, _, _ = self.relay("pathlib.Path('venv/lib/helper.py').write_text('changed')")
        self.assertEqual((task.status, real.read_text()), ("tested_green", "VALUE = 1\n"))

    @unittest.skipUnless(lock.probe().kind, "this computer can't lock test runs in")
    def test_a_locked_test_cannot_change_a_real_package_even_through_a_link(self):
        real = self.write("venv/lib/helper.py", "VALUE = 1\n")
        with mock.patch.object(sandbox_module, "copy_folder", side_effect=OSError("No space left on device")):
            for path in (str(real), "venv/lib/helper.py"):
                task, _, _, _ = self.relay(f"pathlib.Path({path!r}).write_text('changed')")
                self.assertEqual((real.read_text(), task.status), ("VALUE = 1\n", "tested_red"))

    @without_lock
    def test_a_test_that_reaches_the_real_package_is_never_called_proven(self, _):
        real = self.write("venv/lib/helper.py", "VALUE = 1\n")
        task, _, _, _ = self.relay(f"pathlib.Path({str(real)!r}).write_text('changed')")
        self.assertEqual(task.status, "unproven")
        self.assertIn("venv/lib/helper.py", task.tdd["verdict"])

    @without_lock
    def test_without_room_for_a_copy_it_links_and_still_notices_a_change(self, _):
        self.write("venv/lib/helper.py", "VALUE = 1\n")
        with mock.patch.object(sandbox_module, "copy_folder", side_effect=OSError("No space left on device")):
            task, _, _, _ = self.relay("pathlib.Path('venv/lib/helper.py').write_text('changed')")
        self.assertEqual(task.status, "unproven")
        self.assertIn("venv/lib/helper.py", task.tdd["verdict"])

    def test_a_folder_too_big_for_the_disk_is_linked_not_copied(self):
        self.write("node_modules/lib/a.js", "1")
        almost_full = mock.Mock(free=1024)
        with mock.patch.object(sandbox_module.shutil, "disk_usage", return_value=almost_full), Sandbox(self.root) as box:
            self.assertTrue((box.path / "node_modules").is_symlink())
            self.assertEqual((box.path / "node_modules" / "lib" / "a.js").read_text(), "1")

    def test_caches_that_tools_keep_in_a_dependency_folder_are_not_a_change(self):
        self.write("node_modules/lib/a.js", "1")
        with Sandbox(self.root) as box:
            self.write("node_modules/.cache/babel/x.json", "{}")
            self.write("node_modules/lib/__pycache__/a.pyc", "x")
            self.assertEqual(box.changed_dependencies(), [])
            self.write("node_modules/lib/a.js", "22")
            self.assertEqual(box.changed_dependencies(), ["node_modules/lib/a.js"])


ENV = f"""# settings
DB_NAME=stock
PORT=3000
DEBUG=true
export DB_PASSWORD="{SECRET}"
STRIPE=sk_live_9aB3dE5fG7hJ9kL1mN3p
DATABASE_URL=postgres://shop:{SECRET}@db.local:5432/stock
EMPTY_TOKEN=
PRIVATE_KEY="-----BEGIN KEY-----
MIIBVgIBADANBgkqhkiG9w0BAQ
-----END KEY-----"
LOG_LEVEL=debug
"""
SHOW = "print(pathlib.Path('.env').read_text())"


class EnvFiles(Project):
    def copied_env(self, rel=".env"):
        with Sandbox(self.root) as box:
            return (box.path / rel).read_text(encoding="utf-8")

    def test_the_copy_has_every_setting_but_no_secret_value(self):
        self.write(".env", ENV)
        text = self.copied_env()
        for secret in (SECRET, "sk_live_9aB3dE5fG7hJ9kL1mN3p", "MIIBVgIBADANBgkqhkiG9w0BAQ"):
            self.assertNotIn(secret, text)
        for kept in ("# settings", "DB_NAME=stock", "PORT=3000", "DEBUG=true", "EMPTY_TOKEN=\n", "LOG_LEVEL=debug", "postgres://shop:", "@db.local:5432/stock"):
            self.assertIn(kept, text)
        for name in ("DB_PASSWORD", "STRIPE", "PRIVATE_KEY"):
            self.assertRegex(text, rf"{name}=\S+")

    def test_keys_inside_links_are_hidden_and_the_link_still_works(self):
        self.write(".env", "MAPS_URL=https://maps.test/v1?region=sg&api_key=abc123&zoom=3\n"
                           "ALERTS=https://hooks.test/services/T01/9aB3dE5fG7hJ9kL1mN3pQr\nHOME_PAGE=http://localhost:3000/shop?page=2\n")
        self.assertEqual(self.copied_env(), "MAPS_URL=https://maps.test/v1?region=sg&api_key=devsquad-placeholder&zoom=3\n"
                         "ALERTS=https://hooks.test/services/T01/devsquad-placeholder\nHOME_PAGE=http://localhost:3000/shop?page=2\n")

    def test_every_kind_of_env_file_is_covered_and_examples_are_left_as_they_are(self):
        for name in (".env", ".env.local", ".env.production", ".envrc", "deploy/prod.env"):
            with self.subTest(name=name):
                self.write(name, f"API_KEY={SECRET}\n")
                self.assertNotIn(SECRET, self.copied_env(name))
        self.write(".env.example", "API_KEY=put-your-key-here\n")
        self.assertEqual(self.copied_env(".env.example"), "API_KEY=put-your-key-here\n")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs named pipes")
    def test_an_env_file_served_by_a_password_manager_is_left_out(self):
        os.mkfifo(self.root / ".env")   # reading a pipe like this waits for the password manager
        for real in ("", "1"):
            with self.subTest(DEVSQUAD_REAL_ENV=real), mock.patch.dict(os.environ, {"DEVSQUAD_REAL_ENV": real}), Sandbox(self.root) as box:
                self.assertFalse((box.path / ".env").exists())
                self.assertTrue(box.run([PY, "-c", "print('ran')"]).passed)

    def test_the_real_env_file_is_never_changed(self):
        real = self.write(".env", ENV)
        self.copied_env()
        self.assertEqual(real.read_text(encoding="utf-8"), ENV)

    def test_a_test_that_prints_env_and_fails_leaks_nothing(self):
        self.write(".env", ENV)
        task, prompts, _, saved = self.relay(SHOW, code=(WRONG, CODE))   # fails first, so its output goes back to the model
        self.assertIn("DB_NAME=stock", prompts)                          # the trap was sprung: the file was printed
        self.assertNotIn(SECRET, prompts)
        self.assertNotIn(SECRET, saved)
        self.assertEqual(task.status, "tested_green")

    def test_reading_the_real_env_file_directly_leaks_nothing_either(self):
        real = self.write(".env", ENV)
        _, prompts, _, saved = self.relay(f"print(pathlib.Path({str(real)!r}).read_text())", code=(WRONG, CODE))
        self.assertIn("DB_NAME=stock", prompts)
        self.assertNotIn(SECRET, prompts)
        self.assertNotIn(SECRET, saved)

    def test_you_can_ask_for_the_real_values_and_they_are_still_hidden_from_the_output(self):
        self.write(".env", ENV)
        with mock.patch.dict(os.environ, {"DEVSQUAD_REAL_ENV": "1"}):
            self.assertEqual(self.copied_env(), ENV)
            _, prompts, _, saved = self.relay(SHOW, code=(WRONG, CODE))
        self.assertIn("[hidden: DB_PASSWORD]", prompts)
        self.assertNotIn(SECRET, prompts + saved)

    def test_the_run_says_that_values_were_hidden_and_how_to_use_the_real_ones(self):
        self.write(".env", ENV)
        _, _, events, _ = self.relay("pass")
        said = [m for e, m in events if e == "ENV_HIDDEN"]
        self.assertEqual(len(said), 1)
        self.assertIn(".env", said[0])
        self.assertIn("DEVSQUAD_REAL_ENV=1", said[0])

    def test_a_project_without_secrets_is_not_told_anything(self):
        self.write(".env", "PORT=3000\n")
        _, _, events, _ = self.relay("pass")
        self.assertNotIn("ENV_HIDDEN", [e for e, _ in events])

    def test_ordinary_words_in_the_output_are_left_alone(self):
        self.write(".env", "DB_PASSWORD=postgres\nADMIN_PASS=shop\n")
        with Sandbox(self.root) as box:
            out = box.run([PY, "-c", "print('postgresql shop postgres')"]).output
        self.assertEqual(out.strip(), "postgresql shop postgres")

    def test_running_the_projects_own_tests_hides_them_too(self):
        self.write(".env", ENV)
        res = SandboxRunner(self.root).run_tests([PY, "-c", "import sys; print(open('.env').read()); sys.exit(1)"])
        self.assertIn("DB_NAME=stock", res.output)
        self.assertNotIn(SECRET, res.output + (res.failure_summary or ""))



class FixFailingTests(Project):
    """`devsquad fix` runs the project's own failing tests in the same kind of copy."""

    def fix(self, extra):
        self.write("calc.py", WRONG)
        self.write("test_calc.py", test_file(extra))
        provider, events = Scripted("", (CODE,)), []
        relay = AutonomousRelay(provider, self.root, lambda agent, event, data: events.append((event, data["message"])),
                                test_command=[PY, "-m", "unittest", "discover"])
        return relay.fix_failing(), "\n".join(provider.prompts), events

    @without_lock
    def test_a_fix_is_not_proven_if_a_real_package_changed(self, _):
        real = self.write("venv/lib/helper.py", "VALUE = 1\n")
        task, _, _ = self.fix(f"pathlib.Path({str(real)!r}).write_text('changed')")
        self.assertEqual(task.status, "unproven")
        self.assertIn("venv/lib/helper.py", task.tdd["verdict"])

    def test_a_fix_leaks_no_env_secret_and_says_values_were_hidden(self):
        self.write(".env", ENV)
        task, prompts, events = self.fix(SHOW)
        self.assertEqual(task.status, "tested_green")
        self.assertIn("DB_NAME=stock", prompts)
        self.assertNotIn(SECRET, prompts)
        self.assertIn("ENV_HIDDEN", [e for e, _ in events])


if __name__ == "__main__":
    unittest.main()
