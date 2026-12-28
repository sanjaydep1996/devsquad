# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Fresh-eyes review: a second reviewer that sees only the goal and the diff.

The coder's spec, reasoning and earlier attempts are left out on purpose, so the reviewer can't
inherit the coder's blind spots. It needs a local model; with templates it says it was skipped
instead of pretending it looked.
"""

import json
import re
from typing import Any, Dict, List

SYSTEM = ("You are a senior reviewer seeing this change with a fresh pair of eyes. You did not write it. "
          "Look for bugs, missed edge cases, broken behaviour, security problems and missing tests. "
          "Reply with JSON only.")
SEVERITIES = ("high", "medium", "low")


class FreshReviewer:
    def __init__(self, provider: Any):
        self.provider = provider

    def review(self, goal: str, diffs: List[Any]) -> Dict[str, Any]:
        name = getattr(self.provider, "provider_name", "template")
        if self.provider is None or "template" in name:
            return {"verdict": "skipped", "findings": [], "model": "",
                    "note": f"The fresh-eyes review needs a local model (Ollama). Templates can't review code. {getattr(self.provider, 'note', '')}".strip()}
        patch = "\n".join(getattr(d, "patch_text", "") for d in diffs)[:12000]
        prompt = (f"GOAL OF THE CHANGE: {goal}\n\nTHE DIFF:\n```diff\n{patch}\n```\n\n"
                  'Reply with only this JSON: {"verdict": "pass" or "concerns", "findings": '
                  '[{"file": "...", "line": 0, "severity": "high|medium|low", "message": "..."}]}. '
                  "Only real problems; an empty list is fine.")
        model = getattr(self.provider, "model", "")
        try:
            reply = self.provider.complete(prompt, system=SYSTEM, max_tokens=900).text or ""
        except Exception as e:   # the model is down: say so, the run still stands
            return {"verdict": "error", "findings": [], "model": model, "note": f"The reviewer couldn't run: {e}"[:300]}
        match = re.search(r"\{.*\}", reply, re.S)
        try:
            data = json.loads(match.group(0)) if match else None
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return {"verdict": "unreadable", "findings": [], "model": model, "note": "The reviewer's answer wasn't readable.", "raw": reply[:800]}
        findings = []
        for f in data.get("findings") or []:
            if not isinstance(f, dict) or not str(f.get("message", "")).strip():
                continue
            sev = str(f.get("severity", "medium")).lower()
            findings.append({"file": str(f.get("file", ""))[:200], "line": int(f["line"]) if str(f.get("line", "")).isdigit() else 0,
                             "severity": sev if sev in SEVERITIES else "medium", "message": re.sub(r"\s+", " ", str(f["message"])).strip()[:400]})
        verdict = "concerns" if findings or data.get("verdict") == "concerns" else "pass"
        return {"verdict": verdict, "findings": findings[:20], "model": model, "note": ""}
