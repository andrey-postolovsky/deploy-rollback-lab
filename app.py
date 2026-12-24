import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


try:
    SOURCE_REVISION = Path(__file__).with_name("source-revision").read_text().strip()
except FileNotFoundError:
    SOURCE_REVISION = "unknown"


def is_ready():
    return os.getenv("APP_READY", "1") == "1"


# Count only synthetic work requests, not probes or version checks.
WORK_REQUESTS = {200: 0, 503: 0}
WORK_LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/metrics":
            version = os.getenv("APP_VERSION", "dev")
            label = version.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            body = (
                "# HELP deploy_rollback_lab_ready Readiness of the running release.\n"
                "# TYPE deploy_rollback_lab_ready gauge\n"
                f'deploy_rollback_lab_ready{{version="{label}"}} {int(is_ready())}\n'
                "# HELP deploy_rollback_lab_work_requests_total Synthetic work requests by HTTP status.\n"
                "# TYPE deploy_rollback_lab_work_requests_total counter\n"
            )
            with WORK_LOCK:
                body += "".join(
                    f'deploy_rollback_lab_work_requests_total{{version="{label}",status="{status}"}} {count}\n'
                    for status, count in WORK_REQUESTS.items()
                )
            self.respond(200, "text/plain; version=0.0.4; charset=utf-8", body.encode())
            return
        if self.path == "/healthz":
            status, response = 200, {"status": "alive"}
        elif self.path == "/readyz":
            ready = is_ready()
            status, response = (200 if ready else 503), {"ready": ready}
        elif self.path == "/work":
            status = 503 if os.getenv("APP_WORK_FAIL", "0") == "1" else 200
            with WORK_LOCK:
                WORK_REQUESTS[status] += 1
            response = {"version": os.getenv("APP_VERSION", "dev"),
                        "source_revision": SOURCE_REVISION}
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
