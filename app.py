import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/healthz":
            status, response = 200, {"status": "alive"}
        elif self.path == "/readyz":
            ready = os.getenv("APP_READY", "1") == "1"
            status, response = (200 if ready else 503), {"ready": ready}
        elif self.path == "/version":
            status, response = 200, {"version": os.getenv("APP_VERSION", "dev")}
        else:
            status, response = 404, {"error": "not found"}

        body = json.dumps(response).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    with ThreadingHTTPServer(("0.0.0.0", 8080), Handler) as server:
        server.serve_forever()
