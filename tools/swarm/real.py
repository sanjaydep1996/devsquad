# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Seven real runs, watched in DevSquad's window the way a person watches them. Nothing is recorded or made up: `devsquad up` serves a small project, the agents ask
an AI model, the project's tests really run, and a browser reads the Swarm's headlines and how long each one stays. Only the model is a stand-in: it speaks
Ollama's protocol and has its answers ready.

    python3 tools/swarm/real.py [fails] [clean] [repair] [unproven] [crash] [terminal] [desk] [--three FOLDER] [--words] [--pictures FOLDER]

Without names it does all seven, one after another in the same window, in about eight minutes. `fails` is over before the page can see that it began, and has to be
played all the same. In `crash` DevSquad is killed in the middle of the run and started again: the page has to say soon that the run stopped, and the next task has
to play without waiting. At the end of `desk` somebody presses the Swarm's button for the Review Desk, and has to find that change there and no older one.
--three: an unpacked three@0.170.0 package from npm, for the 3D office that makes room for the Swarm. Nothing comes from the internet, so without it the office is flat.
--words: a browser that can't draw 3D, where the page has to tell the same in words.
--pictures: saves the two pictures for the README instead, 1440 x 900 at twice the pixels, from one real run with a repair and a slow model, in about seven minutes.
Only then the window's fonts come from Google, as on a person's computer, and the page draws at its best while a picture is taken.
It needs pytest, and Playwright for Node with Chromium. It ends with 1 when something is wrong, and with 2 when something it needs is missing.
"""

import argparse
import contextlib
import http.server
import json
import os
import pathlib
import queue
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]

# ---------- what a person should read, written down here once more, so that a wrong text on the page is noticed ----------
LINES = {"PLANNING": "Apex plans your task", "TEST_DESIGN": "Gamma writes a test that has to fail first", "CODING": "Alpha writes the code",
         "VERIFYING": "Gamma runs all your tests", "REVERIFYING": "Gamma runs all your tests", "HEALING": "A test failed. Alpha fixes the code, try {} of 3",
         "FRESH_REVIEW": "Apex reads the change with fresh eyes", "GIT_PREP": "Delta packs it up for you"}
ENDINGS = PROVEN, UNPROVEN, STOPPED = "Proven. Your change is ready for you", "Not proven", "The run stopped before its end"
STARTING = "DevSquad is starting"
AWAY, KILLED = "DevSquad isn't answering. This goes on when it's back.", "DevSquad was stopped in the middle of this run."
ACTS = "320 robots act out this one run."
HOLD, SHORTEST = 4, 3.9   # seconds: a headline stays for four, and a tenth is forgiven
# Seconds until the page goes on after DevSquad is back. It asks again three after a question that nobody answered, and looks at the time four times a second. Six are
# for a computer without a graphics card, where the page stands still for up to two seconds at a time
RETURN = 3 + 1 + 6
# The model's own words when it breaks, and what the page makes of them
MODEL_BROKE = "the model runner has stopped"
BROKE = f"The run failed before it finished: Ollama says: {MODEL_BROKE}."
# What the chat has to say, by how the Review Desk has the run
CHAT = {"tested_green": "Done. 2 files staged for review. Proven: the test failed before", "unproven": "Not proven. 2 files staged for review. The test never failed",
        "staged": "The connection broke before the answer came.", "failed": f"That didn't work. Ollama says: {MODEL_BROKE}."}

# ---------- the project, the tasks, and the model's answers ----------
SHOP = "def total(prices):\n    return sum(prices)\n"
TESTS = "import time\n\nfrom src.feature import total\n\n\ndef test_total():\n    assert total([20, 5]) == 25\n\n\ndef test_a_slow_one():   # every project has some\n    time.sleep(1.5)\n"
FILES = {"conftest.py": "", "src/feature.py": SHOP, "tests/test_shop.py": TESTS}


class Job(NamedTuple):
    name: str
    goal: str
    pace: float      # how many seconds the model thinks about each answer
    ends: str        # what the run is made for: how the Review Desk has it in the end, and how many repairs it takes
    repairs: int
    test: str        # Gamma's test
    code: str        # Alpha's code, added to the file
    wrong: str = ""  # Alpha's first try, when it takes two


def test_of(name: str, check: str) -> str:
    return f"from src.feature import {name}\n\n\ndef test_{name}():\n    assert {check}\n"


FREE = "def delivery(total):\n    return 0 if total {} 50 else 10\n"
JOBS = {job.name: job for job in (
    # the model breaks at its first answer: a person's first run ever, and it's over before the page looks for the next one
    Job("fails", "Let people pay on delivery", 0, "failed", 0, "", ""),
    Job("clean", "Add a discount code to the checkout", 5, "tested_green", 0, test_of("with_code", "with_code(200, 'TEN') == 180"),
        "def with_code(total, code):\n    return total * 0.9 if code == 'TEN' else total\n"),
    # the model answers at once, so the run is over long before the show, and the repair must still be seen
    Job("repair", "Add free delivery from 50 dirhams", 0, "tested_green", 1, test_of("delivery", "delivery(50) == 0"), FREE.format(">="), FREE.format(">")),
    # a test that already passes proves nothing, also after it was written again
    Job("unproven", "Make sure that totals are added up right", 4, "unproven", 0, test_of("total", "total([1, 2]) == 3"), "def count(prices):\n    return len(prices)\n"),
    # DevSquad is killed in the middle, so on the Review Desk it's a run that never got an outcome
    Job("crash", "Thank the customer by name on the receipt", 8, "staged", 0, test_of("thanks", "thanks('Mona') == 'Thank you, Mona'"), "def thanks(name):\n    return f'Thank you, {name}'\n"),
    Job("terminal", "Show prices with two decimals", 5, "tested_green", 0, test_of("price", "price(5) == '5.00'"), "def price(amount):\n    return f'{amount:.2f}'\n"),
    # also from the command line, so that the window learns only from the Swarm which change is meant
    Job("desk", "Round every price up to whole dirhams", 0, "tested_green", 0, test_of("whole", "whole(5.2) == 6"), "def whole(price):\n    return int(-(-price // 1))\n"),
)}


def answer(ask: Dict[str, Any], jobs: Dict[str, Job]) -> Tuple[str, float]:
    """What the model says, and how many seconds it thinks first."""
    who, prompt = str(ask.get("system", "")), str(ask.get("prompt", ""))
    # A repair is asked for with the wrong code and the failure, without the goal
    job = next((j for j in jobs.values() if j.goal in prompt or (j.wrong and j.wrong in prompt)), None)
    if job is None:
        return "I don't know that task.", 0
    if "You are Gamma" in who:
        text = f"```python\n{job.test}```"
    elif "You are Alpha" in who:
        text = f"```python\n{SHOP}\n\n{job.wrong if job.wrong and 'AUTO-HEAL' not in prompt else job.code}```"
    elif "You are Delta" in who:
        text = f"branch: feat/{job.name}\ncommit: feat: {job.goal.lower()}"
    elif "fresh pair of eyes" in who:
        text = '{"verdict": "pass", "findings": []}'
    else:
        text = f"## Objectives\n{job.goal}.\n\n## File changes\n`src/feature.py`, with a test for it."
    return text, job.pace


class Model(http.server.BaseHTTPRequestHandler):
    jobs = JOBS

    def log_message(self, *args):
        pass

    def _say(self, what: Dict[str, Any], status: int = 200) -> None:
        body = json.dumps(what).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._say({"version": "0", "models": [{"name": "qwen2.5-coder:7b", "model": "qwen2.5-coder:7b", "size": 1}]})

    def do_POST(self):
        ask = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.jobs["fails"].goal in str(ask.get("prompt", "")):
            return self._say({"error": MODEL_BROKE}, 500)
        text, seconds = answer(ask, self.jobs)
        time.sleep(seconds)
        try:
            self._say({"model": "qwen2.5-coder:7b", "response": text, "done": True, "prompt_eval_count": 1, "eval_count": 1})
        except OSError:
            pass   # DevSquad was killed while the model was thinking


# ---------- was it right? ----------
def headlines(steps: List[Dict[str, Any]]) -> List[Tuple[float, str]]:
    """The headline for each recorded step that has one, and when the step was recorded."""
    out, tries = [], 0
    for step in steps:
        if step["action"] in LINES:
            tries += step["action"] == "HEALING"
            out.append((step["timestamp"], LINES[step["action"]].format(tries)))
    return out


def patience(pace: float) -> float:
    """How many seconds after its step a headline may come. The page notices a run within four: it asks for the list every three and for the run every one.
    After that the show is only behind where a step was shorter than the four seconds its headline stays. With a slow model that's the test run, which takes two.
    With answers at once the whole work is over in four seconds, while up to three headlines have their time before the ending: the show never lags more than two
    steps behind, but for a repair. Six are for a computer without a graphics card, where the page stands still for up to two seconds at a time."""
    return 4 + (2 if pace >= HOLD else 3 * HOLD) + 6


def judge(job: Job, steps: List[Dict[str, Any]], seen: List[Dict[str, Any]], desk: Dict[str, Any], now: float, said: Optional[str] = None,
          words: bool = False, back: Optional[float] = None) -> Tuple[List[Tuple[str, float, Optional[float]]], List[str]]:
    """What a person read about this run: each headline, the seconds it stayed, and the seconds it came after its step. And everything that's wrong with it.
    desk is the task as the Review Desk has it, said the chat's last words. back is when DevSquad answered again, for the run in which it was killed. That one is
    still open on the desk."""
    wrong = [f"an error on the page: {s['error']}" for s in seen if "error" in s]
    seen = [s for s in seen if "error" not in s]
    start = next((i for i, s in enumerate(seen) if job.goal in s["mine"]), None)
    if start is None:
        return [], wrong + ["it was never shown"]
    seen, shown = seen[start:], []
    for s in seen:
        if not shown or shown[-1][0] != s["line"]:
            shown.append((s["line"], s["at"]))
    ends = [at for _, at in shown[1:]] + [now]
    stayed, behind = [end - at for (_, at), end in zip(shown, ends)], [None] * len(shown)

    told, i, had, ended = headlines(steps), -1, set(), shown[-1][0] in ENDINGS
    for n, (line, at) in enumerate(shown[:-1] if ended else shown):
        if line == AWAY or (line == STARTING and n == 0):
            continue
        returned = n and shown[n - 1][0] == AWAY   # DevSquad was away: the run goes on where it was
        found = next((k for k in range(max(0, i if returned else i + 1), len(told)) if told[k][1] == line), None)
        if found is None:
            wrong.append(f'"{line}" doesn\'t belong there')
            continue
        i = found
        had.add(i)
        if not returned:
            behind[n] = at - told[i][0]
        if stayed[n] < SHORTEST and not (n + 1 < len(shown) and shown[n + 1][0] == AWAY):   # DevSquad was killed just then
            wrong.append(f'"{line}" stayed for only {stayed[n]:.2f} s')
    if ended:
        behind[-1] = shown[-1][1] - steps[-1]["timestamp"]
    for n, (line, at) in enumerate(shown):
        if line != AWAY:
            continue
        if back is None:
            wrong.append("the page said that DevSquad is away, but it was there")
        elif n + 1 < len(shown):
            behind[n + 1] = None      # not its step counts, but when DevSquad was back
            if shown[n + 1][1] - back > RETURN:
                wrong.append(f'"{shown[n + 1][0]}" came {shown[n + 1][1] - back:.1f} s after DevSquad was back')
    for (line, _), late in zip(shown, behind):
        if late is not None and late < -.05:
            wrong.append(f'"{line}" came {-late:.1f} s before it happened')
        elif late is not None and late > patience(job.pace):
            wrong.append(f'"{line}" came {late:.1f} s after it happened')
    for k, (_, line) in enumerate(told):
        if k not in had and job.pace:   # with answers at once the show catches up
            wrong.append(f'"{line}" was left out')
    # Was it the run it was made to be?
    for who, repairs in (("DevSquad recorded", [line for _, line in told]), ("the page showed", [line for line, _ in shown])):
        count = sum("Alpha fixes" in line for line in repairs)
        if count != job.repairs:
            wrong.append(f"this run was made for {job.repairs} repair{'' if job.repairs == 1 else 's'}, but {who} {count}")
    if desk["status"] == "nowhere":
        wrong.append("it isn't on the Review Desk")
    else:
        if desk["status"] != job.ends:
            wrong.append(f"on the Review Desk it is {desk['status']}, but this run was made to be {job.ends}")
        if shown[-1][0] != {"tested_green": PROVEN, "staged": STOPPED, "failed": STOPPED}.get(desk["status"], UNPROVEN):
            wrong.append(f'it ended with "{shown[-1][0]}", but on the Review Desk it is {desk["status"]}')
    if shown[-1][0] == STOPPED and seen[-1]["note"] != {"staged": KILLED, "failed": BROKE}.get(job.ends, seen[-1]["note"]):
        wrong.append(f'the page says why it stopped: "{seen[-1]["note"]}"')
    if said is not None and not said.startswith(CHAT[job.ends]):
        wrong.append(f'the chat says "{said[:200]}"')
    if any(ACTS not in s["mine"] for s in seen):
        wrong.append(f'"{ACTS}" was missing at "{next(s["line"] for s in seen if ACTS not in s["mine"])}"')
    if any(s["mode"] != ("plain" if words else "ready") for s in seen):
        wrong.append("the page showed the robots, but this was about the words" if words else "the page told it in words, without the robots")
    if any(s["touched"] != seen[0]["touched"] for s in seen):
        wrong.append("somebody touched the page")
    return list(zip([line for line, _ in shown], stayed, behind)), wrong


def judge_desk(job: Job, run_id: str, got: Dict[str, Any]) -> List[str]:
    """What the Review Desk showed after somebody pressed the Swarm's button at the end of this run."""
    wrong = []
    if job.goal not in got["text"] or run_id not in got["text"] or f"Status: {job.ends}" not in got["text"]:
        wrong.append(f'the desk shows "{got["text"][:200]}"')
    if got["marked"] != [run_id]:
        wrong.append(f"marked in the list is {', '.join(got['marked']) or 'nothing'}")
    if got["waiting"] < 2:
        wrong.append("there was no older change beside it, so this says nothing")
    if not got["apply"]:
        wrong.append("there's no button to apply it")
    return wrong


