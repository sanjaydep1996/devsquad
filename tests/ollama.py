# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""A stand-in for Ollama that knows only the models it's given, and answers for the others what Ollama answers."""

import contextlib
import http.server
import json
import os
import threading
from unittest import mock


class Ollama:
    def __init__(self, models):
        """`models` is a name and its size in GB, or what /api/tags says about it. It may change while this runs."""
        self.posts = []                                            # where something was sent to
        self.models, self.asked, self.fails = models, [], None     # fails: (status, what the body says), for every answer of a model

    def tags(self):
        return {"models": [{"name": n, "model": n, **(about if isinstance(about, dict) else {"size": int(about * 1e9)})} for n, about in self.models.items()]}

    def answer(self, asked):
        self.asked.append(asked["model"])
        if self.fails:
            return self.fails
        if asked["model"] not in self.models:
            return 404, json.dumps({"error": f"model '{asked['model']}' not found"})
        return 200, json.dumps({"model": asked["model"], "response": "```python\nx = 1\n```", "done": True})


@contextlib.contextmanager
def ollama(models, **env):
    """Runs the stand-in, and points DevSquad at it. `env` are more settings, for example DEVSQUAD_MODEL."""
    it = Ollama(models)

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def say(self, status, body):
            self.send_response(status)
            self.send_header("Content-Length", str(len(body.encode())))
            self.end_headers()
            self.wfile.write(body.encode())

        def do_GET(self):
            self.say(200, json.dumps(it.tags()))

        def do_POST(self):
            it.posts.append(self.path)
            self.say(*it.answer(json.loads(self.rfile.read(int(self.headers["Content-Length"])))))

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()     # looks often whether it should stop
    clean = {k: v for k, v in os.environ.items() if k not in ("DEVSQUAD_MODEL", "DEVSQUAD_PROVIDER")}
    try:
        with mock.patch.dict(os.environ, {**clean, "DEVSQUAD_OLLAMA_URL": f"http://127.0.0.1:{server.server_port}", **env}, clear=True):
            yield it
    finally:
        server.shutdown()
        server.server_close()
