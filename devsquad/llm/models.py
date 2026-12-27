# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Which of the models installed in Ollama DevSquad works with."""

import json
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

RECOMMENDED_MODEL = "qwen2.5-coder:7b"
VISION_MODELS = ("llava", "llama3.2-vision", "moondream", "bakllava", "minicpm-v", "qwen2.5vl")
CODING_MODELS = ("coder", "code", "devstral")
NUMBERS_ONLY = ("embed", "minilm", "bge-", "paraphrase", "rerank")   # they turn text into numbers, and can't write any
NOTHING_USABLE = f"Ollama is running, but it has no model that can write code. Download one with: ollama pull {RECOMMENDED_MODEL}"

Model = Dict[str, Any]   # one entry of Ollama's own list: "name", "size" and more


def installed(url: str) -> Optional[List[Model]]:
    """What Ollama has, or None when it isn't running."""
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=3) as resp:
            models = json.loads(resp.read().decode("utf-8"))["models"]
        return [m for m in models if isinstance(m, dict) and isinstance(m.get("name"), str)] if isinstance(models, list) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def there(name: str, models: List[Model]) -> bool:
    """Whether this model is installed. A name without a tag means the latest one, as it does for Ollama."""
    full = lambda n: (n if ":" in n.split("/")[-1] else f"{n}:latest").lower()
    return full(name) in [full(m["name"]) for m in models]


def is_coding(name: str) -> bool:
    return any(word in name.lower() for word in CODING_MODELS)


def writes(model: Model) -> bool:
    """Whether it can write text on this computer. Ollama's cloud models are in the same list, but they send your code away."""
    name, details = model["name"].lower(), model.get("details")
    family = str(details.get("family", "")) if isinstance(details, dict) else ""
    away = model.get("remote_host") or model.get("remote_model") or name.endswith(("-cloud", ":cloud"))
    return not (away or "bert" in family or any(word in name for word in NUMBERS_ONLY) or name.split("/")[-1].startswith(VISION_MODELS))


def choose(models: List[Model]) -> str:
    """The recommended model, else another coding model, else another one that writes text, the bigger first. "" when there's none."""
    if there(RECOMMENDED_MODEL, models):
        return RECOMMENDED_MODEL
    size = lambda m: m["size"] if isinstance(m.get("size"), (int, float)) else 0
    return max((m for m in models if writes(m)), key=lambda m: (is_coding(m["name"]), size(m), m["name"]), default={"name": ""})["name"]


def own_words(e: Exception) -> str:
    """What Ollama itself says about an error, or "" when it says nothing."""
    try:
        said = json.loads(e.read().decode("utf-8"))["error"] if isinstance(e, urllib.error.HTTPError) else ""
        return said.strip().rstrip(".") if isinstance(said, str) else ""
    except (OSError, ValueError, KeyError, TypeError):
        return ""