# ---------- DevSquad, the window, and the runs ----------
def path() -> str:
    """Where programs are looked for, by this script and by DevSquad: beside the Python that runs this first, so that a virtual environment needn't be active."""
    return os.pathsep.join([str(pathlib.Path(sys.executable).parent), os.environ.get("PATH", "")])


def missing() -> List[str]:
    return [why for program, why in (("node", "Node.js, for the browser"), ("pytest", "pytest, for the project's tests")) if not shutil.which(program, path=path())]


class DevSquad:
    def __init__(self, root: pathlib.Path, model: str):
        self.root = root
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        # None of the settings of whoever runs this
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("DEVSQUAD_")}, "PYTHONPATH": str(REPO), "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1",
                    "DEVSQUAD_OLLAMA_URL": model, "DEVSQUAD_VLLM_URL": "http://127.0.0.1:9/v1", "PATH": path()}
        self.process: Optional[subprocess.Popen] = None

    def command(self, *args: str) -> subprocess.Popen:
        with open(self.root / "said.log", "a") as log:
            return subprocess.Popen([sys.executable, "-m", "devsquad", *args], cwd=self.root / "shop", env=self.env, stdout=log, stderr=log)

    def up(self) -> None:
        self.process = self.command("up", "--no-browser", "--port", str(self.port))
        for _ in range(100):
            try:
                self.get("/api/status")
                return
            except OSError:
                time.sleep(.2)
        raise RuntimeError("DevSquad didn't start: " + (self.root / "said.log").read_text()[-500:])

    def kill(self) -> None:
        self.process.kill()
        self.process.wait()

    def get(self, path: str) -> Any:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{self.port}{path}", timeout=20) as r:
            return json.load(r)

    def record(self, goal: str) -> List[Dict[str, Any]]:
        """The steps that DevSquad wrote down for the newest run with this goal, straight from its file."""
        found = []
        for log in (self.root / "shop/.devsquad/flight_recorder").glob("*.jsonl"):
            steps = [{**json.loads(line), "id": log.stem} for line in log.read_text(encoding="utf-8").splitlines()]
            if steps and steps[0]["payload"].get("goal") == goal:
                found.append(steps)
        return max(found, key=lambda steps: steps[0]["timestamp"], default=[])


