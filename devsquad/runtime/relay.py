# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Autonomous Relay Engine: orchestrates the multi-agent pipeline with closed-loop auto-healing."""

import pathlib
import time
import uuid
from typing import Any, Callable, Dict, List, Optional
from ..agents.personas import AlphaCoder, ApexLead, DeltaDevOps, GammaQA
from ..core.context import RepoContextEngine
from ..core.diff import DiffEngine, FileDiff
from ..core.runner import SandboxRunner, TestRunResult
from ..core.flight_recorder import FlightRecorder
from ..core.knowledge import KnowledgeBase
from ..core.sandbox import Sandbox
from ..core.staging import StagedTask, StagingDeck
from ..llm.base import BaseProvider


NOT_RUN = (124, 126, 5)   # timed out, blocked by the command guard, no tests collected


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
    if result.passed:
        return "passed"
    if result.exit_code in NOT_RUN or "NO TESTS RAN" in (result.output or "") or "no tests ran" in (result.output or ""):
        return "not_run"
    return "failed"


def evidence(result: TestRunResult) -> Dict[str, Any]:
    out = result.output or ""
    keep = [l.strip() for l in out.splitlines() if any(k in l for k in ("Error", "error:", "assert", "FAIL", "cannot import", "Traceback", "expected"))]
    summary = "\n".join(keep[:8]) or "\n".join(out.strip().splitlines()[-8:])
    return {"command": result.command, "passed": result.passed, "exit_code": result.exit_code, "seconds": result.duration_s,
            "summary": summary[:1500], "output_tail": out[-2500:]}


class AutonomousRelay:
    """Executes end-to-end engineering tasks across specialized agent personas."""

    def __init__(
        self,
        provider: BaseProvider,
        root: Optional[pathlib.Path] = None,
        event_callback: Optional[Callable[[str, str, Dict], None]] = None,
        max_heal_retries: int = 3,
        test_command: Optional[List[str]] = None,
    ):
        self.root = (root or pathlib.Path.cwd()).resolve()
        self.provider = provider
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

    def _read(self, rel: str) -> str:
        try:
            return (self.root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return ""

    def after_tests(self, task: StagedTask) -> None:
        """Reviews that run once the tests are done (fresh-eyes review, pattern review, contracts)."""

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
        task = self.staging.create_task(tid, goal)

        # 1. Repo Context Analysis
        self._log(task, "System", "ANALYSIS", f"Analyzing repository context at {self.root.name}...")
        meta = self.context_engine.analyze()
        tree = self.context_engine.get_file_tree(max_files=60)
        rules = self.context_engine.read_rules_context()

        # Target defaults
        t_file = target_file or ("src/feature.py" if "python" in meta.languages else "src/feature.js")
        t_test = test_file or ("tests/test_feature.py" if "python" in meta.languages else "tests/feature.test.js")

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
        existing_test = self._read(t_test)
        test_cmd = self.test_command or (meta.test_runners[0].command if meta.test_runners else ["python3", "-m", "unittest", "discover"])
        red_cmd = focused_command(test_cmd, t_test)
        gamma_spec = (spec + "\n\n" + kb.as_prompt(briefs["gamma_qa"])).strip()
        self._log(task, "Gamma", "TEST_DESIGN", f"Writing the test first, in {t_test}, before any code exists...")
        test_code = self.gamma.write_failing_tests(goal, gamma_spec, existing_code, t_file, t_test)
        tdd: Dict[str, Any] = {"red_command": " ".join(red_cmd), "green_command": " ".join(test_cmd), "rewrites": 0, "heals": 0}

        with Sandbox(self.root) as box:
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
            while not test_res.passed and test_res.exit_code != 126 and heal_attempt < self.max_heal_retries:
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

        task.test_result = test_res
        task.diffs = [DiffEngine.create_diff(t_file, existing_code, impl_code), DiffEngine.create_diff(t_test, existing_test, test_code)]
        task.tdd = tdd
        if not proven:
            task.status = "unproven"
            self._log(task, "Gamma", "UNPROVEN", "Kept in the Review Desk but not proven: " + tdd["verdict"])
        elif test_res.passed:
            task.status = "tested_green"
            tdd["verdict"] = "Proven: the test failed before the change and the whole suite passes after it."
            self._log(task, "Gamma", "VERIFIED_GREEN", f"Red then green: proven. All tests passed in {test_res.duration_s}s.")
        else:
            task.status = "tested_red"
            tdd["verdict"] = "The test failed before the change, but the suite still fails after it."
            self._log(task, "Gamma", "VERIFIED_RED", "The suite still fails. Kept in the Review Desk for you to look at.")

        self.after_tests(task)

        # 6. Stage 5: Delta DevOps Git Preparation
        self._log(task, "Delta", "GIT_PREP", "Preparing branch name and conventional commit message...")
        git_meta = self.delta.prepare_git_metadata(goal, [t_file, t_test])
        task.git_branch = git_meta.get("branch", f"feat/{tid}")
        task.artifacts["COMMIT_MSG"] = git_meta.get("commit_message", f"feat: {goal}")
        self._log(task, "Delta", "STAGED", f"Branch '{task.git_branch}' prepared. Ready for human review at Review Desk.")

        # Save to Staging Deck
        self.staging.save_task(task)
        return task
