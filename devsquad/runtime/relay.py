# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Autonomous Relay Engine: orchestrates the multi-agent pipeline with closed-loop auto-healing."""

import functools
import pathlib
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional
from ..agents.personas import AlphaCoder, ApexLead, DeltaDevOps, GammaQA
from ..core.claims import beside
from ..core.context import RepoContextEngine
from ..core.diff import DiffEngine, FileDiff
from ..core.runner import NOT_RUN, SandboxRunner, TestRunResult, green, ran_nothing  # noqa: F401  (NOT_RUN: re-exported for older imports)
from ..core.flight_recorder import FlightRecorder
from ..core.knowledge import KnowledgeBase
from ..core.sandbox import Sandbox
from ..core.fixer import suspects
from ..core.workspace import Workspace
from ..core.code_review import CodeReviewer
from ..core.fresh_review import FreshReviewer
from ..core.notifications import notify_event
from ..core.staging import StagedTask, StagingDeck
from ..core.uae_data_guard import scan_diffs
from ..llm.base import BaseProvider


def focused_command(command: List[str], test_file: str) -> List[str]:
    """The test command narrowed to the new test file, so 'it fails' means the new test fails."""
    cmd = [c for c in command if c != "-v"]
    if "pytest" in [pathlib.Path(c).name for c in cmd]:
        return cmd + [test_file]
    if "unittest" in cmd and "/" not in test_file:
        base = cmd[:cmd.index("unittest") + 1]
        return base + ["discover", "-s", ".", "-p", pathlib.Path(test_file).name]
    return list(command)


def red_outcome(result: TestRunResult) -> str:
    """'failed' (good: the test is red), 'passed', or 'not_run' (blocked, timed out, nothing collected)."""
    if ran_nothing(result):
        return "not_run"
    return "passed" if result.passed else "failed"


def evidence(result: TestRunResult) -> Dict[str, Any]:
    out = result.output or ""
    keep = [l.strip() for l in out.splitlines() if any(k in l for k in ("Error", "error:", "assert", "FAIL", "cannot import", "Traceback", "expected"))]
    summary = "\n".join(keep[:8]) or "\n".join(out.strip().splitlines()[-8:])
    return {"command": result.command, "passed": result.passed, "exit_code": result.exit_code, "seconds": result.duration_s,
            "summary": summary[:1500], "output_tail": out[-2500:]}


_TURNS: Dict[pathlib.Path, threading.Lock] = {}
_AT_WORK: Dict[pathlib.Path, BaseProvider] = {}     # the AI of each run that is going on in this process, whichever relay runs it
_TURNS_GUARD = threading.Lock()


def _one_at_a_time(run):
    """One run at a time in a project: each copies the project and shares one local model, so runs side by side
    only slow each other down. A run that dies is marked failed instead of staying "staged" with nothing in it."""
    @functools.wraps(run)
    def wrapper(self, *args, **kwargs):
        with _TURNS_GUARD:
            turn = _TURNS.setdefault(self.root, threading.Lock())
        if not turn.acquire(blocking=False):
            self.event_cb("System", "QUEUED", {"message": "Another run is using this project. This one starts when it finishes."})
            turn.acquire()
        self._open_task, self._let_go = None, lambda: None
        try:
            self._use(self.choose() if self.choose else self.provider)
            _AT_WORK[self.root] = self.provider
            return run(self, *args, **kwargs)
        except BaseException as e:
            task = self._open_task
            if task is not None:
                why = "it was stopped" if isinstance(e, KeyboardInterrupt) else str(e) or type(e).__name__
                task.status, task.tdd = "failed", {**(task.tdd or {}), "verdict": f"The run failed before it finished: {why}"}
                self._log(task, "System", "RUN_FAILED", task.tdd["verdict"])
                self.staging.save_task(task)
            raise
        finally:
            self._open_task = None
            _AT_WORK.pop(self.root, None)
            self._let_go()      # only now, when the outcome is saved: a run that nobody holds and that has none was stopped
            turn.release()
    return wrapper


