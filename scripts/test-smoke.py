#!/usr/bin/env python3
"""Exercise smoke.sh against a local HTTP fixture (port 8080 must be free)."""

import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import socket
import subprocess
from threading import Thread
import unittest


SMOKE = Path(__file__).with_name("smoke.sh")


class Fixture(BaseHTTPRequestHandler):
    replies = {}

    def do_GET(self):
        status, body = self.replies.get(self.path, (404, b""))
        self.send_response(status)
        if status == 301:
            self.send_header("Location", "/readyz")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class SmokeTest(unittest.TestCase):
    def smoke(self):
        return subprocess.run(
            ["bash", str(SMOKE), "v1"],
            capture_output=True,
            text=True,
            timeout=20,
            env={**os.environ, "no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"},
        )

    def test_http_responses(self):
        healthy = {"/healthz": (200, b""), "/readyz": (200, b""),
                   "/version": (200, b'{"version":"v1"}')}
        cases = [
            ("healthy", {}, 0, "Smoke check passed for version v1"),
            ("redirect", {"/healthz": (301, b"")}, 1, "/healthz returned HTTP 301"),
            ("unready", {"/readyz": (503, b"")}, 1, "/readyz returned HTTP 503"),
            ("missing version", {"/version": (404, b"")}, 1, "/version returned HTTP 404"),
            ("invalid JSON", {"/version": (200, b"{")}, 1, "/version did not return valid JSON"),
            ("non-string version", {"/version": (200, b'{"version":1}')}, 1,
             "/version did not return a version string"),
            ("wrong version", {"/version": (200, b'{"version":"v2"}')}, 1,
             "Expected version v1, got v2"),
        ]
        with HTTPServer(("127.0.0.1", 8080), Fixture) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                for name, changes, code, message in cases:
                    with self.subTest(case=name):
                        Fixture.replies = {**healthy, **changes}
                        result = self.smoke()
                        self.assertEqual(result.returncode, code, result.stderr)
                        output = result.stdout if code == 0 else result.stderr
                        self.assertIn(message, output)
            finally:
                server.shutdown()
                thread.join()

    def test_unreachable(self):
        # Reserve the port without listening, so no unrelated service can answer.
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", 8080))
            result = self.smoke()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("/healthz could not be reached", result.stderr)


if __name__ == "__main__":
    unittest.main()
