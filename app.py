import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


try:
    SOURCE_REVISION = Path(__file__).with_name("source-revision").read_text().strip()
except FileNotFoundError:
    SOURCE_REVISION = "unknown"


def is_ready():
    return os.getenv("APP_READY", "1") == "1"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/metrics":
            version = os.getenv("APP_VERSION", "dev")
            label = version.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            body = (
                "# HELP deploy_rollback_lab_ready Readiness of the running release.\n"
                "# TYPE deploy_rollback_lab_ready gauge\n"
                f'deploy_rollback_lab_ready{{version="{label}"}} {int(is_ready())}\n'
            ).encode()
            self.respond(200, "text/plain; version=0.0.4; charset=utf-8", body)
            return
        if self.path == "/healthz":
            status, response = 200, {"status": "alive"}
        elif self.path == "/readyz":
            ready = is_ready()
            status, response = (200 if ready else 503), {"ready": ready}
        elif self.path == "/version":
            status, response = 200, {
                "version": os.getenv("APP_VERSION", "dev"),
                "source_revision": SOURCE_REVISION,
            }
        else:
            status, response = 404, {"error": "not found"}

        self.respond(status, "application/json", json.dumps(response).encode())

    def respond(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    with ThreadingHTTPServer(("0.0.0.0", 8080), Handler) as server:
        server.serve_forever()
