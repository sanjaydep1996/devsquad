# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Several DevSquads on one project: a shared board on the project's git server, and one card at a time for each.

A card names the file it changes. Whoever takes a card holds that file and its test until the work is handed in
and someone calls it done, so two DevSquads never change the same file. The work starts from the newest shared
version, in a clean copy. Only proven work is pushed, on its own branch, and nothing is merged here.
"""

import contextlib
import os
import pathlib
import re
import shutil
import tempfile
import time
import uuid
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from ..core.claims import CARD_ID, DAMAGED, ROOT, Claim, ClaimError, Claims, Lost, Taken, beside, card_ref, clean_files, file_ref, not_a_plain_file, plain, sound, test_for
from ..core.env_files import is_env_file
from ..core.sandbox import DEPENDENCIES, SKIP
from ..core.shipping import Shipper, ShipError

TRIES = 3


class Team:
    def __init__(self, root: pathlib.Path, claims: Optional[Claims] = None):
        self.root = pathlib.Path(root).resolve()
        self.claims = claims or Claims(self.root)

    def join(self) -> None:
        """From now on the Studio in this copy also respects what others have claimed."""
        self.claims.refs.git("config", "devsquad.swarm", self.claims.refs.remote)

    # ----- the board -----
    def add(self, title: str, file: str, test_file: str = "", body: str = "") -> Dict[str, Any]:
        title = plain(title, 140)
        if not title:
            raise ClaimError("A card needs a title.")
        file = clean_files([file])[0]
        test_file = clean_files([test_file or test_for(file)])[0]
        if file_ref(file) == file_ref(test_file):
            raise ClaimError(f"{file} can't be its own test. Name another file with --test-file.")
        for problem in (not_a_plain_file(self.root, f) for f in (file, test_file)):
            if problem:
                raise ClaimError(problem)
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-") or "card"
        card = {"id": f"{slug}-{uuid.uuid4().hex[:6]}", "title": title, "body": str(body)[:4000], "file": file, "test_file": test_file,
                "by": self.claims.me(), "created": time.time(), "tries": 0, "note": ""}
        refs = self.claims.refs
        why = refs.change([(f"{ROOT}cards/{card['id']}", refs.write(card), "")])
        if why:
            raise ClaimError(f"The card wasn't added. The git server refused it: {why}")
        self.join()
        return card

    def cards(self) -> List[Dict[str, Any]]:
        """Every card, oldest first, with its state: free, working, review, waiting (its file is busy), stuck, unreadable,
        or damaged (an entry on the server that makes no sense holds it)."""
        refs = self.claims.refs
        there = refs.all()
        entries = refs.read_all(there)
        out = []
        for name, sha in there.items():
            if not name.startswith(f"{ROOT}cards/"):
                continue
            card = self._checked(name[len(ROOT) + 6:], entries.get(name))
            card["_ref"] = (name, sha)
            if card["state"] != "unreadable":
                holders = [sound(entries[ref]) for ref in (card_ref(card["id"]), file_ref(card["file"]), file_ref(card["test_file"])) if ref in entries]
                held = next((h for h in holders if not self.claims.ran_out(h)), None)
                if held is DAMAGED:
                    card["state"] = "damaged"
                elif held and held.get("card") == card["id"]:
                    card["state"] = "review" if held.get("state") == "review" else "working"
                elif held:
                    card["state"] = "waiting"
                elif card["tries"] >= TRIES:
                    card["state"] = "stuck"
                if held:
                    card.update(holder=plain(held.get("by")), holder_card=plain(held.get("card")), until=held.get("until"), branch=plain(held.get("branch"), 120))
            out.append(card)
        return sorted(out, key=lambda c: (c["created"], c["id"]))

    @staticmethod
    def _checked(card_id: str, data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """A card comes from someone else's computer, so nothing in it is taken on trust."""
        data = data or {}
        card = {"id": card_id, "title": plain(data.get("title"), 140), "body": str(data.get("body") or "")[:4000], "by": plain(data.get("by")), "note": plain(data.get("note"), 200),
                "created": data["created"] if isinstance(data.get("created"), (int, float)) else 0, "tries": data["tries"] if isinstance(data.get("tries"), int) else 0, "state": "free"}
        try:
            card["file"], card["test_file"] = clean_files([data.get("file") or ""])[0], clean_files([data.get("test_file") or ""])[0]
        except ClaimError:
            card["state"] = "unreadable"
        if not CARD_ID.fullmatch(card_id) or not card["title"] or ("test_file" in card and file_ref(card["file"]) == file_ref(card["test_file"])):
            card["state"] = "unreadable"
        return card

    def take_next(self, skip: Callable[[Dict[str, Any]], bool] = lambda card: False) -> Optional[Tuple[Dict[str, Any], Claim]]:
        """The oldest card that is free, claimed. None if there is nothing to do."""
        for card in self.cards():
            if card["state"] != "free" or skip(card):
                continue
            try:
                claim = self.claims.take(card["id"], [card["file"], card["test_file"]])
            except Taken:
                continue                                    # someone was faster
            if self.claims.refs.all().get(card["_ref"][0]) != card["_ref"][1]:
                self.claims.give_back(claim)                # finished or changed before we got it
                continue
            return card, claim
        return None

    def put_back(self, card: Dict[str, Any], claim: Claim, note: str = "", tried: bool = True) -> None:
        """Frees the card and its files, and leaves a word for whoever takes it next."""
        refs, (name, sha) = self.claims.refs, card["_ref"]
        entry = {k: card[k] for k in ("id", "title", "body", "file", "test_file", "by", "created")}
        entry.update(tries=card["tries"] + (1 if tried else 0), note=plain(note, 200) if note else card["note"])
        new = refs.write(entry)
        if refs.change([(name, new, sha), *((ref, None, claim.sha) for ref in claim.refs)]):
            self.claims.give_back(claim)                    # the card itself changed meanwhile: only free it
        else:
            card.update(tries=entry["tries"], note=entry["note"], _ref=(name, new))
            claim.sha, claim.lost = "", True                # it's nobody's now

    def done(self, card_id: str, force: bool = False) -> None:
        """The work is merged: the card goes, and its files are free. `force` is for work that isn't wanted any more,
        and for a computer that won't come back."""
        refs, name = self.claims.refs, f"{ROOT}cards/{card_id}"
        there = refs.all() if CARD_ID.fullmatch(card_id) else {}
        if name not in there:
            raise ClaimError(f"There's no card called {plain(card_id)}. `devsquad swarm status` lists them.")
        card = self._checked(card_id, refs.read(name, there[name]))
        held = refs.read(card_ref(card_id), there[card_ref(card_id)]) if card_ref(card_id) in there else None
        branch = plain((held or {}).get("branch"), 120) if (held or {}).get("state") == "review" else ""
        if branch and not force and not self._merged(branch):
            raise ClaimError(f"{branch} isn't merged yet, so its files stay taken. If this work isn't wanted any more, add --force.")
        self.claims.finish(card_id, also=[(name, None, there[name])], files=[card[k] for k in ("file", "test_file") if k in card], force=force)

    def _merged(self, branch: str) -> bool:
        """Whether the shared main branch has this work: as a merge, or squashed into other commits. A branch that is gone
        from the server was deleted after its merge, or thrown away."""
        refs, name = self.claims.refs, f"refs/heads/{branch}"
        if not re.fullmatch(r"swarm/[a-z0-9-]+", branch):
            return False
        tip = refs.all(name).get(name)
        if not tip:
            return True
        main = self.newest()
        refs.git("fetch", "-q", "--no-tags", "--no-write-fetch-head", refs.remote, name)
        if refs.git("merge-base", "--is-ancestor", tip, main).returncode == 0:
            return True
        changed = refs.git("diff", "--name-only", "-z", f"{main}...{tip}")
        files = [f for f in changed.stdout.split("\0") if f]
        return changed.returncode == 0 and refs.git("diff", "--quiet", main, tip, "--", *files).returncode == 0

    # ----- one card, from start to finish -----
    def newest(self) -> str:
        """The newest version of the project's shared main branch: what everybody has."""
        refs = self.claims.refs
        head = refs.git("ls-remote", "--symref", refs.remote, "HEAD")
        if head.returncode != 0:
            raise ClaimError(f"The project's git server can't be reached: {refs.why(head)}")
        main = re.search(r"^ref: refs/heads/(\S+)\tHEAD$", head.stdout, re.M)
        # Some servers never say which branch is the main one: then it's the one this copy follows
        name = main[1] if main else refs.git("rev-parse", "--abbrev-ref", "@{u}").stdout.strip().partition("/")[2]
        if not name:
            raise ClaimError("The shared project has no main branch yet, so there's nothing to start from. Push one first.")
        fetched = refs.git("fetch", "-q", refs.remote, f"+refs/heads/{name}:refs/remotes/{refs.remote}/{name}", timeout=180)
        if fetched.returncode != 0:
            raise ClaimError(f"The project's git server can't be reached: {refs.why(fetched)}")
        return refs.git("rev-parse", f"refs/remotes/{refs.remote}/{name}").stdout.strip()

    @contextlib.contextmanager
    def clean_copy(self) -> Iterator[Tuple[pathlib.Path, str]]:
        """The newest shared version in a folder of its own, for one card. What you're editing, files only you have and
        commits you haven't shared never get into the work. Your installed packages, .env files and DevSquad's own
        records are linked in."""
        git, start = self.claims.refs.git, self.newest()
        git("worktree", "prune")                            # what a computer that lost power left behind
        top = pathlib.Path(tempfile.mkdtemp(prefix="devsquad-swarm-"))
        folder, links = top / self.root.name, []
        try:
            made = git("worktree", "add", "-q", "--detach", str(folder), start, timeout=180)
            if made.returncode != 0:
                raise ClaimError(f"Git couldn't make a clean copy: {self.claims.refs.why(made)}")
            self._link_in(folder, links)
            yield folder, start
        finally:
            for link in links:                              # first the links, so that nothing is ever deleted through one
                link.unlink(missing_ok=True)
            git("worktree", "remove", "--force", str(folder))
            shutil.rmtree(top, ignore_errors=True)

    def _link_in(self, folder: pathlib.Path, links: List[pathlib.Path]) -> None:
        def link(name: pathlib.Path, real: pathlib.Path) -> None:
            if name.parent.is_dir() and not os.path.lexists(name):
                try:
                    name.symlink_to(real)
                except OSError as e:                        # Windows allows links only in its developer mode
                    raise ClaimError(f"This computer doesn't allow links, and the clean copy needs them ({e}). On Windows, turn on Developer Mode.") from None
                links.append(name)
        records = self.root / ".devsquad"
        records.mkdir(exist_ok=True)
        if (folder / ".devsquad").is_dir():                 # some projects share a part of it
            shutil.rmtree(folder / ".devsquad")
        link(folder / ".devsquad", records)
        for where, dirs, files in os.walk(self.root):
            here = folder / os.path.relpath(where, self.root)
            for name in [d for d in dirs if d in DEPENDENCIES] + [f for f in files if is_env_file(f)]:
                link(here / name, pathlib.Path(where) / name)
            dirs[:] = [d for d in dirs if d not in SKIP and d not in DEPENDENCIES]

    def editing(self, card: Dict[str, Any]) -> bool:
        return bool(self.claims.refs.git("status", "--porcelain", "--", card["file"], card["test_file"]).stdout.strip())

    def work(self, run: Callable[[pathlib.Path, Dict[str, Any]], Any], agree: Callable[[Dict[str, Any], Any, Dict[str, Any]], bool], say: Callable[[str], None]) -> bool:
        """Takes one card, runs the agents on it in a clean copy and hands in the result. True only if work was pushed."""
        self.join()
        mine: List[str] = []
        got = self.take_next(skip=lambda card: self.editing(card) and not mine.append(card["file"]))
        for file in mine:
            say(f"Left a card for others, because you're editing {file}.")
        if not got:
            say("No card is free right now.")
            return False
        card, claim = got
        say(f"Took '{card['title']}' ({card['file']}).")
        branch, shipper = f"swarm/{card['id']}-{claim.token[:4]}", Shipper(self.root)
        try:
            # The copy is made after the claim, so everything that was merged before this card's files were free is in it
            with self.clean_copy() as (folder, start), self.claims.kept(claim):
                problem = next(filter(None, (not_a_plain_file(folder, card[k]) for k in ("file", "test_file"))), "")
                job = {**card, "test_file": beside(folder, card["test_file"], card["id"][-6:])}
                task = None if problem else run(folder, job)
            problem, fair = self._problem(task, job) if task else (problem, True)
            if problem:
                say(f"Not proven, so nothing was pushed: {problem}" if task else f"Nobody can work on this card: {problem}")
                self.put_back(card, claim, problem, tried=fair)
                return False
            # The person gets as long as a claim lasts. A later yes still counts if nobody took the card meanwhile
            self.claims.renew(claim)
            task.git_branch = branch
            if not agree(card, task, shipper.preview(task)):
                self.put_back(card, claim, tried=False)
                say("Nothing was pushed, and the card is free again.")
                return False
            shipped = shipper.ship(task, confirm=True, start=start, push=lambda name, commit: self.claims.to_review(claim, name, commit))
        except Lost as e:
            say(f"{e} Nothing was pushed: this work stays on this computer.")
            return False
        except (ClaimError, ShipError) as e:
            try:
                self.put_back(card, claim, tried=False)
                then = "The card is free again."
            except ClaimError:
                then = "The card frees itself when its time runs out."
            raise ClaimError(f"Nothing was pushed. {e} {then}") from None
        except BaseException as e:                          # a crash or Ctrl+C: don't keep others waiting for the time limit
            with contextlib.suppress(ClaimError):
                self.put_back(card, claim, f"the run stopped: {e or type(e).__name__}", tried=isinstance(e, Exception))
            raise
        say(f"Pushed {shipped['branch']}." + (f" Pull request: {shipped['pr_url']}" if shipped["pr_url"] else ""))
        return True

    @staticmethod
    def _problem(task: Any, job: Dict[str, Any]) -> Tuple[str, bool]:
        """Why this work can't be handed in, or "", and whether that says something about the card."""
        others = sorted({d.file_path for d in task.diffs} - {job["file"], job["test_file"]})
        if others:
            return f"the run changed files that aren't this card's: {plain(', '.join(others), 150)}", True
        if task.status == "tested_green":
            return "", True
        tdd = task.tdd or {}
        # Tests that were broken before, or a test program that is missing here, would stop any card
        fair = not tdd.get("already_red") and all((tdd.get(k) or {}).get("exit_code") not in (126, 127) for k in ("red", "green"))
        return plain(tdd.get("verdict") or f"the run ended as {task.status}", 200), fair
