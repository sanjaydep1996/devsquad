# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Staging Deck: manages task proposals, verified diffs, review status, and atomic workspace apply."""

import json
import pathlib
import re
import shutil
import time
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Dict, List, Optional
from .diff import DiffEngine, FileDiff
from .notifications import notify_event
from .runner import TestRunResult
from .safe_io import write_text

SCHEMA_VERSION = 1   # of manifest.json; fields this version doesn't know are ignored, so newer files still load


@dataclass
class StagedTask:
    task_id: str
    goal: str
    status: str  # "staged", "tested_green", "tested_red", "unproven", "applied", "rejected", "failed"
    created_at: float
    diffs: List[FileDiff] = field(default_factory=list)
    test_result: Optional[TestRunResult] = None
    git_branch: Optional[str] = None
    artifacts: Dict[str, str] = field(default_factory=dict)
    relay_logs: List[str] = field(default_factory=list)
    tdd: Dict[str, Any] = field(default_factory=dict)      # red and green test evidence (proven TDD)
    review: Dict[str, Any] = field(default_factory=dict)   # fresh-eyes review, pattern review and contract checks
    applied_files: List[Dict[str, Any]] = field(default_factory=list)   # what apply wrote: path, and if it existed before
    ai: Dict[str, str] = field(default_factory=dict)       # who wrote it: provider, model, and a note when that needs one


def is_proven(task: StagedTask) -> bool:
    """Proven means the test failed before the change and the whole suite passed after it (status
    tested_green, or applied from tested_green). A passing suite on its own proves nothing: the test may
    never have failed, or no tests ran. A task that was never tested isn't proven either."""
    if task.status == "tested_green":
        return True
    return task.status == "applied" and (task.tdd or {}).get("applied_from") == "tested_green"


def unfinished(task: StagedTask) -> bool:
    """The run is still going on, or it was cut off: its changes, its test result and its verdict are saved only at its end."""
    return not (task.diffs or task.test_result or (task.tdd or {}).get("verdict"))


# Statuses that need force=True to apply: there's no evidence the change works, or evidence that it doesn't
NEEDS_FORCE = {
    "unproven": "this change's test never failed, or no tests ran after it, so nothing proves the change works",
    "tested_red": "the test suite still fails with this change",
}


def _known(cls, data: Dict[str, Any]) -> Dict[str, Any]:
    """Only the fields this version has, so a task saved by a newer DevSquad still loads."""
    return {f.name: data[f.name] for f in fields(cls) if f.name in data}


