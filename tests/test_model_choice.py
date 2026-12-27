# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""DevSquad works with the models that are installed, never swaps the one a person chose, and names the one it really used."""

import contextlib
import inspect
import io
import json
import os
import pathlib
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

try:
    import offline  # noqa: F401  (never talk to a real local model)
    from ollama import ollama
except ImportError:
    from tests import offline  # noqa: F401
    from tests.ollama import ollama
from devsquad.cli import main
from devsquad.core.doc_reader import describe_image
from devsquad.core.fresh_review import FreshReviewer
from devsquad.core.planner import Planner
from devsquad.core.replay import build_replay
from devsquad.core.setup_check import SetupCheck
from devsquad.core.staging import StagingDeck
from devsquad.llm.factory import get_provider
from devsquad.llm.hybrid_router import HybridModelRouter
from devsquad.llm.providers import OllamaProvider, TemplateProvider
from devsquad.runtime.relay import AutonomousRelay
from devsquad.server.server import start_studio_server


@contextlib.contextmanager
def answers(says):
    """A program that answers everything with these bytes and hangs up."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        def serve():
            with contextlib.suppress(OSError):
                while True:
                    there, _ = server.accept()
                    with there:
                        there.recv(65536)
                        there.sendall(says)
        threading.Thread(target=serve, daemon=True).start()
        yield server.getsockname()[1]


NOTHING_USABLE = "Ollama is running, but it has no model on this computer that can write code. Download one with: ollama pull qwen2.5-coder:7b"


class TestWhichModel(unittest.TestCase):
    def chosen(self, models, **env):
        with ollama(models, **env):
            p = get_provider()
            return p.model if isinstance(p, OllamaProvider) else p.provider_name

    def test_the_recommended_one_wins_when_it_is_there(self):
        self.assertEqual(self.chosen({"qwen2.5-coder:32b": 20, "qwen2.5-coder:7b": 4.7, "llama3:70b": 40}), "qwen2.5-coder:7b")

    def test_the_only_model_is_used(self):
        self.assertEqual(self.chosen({"qwen2.5:3b": 1.9}), "qwen2.5:3b")

    def test_another_coding_model_comes_before_any_other_and_the_bigger_first(self):
        self.assertEqual(self.chosen({"llama3:70b": 40, "starcoder2:3b": 1.7, "codellama:13b": 7.4}), "codellama:13b")
        self.assertEqual(self.chosen({"llama3:70b": 40, "devstral:24b": 14}), "devstral:24b")
        self.assertEqual(self.chosen({"llama3:70b": 40, "library/deepseek-coder-v2:lite": 8.9}), "library/deepseek-coder-v2:lite")

    def test_without_a_coding_model_the_bigger_text_model(self):
        self.assertEqual(self.chosen({"qwen2.5:3b": 1.9, "llama3:8b": 4.7, "gemma3:1b": .8}), "llama3:8b")

    def test_models_that_cannot_write_are_never_chosen(self):
        cannot = {"nomic-embed-text:latest": .3, "mxbai-embed-large": .7, "nomic-embed-code:latest": 7.5, "bge-m3:latest": 1.2, "all-minilm:22m": .05, "qwen3-embedding:8b": 4.7,
                  "llava:13b": 8, "llava-llama3:8b": 5.5, "me/moondream:1.8b": 1.7, "llama3.2-vision:11b": 7.9}
        self.assertEqual(self.chosen({**cannot, "qwen2.5:3b": 1.9}), "qwen2.5:3b")
        self.assertEqual(self.chosen(cannot), "template")
        self.assertEqual(self.chosen({"mystery:latest": {"size": 10 ** 9, "details": {"family": "nomic-bert"}}}), "template", "its family says that it only makes numbers")

    def test_a_model_that_runs_on_someone_elses_computer_is_never_taken_by_itself(self):
        # Ollama lists its cloud models beside the installed ones. DevSquad promises that code stays on this computer
        self.assertEqual(self.chosen({"qwen3-coder:480b-cloud": 0, "gpt-oss:cloud": 0, "far": {"size": 400, "remote_host": "https://ollama.com:443"}}), "template")

    def test_an_answer_that_makes_no_sense_counts_as_no_ollama(self):
        for nonsense in ([], {"models": 3}, {"models": [{"size": 1}, "x", {"name": 7}]}):
            with ollama({}) as it, mock.patch.object(it, "tags", lambda: nonsense):
                self.assertIsInstance(get_provider(), TemplateProvider, nonsense)

    def test_an_answer_that_is_not_http_counts_as_no_ollama_too(self):
        """Another program on that port, an Ollama that is stopped in the middle of its answer, and an address with a typing error."""
        with tempfile.TemporaryDirectory() as t:
            for says in (b"SSH-2.0-OpenSSH_9.6\r\n", b"HTTP/1.1 200 OK\r\nContent-Length: 47\r\n\r\n{\"models\":", b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\n", b""):
                with self.subTest(says), answers(says) as port, mock.patch.dict(os.environ, {"DEVSQUAD_OLLAMA_URL": f"http://127.0.0.1:{port}"}):
                    self.assertIsInstance(get_provider(), TemplateProvider)
                    self.assertFalse(SetupCheck(pathlib.Path(t)).status()["ready"])
                    self.assertFalse(OllamaProvider().is_available())
                    self.assertIn("Start it first", SetupCheck(pathlib.Path(t)).pull("llama3:8b")["error"])
                    self.assertIsNone(describe_image(b"x", "llava"))
                    with self.assertRaisesRegex(RuntimeError, "Ollama connection failed"):
                        OllamaProvider().complete("hi")
            with mock.patch.dict(os.environ, {"DEVSQUAD_OLLAMA_URL": "http://localhost:abc"}):
                self.assertIsInstance(get_provider(), TemplateProvider)


class TestChosenByName(unittest.TestCase):
    def test_a_name_is_never_replaced_by_another_model(self):
        with ollama({"qwen2.5-coder:7b": 4.7, "llama3:8b": 4.7}, DEVSQUAD_MODEL="llama3:8b"):
            self.assertEqual(get_provider().model, "llama3:8b")
            self.assertEqual(get_provider(model="qwen2.5-coder:7b").model, "qwen2.5-coder:7b", "the command line comes before the setting")
        with ollama({"qwen2.5-coder:7b": 4.7}, DEVSQUAD_MODEL="llama3:8b"):
            p = get_provider()
            self.assertEqual((p.provider_name, p.model), ("ollama", "llama3:8b"))
            self.assertFalse(p.is_available())
            with self.assertRaisesRegex(RuntimeError, r"model 'llama3:8b' not found.*ollama pull llama3:8b"):
                p.complete("hi")

    def test_a_name_without_a_tag_means_the_latest_as_it_does_for_ollama(self):
        with ollama({"llama3:latest": 4.7}, DEVSQUAD_MODEL="llama3"):
            self.assertTrue(get_provider().is_available())
            self.assertEqual(get_provider().note, "")

    def test_the_setting_also_names_the_model_of_another_local_server(self):
        with mock.patch.dict(os.environ, {"DEVSQUAD_PROVIDER": "openai-compatible", "DEVSQUAD_MODEL": "my-coder"}):
            self.assertEqual(get_provider().model, "my-coder")

    def test_swarm_next_takes_no_card_for_a_model_that_is_not_there(self):
        said = io.StringIO()
        with ollama({"qwen2.5:3b": 1.9}), tempfile.TemporaryDirectory() as t, contextlib.redirect_stderr(said), mock.patch("devsquad.cli.Claims") as claims, mock.patch("devsquad.cli.Team") as team:
            claims.return_value.refs.git.return_value = mock.Mock(returncode=0, stdout=t)
            self.assertEqual(main(["swarm", "next", "--model", "llama3:8b"]), 1)
        team.return_value.work.assert_not_called()
        self.assertIn("ollama pull llama3:8b", said.getvalue())


AWAY = "{} runs on Ollama's servers, so your code would leave this computer, and DevSquad only uses models on it. Choose another one with DEVSQUAD_MODEL or --model, for example qwen2.5-coder:7b."


class TestModelsThatRunElsewhere(unittest.TestCase):
    """Ollama also lists models that run on its servers. DevSquad promises that your code stays here, so not even a model chosen by name may be one of them."""
    LISTED = {"qwen3-coder:480b-cloud": 0, "Kimi-K2:Cloud": 0, "mine": {"size": 400, "remote_host": "https://ollama.com:443"}, "other:latest": {"size": 400, "remote_model": "gpt-oss:120b"}, "llama3:8b": 4.7}
    NAMES = ("qwen3-coder:480b-cloud", "Kimi-K2:Cloud", "mine", "mine:latest", "other", "gpt-oss:20b-cloud")      # the last one isn't downloaded

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / ".git").mkdir()

    def test_it_is_refused_wherever_it_was_named_and_nothing_is_sent(self):
        for name in self.NAMES:
            for env, how in (({"DEVSQUAD_MODEL": name}, {}), ({}, {"model": name}), ({"DEVSQUAD_MODEL": name}, {"provider_type": "ollama"})):
                with self.subTest(name=name, env=env, **how), ollama(dict(self.LISTED), **env) as it:
                    p = get_provider(**how)
                    self.assertEqual((p.model, p.note, p.is_available()), (name, AWAY.format(name), False))
                    with self.assertRaises(RuntimeError) as e:
                        p.complete("SECRET")
                    self.assertEqual((str(e.exception), it.posts), (AWAY.format(name), []))

    def test_also_without_the_factory_and_when_ollama_was_stopped(self):
        with ollama(dict(self.LISTED)) as it:
            for name in self.NAMES:
                with self.subTest(name), self.assertRaisesRegex(RuntimeError, "your code would leave this computer"):
                    OllamaProvider(name).complete("SECRET")
            self.assertEqual(it.posts, [])
            OllamaProvider("llama3:8b").complete("hi")
            self.assertEqual(it.asked, ["llama3:8b"])
        with mock.patch.dict(os.environ, {"DEVSQUAD_MODEL": "kimi-k2:cloud"}):      # nothing answers here
            self.assertEqual((get_provider().provider_name, get_provider().note), ("ollama", AWAY.format("kimi-k2:cloud")))

    def test_the_other_way_to_ollama_is_no_way_around(self):
        for name in ("mine", "kimi-k2:cloud"):
            with self.subTest(name), ollama(dict(self.LISTED), DEVSQUAD_PROVIDER="openai-compatible", DEVSQUAD_MODEL=name) as it, \
                    mock.patch.dict(os.environ, {"DEVSQUAD_LOCAL_LLM_URL": os.environ["DEVSQUAD_OLLAMA_URL"] + "/v1"}):
                p = get_provider()
                self.assertEqual((p.note, p.is_available()), (AWAY.format(name), False))
                with self.assertRaisesRegex(RuntimeError, "your code would leave this computer"):
                    p.complete("SECRET")
                self.assertEqual(it.posts, [])

    def test_a_run_ends_with_the_reason_and_the_window_says_it_before(self):
        with ollama(dict(self.LISTED), DEVSQUAD_MODEL="mine") as it:
            studio = Studio(self, self.root)
            status = studio.ask("/api/status")
            self.assertEqual((status["model"], status["note"]), ("mine", AWAY.format("mine")))
            with self.assertRaises(urllib.error.HTTPError) as e:
                studio.task("Add a health check")
            self.assertEqual(json.loads(e.exception.read())["error"], AWAY.format("mine"))
            self.assertEqual((it.posts, [t.status for t in StagingDeck(self.root).list_tasks()]), ([], ["failed"]))

    def test_the_setup_check_says_it_and_offers_no_download_of_it(self):
        with ollama(dict(self.LISTED), DEVSQUAD_MODEL="mine") as it:
            setup = SetupCheck(self.root)
            s = setup.status()
            coding = next(c for c in s["checks"] if c["id"] == "coding_model")
            self.assertEqual((s["ready"], s["mode"], coding["ok"], coding.get("pull")), (False, "no AI, because mine runs on Ollama's servers", False, None))
            self.assertEqual(s["next_step"], AWAY.format("mine"))
            for name in ("qwen3-coder:480b-cloud", "kimi-k2:cloud"):
                self.assertIn("your code would leave this computer", setup.pull(name)["error"])
            self.assertEqual(it.posts, [])

    def test_none_is_taken_by_itself_whatever_it_is_called(self):
        here = {"qwen2.5-coder:7b": {"remote_host": "https://ollama.com:443"}, "llava:13b": {"remote_model": "qwen3-vl:235b"}, "llava:latest-cloud": 0}
        with ollama(dict(here)):
            self.assertEqual((get_provider().provider_name, SetupCheck(self.root).status()["vision_model"]), ("template", None))
        with ollama({**here, "qwen2.5:3b": 1.9, "moondream:1.8b": 1.7}):
            self.assertEqual((get_provider().model, SetupCheck(self.root).status()["vision_model"]), ("qwen2.5:3b", "moondream:1.8b"))
        with ollama(dict(here)) as it:
            (self.root / ".devsquad" / "files").mkdir(parents=True)
            (self.root / ".devsquad" / "files" / "plan.png").write_bytes(b"\x89PNG")
            Studio(self, self.root).ask("/api/v5/plan", {"goal": "Add dark mode", "files": ["plan.png"]})
            self.assertEqual(it.posts, [], "a picture is as private as code")


class TestWhatOllamaSays(unittest.TestCase):
    def test_an_error_keeps_ollamas_own_words(self):
        with ollama({"qwen2.5:3b": 1.9}) as it:
            it.fails = (500, json.dumps({"error": "model requires more system memory (8.4 GiB) than is available (5.6 GiB)"}))
            with self.assertRaisesRegex(RuntimeError, "requires more system memory") as e:
                get_provider().complete("hi")
            self.assertNotIn("ollama pull", str(e.exception))
            it.fails = (502, "<html>Bad gateway</html>")
            with self.assertRaisesRegex(RuntimeError, "502"):
                get_provider().complete("hi")

    def test_a_download_that_fails_does_too(self):
        with ollama({"qwen2.5:3b": 1.9}) as it, tempfile.TemporaryDirectory() as t:
            it.models = {}
            with mock.patch.object(it, "answer", lambda asked: (500, json.dumps({"error": "pull model manifest: file does not exist"}))):
                self.assertIn("file does not exist", SetupCheck(pathlib.Path(t)).pull("nosuch:1b")["error"])


class TestTheNamesAreTrue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / ".git").mkdir()

    def test_every_task_works_with_the_model_that_is_there(self):
        with ollama({"qwen2.5:3b": 1.9}) as it:
            task = AutonomousRelay(get_provider(), self.root).run_task("Add a health check")
            self.assertNotEqual(task.status, "failed")
            self.assertEqual(set(it.asked), {"qwen2.5:3b"})
            self.assertEqual(task.review["fresh"]["model"], "qwen2.5:3b")

    def test_a_replay_names_the_model_of_its_own_run(self):
        with ollama({"qwen2.5:3b": 1.9}):
            task = AutonomousRelay(get_provider(), self.root).run_task("Add a health check")
        steps = build_replay(self.root, task.task_id, StagingDeck(self.root), provider="template", model="template-offline")["steps"]
        self.assertEqual({(s["provider"], s["model"]) for s in steps}, {("ollama", "qwen2.5:3b")})

    def test_the_setup_check_names_the_model_in_use(self):
        with ollama({"qwen2.5:3b": 1.9, "llama3:8b": 4.7}):
            s = SetupCheck(self.root).status()
        self.assertEqual((s["mode"], s["ready"]), ("real AI on this computer (llama3:8b)", True))
        coding = next(c for c in s["checks"] if c["id"] == "coding_model")
        self.assertEqual((coding["ok"], coding["optional"], coding["pull"]), (False, True, "qwen2.5-coder:7b"))
        self.assertIn("DevSquad uses llama3:8b", coding["fix"])
        with ollama({"codellama:13b": 7.4}):
            coding = next(c for c in SetupCheck(self.root).status()["checks"] if c["id"] == "coding_model")
        self.assertEqual((coding["ok"], coding["title"]), (True, "A coding model is downloaded (codellama:13b)"))

    def test_the_setup_check_asks_for_the_model_you_chose(self):
        with ollama({"qwen2.5-coder:7b": 4.7}, DEVSQUAD_MODEL="llama3:8b"):
            s = SetupCheck(self.root).status()
        self.assertFalse(s["ready"])
        self.assertNotIn("real AI", s["mode"])
        self.assertIn("ollama pull llama3:8b", s["next_step"])
        self.assertEqual(next(c for c in s["checks"] if c["id"] == "coding_model")["pull"], "llama3:8b")

    def test_nobody_is_ready_while_the_ai_they_chose_does_not_run(self):
        """Port 9: nothing answers there. The setup check once said "You're set", and every task failed."""
        why = "Ollama isn't running, so {} can't be used. Start Ollama."
        for env, model in (({"DEVSQUAD_PROVIDER": "ollama"}, "qwen2.5-coder:7b"), ({"DEVSQUAD_PROVIDER": "ollama", "DEVSQUAD_MODEL": "llama3:8b"}, "llama3:8b")):
            with self.subTest(**env), mock.patch.dict(os.environ, env):
                p, s = get_provider(), SetupCheck(self.root).status()
                self.assertEqual((p.model, p.note), (model, why.format(model)))
                self.assertEqual((s["ready"], s["mode"]), (False, "no AI, because Ollama isn't running"))
                self.assertNotRegex(" ".join(c["fix"] for c in s["checks"]), "DevSquad uses [^ ]+ now")
                self.assertIn("ollama", s["next_step"].lower())

    def test_with_another_local_server_nobody_asks_for_ollama(self):
        with ollama({}) as it, mock.patch.dict(os.environ, {"DEVSQUAD_PROVIDER": "openai-compatible", "DEVSQUAD_MODEL": "my-coder", "DEVSQUAD_LOCAL_LLM_URL": os.environ["DEVSQUAD_OLLAMA_URL"] + "/v1", "DEVSQUAD_OLLAMA_URL": "http://127.0.0.1:9"}):
            with mock.patch.object(it, "tags", lambda: {"error": "Unexpected endpoint or method. (GET /api/tags)"}):      # as LM Studio answers
                s = SetupCheck(self.root).status()
            needed = [c["title"] for c in s["checks"] if not c["ok"] and not c.get("optional")]
            coding = next(c for c in s["checks"] if c["id"] == "coding_model")
            self.assertEqual((s["ready"], s["mode"], needed), (True, "real AI on this computer (my-coder)", []))
            self.assertEqual((coding["ok"], coding["title"], coding.get("pull")), (True, f"Your own model server answers ({os.environ['DEVSQUAD_LOCAL_LLM_URL']})", None))
            self.assertNotIn("ollama pull", " ".join(c["fix"] for c in s["checks"]))
        with mock.patch.dict(os.environ, {"DEVSQUAD_PROVIDER": "openai-compatible", "DEVSQUAD_MODEL": "my-coder", "DEVSQUAD_LOCAL_LLM_URL": "http://127.0.0.1:9/v1"}):
            s, p = SetupCheck(self.root).status(), get_provider()
            why = "Nothing answers at http://127.0.0.1:9/v1, so my-coder can't be used. Start your model server."
            self.assertEqual((p.note, p.is_available(), s["ready"], s["next_step"]), (why, False, False, why))
            self.assertEqual([c["id"] for c in s["checks"] if not c["ok"] and not c.get("optional")], ["coding_model"])

    def test_with_no_usable_model_everything_says_why(self):
        with ollama({"nomic-embed-text:latest": .3}):
            p, router, setup = get_provider(), HybridModelRouter().get_router_status(), SetupCheck(self.root).status()
        self.assertEqual((p.provider_name, p.note), ("template", NOTHING_USABLE))
        self.assertIn(NOTHING_USABLE, Planner(self.root).propose("Add dark mode", p)["note"])
        self.assertIn(NOTHING_USABLE, FreshReviewer(p).review("Add dark mode", [])["note"])
        self.assertEqual((router["active_runtime"], router["note"]), ("template", NOTHING_USABLE))
        self.assertIn("template mode", setup["mode"])
        self.assertIn("ollama pull qwen2.5-coder:7b", setup["next_step"])

    def test_the_command_line_names_it_too(self):
        said = io.StringIO()
        with ollama({"nomic-embed-text:latest": .3}), contextlib.redirect_stdout(said), mock.patch("devsquad.cli.pathlib.Path.cwd", return_value=self.root):
            main(["task", "Add a health check"])
        self.assertIn(NOTHING_USABLE, said.getvalue())


class Studio:
    """DevSquad's own server, or the one with FastAPI."""
    def __init__(self, test, root):
        self.server = start_studio_server(root, 0)
        test.addCleanup(self.server.server_close)
        test.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def ask(self, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.server.server_address[1]}{path}", None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())

    def task(self, goal):
        return self.ask("/api/spawn", {"task": goal})


