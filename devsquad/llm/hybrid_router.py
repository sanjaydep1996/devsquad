# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Local model router: finds models served by Ollama or vLLM on this computer. DevSquad never calls cloud models."""

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from .base import BaseProvider, LLMResponse, LLMUsage
from . import endpoints
from .models import NOTHING_USABLE, writes


@dataclass
class LocalModelInfo:
    """Metadata about a detected local model."""
    name: str
    runtime: str  # 'ollama' or 'vllm'
    size_bytes: int
    parameter_size: str
    quantization: str
    is_ready: bool
    writes: bool = True   # False: it only makes numbers or looks at pictures, so agents can't work with it


# Models to suggest when none are installed. Suggestions only: they are never listed as available.
SUGGESTED_MODELS = ("qwen2.5-coder:7b", "deepseek-coder-v2:lite")


class HybridModelRouter:
    """Finds local models (Ollama, vLLM) and estimates what running them locally saved. It never routes to
    a cloud model: with no local model, agents fall back to templates."""

    # Benchmark pricing for savings estimation ($ per 1M tokens)
    FRONTIER_INPUT_PRICE_PER_M = 3.00
    FRONTIER_OUTPUT_PRICE_PER_M = 15.00

    def __init__(
        self,
        ollama_url: Optional[str] = None,
        vllm_url: Optional[str] = None,
    ):
        self.ollama_url = (ollama_url or endpoints.ollama_url()).rstrip("/")
        self.vllm_url = (vllm_url or endpoints.vllm_url()).rstrip("/")
        self.total_local_input_tokens = 0
        self.total_local_output_tokens = 0

    def discover_local_models(self) -> List[LocalModelInfo]:
        """Discovers running local models from Ollama and vLLM."""
        models: List[LocalModelInfo] = []

        # 1. Query Ollama /api/tags
        try:
            req = urllib.request.Request(f"{self.ollama_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                for m in data.get("models", []):
                    details = m.get("details", {})
                    models.append(
                        LocalModelInfo(
                            name=m.get("name", "unknown"),
                            runtime="ollama",
                            size_bytes=m.get("size", 0),
                            parameter_size=details.get("parameter_size", "unknown"),
                            quantization=details.get("quantization_level", "unknown"),
                            is_ready=True,
                            writes=writes({**m, "name": m.get("name", "unknown")}),
                        )
                    )
        except Exception:
            pass

        # 2. Query vLLM /v1/models
        try:
            req = urllib.request.Request(f"{self.vllm_url}/models", method="GET")
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                for m in data.get("data", []):
                    models.append(
                        LocalModelInfo(
                            name=m.get("id", "vllm-model"),
                            runtime="vllm",
                            size_bytes=0,
                            parameter_size="unknown",
                            quantization="FP16/AWQ",
                            is_ready=True,
                        )
                    )
        except Exception:
            pass

        return models

    def record_usage(self, input_tokens: int, output_tokens: int) -> float:
        """Records local token usage and returns calculated dollar savings."""
        self.total_local_input_tokens += input_tokens
        self.total_local_output_tokens += output_tokens
        return self.calculate_savings_usd()

    def calculate_savings_usd(self) -> float:
        """Calculates total dollar savings by routing tokens locally instead of cloud APIs."""
        saved_input = (self.total_local_input_tokens / 1_000_000.0) * self.FRONTIER_INPUT_PRICE_PER_M
        saved_output = (self.total_local_output_tokens / 1_000_000.0) * self.FRONTIER_OUTPUT_PRICE_PER_M
        return round(saved_input + saved_output, 4)

    def get_router_status(self) -> Dict[str, Any]:
        """Which local models are running, and the estimated savings. estimated_savings_usd is an estimate:
        local tokens priced at the frontier rates above, not money that was actually spent elsewhere."""
        models = self.discover_local_models()
        any_ready = any(m.is_ready for m in models)
        savings = self.calculate_savings_usd()

        runtimes = sorted({m.runtime for m in models if m.is_ready and m.writes})
        return {
            # Local only: DevSquad never calls a cloud model. With no local model, agents use templates.
            "mode": "local",
            "active_runtime": runtimes[0] if runtimes else "template",
            "local_daemon_online": any_ready,
            "note": "" if runtimes else NOTHING_USABLE if models else ("No local model found (Ollama or vLLM), so agents use templates. "
                                       "To get real AI for free: ollama pull " + SUGGESTED_MODELS[0]),
            "suggested_models": [] if models else list(SUGGESTED_MODELS),
            "models_available": [
                {
                    "name": m.name,
                    "runtime": m.runtime,
                    "parameter_size": m.parameter_size,
                    "quantization": m.quantization,
                    "ready": m.is_ready,
                }
                for m in models
            ],
            "metrics": {
                "local_input_tokens": self.total_local_input_tokens,
                "local_output_tokens": self.total_local_output_tokens,
                "total_local_tokens": self.total_local_input_tokens + self.total_local_output_tokens,
                "estimated_savings_usd": savings,
            },
        }