def _plain(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


class StagingDeck:
    """Manages proposed workspace mutations before they touch the real repository."""

    def __init__(self, root: Optional[pathlib.Path] = None):
        self.root = (root or pathlib.Path.cwd()).resolve()
        self.staging_dir = (self.root / ".devsquad" / "staging").resolve()
        self.staging_dir.mkdir(parents=True, exist_ok=True)

    def _sanitize_id(self, task_id: str) -> str:
        cleaned = re.sub(r"[^a-zA-Z0-9_\-]", "", task_id)
        if not cleaned:
            raise ValueError(f"Invalid task ID: {task_id}")
        target = (self.staging_dir / cleaned).resolve()
        if not target.is_relative_to(self.staging_dir):
            raise ValueError(f"Directory traversal detected in task ID: {task_id}")
        return cleaned

    def create_task(self, task_id: str, goal: str, ai: Optional[Dict[str, str]] = None) -> StagedTask:
        """Initializes a new staged task entry."""
        tid = self._sanitize_id(task_id)
        task = StagedTask(
            task_id=tid,
            goal=goal,
            status="staged",
            created_at=time.time(),
            ai=ai or {},
        )
        self.save_task(task)
        return task

    def save_task(self, task: StagedTask):
        """Persists task state to .devsquad/staging/<task_id>/manifest.json."""
        tid = self._sanitize_id(task.task_id)
        task_dir = self.staging_dir / tid
        task_dir.mkdir(parents=True, exist_ok=True)

        manifest = task_dir / "manifest.json"
        data = {"schema_version": SCHEMA_VERSION, **asdict(task)}
        write_text(manifest, json.dumps(data, indent=2))

        # Save individual diff files for easy inspection
        diffs_dir = task_dir / "diffs"
        diffs_dir.mkdir(parents=True, exist_ok=True)
        for d in task.diffs:
            safe_name = d.file_path.replace("/", "__") + ".patch"
            (diffs_dir / safe_name).write_text(d.patch_text, encoding="utf-8")

    def load_task(self, task_id: str) -> Optional[StagedTask]:
        """Loads a task by ID. A missing or damaged task is None; `unreadable` lists the damaged ones."""
        try:
            tid = self._sanitize_id(task_id)
        except ValueError:
            return None
        manifest = self.staging_dir / tid / "manifest.json"
        if not manifest.exists():
            return None

        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            test_res = data.get("test_result")
            return StagedTask(
                task_id=data["task_id"],
                goal=data["goal"],
                status=data["status"],
                created_at=data["created_at"],
                diffs=[FileDiff(**_known(FileDiff, d)) for d in data.get("diffs") or []],
                test_result=TestRunResult(**_known(TestRunResult, test_res)) if test_res else None,
                git_branch=data.get("git_branch"),
                artifacts=data.get("artifacts") or {},
                relay_logs=data.get("relay_logs") or [],
                tdd=data.get("tdd") or {},
                review=data.get("review") or {},
                applied_files=data.get("applied_files") or [],
                ai=data.get("ai") or {},
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def unreadable(self) -> List[str]:
        """Tasks whose manifest is damaged. They're skipped everywhere else, never deleted."""
        return [p.name for p in sorted(self.staging_dir.iterdir())
                if (p / "manifest.json").exists() and self.load_task(p.name) is None] if self.staging_dir.exists() else []

    def list_tasks(self) -> List[StagedTask]:
        """Returns all staged tasks sorted by creation date."""
        tasks = []
        if not self.staging_dir.exists():
            return []

        for p in sorted(self.staging_dir.iterdir(), reverse=True):
            if p.is_dir() and (p / "manifest.json").exists():
                t = self.load_task(p.name)
                if t:
                    tasks.append(t)
        return tasks

    def apply_task(self, task_id: str, force: bool = False) -> List[str]:
        """Applies all staged file changes to the real repository.

        A change that isn't proven (its test never failed, or no tests ran) or whose suite still fails is
        refused unless you force it."""
        task = self.load_task(task_id)
        if not task:
            raise ValueError(f"Task {task_id} not found in Staging Deck.")
        if task.status == "applied":
            raise ValueError("Not applied: this task is already applied.")
        if task.status == "failed":
            raise ValueError("Not applied: this run failed before it finished, so there's no change to apply.")
        if unfinished(task):
            raise ValueError("Not applied: this run hasn't finished, so there's no change to apply.")
        # A change that was rolled back is as proven, or not, as it was before it was applied
        evidence = (task.tdd or {}).get("applied_from", task.status) if task.status == "rejected" else task.status
        if evidence in NEEDS_FORCE and not force:
            raise ValueError(f"Not applied: {NEEDS_FORCE[evidence]}. "
                             "Look at it and apply it on purpose if you still want it.")
        # Force is for unproven changes. It never replaces work done in these files since the run started.
        stale = [d.file_path for d in task.diffs if not self._as_the_run_saw_it(d)]
        if stale:
            raise ValueError(f"Not applied: {', '.join(stale)} changed since this run started, and applying would "
                             "overwrite that. Run the task again on the current code.")
        applied_from = evidence

        results = []
        applied = []  # (file_path, existed_before) for each file written so far
        for d in task.diffs:
            existed = (self.root / d.file_path).exists()
            try:
                ok, msg = DiffEngine.apply_file_change(
                    self.root,
                    d.file_path,
                    d.modified_content,
                    backup=True,
                )
            except OSError as e:   # its folder or backup can't be written
                ok, msg = False, f"Failed applying changes to {d.file_path}: {e}"
            results.append(msg)
            if not ok:
                for diff, (_, before) in zip(task.diffs, applied):
                    self._put_back(diff, before)
                raise RuntimeError(f"Failed applying staged changes, nothing was kept: {msg}")
            applied.append((d.file_path, existed))

        task.status = "applied"
        task.applied_files = [{"path": path, "existed": existed} for path, existed in applied]
        task.tdd = {**(task.tdd or {}), "applied_from": applied_from}   # so "proven" survives the apply
        self.save_task(task)
        notify_event(self.root, "review_approved", f"Applied {task.task_id}", task.goal[:200])
        return results

    def _current(self, rel: str) -> Optional[str]:
        """The file's text today, None if there's no such file. An unreadable file never matches anything."""
        target = self.root / rel
        if not target.exists():
            return None
        try:
            return _plain(target.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return "\0unreadable"

    def _as_the_run_saw_it(self, d: FileDiff) -> bool:
        now = self._current(d.file_path)
        return now == _plain(d.original_content) if now is not None else (d.is_new or not d.original_content)

    def _put_back(self, d: FileDiff, existed: bool) -> str:
        """Returns one file to what it was before the apply."""
        target = (self.root / d.file_path).resolve()
        backup = target.with_suffix(target.suffix + ".devsquad.bak")
        if not existed:
            target.unlink(missing_ok=True)
            return f"Deleted {d.file_path} (this change created it)"
        try:
            same = _plain(backup.read_text(encoding="utf-8")) == _plain(d.original_content)
        except (OSError, UnicodeDecodeError):
            same = False
        if same:   # the backup keeps the exact bytes, such as Windows line endings
            shutil.copyfile(backup, target)
            backup.unlink()
        else:      # a later change to the same file took the backup's place; the task has the text
            target.write_text(d.original_content, encoding="utf-8")
        return f"Restored {d.file_path}"

    def rollback_task(self, task_id: str) -> List[str]:
        """Undoes an applied task: its files go back to what they were, and files it created are deleted.

        Nothing is undone if any of its files was edited since, so newer work is never lost."""
        task = self.load_task(task_id)
        if not task:
            raise ValueError(f"Task {task_id} not found in Staging Deck.")
        if task.status != "applied":
            raise ValueError(f"Task {task_id} isn't applied (it's {task.status.replace('_', ' ')}), so there's nothing to undo.")

        # Tasks applied before this was recorded: a new file is one that had no content
        existed = {f["path"]: f["existed"] for f in task.applied_files}
        todo, edited = [], []
        for d in task.diffs:
            before, now = existed.get(d.file_path, not d.is_new), self._current(d.file_path)
            if now == (_plain(d.original_content) if before else None):
                continue   # already as it was
            (todo if now == _plain(d.modified_content) else edited).append((d, before))
        if edited:
            raise ValueError(f"Nothing was undone: {', '.join(d.file_path for d, _ in edited)} changed after this task was "
                             "applied, and undoing would lose that. Undo newer tasks first, or change the file by hand.")

        results = [self._put_back(d, before) for d, before in todo]
        task.status = "rejected"
        self.save_task(task)
        return results or ["Every file was already as it was before the apply."]