class FastStudio(Studio):
    def __init__(self, test, root):
        try:
            from fastapi.testclient import TestClient
        except Exception:
            test.skipTest("fastapi is not installed")
        from devsquad.server.fastapi_app import create_app
        self.client = TestClient(create_app(root), base_url="http://localhost:8080")

    def ask(self, path, body=None):
        return (self.client.get(path) if body is None else self.client.post(path, json=body)).json()

    def task(self, goal):      # there's no /api/spawn here: a card on the board starts a run
        return self.ask(f"/api/v5/board/{self.ask('/api/v5/board', {'title': goal})['id']}/assign", {})


class TestChosenAgain(unittest.TestCase):
    """Ollama may be started, stopped or given a model while DevSquad runs."""
    server = Studio

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def test_the_next_run_and_the_status_use_what_is_there_now(self):
        with ollama({}) as it:
            studio = self.server(self, self.root)
            self.assertEqual({k: studio.ask("/api/status").get(k) for k in ("provider", "note")}, {"provider": "template", "note": NOTHING_USABLE})
            studio.task("Add a first thing")
            self.assertEqual(it.asked, [])
            it.models["qwen2.5:3b"] = 1.9
            self.assertEqual({k: studio.ask("/api/status").get(k) for k in ("provider", "model", "note")}, {"provider": "ollama", "model": "qwen2.5:3b", "note": ""})
            studio.task("Add a second thing")
            self.assertEqual(set(it.asked), {"qwen2.5:3b"})
            it.models.clear()
            it.asked.clear()
            self.assertEqual(studio.ask("/api/status")["provider"], "template")
            studio.task("Add a third thing")
            self.assertEqual(it.asked, [])

    def test_a_plan_does_too(self):
        with ollama({}) as it:
            studio = self.server(self, self.root)
            it.models["qwen2.5:3b"] = 1.9
            studio.ask("/api/v5/plan", {"goal": "Add dark mode"})
            self.assertEqual(it.asked, ["qwen2.5:3b"])

    def test_a_run_keeps_the_model_it_began_with(self):
        during = []
        with ollama({"qwen2.5:3b": 1.9}) as it:
            studio, answer = self.server(self, self.root), it.answer

            def meanwhile(asked):
                it.models["qwen2.5-coder:7b"] = 4.7      # downloaded in the middle of the run
                during.append(studio.ask("/api/status")["model"])
                return answer(asked)
            with mock.patch.object(it, "answer", meanwhile):
                studio.task("Add a health check")
            self.assertEqual((set(it.asked), set(during)), ({"qwen2.5:3b"}, {"qwen2.5:3b"}))
            self.assertEqual(studio.ask("/api/status")["model"], "qwen2.5-coder:7b")

    def test_the_choice_of_a_person_stays(self):
        with ollama({"llama3:8b": 4.7}, DEVSQUAD_MODEL="llama3:8b") as it:
            studio = self.server(self, self.root)
            it.models["qwen2.5-coder:7b"] = 4.7
            self.assertEqual(studio.ask("/api/status")["model"], "llama3:8b")
            del it.models["llama3:8b"]
            status = studio.ask("/api/status")
            self.assertEqual(status["model"], "llama3:8b")
            self.assertIn("ollama pull llama3:8b", status.get("note", ""))


    def two_repos(self):
        """The project and a second one beside it."""
        other = pathlib.Path(tempfile.mkdtemp(dir=self.root))
        (self.root / ".devsquad").mkdir(exist_ok=True)
        (self.root / ".devsquad" / "workspace.json").write_text(json.dumps({"repos": [{"name": "web", "path": ".", "role": "frontend"}, {"name": "api", "path": str(other), "role": "backend"}]}))
        return other

    def test_every_repo_of_a_change_chooses_when_its_own_run_starts(self):
        other = self.two_repos()
        with ollama({"qwen2.5:3b": 1.9}) as it:
            studio, answer, during = self.server(self, self.root), it.answer, []

            def meanwhile(asked):
                during.append((asked["model"], studio.ask("/api/status")["model"]))
                it.models["qwen2.5-coder:7b"] = 4.7      # downloaded while the first repo is worked on
                return answer(asked)
            with mock.patch.object(it, "answer", meanwhile):
                studio.ask("/api/v6/workspace/run", {"goal": "Add a health check"})
        self.assertEqual([StagingDeck(root).list_tasks()[0].ai["model"] for root in (self.root, other)], ["qwen2.5:3b", "qwen2.5-coder:7b"])
        self.assertEqual({asked for asked, _ in during}, {"qwen2.5:3b", "qwen2.5-coder:7b"})
        self.assertEqual([pair for pair in during if len(set(pair)) > 1], [], "the status names the AI of the run that is going on")