class Window:
    """A browser with DevSquad's window in it, and window.js as the person in front of it."""

    def __init__(self, three: str, **how: Any):
        self.seen: List[Dict[str, Any]] = []
        self.judged = 0   # so much of it belongs to earlier runs
        self.answers: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self.process = subprocess.Popen([shutil.which("node", path=path()), str(HERE / "window.js"), json.dumps({"three": three, **how})], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self) -> None:
        for line in self.process.stdout:
            what = json.loads(line)
            self.seen.append(what["seen"]) if "seen" in what else self.answers.put(what)
        self.answers.put({"error": "the browser is gone"})

    def ask(self, *what: Any) -> str:
        try:
            self.process.stdin.write(json.dumps(what) + "\n")
            self.process.stdin.flush()
            said = self.answers.get(timeout=100)
        except (OSError, queue.Empty):
            said = {"error": "the browser is gone"}
        if "error" in said:
            if self.process.poll() == 2:
                sys.exit(2)   # it has said what's missing
            raise RuntimeError(f"{what[0]}: {said['error']}")
        return said["answer"]

    def wait(self, job: Job, there: Any, seconds: float) -> bool:
        """Until the page says something about this run for which `there` is true."""
        end = time.time() + seconds
        while time.time() < end:
            last = next((s for s in reversed(self.seen) if "error" not in s), None)
            if last and job.goal in last["mine"] and there(last):
                return True
            time.sleep(.1)
        return False

    def close(self) -> None:
        with contextlib.suppress(OSError):   # it's gone already
            self.process.stdin.close()
        try:
            self.process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.process.kill()


