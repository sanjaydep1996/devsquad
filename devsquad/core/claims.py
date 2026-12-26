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
import json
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

    def git(self, *args: str, text: Optional[str] = None) -> subprocess.CompletedProcess:
        # The author is DevSquad, so nobody's email address is sent along
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", **{f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
               for what, value in (("NAME", "DevSquad"), ("EMAIL", "devsquad@localhost.invalid"))}}
        try:
            return subprocess.run(["git", *args], cwd=str(self.root), input=text, capture_output=True, text=True, timeout=60, env=env)
        except FileNotFoundError:
            raise ClaimError("Git isn't installed, and sharing work needs it.") from None
        except subprocess.TimeoutExpired:
            raise ClaimError("The project's git server didn't answer in time.") from None

    @staticmethod
    def why(result: subprocess.CompletedProcess) -> str:
        lines = [l for l in (result.stderr or result.stdout or "").splitlines() if l.strip()]
        return plain(next((l for l in lines if "fatal" in l or "rejected" in l), lines[-1] if lines else "no reason given"), 200)

    def all(self) -> Dict[str, str]:
        """Every entry on the server now: {name: version}."""
        out = self.git("ls-remote", self.remote, f"{ROOT}*")
        if out.returncode != 0:
            raise ClaimError(f"The project's git server can't be reached: {self.why(out)}")
        return {name: sha for sha, _, name in (line.partition("\t") for line in out.stdout.splitlines())}

    def read(self, name: str, sha: str) -> Optional[Dict[str, Any]]:
        """What an entry says, or None if it changed meanwhile."""
        for fetched in (False, True):
            if fetched and self.git("fetch", "-q", "--no-tags", "--no-write-fetch-head", self.remote, name).returncode != 0:
                return None
            out = self.git("cat-file", "blob", f"{sha}:entry.json")
            if out.returncode == 0:
                try:
                    data = json.loads(out.stdout)
                except ValueError:
                    data = None
                if not isinstance(data, dict):
                    raise ClaimError(f"An entry on the git server can't be read: {name}. Someone has to look at it.")
                return data
        return None

    def read_all(self, there: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
        """What all these entries say. Damaged ones are left out."""
        missing = [name for name, sha in there.items() if self.git("cat-file", "-e", sha).returncode != 0]
        if missing:
            self.git("fetch", "-q", "--no-tags", "--no-write-fetch-head", self.remote, *missing)
        out = {}
        for name, sha in there.items():
            try:
                data = self.read(name, sha)
            except ClaimError:
                data = None
            if data:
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

    def change(self, changes: List[Tuple[str, Optional[str], str]]) -> str:
        """Changes several entries at once, or none: (name, new version or None to delete it, the version it must
        still have or "" for none). Returns "" when done, else why the server said no."""
        out = self.git("push", "--porcelain", "--atomic", "--no-verify", *(f"--force-with-lease={name}:{old}" for name, _, old in changes),
                       self.remote, *(f"{new or ''}:{name}" for name, new, _ in changes))
        if out.returncode == 0:
            return ""
        if any(line.startswith("!") for line in out.stdout.splitlines()):
            return self.why(out)
        raise ClaimError(f"The project's git server can't be reached: {self.why(out)}")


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
        return [card_ref(str(held.get("card"))), *(file_ref(str(f)) for f in held.get("files") or [])]

    def _entry(self, claim: Claim, by: str, **more: Any) -> Dict[str, Any]:
        return {"card": claim.card, "files": claim.files, "by": by, "token": claim.token, "state": "working", "until": claim.until, **more}

    def ran_out(self, held: Dict[str, Any]) -> bool:
        until = held.get("until")
        return held.get("state") == "working" and isinstance(until, (int, float)) and until + self.grace < self._clock()

    def _who(self, held: Dict[str, Any], path: Optional[str]) -> str:
        what, by = path or f"Card {plain(held.get('card'))}", plain(held.get("by")) or "Someone"
        card = f" for card {plain(held.get('card'))}" if path else ""
        if held.get("state") == "review":
            return f"{what} is waiting for review: {by} changed it{card}."
        until = held.get("until")
        when = f" until {time.strftime('%H:%M', time.localtime(until))}" if isinstance(until, (int, float)) else ""
        return f"{what} is taken: {by} is working on it{card}{when}."

    def _swap(self, claim: Claim, entry: Optional[Dict[str, Any]]) -> None:
        """Replaces or removes a claim that must still be ours."""
        for _ in range(2):
            new = self.refs.write(entry) if entry else None
            if not self.refs.change([(name, new, claim.sha) for name in claim.refs]):
                claim.sha = new or ""
                return
            # Perhaps the server did our last change and only its answer got lost
            there = self.refs.all()
            now = {there.get(name) for name in claim.refs}
            sha = now.pop() if len(now) == 1 else None
            held = self.refs.read(claim.refs[0], sha) if sha and sha != claim.sha else None
            if not held or held.get("token") != claim.token:
                break
            claim.sha = sha
        claim.lost = True
        raise Lost(f"Card {claim.card} isn't yours any more: the time ran out and someone else took over.")

    def finish(self, card: str, also: Iterable[Tuple[str, Optional[str], str]] = ()) -> None:
        """Frees a card's files after the review, whoever did the work. Refused while someone is working on it."""
        for _ in range(3):
            there = self.refs.all()
            held = self.refs.read(card_ref(card), there[card_ref(card)]) if card_ref(card) in there else None
            if held and held.get("state") != "review" and not self.ran_out(held):
                raise Taken(self._who(held, None))
            names = {card_ref(card), *(self._names(held) if held else [])}
            changes = [*also, *((n, None, there[n]) for n in names if there.get(n) and there[n] == there.get(card_ref(card)))]
            if not changes or not self.refs.change(changes):
                return
        raise ClaimError("The card changed at the same moment. Try again.")

    def renew(self, claim: Claim) -> None:
        until = self._clock() + self.lease
        self._swap(claim, {**self._entry(claim, self.me()), "until": until})
        claim.until = until

    def to_review(self, claim: Claim, branch: str) -> None:
        """The work is done. The card and its files stay taken, without a time limit, until someone calls it done."""
        self._swap(claim, self._entry(claim, self.me(), state="review", until=None, branch=branch))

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