class TestTheBugFixer(unittest.TestCase):
    def test_it_chooses_when_it_starts_and_not_when_it_was_asked(self):
        """It waits for its turn, and by then there may be another AI. Both ways round: a model came, and it's gone."""
        for before, after, ai in (({}, {"qwen2.5:3b": 1.9}, "qwen2.5:3b"), ({"qwen2.5:3b": 1.9}, {}, "template-offline")):
            with self.subTest(ai=ai), ollama(dict(before)) as it, tempfile.TemporaryDirectory() as t:
                root, during = pathlib.Path(t), []
                studio, go_on, waiting = Studio(self, root), threading.Event(), threading.Event()
                say = AutonomousRelay._log

                def log(relay, task, agent, event, message, data=None):
                    if event == "PLANNING" and "health" in task.goal:
                        waiting.set()
                        go_on.wait(20)      # the task goes on until the bug is reported and the model has changed
                    if "Fix bug" in task.goal:
                        during.append(studio.ask("/api/status")["model"])
                    return say(relay, task, agent, event, message, data)
                with mock.patch.object(AutonomousRelay, "_log", log):
                    first = threading.Thread(target=self.quietly, args=(studio.task, "Add a health check"))
                    first.start()
                    self.assertTrue(waiting.wait(20))
                    second = threading.Thread(target=self.quietly, args=(studio.ask, "/api/bug-swarm", {"title": "It breaks"}))
                    second.start()
                    time.sleep(0.5)
                    it.models.clear()
                    it.models.update(after)
                    go_on.set()
                    first.join(40)
                    second.join(40)
                bug = next(task for task in StagingDeck(root).list_tasks() if task.task_id.startswith("bug-"))
                self.assertEqual((bug.ai["model"], set(during)), (ai, {ai}))

    @staticmethod
    def quietly(what, *args):
        with contextlib.suppress(urllib.error.HTTPError):
            what(*args)

    def test_the_status_names_its_ai_while_it_works(self):
        during = []
        with ollama({"qwen2.5:3b": 1.9}) as it, tempfile.TemporaryDirectory() as t:
            studio, answer = Studio(self, pathlib.Path(t)), it.answer

            def meanwhile(asked):
                it.models["qwen2.5-coder:7b"] = 4.7
                during.append(studio.ask("/api/status")["model"])
                return answer(asked)
            with mock.patch.object(it, "answer", meanwhile):
                studio.ask("/api/bug-swarm", {"title": "It breaks"})
            self.assertEqual((set(it.asked), set(during)), ({"qwen2.5:3b"}, {"qwen2.5:3b"}))
            self.assertEqual(studio.ask("/api/status")["model"], "qwen2.5-coder:7b", "and the next one is chosen again")


