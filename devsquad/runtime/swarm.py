# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Issue-to-Repro Bug Swarm: turns a bug report into a reproduction test that has to fail, then a fix.

It runs the relay's proven-TDD run with the issue as the goal and the trace as reference: Gamma writes a
test that reproduces the bug and must fail on today's code, Alpha changes the code until the whole suite
passes, and the result goes to the Review Desk with the evidence of both runs. Nothing is "verified"
unless the test failed first and the suite passed after.
"""

import pathlib
import uuid
from typing import Callable, Dict, Optional
from ..core.staging import StagedTask
from ..llm.base import BaseProvider
from .relay import AutonomousRelay


class BugSwarm:
    """Reproduces a reported bug as a failing test before fixing it, using the relay's proven-TDD run."""

    def __init__(
        self,
        provider: BaseProvider,
        root: pathlib.Path,
        event_callback: Optional[Callable[[str, str, Dict], None]] = None,
        choose: Optional[Callable[[], BaseProvider]] = None,
    ):
        self.root = root.resolve()
        self.provider, self.choose = provider, choose   # as for the relay
        self.event_cb = event_callback or (lambda agent, event, data: None)

    def run_swarm(
        self,
        issue_title: str,
        issue_body_or_trace: str,
        target_file: Optional[str] = None,
        test_file: Optional[str] = None,
    ) -> StagedTask:
        """Reproduce, then fix. The task's status says what was proven: tested_green (the reproduction failed
        and the suite passes after the fix), tested_red (still failing) or unproven (the reproduction never
        failed, or no tests ran)."""
        title = (issue_title or "").strip() or "Reported issue"
        reference = f"Bug report: {title}\n\n{issue_body_or_trace.strip()}" if (issue_body_or_trace or "").strip() else ""
        relay = AutonomousRelay(self.provider, self.root, event_callback=self.event_cb, choose=self.choose)
        return relay.run_task(f"Fix bug: {title}", target_file=target_file, test_file=test_file,
                              task_id=f"bug-{uuid.uuid4().hex[:8]}", reference=reference)
