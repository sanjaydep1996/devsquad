# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Imported by the tests: they never talk to a real local model, so whatever is installed here can't change results."""

import os

os.environ["DEVSQUAD_OLLAMA_URL"] = "http://127.0.0.1:9"      # port 9 (discard): nothing answers
os.environ["DEVSQUAD_VLLM_URL"] = "http://127.0.0.1:9/v1"
