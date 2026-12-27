# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Claims: several DevSquads share one project, and no two ever work on the same card or the same file.

A claim is a small entry on the project's git server, under refs/devsquad/, where branches and tags don't look.
One push takes the card and all its files together: the server accepts all of it or none of it, and only if
nobody got there first. A claim runs out unless it is renewed, so a computer that goes offline can't block a card.

Computers' clocks may differ by a minute or so: others wait `grace` seconds longer than the owner may work.
"""

import contextlib
import hashlib
import itertools
import json
import math
import os
import pathlib
import re
import subprocess
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from .env_files import is_env_file

ROOT = "refs/devsquad/"
CARD_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,80}")
PRIVATE = {".git", ".devsquad"}
MAX_FILES = 10
DAMAGED = {"state": "damaged"}                          # an entry that makes no sense: nobody has it, and nobody may take it


class ClaimError(ValueError):
    """Something went wrong with a claim. The message is safe to show to the person."""


class Taken(ClaimError):
    """Someone else has the card or one of its files."""


class Lost(ClaimError):
    """This claim ran out and someone else has it now."""


@dataclass
class Claim:
    card: str
    files: List[str]
    token: str
    until: float
    sha: str = ""
    lost: bool = field(default=False, compare=False)

    @property
    def refs(self) -> List[str]:
        return [card_ref(self.card), *(file_ref(f) for f in self.files)]


def card_ref(card: str) -> str:
    return f"{ROOT}claims/{card}"


def file_ref(path: str) -> str:
    """The same entry for the same file, also where Calc.py and calc.py are one file, as on a Mac."""
    return f"{ROOT}files/{hashlib.sha1(unicodedata.normalize('NFC', path).casefold().encode()).hexdigest()}"


def plain(value: Any, limit: int = 80) -> str:
    """Text from someone else's computer, without line breaks or terminal codes."""
    return re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in str(value or ""))).strip()[:limit]


def clean_files(files: Iterable[str]) -> List[str]:
    """Paths inside the project, written one way. Never git's or DevSquad's own files, nor files with passwords."""
    out: List[str] = []
    for raw in files:
        p = pathlib.PurePosixPath(str(raw).strip().replace("\\", "/"))
        if not p.parts or p.is_absolute() or ".." in p.parts or ":" in p.parts[0] or not str(p).isprintable() or len(str(p)) > 150:
            raise ClaimError(f"This isn't a file inside the project: {plain(raw)!r}.")
        if PRIVATE & {part.casefold() for part in p.parts} or is_env_file(p.name):
            raise ClaimError(f"{p} is private to each computer, so a card can't change it.")
        if str(p) not in out:
            out.append(str(p))
    if len(out) > MAX_FILES:
        raise ClaimError(f"A card can name {MAX_FILES} files at most.")
    return out


def not_a_plain_file(root: pathlib.Path, path: str) -> str:
    """Why this name can't stand for one file: a link gives a file a second name, and a folder is many files. Else ""."""
    here = pathlib.Path(root)
    for part in pathlib.PurePosixPath(path).parts:
        here = here / part
        if here.is_symlink():
            return f"{path} leads through a link, so the file has another name too. Name the real file."
    return f"{path} is a folder. A card changes one file." if here.is_dir() else ""


def beside(root: pathlib.Path, path: str, mark: str = "") -> str:
    """Where a new test goes: `path`, or a name next to it if there are tests in it already. Those must never be lost."""
    p = pathlib.PurePosixPath(path)

    def used(name: str) -> bool:
        try:
            return bool((pathlib.Path(root) / p.with_name(name)).read_bytes().strip())
        except OSError:
            return False
    if not used(p.name):
        return path
    first, dot, rest = p.name.partition(".")                # test programs look at the start or the end of a name, so both stay
    stem, end = re.fullmatch(r"(.+?)([_-](?:test|spec)|Tests?|Spec)?", first).groups()
    marks = itertools.chain([mark] if mark else [], (f"{mark}{'_' if mark else ''}{n}" for n in itertools.count(2)))
    return str(p.with_name(next(name for name in (f"{stem}_{m}{end or ''}{dot}{rest}" for m in marks) if not used(name))))


