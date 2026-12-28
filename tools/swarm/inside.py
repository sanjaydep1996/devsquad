# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""A real DevSquad for `check.js inside`: the standard server on a small project, with runs written down by DevSquad's own recorder and staging deck.

    python3 tools/swarm/inside.py FOLDER PORT

No model runs. The project is made in FOLDER if it isn't there yet, and port 0 takes a free one. It prints the port, then takes one JSON list per line and
answers each with a line: ["steps", RUN, GOAL, [[SECONDS_AGO, AGENT, ACTION, MESSAGE], ...]] or ["end", RUN, GOAL, STATUS, VERDICT]. It ends with its input.
"""

import json
import os
import pathlib
import sys
import threading
import time
from unittest import mock

os.environ["DEVSQUAD_OLLAMA_URL"] = "http://127.0.0.1:9"      # port 9 (discard): nothing answers, whatever is installed here
os.environ["DEVSQUAD_VLLM_URL"] = "http://127.0.0.1:9/v1"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from devsquad.core.diff import DiffEngine
from devsquad.core.flight_recorder import FlightRecorder
from devsquad.core.runner import TestRunResult
from devsquad.core.staging import StagingDeck
from devsquad.server.server import start_studio_server

BEFORE, AFTER = "def total(prices):\n    return sum(prices)\n", "def total(prices, off=0):\n    return sum(prices) * (100 - off) / 100\n"


def steps(root, run, goal, made):
    for n, (ago, agent, action, message) in enumerate(made, 1):
        with mock.patch("devsquad.core.flight_recorder.time.time", return_value=time.time() - ago):
            FlightRecorder(root).record_event(run, n, agent, action, payload={"message": message, "goal": goal})


def end(root, run, goal, status, verdict):
    """The change waits on the Review Desk and can really be applied."""
    deck = StagingDeck(root)
    task = deck.create_task(run, goal)
    good = status == "tested_green"
    task.status, task.tdd = status, {"verdict": verdict, "proven": good}
    task.test_result = TestRunResult(passed=good, exit_code=0 if good else 1, duration_s=1.0, command="pytest -q", output="144 passed")
    task.diffs = [DiffEngine.create_diff("shop.py", BEFORE, AFTER)]
    deck.save_task(task)


def main():
    root = pathlib.Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=True)
    if not (root / "shop.py").exists():
        (root / "shop.py").write_text(BEFORE, encoding="utf-8")
    server = start_studio_server(root, int(sys.argv[2]))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(server.server_address[1], flush=True)
    for line in sys.stdin:
        what, *more = json.loads(line)
        {"steps": steps, "end": end}[what](root, *more)
        print("done", flush=True)


if __name__ == "__main__":
    main()
