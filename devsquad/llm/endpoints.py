# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Where DevSquad looks for local models. Set DEVSQUAD_OLLAMA_URL or DEVSQUAD_VLLM_URL to change it."""

import os


def ollama_url() -> str:
    return os.getenv("DEVSQUAD_OLLAMA_URL", "http://localhost:11434").rstrip("/")


def model_timeout() -> float:
    """Seconds to wait for one answer. Local models can take minutes; DEVSQUAD_MODEL_TIMEOUT changes it."""
    try:
        return max(1.0, float(os.getenv("DEVSQUAD_MODEL_TIMEOUT", "")))
    except ValueError:
        return 300.0


def vllm_url() -> str:
    return os.getenv("DEVSQUAD_VLLM_URL", "http://localhost:8000/v1").rstrip("/")