def when(until: Any) -> str:
    """" until 14:30", or "" for a time that makes no sense."""
    try:
        far = abs(until - time.time()) > 86400
        return time.strftime(" until %d %b %Y" if far else " until %H:%M", time.localtime(until))
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def sound(held: Dict[str, Any]) -> Dict[str, Any]:
    """The claim as it is, or DAMAGED if it could never end."""
    until = held.get("until")
    timed = isinstance(until, (int, float)) and math.isfinite(until)
    return held if held.get("state") == "review" or (held.get("state") == "working" and timed) else DAMAGED


def test_for(path: str) -> str:
    """Where the test of a file goes when nobody says."""
    p = pathlib.PurePosixPath(path)
    if p.suffix == ".py":
        return f"tests/test_{p.stem}.py"
    if p.suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs"):
        return f"tests/{p.stem}.test{p.suffix}"
    raise ClaimError(f"Say which test file belongs to {plain(path)}.")


class GitRefs:
    """Small JSON entries on a git server that only change if they are still what you last saw."""

    def __init__(self, root: pathlib.Path, remote: str = "origin"):
        self.root, self.remote = pathlib.Path(root).resolve(), remote

    def git(self, *args: str, text: Optional[str] = None, timeout: float = 60) -> subprocess.CompletedProcess:
        # The author is DevSquad, so nobody's email address is sent along
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", **{f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
               for what, value in (("NAME", "DevSquad"), ("EMAIL", "devsquad@localhost.invalid"))}}
        try:
            return subprocess.run(["git", *args], cwd=str(self.root), input=text, capture_output=True, text=True, timeout=timeout, env=env)
        except FileNotFoundError:
            raise ClaimError("Git isn't installed, and sharing work needs it.") from None
        except subprocess.TimeoutExpired:
            raise ClaimError("The project's git server didn't answer in time.") from None

    @staticmethod
    def why(result: subprocess.CompletedProcess) -> str:
        lines = [l for l in (result.stderr or result.stdout or "").splitlines() if l.strip()]
        return plain(next((l for l in lines if "fatal" in l or "rejected" in l), lines[-1] if lines else "no reason given"), 200)

    def all(self, *names: str) -> Dict[str, str]:
        """Every entry on the server now, or these: {name: version}."""
        out = self.git("ls-remote", self.remote, *(names or [f"{ROOT}*"]))
        if out.returncode != 0:
            raise ClaimError(f"The project's git server can't be reached: {self.why(out)}")
        return {name: sha for sha, _, name in (line.partition("\t") for line in out.stdout.splitlines())}

    def read(self, name: str, sha: str) -> Optional[Dict[str, Any]]:
        """What an entry says, {} if that can't be read, or None if it changed meanwhile."""
        for fetched in (False, True):
            if fetched and self.git("fetch", "-q", "--no-tags", "--no-write-fetch-head", self.remote, name).returncode != 0:
                return None
            out = self.git("cat-file", "blob", f"{sha}:entry.json")
            if out.returncode == 0:
                try:
                    data = json.loads(out.stdout)
                except ValueError:
                    data = None
                return data if isinstance(data, dict) else {}
            if self.git("cat-file", "-e", sha).returncode == 0:
                return {}                                   # it's here, but it isn't an entry
        return None

    def read_all(self, there: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
        """What all these entries say: {} for one that can't be read. Those that changed meanwhile are left out."""
        missing = [name for name, sha in there.items() if self.git("cat-file", "-e", sha).returncode != 0]
        if missing:
            self.git("fetch", "-q", "--no-tags", "--no-write-fetch-head", self.remote, *missing)
        out = {}
        for name, sha in there.items():
            data = self.read(name, sha)
            if data is not None:
                out[name] = data
        return out

    def write(self, data: Dict[str, Any]) -> str:
        """Prepares an entry. Nothing is sent until `change`."""
        version = ""
        for args, text in ((("hash-object", "-w", "--stdin"), json.dumps(data)), (("mktree",), "100644 blob {}\tentry.json\n"), (("commit-tree", "{}", "-m", "DevSquad"), None)):
            out = self.git(*(a.format(version) for a in args), text=text.format(version) if text and "{}" in text and args[0] == "mktree" else text)
            if out.returncode != 0:
                raise ClaimError(f"Git couldn't save the entry: {self.why(out)}")
            version = out.stdout.strip()
        return version

    def change(self, changes: List[Tuple[str, Optional[str], str]], checks: bool = False) -> str:
        """Changes several entries at once, or none: (name, new version or None to delete it, the version it must
        still have or "" for none). Returns "" when done, else why not. `checks` runs the person's own pre-push check."""
        lost = None
        try:
            out = self.git("push", "--porcelain", "--atomic", *([] if checks else ["--no-verify"]), *(f"--force-with-lease={name}:{old}" for name, _, old in changes),
                           self.remote, *(f"{new or ''}:{name}" for name, new, _ in changes), timeout=180 if checks else 60)
            if out.returncode == 0:
                return ""
            if any(line.startswith("!") for line in out.stdout.splitlines()):
                return self.why(out)
        except ClaimError as e:
            lost = str(e)
        try:                                                # perhaps the server did it, and only its answer got lost
            there = self.all(*(name for name, _, _ in changes))
        except ClaimError as e:
            raise ClaimError(lost or str(e)) from None
        if all(there.get(name, "") == (new or "") for name, new, _ in changes):
            return ""
        return lost or self.why(out)


class Claims:
    """`remote` is the shared git server, or "." for several DevSquads on one computer."""

    def __init__(self, root: pathlib.Path, remote: str = "origin", lease: float = 1800.0, grace: float = 60.0, clock: Callable[[], float] = time.time):
        self.refs, self.lease, self.grace, self._clock = GitRefs(root, remote), lease, grace, clock

    def me(self) -> str:
        return plain(self.refs.git("config", "user.name").stdout) or "Someone"

    def take(self, card: str, files: Iterable[str]) -> Claim:
        """Takes the card and all its files, or raises Taken and takes nothing."""
        if not CARD_ID.fullmatch(card or ""):
            raise ClaimError(f"This isn't a card's name: {plain(card)!r}.")
        paths, by, why = clean_files(files), self.me(), ""
        for _ in range(6):
            try:
                there = self.refs.all()
            except ClaimError as e:
                raise ClaimError(f"Nothing was claimed. {e}") from None
            claim = Claim(card, paths, uuid.uuid4().hex, self._clock() + self.lease)
            changes = self._free(claim, there)
            if changes is None:
                continue                                    # it changed while we looked
            claim.sha = self.refs.write(self._entry(claim, by))
            why = self.refs.change([(name, claim.sha if new else None, old) for name, new, old in changes])
            if not why:
                return claim
            now = self.refs.all()
            if all(now.get(name, "") == old for name, _, old in changes):
                raise ClaimError(f"Nothing was claimed. The git server refused it: {why}")
        raise ClaimError("Nothing was claimed: too many others are claiming at this moment. Try again.")

    def _free(self, claim: Claim, there: Dict[str, str]) -> Optional[List[Tuple[str, bool, str]]]:
        """What to change to get this claim, given what is there now. Raises Taken if someone is in the way."""
        changes = {name: (name, True, there.get(name, "")) for name in claim.refs}
        for name, path in zip(claim.refs, [None, *claim.files]):
            if name not in there:
                continue
            held = self.refs.read(name, there[name])
            if held is None:
                return None
            if not self.ran_out(held):
                raise Taken(self._who(held, path))
            for left in self._names(held):                  # the rest of a claim that ran out goes with it
                if there.get(left) == there[name]:
                    changes.setdefault(left, (left, False, there[left]))
        return list(changes.values())

    @staticmethod
    def _names(held: Dict[str, Any]) -> List[str]:
        files = held.get("files")
        return [card_ref(str(held.get("card"))), *(file_ref(str(f)) for f in (files if isinstance(files, list) else []))]

    def _entry(self, claim: Claim, by: str, **more: Any) -> Dict[str, Any]:
        return {"card": claim.card, "files": claim.files, "by": by, "token": claim.token, "state": "working", "until": claim.until, **more}

    def ran_out(self, held: Dict[str, Any]) -> bool:
        until = held.get("until")
        return held.get("state") == "working" and isinstance(until, (int, float)) and until + self.grace < self._clock()

    def _who(self, held: Dict[str, Any], path: Optional[str]) -> str:
        held = sound(held)
        if held is DAMAGED:
            return f"{path or 'This card'} is held by an entry on the git server that is damaged. `devsquad swarm done` clears it with its card."
        what, by = path or f"Card {plain(held.get('card'))}", plain(held.get("by")) or "Someone"
        card = f" for card {plain(held.get('card'))}" if path else ""
        if held.get("state") == "review":
            return f"{what} is waiting for review: {by} changed it{card}."
        return f"{what} is taken: {by} is working on it{card}{when(held.get('until'))}."

    def _swap(self, claim: Claim, entry: Optional[Dict[str, Any]], also: Iterable[Tuple[str, Optional[str], str]] = ()) -> None:
        """Replaces or removes a claim that must still be ours, and does `also` in the same moment, or nothing."""
        new, also = self.refs.write(entry) if entry else None, list(also)
        for _ in range(2):
            why = self.refs.change([*also, *((name, new, claim.sha) for name in claim.refs)], checks=bool(also))
            if not why:
                claim.sha = new or ""
                return
            there = self.refs.all()
            now = {there.get(name) for name in claim.refs}
            sha = now.pop() if len(now) == 1 else None
            if sha and sha == claim.sha:
                raise ClaimError(f"It wasn't accepted: {why}")    # still ours, so nobody took over
            held = self.refs.read(claim.refs[0], sha) if sha else None
            if not held or held.get("token") != claim.token:
                break
            claim.sha = sha                                 # our last change did arrive, and only its answer got lost
        claim.lost = True
        raise Lost(f"Card {claim.card} isn't yours any more: the time ran out or a person freed it, and someone else may have it now.")

    def finish(self, card: str, also: Iterable[Tuple[str, Optional[str], str]] = (), files: Iterable[str] = (), force: bool = False) -> None:
        """Frees a card's files after the review, whoever did the work. Refused while someone is working on it, unless a
        person insists: whoever had it can't hand anything in then. `files` are the card's, in case its claim can't be read."""
        mine = card_ref(card)
        for _ in range(3):
            there = self.refs.all()
            held = self.refs.read(mine, there[mine]) if mine in there else {}
            if held is None:
                continue
            held = sound(held)
            if held.get("state") == "working" and not force and not self.ran_out(held):
                raise Taken(f"{self._who(held, None)} If that computer is gone for good, add --force.")
            names = {name for name in (mine, *self._names(held)) if name in there and there[name] == there.get(mine)}
            for name in map(file_ref, files):
                if name in there and name not in names and sound(self.refs.read(name, there[name]) or DAMAGED) is DAMAGED:
                    names.add(name)
            changes = [*also, *((name, None, there[name]) for name in names)]
            if not changes or not self.refs.change(changes):
                return
        raise ClaimError("The card changed at the same moment. Try again.")

    def busy(self, files: Iterable[str]) -> str:
        """Who has one of these files right now, in a sentence, or ""."""
        there = self.refs.all()
        for path in files:
            name = file_ref(path)
            held = self.refs.read(name, there[name]) if name in there else None
            if held is not None and not self.ran_out(held):
                return self._who(held, path)
        return ""

    def renew(self, claim: Claim) -> None:
        until = self._clock() + self.lease
        self._swap(claim, {**self._entry(claim, self.me()), "until": until})
        claim.until = until

    def to_review(self, claim: Claim, branch: str, commit: str = "") -> None:
        """The work is done. The card and its files stay taken, without a time limit, until someone calls it done.
        With `commit`, the branch is pushed in the same moment: either both happen, or someone else has the card by
        now and nothing is pushed. So one card can't end in two branches, whatever the computers' clocks say."""
        self._swap(claim, self._entry(claim, self.me(), state="review", until=None, branch=branch), also=[(f"refs/heads/{branch}", commit, "")] if commit else [])

    def give_back(self, claim: Claim) -> None:
        self._swap(claim, None)

    def holds(self, claim: Claim) -> bool:
        """Whether this claim is surely still ours, also when the server can't be asked."""
        return not claim.lost and self._clock() < claim.until

    @contextlib.contextmanager
    def kept(self, claim: Claim) -> Iterator[Claim]:
        """Renews the claim in the background for as long as the work goes on."""
        stop = threading.Event()

        def renew() -> None:
            while not stop.wait(self.lease / 4):
                try:
                    self.renew(claim)
                except Lost:
                    return
                except ClaimError:
                    pass                                    # no connection just now: `holds` turns false in time
        thread = threading.Thread(target=renew, daemon=True)
        thread.start()
        try:
            yield claim
        finally:
            stop.set()
            thread.join()
