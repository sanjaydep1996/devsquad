# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""One setting decides where DevSquad looks for local models, so tests never reach a real Ollama."""

try:
    import offline  # noqa: F401  (never talk to a real local model)
except ImportError:
    from tests import offline  # noqa: F401
import os
import unittest
from unittest import mock

from devsquad.core.ai_discovery import AIDiscoveryEngine
from devsquad.core.setup_check import SetupCheck
from devsquad.llm.hybrid_router import HybridModelRouter
from devsquad.llm.providers import OllamaProvider


class EndpointTests(unittest.TestCase):
    def test_every_ollama_client_follows_the_setting(self):
        with mock.patch.dict(os.environ, {"DEVSQUAD_OLLAMA_URL": "http://127.0.0.1:9/", "DEVSQUAD_VLLM_URL": "http://127.0.0.1:9/v1"}):
            self.assertEqual(OllamaProvider().base_url, "http://127.0.0.1:9")
            router = HybridModelRouter()
            self.assertEqual((router.ollama_url, router.vllm_url), ("http://127.0.0.1:9", "http://127.0.0.1:9/v1"))
            self.assertEqual(SetupCheck().ollama_url, "http://127.0.0.1:9")
            self.assertFalse(any(m.is_ready for m in router.discover_local_models()))
            self.assertEqual(AIDiscoveryEngine().detect_local_models(), [])

    def test_the_test_suite_never_talks_to_a_real_ollama(self):
        self.assertTrue(os.environ.get("DEVSQUAD_OLLAMA_URL", "").startswith("http://127.0.0.1:9"))


if __name__ == "__main__":
    unittest.main()
