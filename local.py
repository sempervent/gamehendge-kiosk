"""Dependency-free, loopback-only service for hosts without Docker."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit
from telemetry import BASE, snapshot


def operations():
    return snapshot().get("operations") or {}


def payload(route):
    if route == "/api/status":
        return snapshot()
    if route == "/healthz":
        return {"console": "0.1.0"}
    data = operations()
    if route == "/api/operations":
        return data
    if route == "/api/incidents":
        return {"schema": "gamehendge.incidents.v1", "items": (data.get("incidents") or [])[:50]}
    if route.startswith("/api/incidents/"):
        ident = unquote(route.split("/api/incidents/", 1)[1])
        for row in data.get("incidents") or []:
            if row.get("id") == ident:
                return row
        return None
    if route == "/api/resources":
        return {"schema": "gamehendge.resources.v1", "items": (data.get("resources") or [])[:200]}
    if route == "/api/findings":
        return {"schema": "gamehendge.findings.v1", "items": data.get("queue") or []}
    if route == "/api/forecast":
        return {"schema": "gamehendge.forecast.v1", "items": data.get("forecasts") or {}}
    if route == "/api/coverage":
        return {
            "schema": "gamehendge.coverage.v1",
            "items": [
                row
                for row in data.get("queue") or []
                if row.get("queue") in ("Improve monitoring", "Improve monitoring coverage")
            ],
        }
    if route == "/api/events":
        return {"schema": "gamehendge.events.v1", "items": data.get("events") or []}
    if route == "/api/runbooks":
        from ops_runbooks import load_library

        return {
            "schema": "gamehendge.runbooks.v1",
            "items": [
                {"id": book["id"], "title": book["title"], "risk": book["risk"]}
                for book in load_library()
            ],
        }
    if route.startswith("/api/runbooks/"):
        from ops_runbooks import by_id

        return by_id(unquote(route.split("/api/runbooks/", 1)[1]))
    return False


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        route = urlsplit(self.path).path
        mime = "application/json"
        body = None
        if route in files:
            body, mime = files[route]
        else:
            data = payload(route)
            if data is None:
                self.send_error(404)
                return
            if data is False:
                self.send_error(404)
                return
            body = json.dumps(data, allow_nan=False).encode()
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
    ThreadingHTTPServer(("127.0.0.1", int(os.getenv("PORT", "8787"))), Handler).serve_forever()