class AutonomousRelay:
    """Executes end-to-end engineering tasks across specialized agent personas."""

    def __init__(
        self,
        provider: BaseProvider,
        root: Optional[pathlib.Path] = None,
        event_callback: Optional[Callable[[str, str, Dict], None]] = None,
        max_heal_retries: int = 3,
        test_command: Optional[List[str]] = None,
        choose: Optional[Callable[[], BaseProvider]] = None,
    ):
        """`choose` picks the AI again at the start of every run. Without it, every run uses `provider`."""
        self.root = (root or pathlib.Path.cwd()).resolve()
        self.provider, self.choose = provider, choose
        self.event_cb = event_callback or (lambda agent, event, data: None)
        self.max_heal_retries = max_heal_retries
        self.test_command = test_command

        self.context_engine = RepoContextEngine(self.root)
        self.staging = StagingDeck(self.root)
        self.runner = SandboxRunner(self.root)

        self.apex = ApexLead(provider)
        self.alpha = AlphaCoder(provider)
        self.gamma = GammaQA(provider)
        self.delta = DeltaDevOps(provider)
        self.recorder = FlightRecorder(self.root)

    def current(self) -> BaseProvider:
        """The AI as of now: the one of the run that is going on, also when that's a bug fixer's or another repo's, because a run keeps the one it began with.
        Otherwise it's chosen again. Ollama may have been started, stopped or given a model since the last run."""
        at_work = dict(_AT_WORK)
        return at_work.get(self.root) or next(iter(at_work.values()), None) or (self.choose() if self.choose else self.provider)

    def _use(self, provider: BaseProvider) -> None:
        self.provider = provider
        for agent in (self.apex, self.alpha, self.gamma, self.delta):
            agent.provider = provider

    def _begin(self, tid: str, goal: str) -> StagedTask:
        self._let_go = self.recorder.hold(tid)      # before there's a record of it
        ai = {key: str(getattr(self.provider, name, "")) for key, name in (("provider", "provider_name"), ("model", "model"), ("note", "note"))}
        self._open_task = self.staging.create_task(tid, goal, ai=ai)
        return self._open_task

    def _log(self, task: StagedTask, agent: str, event: str, message: str, data: Optional[Dict] = None):
        payload = data or {}
        entry = f"[{time.strftime('%H:%M:%S')}] [{agent}] {event}: {message}"
        task.relay_logs.append(entry)
        # The flight recorder keeps every stage, so a run can be replayed and a failure explained
        try:
            self.recorder.record_event(
                session_id=task.task_id,
                step=len(task.relay_logs),
                agent=agent,
                action=event,
                status="error" if event.endswith("_RED") or "FAIL" in event else "ok",
                payload={"message": message, "goal": task.goal},
                diff=str(payload.get("diff", ""))[:20000],
                file_path=payload.get("file_path"),
            )
        except OSError:
            pass   # a full disk mustn't stop the run
        self.event_cb(agent, event, {"message": message, "task_id": task.task_id, "goal": task.goal, **payload})

    def _say_env_hidden(self, task: StagedTask, box: Sandbox) -> None:
        if box.hidden_env:
            self._log(task, "System", "ENV_HIDDEN", f"The copy has placeholders instead of the secret values in {', '.join(box.hidden_env)}. "
                      "If your tests need the real ones, set DEVSQUAD_REAL_ENV=1.")

    def _say_locked(self, task: StagedTask, box: Sandbox) -> None:
        """What the lock on test runs does on this computer, in plain words."""
        said = {"private": "They can write only in the copy, and reach nobody outside this run.", "none": "They can write only in the copy, and can't open connections, not even to a server of their own.",
                "local": "They can write only in the copy, and connect only to programs on this computer.", "open": "They can write only in the copy. The network is open, because DEVSQUAD_TEST_NETWORK=1."}
        if box.lock.kind:
            self._log(task, "System", "LOCKED", f"Test runs are locked in. {said[box.lock.network]}")
        else:
            self._log(task, "System", "NOT_LOCKED", "This computer can't lock test runs in, so a generated test can change your files and use the network like any program you start.")

    def _say_if_lock_was_hit(self, task: StagedTask, *results: TestRunResult) -> None:
        if any(r.hit_lock for r in results):
            self._log(task, "System", "LOCK_HIT", "A test may have tried to write outside the copy or to open a connection. Both are refused. "
                      "If your tests need it, set DEVSQUAD_TEST_WRITES=/a/folder or DEVSQUAD_TEST_NETWORK=1.")

    def _distrust_if_dependencies_changed(self, task: StagedTask, tdd: Dict[str, Any], changed: List[str]) -> bool:
        """A run during which real installed packages changed isn't proven: the next run may behave differently."""
        if not changed:
            return False
        names = ", ".join(changed[:3]) + (f" and {len(changed) - 3} more" if len(changed) > 3 else "")
        task.status = "unproven"
        tdd["verdict"] = (f"Your real installed packages changed while this ran, so the result can't be trusted: {names}. "
                          "A generated test did it, unless you installed something meanwhile. Check them, or reinstall your packages.")
        self._log(task, "Gamma", "DEPENDENCIES_CHANGED", tdd["verdict"])
        return True

    def _read(self, rel: str) -> str:
        try:
            return (self.root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return ""

    def after_tests(self, task: StagedTask) -> None:
        """Reviews that run once the tests are done: Gamma's pattern rules and a fresh-eyes reviewer."""
        patch = "\n".join(d.patch_text for d in task.diffs)
        patterns = CodeReviewer(self.root).review_text(patch, f"the staged run {task.task_id}", f"staged:{task.task_id}")
        task.review["patterns"] = patterns
        self._log(task, "Gamma", "PATTERN_REVIEW", patterns["summary"])
        self._log(task, "Apex", "FRESH_REVIEW", "Reviewing the diff with fresh eyes (goal and diff only)...")
        fresh = FreshReviewer(self.provider).review(task.goal, task.diffs)
        task.review["fresh"] = fresh
        if fresh["verdict"] in ("pass", "concerns"):
            msg = "No problems found." if fresh["verdict"] == "pass" else "; ".join(f"{f['severity']}: {f['message']}" for f in fresh["findings"][:3])
        else:
            msg = fresh.get("note", "")
        self._log(task, "Apex", "FRESH_REVIEW_DONE", msg)
        # Contract drift: would this change break an API call the frontend makes?
        try:
            ws = Workspace(self.root)
            name = next((r.name for r in ws.repos() if r.path == self.root), self.root.name)
            out = ws.contract_drift({name: {d.file_path: d.modified_content for d in task.diffs if not d.is_deleted}})
        except (OSError, ValueError) as e:
            out = {"breaking": [], "summary": f"The contract check couldn't run: {e}", "check": {"endpoints": 0, "calls": 0}}
        if out["check"]["endpoints"] or out["check"]["calls"] or out["breaking"]:
            task.review["contracts"] = out
            self._log(task, "Gamma", "CONTRACT_DRIFT" if out["breaking"] else "CONTRACTS_OK", out["summary"])
        # UAE personal data: Emirates IDs, IBANs, mobiles and TRNs the change would add (masked, never the value)
        uae = scan_diffs(task.diffs)
        if uae["findings"]:
            task.review["uae_data"] = uae
            self._log(task, "Gamma", "UAE_DATA", uae["summary"])

    def stage(self, task: StagedTask) -> StagedTask:
        """Saves a finished run to the Review Desk and sends the alert the person set up, if any."""
        self.staging.save_task(task)
        if task.status == "tested_red":
            notify_event(self.root, "ci_broken", f"Tests failed: {task.goal[:80]}",
                         f"{task.task_id} is on the Review Desk; the suite still fails.")
        else:
            notify_event(self.root, "task_staged", f"Ready for review: {task.goal[:80]}",
                         f"{task.task_id} ({task.status.replace('_', ' ')}) is on the Review Desk.")
        return task

    @_one_at_a_time
    def fix_failing(self, command: Optional[List[str]] = None, task_id: Optional[str] = None) -> StagedTask:
        """Fix my failing test: runs the tests, finds the code the failure points at, and fixes that code
        (never the tests) until the suite passes. The original failure is the red evidence."""
        meta = self.context_engine.analyze()
        cmd = list(command or self.test_command or (meta.test_runners[0].command if meta.test_runners else ["python3", "-m", "unittest", "discover"]))
        with Sandbox(self.root) as box:
            red = box.run(cmd)
            if red.exit_code == 126:
                raise ValueError(red.output)
            if red_outcome(red) == "not_run" and red.exit_code in (0, 5):       # 5: Python's tools, when they found none
                raise ValueError("No test ran, so there's nothing to fix. The project has no tests yet, or every one of them is skipped. "
                                 "Write a test that shows what's broken, then try again.")
            if red_outcome(red) == "not_run":
                raise ValueError("The tests couldn't run: " + (red.failure_summary or red.output)[:300])
            if red.passed:
                raise ValueError("The tests already pass, so there's nothing to fix.")
            files = suspects(box.path, red.output)
            if not files:
                raise ValueError("Couldn't tell which code file the failure comes from. Run the task with the file named instead.")
            first = next((l.strip() for l in red.output.splitlines() if "Error" in l or "assert" in l.lower()), "the failing tests")
            goal = f"Fix failing tests: {first[:120]}"
            tid = task_id or f"task-{uuid.uuid4().hex[:8]}"
            task = self._begin(tid, goal)
            target = files[0]
            original = self._read(target)
            self._log(task, "Gamma", "RED_PROVEN", f"The tests fail today ({' '.join(cmd)}): {first[:160]}")
            self._log(task, "Apex", "DIAGNOSIS", f"The failure points at {target}" + (f" (also {', '.join(files[1:3])})" if len(files) > 1 else "") + ". Tests are left as they are.")
            code, result, heals = original, red, 0
            # Stop once the suite exits 0: if no tests ran, healing can't help, and the verdict below says so
            while not result.passed and heals < self.max_heal_retries:
                heals += 1
                self._log(task, "Alpha", "HEALING", f"Fixing {target} (attempt {heals}/{self.max_heal_retries})...")
                code = self.alpha.auto_heal(target, code, (result.failure_summary or "") + "\n" + result.output[-2500:])
                box.write(target, code)
                result = box.run(cmd)
                self._log(task, "Gamma", "REVERIFYING", "All tests pass." if green(result) else
                          (f"No tests ran after fix #{heals}." if result.passed else f"Still failing after fix #{heals}."))
            changed = box.changed_dependencies()
            self._say_env_hidden(task, box)
            self._say_locked(task, box)
            self._say_if_lock_was_hit(task, red, result)
        task.artifacts[target] = code
        task.diffs = [DiffEngine.create_diff(target, original, code)]
        task.test_result = result
        if green(result):
            verdict, task.status = "Proven: the suite failed before the fix and passes after it.", "tested_green"
        elif result.passed:   # exit code 0, but not a single test ran: that's no evidence
            verdict, task.status = "After the fixes no tests ran at all, so nothing shows the fix works.", "unproven"
        else:
            verdict, task.status = "The suite still fails after the fixes.", "tested_red"
        # "proven" is about the red run: the failure was real before any fix
        task.tdd = {"red": evidence(red), "green": evidence(result), "proven": True, "rewrites": 0, "heals": heals,
                    "red_command": " ".join(cmd), "green_command": " ".join(cmd), "verdict": verdict}
        self._distrust_if_dependencies_changed(task, task.tdd, changed)
        self.after_tests(task)
        git_meta = self.delta.prepare_git_metadata(goal, [target])
        task.git_branch = git_meta.get("branch", f"fix/{tid}")
        task.artifacts["COMMIT_MSG"] = git_meta.get("commit_message", f"fix: {goal}")
        self._log(task, "Delta", "STAGED", "Ready for review at the Review Desk.")
        return self.stage(task)

    @_one_at_a_time
    def run_task(
        self,
        goal: str,
        target_file: Optional[str] = None,
        test_file: Optional[str] = None,
        task_id: Optional[str] = None,
        reference: str = "",
    ) -> StagedTask:
        """Executes the full relay: Spec -> Code -> Test -> Auto-Heal -> Git metadata -> Staging.

        `reference` is the text of any files the person attached; the architect plans from it.
        """
        tid = task_id or f"task-{uuid.uuid4().hex[:8]}"
        task = self._begin(tid, goal)

        # 1. Repo Context Analysis
        self._log(task, "System", "ANALYSIS", f"Analyzing repository context at {self.root.name}...")
        meta = self.context_engine.analyze()
        tree = self.context_engine.get_file_tree(max_files=60)
        rules = self.context_engine.read_rules_context()

        # Target defaults
        # npm runs the tests in JavaScript, so where it comes first the new file is JavaScript too, also beside a script in Python
        npm_first = bool(meta.test_runners) and meta.test_runners[0].name == "npm-test" and not {"javascript", "typescript"}.isdisjoint(meta.languages)
        python = "python" in meta.languages and not npm_first
        t_file = target_file or ("src/feature.py" if python else "src/feature.js")
        t_test = test_file or ("tests/test_feature.py" if python else "tests/feature.test.js")

        # Each agent looks up its field guides for this task and decides from them, naming the guide
        kb = KnowledgeBase(self.root)
        briefs = {a: kb.brief(a, goal) for a in ("apex", "alpha_be", "gamma_qa", "delta_devops")}
        task.artifacts["decisions.md"] = "# Decisions from the field guides\n\n" + "\n".join(
            f"- **{d['owner']}** ({d['source']}): {d['decision']}" for a in briefs for d in kb.decide(a, goal)) + "\n"
        names = {"apex": "Apex", "alpha_be": "Alpha", "gamma_qa": "Gamma", "delta_devops": "Delta"}
        for a, entries in briefs.items():
            if entries:
                self._log(task, names[a], "DRAWING_ON", "; ".join(f"{e.field}: {e.title}" for e in entries))

        # 2. Stage 1: Apex Architect
        self._log(task, "Apex", "PLANNING", f"Creating architecture specification for '{goal}'...")
        context_str = f"Languages: {', '.join(meta.languages)}\nFiles:\n{tree}"
        if reference:
            context_str += f"\n\n{reference}"
            self._log(task, "Apex", "READING", "Reading the attached reference files...")
        spec = self.apex.plan(goal, context_str, (rules + "\n\n" + kb.as_prompt(briefs["apex"])).strip())
        task.artifacts["spec.md"] = spec
        self._log(task, "Apex", "SPEC_READY", f"Architecture specification drafted ({len(spec.splitlines())} lines).")

        # 3. Proven TDD: Gamma writes the test first, and it has to fail before any code is written
        existing_code = self._read(t_file)
        older, t_test = t_test, beside(self.root, t_test)
        if t_test != older:
            self._log(task, "Gamma", "TESTS_KEPT", f"{older} already has tests. They stay as they are, and the new one goes into {t_test}.")
        existing_test = self._read(t_test)
        test_cmd = self.test_command or (meta.test_runners[0].command if meta.test_runners else ["python3", "-m", "unittest", "discover"])
        red_cmd = focused_command(test_cmd, t_test)
        gamma_spec = (spec + "\n\n" + kb.as_prompt(briefs["gamma_qa"])).strip()
        self._log(task, "Gamma", "TEST_DESIGN", f"Writing the test first, in {t_test}, before any code exists...")
        test_code = self.gamma.write_failing_tests(goal, gamma_spec, existing_code, t_file, t_test)
        tdd: Dict[str, Any] = {"red_command": " ".join(red_cmd), "green_command": " ".join(test_cmd), "rewrites": 0, "heals": 0}

        with Sandbox(self.root) as box:
            self._say_env_hidden(task, box)
            self._say_locked(task, box)
            box.write(t_test, test_code)
            self._log(task, "Gamma", "RED_CHECK", f"Running the new test against today's code: it must fail. ({tdd['red_command']})")
            red = box.run(red_cmd)
            if red_outcome(red) == "passed":
                tdd["rewrites"] = 1
                self._log(task, "Gamma", "TEST_NOT_RED", "The test passed before any code was written, so it doesn't test the goal yet. Rewriting it...")
                test_code = self.gamma.rewrite_to_fail(goal, test_code, red.output)
                box.write(t_test, test_code)
                red = box.run(red_cmd)
            tdd["red"] = evidence(red)
            proven = red_outcome(red) == "failed"
            tdd["proven"] = proven
            if proven:
                self._log(task, "Gamma", "RED_PROVEN", f"The test fails as it should: {tdd['red']['summary'].splitlines()[0] if tdd['red']['summary'] else 'failed'}")
            elif red_outcome(red) == "not_run":
                tdd["verdict"] = f"The test couldn't run, so nothing was proven: {(red.failure_summary or red.output)[:200]}"
                self._log(task, "Gamma", "RED_NOT_RUN", tdd["verdict"])
            else:
                tdd["verdict"] = "The test never failed, even after a rewrite, so it doesn't prove the change works."
                self._log(task, "Gamma", "RED_MISSING", tdd["verdict"])
            task.artifacts[t_test] = test_code
            self._log(task, "Gamma", "TESTS_READY", f"Test written in {t_test}.")

            # 4. Alpha writes the code with the failing test in front of it
            self._log(task, "Alpha", "CODING", f"Implementing the change in {t_file} until the test passes...")
            impl_code = self.alpha.implement(goal, (spec + "\n\n" + kb.as_prompt(briefs["alpha_be"])).strip(), t_file, existing_code, tests=test_code)
            task.artifacts[t_file] = impl_code
            self._log(task, "Alpha", "CODE_READY", f"Implementation completed for {t_file}.")
            box.write(t_file, impl_code)

            # 5. Green: the whole suite, healing up to max_heal_retries times
            self._log(task, "Gamma", "VERIFYING", f"Running the whole test suite in a sandbox copy ({tdd['green_command']})...")
            test_res = box.run(test_cmd)
            heal_attempt = 0
            # Changing the code can't fix a blocked or missing test command, or a project without tests, so don't try
            while not test_res.passed and (test_res.exit_code == 124 or not ran_nothing(test_res)) and heal_attempt < self.max_heal_retries:
                heal_attempt += 1
                self._log(task, "Gamma", "TEST_FAILED",
                          f"Tests failed (attempt {heal_attempt}/{self.max_heal_retries}). Sending the failure to Alpha...",
                          {"traceback": test_res.failure_summary})
                self._log(task, "Alpha", "HEALING", f"Fixing the code (attempt #{heal_attempt})...")
                impl_code = self.alpha.auto_heal(t_file, impl_code, (test_res.failure_summary or "") + "\n" + test_res.output[-2000:])
                task.artifacts[t_file] = impl_code
                box.write(t_file, impl_code)
                self._log(task, "Gamma", "REVERIFYING", f"Re-running the test suite after fix #{heal_attempt}...")
                test_res = box.run(test_cmd)
            tdd["heals"] = heal_attempt
            tdd["green"] = evidence(test_res)
            if not test_res.passed and test_res.exit_code not in (126, 127):
                # Is it this change at all? The same suite, without the change and without its test
                box.remove(t_test)
                if (self.root / t_file).is_file():
                    box.write(t_file, existing_code)
                else:
                    box.remove(t_file)
                tdd["already_red"] = not box.run(test_cmd).passed
                tdd["too_slow"] = tdd["already_red"] and test_res.exit_code == 124
            self._say_if_lock_was_hit(task, red, test_res)
            changed = box.changed_dependencies()

        task.test_result = test_res
        task.diffs = [DiffEngine.create_diff(t_file, existing_code, impl_code), DiffEngine.create_diff(t_test, existing_test, test_code)]
        task.tdd = tdd
        nothing_ran = ran_nothing(test_res) and test_res.exit_code != 124   # a timeout after the change is a failure
        if self._distrust_if_dependencies_changed(task, tdd, changed):
            pass
        elif not proven:
            task.status = "unproven"
            self._log(task, "Gamma", "UNPROVEN", "Kept in the Review Desk but not proven: " + tdd["verdict"])
        elif nothing_ran:
            # Exit code 0 with no tests, a blocked command or an empty suite: no evidence the change works
            task.status = "unproven"
            tdd["verdict"] = ("The test failed before the change, but no tests ran after it, so nothing shows the change works: "
                              + (test_res.failure_summary or test_res.output or "no tests ran").strip()[:200])
            self._log(task, "Gamma", "GREEN_NOT_RUN", tdd["verdict"])
        elif test_res.passed:
            task.status = "tested_green"
            tdd["verdict"] = "Proven: the test failed before the change and the whole suite passes after it."
            self._log(task, "Gamma", "VERIFIED_GREEN", f"Red then green: proven. All tests passed in {test_res.duration_s}s.")
        else:
            task.status = "tested_red"
            tdd["verdict"] = "The test failed before the change, but the suite still fails after it."
            if tdd.get("already_red"):
                tdd["verdict"] = "The project's tests already failed before this change, so nothing can be proven until they pass. `devsquad fix` can help with that."
            if tdd.get("too_slow"):
                tdd["verdict"] = f"The project's tests take longer than {box.timeout_s:.0f} seconds, also without this change. Set DEVSQUAD_TEST_TIMEOUT to more seconds."
            self._log(task, "Gamma", "VERIFIED_RED", (tdd["verdict"] if tdd.get("already_red") else "The suite still fails.") + " Kept in the Review Desk for you to look at.")

        self.after_tests(task)

        # 6. Stage 5: Delta DevOps Git Preparation
        self._log(task, "Delta", "GIT_PREP", "Preparing branch name and conventional commit message...")
        git_meta = self.delta.prepare_git_metadata(goal, [t_file, t_test])
        task.git_branch = git_meta.get("branch", f"feat/{tid}")
        task.artifacts["COMMIT_MSG"] = git_meta.get("commit_message", f"feat: {goal}")
        self._log(task, "Delta", "STAGED", f"Branch '{task.git_branch}' prepared. Ready for human review at Review Desk.")

        # Save to Staging Deck
        return self.stage(task)
