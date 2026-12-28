import http.client
import json
import pathlib
import tempfile
import threading
import unittest

from devsquad.core.export import replay_markdown
from devsquad.core.flight_recorder import FlightRecorder
from devsquad.core.replay import agent_id, build_replay
from devsquad.core.staging import StagingDeck
from devsquad.server.server import start_studio_server


class TestReplay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def test_steps_come_from_the_flight_recorder(self):
        rec = FlightRecorder(self.root)
        rec.record_event("task-1", 1, "Apex", "PLANNING", payload={"message": "Planning login", "goal": "Add login"})
        rec.record_event("task-1", 2, "Alpha", "CODING", payload={"message": "Writing auth.py"})
        rec.record_event("task-1", 3, "Gamma", "TESTS_RED", status="error", payload={"message": "1 failed"})
        r = build_replay(self.root, "task-1")
        self.assertEqual(r["goal"], "Add login")
        self.assertEqual([s["agent_name"] for s in r["steps"]], ["apex", "alpha_be", "gamma_qa"])
        self.assertEqual(r["steps"][1]["tool_name"], "CODING: Writing auth.py")
        self.assertEqual(r["steps"][2]["status"], "failed")
        self.assertEqual(r["total_cost_usd"], 0.0)

    def test_older_runs_replay_from_their_log(self):
        deck = StagingDeck(self.root)
        task = deck.create_task("task-old", "Fix the header")
        task.relay_logs = ["[10:00:00] [Apex] PLANNING: Plan it", "[10:00:04] [Delta] CI_READY: Pipeline added"]
        deck.save_task(task)
        r = build_replay(self.root, "task-old", staging=deck)
        self.assertEqual([s["agent_name"] for s in r["steps"]], ["apex", "delta_devops"])
        self.assertEqual(r["steps"][0]["duration_ms"], 4000)

    def test_only_what_the_run_recorded_is_named_as_its_ai(self):
        """An older DevSquad recorded none. The model that is there now has nothing to do with that run."""
        deck, rec = StagingDeck(self.root), FlightRecorder(self.root)
        for run, ai in (("task-1", None), ("task-2", {"provider": "ollama", "model": "qwen2.5:3b", "note": ""})):
            deck.create_task(run, "Add login", ai=ai)
            rec.record_event(run, 1, "Apex", "PLANNING", payload={"message": "Planning login", "goal": "Add login"})
        named = lambda run: {(s["provider"], s["model"]) for s in build_replay(self.root, run, deck)["steps"]}
        self.assertEqual((named("task-1"), named("task-2")), ({("", "")}, {("ollama", "qwen2.5:3b")}))
        self.assertIn("**Model:** not recorded ", replay_markdown(build_replay(self.root, "task-1", deck)))
        self.assertIn("**Model:** ollama / qwen2.5:3b ", replay_markdown(build_replay(self.root, "task-2", deck)))

    def test_unknown_or_unsafe_ids_have_no_replay(self):
        self.assertIsNone(build_replay(self.root, "nope"))
        self.assertIsNone(build_replay(self.root, "../../etc/passwd"))

    def test_agent_names_map_to_teammates(self):
        self.assertEqual([agent_id(n) for n in ("Alpha BE", "beta", "Zeta", "System")], ["alpha_be", "beta_fe", "zeta_docs", "System"])

    def test_route_over_http(self):
        FlightRecorder(self.root).record_event("task-9", 1, "Apex", "PLANNING", payload={"message": "go"})
        server = start_studio_server(self.root, port=0)
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        conn.request("GET", "/api/replay?session_id=task-9"); resp = conn.getresponse()
        replay = json.loads(resp.read())
        self.assertEqual((resp.status, replay["step_count"], replay["steps"][0]["provider"], replay["steps"][0]["model"]), (200, 1, "", ""))
        conn.request("GET", "/api/replay?session_id=missing"); resp = conn.getresponse(); resp.read()
        self.assertEqual(resp.status, 404)
        conn.close()


if __name__ == "__main__":
    unittest.main()