def run(job: Job, squad: DevSquad, window: Window, words: bool) -> bool:
    """One task, from the person's words to the ending. Nobody helps the page."""
    wrong, shell, back = [], None, None
    if job.name in ("terminal", "desk"):
        shell = squad.command("task", job.goal)
    else:
        window.ask("type", job.goal)
    if job.name == "crash":
        if window.wait(job, lambda s: s["line"] == LINES["CODING"], 90):
            time.sleep(1.5)
            squad.kill()
            if not window.wait(job, lambda s: s["line"] == AWAY, 15):
                wrong.append("the page didn't say that DevSquad is away")
            time.sleep(3)   # a person needs a moment to start it again
            squad.up()
            back = time.time()
    window.wait(job, lambda s: s["line"] in ENDINGS, 60 if back else 100)
    time.sleep(4.5)   # an ending stays too
    steps = squad.record(job.goal)
    if not headlines(steps):
        print(f"WRONG  {job.name}: DevSquad recorded no step of it. The chat says: {window.ask('chat')[:300]}", flush=True)
        return False
    desk = next((t for t in squad.get("/api/tasks") if t["task_id"] == steps[0]["id"]), {"status": "nowhere"})
    if shell and shell.wait(timeout=20) != (0 if desk["status"] == "tested_green" else 1):
        wrong.append(f"the command ended with {shell.returncode}")
    until = len(window.seen)
    seen, window.judged = window.seen[window.judged:until], until
    shown, found = judge(job, steps, seen, desk, time.time(), None if shell else window.ask("chat"), words, back)
    wrong += found
    if job.name == "desk" and shown and shown[-1][0] in ENDINGS:
        wrong += judge_desk(job, steps[0]["id"], json.loads(window.ask("desk")))
    took, late, last = steps[-1]["timestamp"] - steps[0]["timestamp"], max([late for *_, late in shown if late is not None], default=0), next((s["note"] for s in reversed(seen) if "note" in s), "")
    print(f"{'WRONG' if wrong else 'right'}  {job.name}: {took:.1f} s of work, on the Review Desk {desk['status']}. " + ", ".join(f"{line} ({s:.1f} s)" for line, s, _ in shown)
          + (f". {last} That came {next((s['at'] for s in seen if s.get('line') == STOPPED), 0) - back:.1f} s after DevSquad was back" if back else "") + f". At most {late:.1f} s behind", flush=True)
    for what in wrong:
        print(f"       {what}", flush=True)
    if wrong:
        (squad.root / f"{job.name}-seen.json").write_text(json.dumps(seen, indent=1), encoding="utf-8")
    return not wrong


