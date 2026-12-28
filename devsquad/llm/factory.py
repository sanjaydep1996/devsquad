# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Provider factory. DevSquad only uses free AI: Ollama, another local server, or templates."""

import os
from typing import Callable, List, Optional
from . import endpoints, models
from .base import BaseProvider
from .providers import OllamaProvider, OpenAICompatibleProvider, TemplateProvider


def get_provider(
    provider_type: Optional[str] = None,
    model: Optional[str] = None,
    installed: Optional[Callable[[], Optional[List[models.Model]]]] = None,
) -> BaseProvider:
    """Returns a free provider. Keys for paid services are never read, and paid names fall back to templates.

    A model chosen by name (`model`, or DEVSQUAD_MODEL) is never replaced by another one. It's refused when it runs on Ollama's servers, and the note says so.
    Without a name it's one that is installed.
    `installed` is for callers that have already asked Ollama what it has."""
    ptype = provider_type or os.getenv("DEVSQUAD_PROVIDER")
    wanted = model or os.getenv("DEVSQUAD_MODEL")

    if ptype == "openai-compatible":
        local = OpenAICompatibleProvider(
            base_url=os.getenv("DEVSQUAD_LOCAL_LLM_URL", "http://localhost:1234/v1"),
            model=wanted or "local-model",
        )
        if not local.local:
            return TemplateProvider()
        if not models.answers(local.base_url):
            local.note = f"Nothing answers at {local.base_url}, so {local.model} can't be used. Start your model server."
        elif wanted and models.away(wanted, models.installed(local.ollama_url) or []):
            local.note = f"{models.refused(wanted)} {models.NAME_ANOTHER}"
        return local
    if ptype and ptype != "ollama":
        # "template", or a paid service DevSquad doesn't support
        return TemplateProvider()

    # Nothing requested: use Ollama if it's running, because it's free and stays on this computer
    found = installed() if installed else models.installed(endpoints.ollama_url())
    name = wanted or models.choose(found or [])
    if wanted and models.away(wanted, found or []):
        elsewhere = OllamaProvider(model=wanted)
        elsewhere.note = f"{models.refused(wanted)} {models.NAME_ANOTHER}"
        return elsewhere
    stopped = f"Ollama isn't running, so {name or models.RECOMMENDED_MODEL} can't be used. Start Ollama."
    if not ptype and (found is None or not name):
        templates = TemplateProvider()
        templates.note = models.NOTHING_USABLE if found is not None else stopped if wanted else ""
        return templates
    ollama = OllamaProvider(model=name or models.RECOMMENDED_MODEL)
    if found is None:
        ollama.note = stopped
    elif not models.there(ollama.model, found):
        ollama.note = f"Ollama doesn't have the model {ollama.model}. Download it with: ollama pull {ollama.model}"
    return ollama
