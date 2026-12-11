# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Voice standup: each agent says what changed, in about 30 seconds, from real project activity.

The scripts come from facts, not from a model: recent git commits (sorted to the agent whose area
they touched), task board cards, and staged runs with their test results. The Studio reads them
aloud with the browser's own speech (Web Speech API), so it works offline and costs nothing.

Apex opens with the focus and blockers, Alpha covers backend commits, Beta frontend commits, and
Gamma tests and review. A script is capped at about 75 words, roughly 30 seconds of speech.
"""

import pathlib
import re
import subprocess
import time
from typing import Any, Dict, List, Optional

from .staging import StagingDeck

MAX_WORDS = 75
WORDS_PER_SECOND = 2.5
FRONTEND = re.compile(r"\.(jsx?|tsx?|vue|svelte|html?|css|scss|less)$|(^|/)(web|frontend|ui|client|components|pages|public)/", re.IGNORECASE)
TESTS = re.compile(r"(^|/)(tests?|spec|__tests__)/|(^|/)test_[^/]+$|_test\.\w+$|\.(test|spec)\.\w+$", re.IGNORECASE)
PREFIX = re.compile(r"^\s*(\w+)(\([^)]*\))?!?:\s*")
AGENTS = [
    ("Apex", "Tech Lead", {"pitch": 0.9, "rate": 1.0}),
    ("Alpha", "Backend", {"pitch": 1.0, "rate": 1.05}),
    ("Beta", "Frontend", {"pitch": 1.2, "rate": 1.05}),
    ("Gamma", "QA", {"pitch": 1.1, "rate": 1.0}),
]


def _commits(root: pathlib.Path, since_hours: int, limit: int = 20) -> List[Dict[str, Any]]:
    try:
        r = subprocess.run(["git", "log", f"--since={since_hours} hours ago", f"-n{limit}", "--no-merges",
                            "--pretty=format:\x1e%s", "--name-only"],
                           cwd=root, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    if r.returncode != 0:
        return []
    out = []
    for block in r.stdout.split("\x1e"):
        lines = [l for l in block.strip().splitlines() if l.strip()]
        if lines:
            out.append({"subject": lines[0].strip(), "files": lines[1:]})
    return out


def _area(commit: Dict[str, Any]) -> str:
    files = commit["files"]
    kind = (PREFIX.match(commit["subject"]).group(1).lower() if PREFIX.match(commit["subject"]) else "")
    if kind == "test" or (files and all(TESTS.search(f) for f in files)):
        return "Gamma"
    if files and sum(bool(FRONTEND.search(f)) for f in files) * 2 > len(files):
        return "Beta"
    return "Alpha"


def _plain(subject: str) -> str:
    """'feat(api): add orders endpoint' -> 'add orders endpoint'"""
    return PREFIX.sub("", subject).rstrip(".").strip()


def _join(items: List[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _cap(text: str) -> str:
    words = text.split()
    if len(words) <= MAX_WORDS:
        return text
    cut = " ".join(words[:MAX_WORDS]).rstrip(",;")
    return cut + ("" if cut.endswith(".") else ".")


def _tasks(root: pathlib.Path) -> List[Any]:
    try:
        return sorted(StagingDeck(root).list_tasks(), key=lambda t: t.created_at, reverse=True)[:10]
    except (OSError, ValueError):
        return []


def _cards(root: pathlib.Path) -> List[Dict[str, Any]]:
    try:
        from .taskboard import TaskBoard
        return TaskBoard(root).list()
    except Exception:          # a board that can't be read just leaves the cards out of the standup
        return []


def build_standup(root: pathlib.Path, since_hours: int = 36, now: Optional[float] = None) -> Dict[str, Any]:
    root = pathlib.Path(root)
    commits = _commits(root, since_hours)
    tasks = _tasks(root)
    cards = _cards(root)
    tested = [t for t in tasks if t.test_result is not None or t.status in ("tested_green", "tested_red", "unproven")]
    green = [t for t in tested if t.status in ("tested_green", "applied")]
    red = [t for t in tested if t.status == "tested_red"]
    unproven = [t for t in tasks if t.status == "unproven"]
    doing = [c for c in cards if c.get("status") == "in_progress"]
    review = [c for c in cards if c.get("status") == "review"]
    by = {"Alpha": [], "Beta": [], "Gamma": []}
    for c in commits:
        by[_area(c)].append(_plain(c["subject"]))

    focus = doing[0]["title"] if doing else (tasks[0].goal if tasks else "")
    apex = [f"Morning, team. Since the last standup we landed {len(commits)} commit{'s' if len(commits) != 1 else ''}."
            if commits else "Morning, team. No new commits since the last standup."]
    if focus:
        apex.append(f"Today's focus is {focus}.")
    if review:
        apex.append(f"{len(review)} card{'s are' if len(review) > 1 else ' is'} waiting for review.")
    blockers = len(red) + len(unproven)
    apex.append(f"Blockers: {blockers} run{'s' if blockers != 1 else ''} need attention." if blockers else "No blockers.")

    def area_script(agent: str, empty: str) -> str:
        done = by[agent][:3]
        if not done:
            return empty
        more = len(by[agent]) - len(done)
        return f"I {'shipped' if agent != 'Gamma' else 'added'} {_join(done)}" + (f", plus {more} more" if more > 0 else "") + "."

    alpha = area_script("Alpha", "No backend changes since the last standup.")
    mine = [c["title"] for c in doing if str(c.get("owner", "")).lower().startswith("alpha")]
    if mine:
        alpha += f" Next up: {mine[0]}."
    beta = area_script("Beta", "No frontend changes since the last standup.")
    gamma = [area_script("Gamma", "")]
    if tested:
        gamma.append(f"{len(green)} run{'s' if len(green) != 1 else ''} green, {len(red)} red.")
        latest = tasks[0]
        word = {"tested_green": "green", "tested_red": "red", "unproven": "unproven: its test never failed",
                "applied": "applied", "staged": "staged"}.get(latest.status, latest.status)
        gamma.append(f"Latest: {latest.goal} is {word}.")
    else:
        gamma.append("No test runs to report.")

    scripts = {"Apex": " ".join(apex), "Alpha": alpha, "Beta": beta, "Gamma": " ".join(g for g in gamma if g)}
    speakers = []
    for name, role, voice in AGENTS:
        script = _cap(scripts[name])
        words = len(script.split())
        speakers.append({"agent": name, "role": role, "script": script, "words": words,
                         "seconds": min(30, max(1, round(words / WORDS_PER_SECOND))), "voice": voice})
    return {"generated_at": now or time.time(), "since_hours": since_hours, "speakers": speakers,
            "sources": {"commits": len(commits), "tasks": len(tasks), "tests": len(tested)}}