def pictures(folder: pathlib.Path, squad: DevSquad, window: Window) -> bool:
    """The repair, while it happens, and its ending."""
    job = Model.jobs["repair"]
    folder.mkdir(parents=True, exist_ok=True)
    window.ask("type", job.goal)
    for name, line in (("swarm-view-fix.jpg", LINES["HEALING"].format(1)), ("swarm-view-proven.jpg", PROVEN)):
        if not window.wait(job, lambda s, line=line: s["line"] == line, 600):
            print(f'WRONG  "{line}" never came')
            return False
        time.sleep(job.pace * .4)   # the robots need time to get there, and a computer without a graphics card draws slowly
        window.ask("picture", str(folder / name))
        if not window.wait(job, lambda s, line=line: s["line"] == line, 1):
            print(f'WRONG  "{line}" was over before the picture was taken')
            return False
        print(folder / name, flush=True)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", metavar="|".join(JOBS), help="which runs, in this order (default: all)")
    parser.add_argument("--three", default="", metavar="FOLDER")
    parser.add_argument("--words", action="store_true")
    parser.add_argument("--pictures", type=pathlib.Path, metavar="FOLDER")
    args = parser.parse_args()
    unknown = [n for n in args.names if n not in JOBS]
    if unknown:
        parser.error(f"there's no run called {unknown[0]}")
    if args.names[:1] == ["desk"]:
        args.names.insert(0, "fails")   # it needs an older run beside it
    if args.words and args.pictures:
        parser.error("without 3D there's nothing to take pictures of")
    for why in missing():
        print(f"This needs {why}.", file=sys.stderr)
        return 2
    if args.pictures:
        Model.jobs = {**JOBS, "repair": JOBS["repair"]._replace(pace=50)}
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))   # so that DevSquad and the browser are stopped too
    model = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    window = Window(args.three, words=args.words, pixels=2 if args.pictures else 1, fonts=bool(args.pictures))
    window.ask("ready")   # it ends here when there's no Playwright
    root = pathlib.Path(tempfile.mkdtemp(prefix="swarm-real-"))
    for name, text in FILES.items():
        (root / "shop" / name).parent.mkdir(parents=True, exist_ok=True)
        (root / "shop" / name).write_text(text, encoding="utf-8")
    squad, good = DevSquad(root, f"http://127.0.0.1:{model.server_port}"), []
    try:
        squad.up()
        if window.ask("open", f"http://127.0.0.1:{squad.port}/") == "no fonts":
            print("The window's own fonts couldn't be loaded, so the pictures show a stand-in.", flush=True)
        good = [pictures(args.pictures, squad, window)] if args.pictures else [run(JOBS[name], squad, window, args.words) for name in args.names or JOBS]
    except RuntimeError as e:
        print(f"WRONG  {e}", flush=True)
    finally:
        window.close()
        if squad.process:
            squad.kill()
    ok = bool(good) and all(good) and len(good) == len(args.names or (["pictures"] if args.pictures else JOBS))
    if ok:
        shutil.rmtree(root, ignore_errors=True)
    else:
        print(f"What DevSquad recorded, and what the page said, is in {root}")
    print(f"{sum(good)} right, {len(good) - sum(good)} wrong")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
