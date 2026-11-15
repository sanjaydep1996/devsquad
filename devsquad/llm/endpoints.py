# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Where DevSquad looks for local models. Set DEVSQUAD_OLLAMA_URL or DEVSQUAD_VLLM_URL to change it."""

import os


def ollama_url() -> str:
    return os.getenv("DEVSQUAD_OLLAMA_URL", "http://localhost:11434").rstrip("/")


def vllm_url() -> str:
    return os.getenv("DEVSQUAD_VLLM_URL", "http://localhost:8000/v1").rstrip("/")
