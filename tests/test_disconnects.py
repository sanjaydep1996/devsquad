# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""A browser dropping its connection is normal and must not print a traceback; real errors still must."""

import contextlib
import io
import pathlib
import socket
import struct
import tempfile
import threading
import time
import unittest

from devsquad.server.server import start_studio_server


class DisconnectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.server = start_studio_server(root=pathlib.Path(tmp.name), port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_address[1]

    def test_a_reset_connection_prints_nothing(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            s = socket.create_connection(("127.0.0.1", self.port))
            s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))   # close with a reset, like a browser abandoning a socket
            s.send(b"GET / HT")
            time.sleep(0.2)
            s.close()
            time.sleep(0.5)
        self.assertNotIn("Traceback", err.getvalue())
        self.assertNotIn("ConnectionResetError", err.getvalue())

    def test_real_errors_are_still_reported(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                raise ValueError("something actually broke")
            except ValueError:
                self.server.handle_error(None, ("127.0.0.1", 1))
        self.assertIn("something actually broke", err.getvalue())


if __name__ == "__main__":
    unittest.main()
