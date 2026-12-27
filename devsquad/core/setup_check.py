# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""First-run setup: what a new user needs before the agents can do real work, and the next step for each gap."""

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.request
from typing import Any, Callable, Dict, List, Optional
from ..llm import endpoints
from ..llm.factory import get_provider
from ..llm.models import NO_ANSWER, RECOMMENDED_MODEL, VISION_MODELS, Model, away, choose, installed, is_coding, own_words, refused, there

MODEL_NAME = re.compile(r"[a-z0-9][a-z0-9._/-]{0,80}(:[a-z0-9._-]{1,40})?")


def vision_model(models: List[str]) -> Optional[str]:
    """The first installed model that can look at images, if any."""
    for name in models:
        if name.split(":")[0].split("/")[-1] in VISION_MODELS:
            return name
    return None


class SetupCheck:
    def __init__(self, root: Optional[pathlib.Path] = None, ollama_url: Optional[str] = None,
                 which: Callable[[str], Optional[str]] = shutil.which):
        self.root = (root or pathlib.Path.cwd()).resolve()
        self.ollama_url = (ollama_url or endpoints.ollama_url()).rstrip("/")
        self.which = which

    def installed(self) -> Optional[List[Model]]:
        """What Ollama has, or None when it isn't running."""
        return installed(self.ollama_url)

    def models(self) -> Optional[List[str]]:
        """The names of the installed Ollama models, or None when Ollama isn't running."""
        found = self.installed()
        return None if found is None else sorted(m["name"] for m in found)

    def sees(self, found: Optional[List[Model]] = None) -> Optional[str]:
        """The installed model that can look at images here. A picture is as private as code, so none that runs elsewhere."""
        found = found if found is not None else self.installed() or []
        return vision_model(sorted(m["name"] for m in found if not away(m["name"], found)))

    def status(self) -> Dict[str, Any]:
        found = self.installed()
        running, models = found is not None, sorted(m["name"] for m in found or [])
        used = get_provider(installed=lambda: found)   # the same choice as for a run
        real, own = used.provider_name != "template" and not used.note, used.provider_name == "openai-compatible"
        gone, best, wanted = used.note.startswith(refused(used.model)), choose(found or []), os.getenv("DEVSQUAD_MODEL")
        if gone:
            coding = {"ok": False, "title": f"The model you chose runs on this computer ({used.model})", "fix": used.note, "optional": False}
        elif own:       # LM Studio and others: nobody needs Ollama then, nor its models
            coding = {"ok": real, "title": f"Your own model server answers ({used.base_url})", "fix": used.note, "optional": False}
        elif wanted:
            coding = {"ok": there(wanted, found or []), "title": f"The model you chose is downloaded ({wanted})", "pull": wanted,
                      "fix": f"DEVSQUAD_MODEL names it, so DevSquad uses no other. Download it here, or run `ollama pull {wanted}`."}
        else:
            coding = {"ok": is_coding(best), "title": f"A coding model is downloaded ({best if is_coding(best) else RECOMMENDED_MODEL})", "pull": RECOMMENDED_MODEL,
                      "fix": (f"DevSquad uses {used.model} now. A coding model writes better code. " if real else "") + f"Download it here, or run `ollama pull {RECOMMENDED_MODEL}` (about 4.7 GB)."}
        why = f"{used.model} runs on Ollama's servers" if gone else "your model server doesn't answer" if own else "Ollama isn't running" if not running else f"{used.model} isn't there"
        mode = f"real AI on this computer ({used.model})" if real else "template mode (example output, not AI)" if used.provider_name == "template" else f"no AI, because {why}"
        seeing = self.sees(found or [])
        try:
            import pytest  # noqa: F401
            has_pytest = True
        except ImportError:
            has_pytest = False
        checks = [
            # With a model that works already, the rest of the way to the recommended one is up to the person
            {"id": "ollama_installed", "ok": bool(self.which("ollama")) or running, "optional": real or own, "title": "Ollama is installed",
             "fix": "Install Ollama from ollama.com. It's free and runs AI models on your computer."},
            {"id": "ollama_running", "ok": running, "optional": real or own, "title": "Ollama is running",
             "fix": "Start it with `ollama serve`, or open the Ollama app."},
            {"id": "coding_model", "optional": real, **coding},
            {"id": "vision_model", "ok": bool(seeing), "optional": True, "title": "A model that can read images (optional)",
             "fix": "Download `llava` so agents can read screenshots and mockups (about 4.7 GB).", "pull": "llava"},
            {"id": "git_repo", "ok": (self.root / ".git").exists(), "title": "The project folder is a git repository",
             "fix": "Run `git init` in your project folder so changes can be reviewed and undone."},
            {"id": "pytest", "ok": has_pytest, "optional": True, "title": "pytest is installed (optional)",
             "fix": f"Run `{pathlib.Path(sys.executable).name} -m pip install pytest` so the agents' tests can run."},
        ]
        needed = [c for c in checks if not c["ok"] and not c.get("optional")]
        return {
            "ready": not needed,
            "mode": mode,
            "models": models,
            "vision_model": seeing,
            "checks": checks,
            "next_step": needed[0]["fix"] if needed else "You're set. Describe a feature or an app to build.",
        }

    def pull(self, model: str, timeout: float = 3600.0) -> Dict[str, Any]:
        """Downloads a model through Ollama. Can take many minutes on a slow connection."""
        model = (model or "").strip().lower()
        if not MODEL_NAME.fullmatch(model):
            return {"ok": False, "error": "That isn't a valid model name."}
        if away(model, []):
            return {"ok": False, "error": f"{refused(model)} Download another one, for example {RECOMMENDED_MODEL}."}
        if self.models() is None:
            return {"ok": False, "error": "Ollama isn't running. Start it first."}
        body = json.dumps({"name": model, "stream": False}).encode("utf-8")
        req = urllib.request.Request(f"{self.ollama_url}/api/pull", data=body, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                result = json.loads(resp.read().decode("utf-8") or "{}")
        except NO_ANSWER as e:
            return {"ok": False, "error": f"The download failed: {own_words(e) or e}"}
        if result.get("error"):
            return {"ok": False, "error": result["error"]}
        return {"ok": True, "model": model, "status": result.get("status", "success")}
