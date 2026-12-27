# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""A run's record as a story: what happened, when, and how it ended. Read from the flight recorder and the Review Desk."""

import json
import pathlib
import re
import stat
import time
import unicodedata
from typing import Any, Dict, Iterator, List, Optional, Tuple

from . import alive
from .flight_recorder import FlightRecorder
from .runner import ran_nothing
from .staging import StagedTask, StagingDeck, is_proven

SILENT_AFTER = 300.0   # seconds without a new step before an unfinished run counts as silent
KILLED = "DevSquad was stopped in the middle of this run."
STAGES = {"PLANNING": "plan", "TEST_DESIGN": "test", "CODING": "code", "VERIFYING": "check", "REVERIFYING": "check",
          "HEALING": "fix", "FRESH_REVIEW": "review", "GIT_PREP": "pack"}
RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
# Colours, cursor moves and window titles that test tools print for a terminal. From one without its end only the first two characters
ESCAPES = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-_])")

# Finished runs already summed up: log file -> (the size and time of its files, summary)
_DONE: Dict[pathlib.Path, Tuple[tuple, Dict[str, Any]]] = {}


def _clean(text: Any, limit: int) -> str:
    """One line of plain text. Terminal codes, line breaks, control characters and broken halves of characters go."""
    text = ESCAPES.sub("", str(text or ""))
    text = "".join(" " if unicodedata.category(c) in ("Cc", "Cs") else c for c in text)
    return " ".join(text.split())[:limit]


def _events(log: pathlib.Path) -> Iterator[Dict[str, Any]]:
    """The record's readable events. A half written line or nonsense is skipped."""
    try:
        if not stat.S_ISREG(log.stat().st_mode):
            return
        with open(log, "rb") as f:
            for line in f:
                try:
                    event = json.loads(line)
                    when = event["timestamp"]
                    if not (isinstance(event["action"], str) and type(when) in (int, float) and 0 <= when < 1e11):
                        continue
                except (ValueError, KeyError, TypeError, RecursionError):
                    continue
                if not isinstance(event.get("payload"), dict):
                    event["payload"] = {}
                yield event
    except OSError:
        return


def _proven(task: StagedTask, events: List[Dict[str, Any]]) -> bool:
    """For an applied or rejected run. A person can force an unproven change onto the project, so only the run's own evidence counts."""
    if task.status == "applied" and not is_proven(task):   # the Review Desk's own definition
        return False
    tdd, result = task.tdd, task.test_result
    if tdd.get("proven") is not True or result is None or result.passed is not True or not isinstance(result.output, str) or tdd.get("applied_from", "tested_green") != "tested_green":
        return False
    # A passing exit code with no tests, or installed packages that changed during the run, proved nothing
    return not ran_nothing(result) and all(e["action"] != "DEPENDENCIES_CHANGED" for e in events)


def _no_outcome(task: Optional[StagedTask]) -> bool:
    """A run that came to its end left a test result or a verdict."""
    return task is not None and task.test_result is None and not task.tdd.get("verdict")


def _summary(run_id: str, held: Optional[bool], events: List[Dict[str, Any]], deck: StagingDeck) -> Dict[str, Any]:
    """The run's id, goal, state, start, length, reason, and what a person decided about its change.

    `held` says whether the run's process is there, asked before anything about the run was read: it saves its outcome before it goes,
    so a run without a process and without an outcome was stopped, and one that ended a moment ago never looks like it."""
    task = deck.load_task(run_id)
    if task is not None and not isinstance(task.tdd, dict):
        task.tdd = {}
    status = task.status if task else "staged"   # "staged" is what a run is saved as until it ends
    crash = events[-1] if events[-1]["action"] == "RUN_FAILED" else None
    reason = ""
    if crash or status == "failed":
        state = "stopped"
        reason = crash["payload"].get("message") if crash else task.tdd.get("verdict")
    elif (status == "staged" and held is False) or (_no_outcome(task) and (status == "rejected" or (status == "applied" and held is False))):
        state, reason = "stopped", KILLED       # for good, whatever a person decides about it later
    elif status == "staged":
        state = "silent" if time.time() - events[-1]["timestamp"] > SILENT_AFTER else "running"
    else:
        state = "proven" if status == "tested_green" or (status in ("applied", "rejected") and _proven(task, events)) else "unproven"
        reason = task.tdd.get("verdict")
    start = events[0]["timestamp"]
    goal = next((e["payload"]["goal"] for e in events if e["payload"].get("goal")), task.goal if task else "")
    decision = status if status in ("applied", "rejected") else ""   # a change that was rolled back is saved as rejected
    return {"id": run_id, "goal": _clean(goal, 140), "state": state, "decision": decision, "at": start,
            "seconds": max(0.0, (time.time() if state == "running" else events[-1]["timestamp"]) - start), "reason": _clean(reason, 400)}


def _stamp(path: pathlib.Path) -> Optional[Tuple[int, int]]:
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_size, info.st_mtime_ns


def runs(root: pathlib.Path, limit: int = 100) -> List[Dict[str, Any]]:
    """The newest runs first."""
    logs, deck = FlightRecorder(root).logs_dir, StagingDeck(root)
    # Only the first event of every record is read to put them in order, so hundreds of runs stay quick
    found = []
    for log in logs.glob("*.jsonl"):
        if RUN_ID.fullmatch(log.stem):
            first = next(_events(log), None)
            if first:
                found.append((first["timestamp"], log.stem, log))
    out = []
    for _, run_id, log in sorted(found, reverse=True)[:max(0, limit)]:
        # The outcome is saved after the last step, and Apply and Reject change it, so its file counts too
        stamp = (_stamp(log), _stamp(deck.staging_dir / run_id / "manifest.json"))
        done = _DONE.get(log)
        if done and done[0] == stamp:
            summary = done[1]
        else:
            held, events = alive.held(log.with_suffix(".lock")), list(_events(log))   # in this order
            if not events:
                continue
            summary = _summary(run_id, held, events, deck)
            if summary["state"] not in ("running", "silent"):
                _DONE[log] = (stamp, summary)
        out.append({key: value for key, value in summary.items() if key != "reason"})
    return out


def story(root: pathlib.Path, run_id: str) -> Optional[Dict[str, Any]]:
    """One run with its stages and steps, or None when there's no such run."""
    if not RUN_ID.fullmatch(run_id or ""):
        return None
    log = FlightRecorder(root).logs_dir / f"{run_id}.jsonl"
    held, events = alive.held(log.with_suffix(".lock")), list(_events(log))   # in this order
    if not events:
        return None
    out = _summary(run_id, held, events, StagingDeck(root))
    stages, steps, tries = [], [], 0
    for e in events:
        at = max(0.0, e["timestamp"] - out["at"])
        tries += e["action"] == "HEALING"
        if e["action"] in STAGES:
            stages.append({"stage": STAGES[e["action"]], "at": at, "try": tries})
        steps.append({"at": at, "agent": _clean(e.get("agent"), 40), "text": _clean(e["payload"].get("message"), 400)})
    return {**out, "stages": stages, "steps": steps}
