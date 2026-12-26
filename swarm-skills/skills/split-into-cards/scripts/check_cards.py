# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Checks a plan of cards before it goes on DevSquad's shared board, and puts one wave of it there.

    python3 check_cards.py plan.json            only checks, and prints the plan
    python3 check_cards.py plan.json --add 1    also puts wave 1 on the board

Run it from the project's folder. It needs nothing but Python; adding needs DevSquad.
"""

import argparse
import ast
import json
import pathlib
import re
import shutil
import subprocess
import sys
import unicodedata

KEYS = {"title", "file", "test_file", "body"}
PRIVATE = {".git", ".devsquad"}
SECRET = re.compile(r"""(?ix) \b(?:api[_-]?key|secret|token|password|passwd|pwd)\b ["']? \s* [:=] \s* ["']? [^\s"']{6,}
                        | \bbearer\s+[a-z0-9._-]{12,} | \b(?:sk|pk|ghp|gho|xox[abp]|AKIA)[-_]?[a-z0-9_-]{16,} | -----BEGIN\ [A-Z ]*PRIVATE\ KEY""")


def same(path):
    """One name for one file, also where Calc.py and calc.py are the same, as on a Mac."""
    return unicodedata.normalize("NFC", path).casefold()


def clean(raw):
    """The path written one way, or a reason why no card can change it."""
    path = pathlib.PurePosixPath(str(raw or "").strip().replace("\\", "/"))
    if not path.parts:
        return None, "names no file"
    if path.is_absolute() or ".." in path.parts or ":" in path.parts[0] or not str(path).isprintable() or len(str(path)) > 150:
        return None, f"names {raw!r}, which isn't a file inside the project"
    if PRIVATE & {part.casefold() for part in path.parts} or re.fullmatch(r"\.env(\..+)?|.+\.env", path.name.casefold()):
        return None, f"names {path}, which is private to each computer"
    return str(path), None


def usual_test(file):
    path = pathlib.PurePosixPath(file)
    if path.suffix == ".py":
        return f"tests/test_{path.stem}.py"
    return f"tests/{path.stem}.test{path.suffix}" if path.suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs") else None


def uses(root, file, others):
    """Which of the other files this file, as it is today, loads."""
    path = pathlib.Path(root) / file
    if not path.is_file():
        return []
    text, found = path.read_text(encoding="utf-8", errors="replace"), set()
    if path.suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found |= {a.name.replace(".", "/") for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                base = pathlib.PurePosixPath(file).parents[node.level - 1].as_posix() + "/" if node.level else ""
                module = (base + (node.module or "").replace(".", "/")).replace("./", "", 1) if base.startswith("./") else base + (node.module or "").replace(".", "/")
                found |= {module.strip("/")} | {f"{module}/{a.name}".strip("/") for a in node.names}
        return [o for o in others if o.endswith(".py") and any(o[:-3] == f or o[:-3].endswith("/" + f) for f in found if f)]
    for name in re.findall(r"""(?:from|import|require\()\s*['"](\.[^'"]+)['"]""", text):
        found.add(re.sub(r"\.\w+$", "", (path.parent / name).resolve().as_posix()))
    return [o for o in others if re.sub(r"\.\w+$", "", (pathlib.Path(root) / o).resolve().as_posix()) in found]


def check(plan, root="."):
    """(problems that stop the plan, things to think about). Fills in each card's test file."""
    problems, warnings, waves = [], [], plan.get("waves") if isinstance(plan, dict) else None
    if not isinstance(waves, list) or not any(waves) or not all(isinstance(w, list) and all(isinstance(c, dict) for c in w) for w in waves):
        return ["The plan needs \"waves\": a list of waves, each a list of cards."], []
    for number, wave in enumerate(waves, 1):
        taken, files = {}, []
        for place, card in enumerate(wave, 1):
            title = " ".join(str(card.get("title") or "").split())
            name = f"Wave {number}, card {place}" + (f" ({title[:50]})" if title else "")
            if not title or len(title) > 140:
                problems.append(f"{name} needs a title of 1 to 140 characters.")
            if set(card) - KEYS:
                problems.append(f"{name} has parts DevSquad doesn't know: {', '.join(sorted(set(card) - KEYS))}. A card is one file and its test.")
            body = str(card.get("body") or "")
            if len(body) > 4000:
                problems.append(f"{name} has a text of {len(body)} characters. The board keeps 4000.")
            if not body.strip():
                warnings.append(f"{name} has no text. The agents see only the card, so say what has to happen, with examples.")
            if SECRET.search(f"{title}\n{body}"):
                problems.append(f"{name} seems to hold a password or key. Everybody on the project can read cards.")
            file, why = clean(card.get("file"))
            if why:
                problems.append(f"{name} {why}.")
                continue
            test, why = clean(card.get("test_file") or usual_test(file))
            if not card.get("test_file") and not usual_test(file):
                problems.append(f"{name} changes {file}. Say which test file belongs to it (test_file), or do it by hand if no test can show it.")
                continue
            if why:
                problems.append(f"{name}: its test file {why}.")
                continue
            card.update(title=title, file=file, test_file=test)
            for path, kind in ((file, "file"), (test, "test")):
                if same(path) in taken and taken[same(path)][0] != name:
                    other, was = taken[same(path)]
                    problems.append(f"{name} and {other} both need {path}" + (", because their files have the same name. Give one of them its own test_file." if kind == was == "test" else ". One would wait for the other: join them, or move one to a later wave."))
                    break
                taken.setdefault(same(path), (name, kind))
            files.append((name, file))
        for name, file in files:
            for other in uses(root, file, [f for _, f in files if f != file]):
                warnings.append(f"{name} changes {file}, which uses {other}, and another card in this wave changes that. If it needs the new version, move it to a later wave.")
    return problems, warnings


def devsquad(*args):
    program = [shutil.which("devsquad")] if shutil.which("devsquad") else [sys.executable, "-m", "devsquad"]
    return subprocess.run([*program, "swarm", *args], capture_output=True, text=True)


def add(waves, number):
    """Puts one wave on the board. Nothing twice, and no wave before the one it builds on is finished."""
    status = devsquad("status", "--json")
    if status.returncode != 0:
        print((status.stderr or status.stdout).strip() or "DevSquad couldn't read the board.")
        return 1
    there = {(c["title"], c.get("file")) for c in json.loads(status.stdout)}
    open_ = [c["title"] for wave in waves[:number - 1] for c in wave if (c["title"], c["file"]) in there]
    if open_:
        print(f"Wave {number} waits: {', '.join(open_)} from an earlier wave isn't done yet. Mark merged cards with `devsquad swarm done`.")
        return 1
    if number > 1:
        print("No earlier card is on the board. Make sure that their work is merged, not only missing.")
    for card in waves[number - 1]:
        if (card["title"], card["file"]) in there:
            print(f"already on the board: {card['title']}")
            continue
        made = devsquad("add", card["title"], "--file", card["file"], "--test-file", card["test_file"], "--body", str(card.get("body") or ""))
        if made.returncode != 0:
            print(f"Stopped at '{card['title']}': {(made.stderr or made.stdout).strip()}\nRun the same command again to add the rest.")
            return 1
        print(f"added: {card['title']}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Checks a plan of cards for DevSquad's shared board.")
    parser.add_argument("plan", help="the plan, a JSON file")
    parser.add_argument("--add", type=int, metavar="WAVE", help="put this wave on the shared board")
    args = parser.parse_args(argv)
    try:
        plan = json.loads(pathlib.Path(args.plan).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"The plan can't be read: {e}")
        return 2
    problems, warnings = check(plan)
    for number, wave in enumerate(plan["waves"] if not problems else [], 1):
        print(f"Wave {number}" + (": can all be built at the same time" if number == 1 else f": after wave {number - 1} is merged"))
        for card in wave:
            print(f"  {card['title']}\n    {card['file']} + {card['test_file']}")
    for text in warnings:
        print(f"Think about: {text}")
    for text in problems:
        print(f"Problem: {text}")
    if problems:
        return 1
    if args.add is None:
        print("The plan holds. Nothing was added to the board.")
        return 0
    if not 1 <= args.add <= len(plan["waves"]):
        print(f"There is no wave {args.add}.")
        return 2
    return add(plan["waves"], args.add)


if __name__ == "__main__":
    sys.exit(main())