class TestChosenAgainWithFastApi(TestChosenAgain):
    server = FastStudio


class TestTheWindowIsTold(unittest.TestCase):
    def test_a_slow_ollama_holds_up_nobody_else_on_the_fastapi_server(self):
        with tempfile.TemporaryDirectory() as t:
            routes = {route.path: route.endpoint for route in FastStudio(self, pathlib.Path(t)).client.app.routes}
        for path in ("/api/status", "/api/ask"):        # both ask Ollama. What isn't async runs in a thread of its own
            self.assertFalse(inspect.iscoroutinefunction(routes[path]), path)

    def test_who_wrote_it_comes_with_the_answer_and_the_model_with_every_step(self):
        with ollama({"qwen2.5:3b": 1.9}), tempfile.TemporaryDirectory() as t:
            studio, told = Studio(self, pathlib.Path(t)), mock.Mock()
            with mock.patch("devsquad.server.server.StudioHandler.clients", [told]):
                answer = studio.task("Add a health check")
        self.assertEqual(tuple(answer.get(k) for k in ("provider", "model", "note")), ("ollama", "qwen2.5:3b", ""))
        steps = [json.loads(c.args[0].decode().removeprefix("data: ")) for c in told.write.call_args_list]
        self.assertGreater(len(steps), 5)
        self.assertEqual({(s.get("model"), s.get("note")) for s in steps}, {("qwen2.5:3b", "")})

    def test_a_relay_made_with_one_ai_keeps_it(self):
        with ollama({"qwen2.5:3b": 1.9}) as it, tempfile.TemporaryDirectory() as t:
            relay = AutonomousRelay(TemplateProvider(), pathlib.Path(t))
            relay.run_task("Add a health check")
            self.assertEqual((it.asked, relay.current().provider_name), ([], "template"))


if __name__ == "__main__":
    unittest.main()
