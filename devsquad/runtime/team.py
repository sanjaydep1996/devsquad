# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Several DevSquads on one project: a shared board on the project's git server, and one card at a time for each.

A card names the file it changes. Whoever takes a card holds that file and its test until the work is handed in
and someone calls it done, so two DevSquads never change the same file. Only proven work is pushed, on its own
branch, and nothing is merged here.
"""

import contextlib
import pathlib
import re
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..core.claims import CARD_ID, ROOT, Claim, ClaimError, Claims, Lost, Taken, card_ref, clean_files, file_ref, plain, test_for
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
        """Every card, oldest first, with its state: free, working, review, waiting (its file is busy), stuck or unreadable."""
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
                holders = [(ref, entries.get(ref)) for ref in (card_ref(card["id"]), file_ref(card["file"]), file_ref(card["test_file"]))]
                held = next((h for _, h in holders if h and not self.claims.ran_out(h)), None)
                if held and held.get("card") == card["id"]:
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
        if not CARD_ID.fullmatch(card_id) or not card["title"]:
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
            claim.sha, claim.lost = "", True

    def done(self, card_id: str) -> None:
        """The work is merged or not wanted any more: the card goes, and its files are free."""
        name = f"{ROOT}cards/{card_id}"
        sha = self.claims.refs.all().get(name) if CARD_ID.fullmatch(card_id) else None
        if not sha:
            raise ClaimError(f"There's no card called {plain(card_id)}. `devsquad swarm status` lists them.")
        self.claims.finish(card_id, also=[(name, None, sha)])

    # ----- one card, from start to finish -----
    def ready(self) -> None:
        """Work starts from what everybody has. Raises if this copy is older, or holds commits nobody has seen."""
        git = self.claims.refs.git
        if git("rev-parse", "--verify", "-q", "@{u}").returncode != 0:
            raise ClaimError("This branch isn't connected to the shared project. Switch to its main branch first.")
        fetched = git("fetch", "-q", "origin")
        if fetched.returncode != 0:
            raise ClaimError(f"The project's git server can't be reached: {self.claims.refs.why(fetched)}")
        behind, ahead = (git("rev-list", "--count", span).stdout.strip() for span in ("HEAD..@{u}", "@{u}..HEAD"))
        if behind != "0":
            raise ClaimError("Your copy is older than the shared project. Run `git pull` first.")
        if ahead != "0":
            raise ClaimError("You have commits that you haven't pushed. They would be sent along with the work, so push them or move them to another branch first.")

    def editing(self, card: Dict[str, Any]) -> bool:
        return bool(self.claims.refs.git("status", "--porcelain", "--", card["file"], card["test_file"]).stdout.strip())

    def work(self, run: Callable[[Dict[str, Any]], Any], agree: Callable[[Dict[str, Any], Any, Dict[str, Any]], bool], say: Callable[[str], None]) -> bool:
        """Takes one card, runs the agents on it and hands in the result. True only if work was pushed."""
        self.ready()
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
            with self.claims.kept(claim):                   # renewed only while agents and person are busy, never while handing in
                task = run(card)
                task.git_branch, proven = branch, task.status == "tested_green"
                yes = proven and agree(card, task, shipper.preview(task))
            if not proven:
                note = (task.tdd or {}).get("verdict") or f"the run ended as {task.status}"
                say(f"Not proven, so nothing was pushed: {plain(note, 200)}")
                self.put_back(card, claim, note)
                return False
            if not yes:
                self.put_back(card, claim, tried=False)
                say("Nothing was pushed, and the card is free again.")
                return False
            self.claims.renew(claim)                        # the last look: is it surely still ours?
        except Lost as e:
            say(f"{e} Nothing was pushed: this work stays on this computer.")
            return False
        except ClaimError as e:
            raise ClaimError(f"Nothing was pushed. {e} The card frees itself when its time runs out.") from None
        except BaseException as e:                          # a crash or Ctrl+C: don't keep others waiting for the time limit
            with contextlib.suppress(ClaimError):
                self.put_back(card, claim, f"the run stopped: {e or type(e).__name__}", tried=isinstance(e, Exception))
            raise
        try:
            shipped = shipper.ship(task, confirm=True)
        except ShipError as e:
            self.put_back(card, claim, str(e), tried=False)
            raise ClaimError(f"The work couldn't be pushed, and the card is free again. {e}") from None
        try:
            self.claims.to_review(claim, shipped["branch"])
        except ClaimError as e:
            raise ClaimError(f"The work was pushed as {shipped['branch']}, but the shared board couldn't be told, so someone else may take the card again. {e}") from None
        say(f"Pushed {shipped['branch']}." + (f" Pull request: {shipped['pr_url']}" if shipped["pr_url"] else ""))
        return True
