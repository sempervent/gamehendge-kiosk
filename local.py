"""Dependency-free, loopback-only service for hosts without Docker."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from telemetry import BASE, snapshot


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        route = urlsplit(self.path).path
        mime = "application/json"
        if route == "/api/status":
            body = json.dumps(snapshot(), allow_nan=False).encode()
        elif route == "/healthz":
            body = b'{"console":"0.1.0"}'
        elif route in files:
            body, mime = files[route]
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


files = {"/": ((BASE / "dist/index.html").read_bytes(), "text/html")}
for path in (BASE / "dist/assets").iterdir():
    if path.suffix in (".css", ".js"):
        files["/assets/" + path.name] = (
            path.read_bytes(),
            "text/css" if path.suffix == ".css" else "text/javascript",
        )
if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8787), Handler).serve_forever()
