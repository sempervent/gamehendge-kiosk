import io, json, time
import telemetry as t
import local
from fastapi.testclient import TestClient
from server import app


def test_inventory():
    assert len(t.inventory) >= 1
    assert len({(x["host"], x["job"]) for x in t.inventory}) == len(t.inventory)


def test_ages():
    rows = []
    for x in t.inventory:
        rows.extend([("up", x, 1), ("stamp", x, 900)])
    states = {
        x["job"]: x["state"] for x in t.assemble({"targets": rows}, 1000)["targets"]
    }
    assert states["node-exporter"] == "stale"
    rows.append(("up", t.inventory[0], 0))
    assert t.assemble({"targets": rows}, 1000)["targets"][0]["state"] == "ambiguous"


def test_failure():
    d = t.assemble({}, time.time())
    assert len(d["errors"]) == len(t.groups) and all(
        x["state"] == "missing" for x in d["targets"]
    )


def test_api(monkeypatch, tmp_path):
    monkeypatch.setenv("INCIDENT_DB", str(tmp_path / "incidents.sqlite"))
    def mock(req, timeout):
        if getattr(req, "data", None) is None:
            return io.BytesIO(
                json.dumps(dict(status="success", data=dict(activeTargets=[]))).encode()
            )
        assert b"query=" in req.data
        return io.BytesIO(
            json.dumps(dict(status="success", data=dict(result=[]))).encode()
        )

    monkeypatch.setattr(t, "urlopen", mock)
    t.cache.clear()
    with TestClient(app) as c:
        assert c.get("/api/status").json()["errors"] == []
        assert c.get("/api/operations").json()["schema"] == "gamehendge.operations.v1"
        assert c.get("/api/runbooks").json()["items"]
        assert c.get("/").status_code == 200
        assert c.get("/api/query").status_code == 404
        assert c.get("/healthz").json()["console"] == "0.1.0"
        for url in local.files:
            assert c.get(url).content == local.files[url][0]


def test_native(monkeypatch):
    class Fake:
        def __init__(self, path):
            self.path = path
            self.wfile = io.BytesIO()

        def send_response(self, n):
            assert n == 200

        def send_header(self, *args):
            pass

        def end_headers(self):
            pass

    monkeypatch.setattr(local, "snapshot", lambda: {"ok": True})
    for url, body in [
        ("/healthz", b"0.1.0"),
        ("/api/status", b"true"),
        ("/", b"Gamehendge"),
    ]:
        fake = Fake(url)
        local.Handler.do_GET(fake)
        assert body in fake.wfile.getvalue()


def test_auth_evidence(tmp_path):
    from monitoring.evidence import count_events, publish

    lines = [
        "Failed password for invalid user example",
        "Accepted publickey for example",
        "Failed publickey for example",
        "Ignored Failed password",
        "session closed",
    ]
    assert count_events(lines) == (2, 1)
    publish(tmp_path, "auth", dict(ssh_failures_15m=2))
    assert (tmp_path / "gamehendge_auth.prom").read_text().splitlines()[
        -1
    ] == "gamehendge_ssh_failures_15m 2"


def test_textfile_dir_uses_default_when_exporter_has_no_flag(tmp_path):
    from monitoring.textfile_dir import discover

    proc = tmp_path / "proc"
    cmd = proc / "42" / "cmdline"
    cmd.parent.mkdir(parents=True)
    cmd.write_bytes(b"/usr/bin/prometheus-node-exporter\0")
    default = tmp_path / "textfile"
    default.mkdir()
    assert discover(proc=proc, default=str(default)) == str(default)


def test_textfile_dir_prefers_explicit_exporter_flag(tmp_path):
    from monitoring.textfile_dir import discover

    explicit = tmp_path / "explicit"
    explicit.mkdir()
    proc = tmp_path / "proc"
    cmd = proc / "7" / "cmdline"
    cmd.parent.mkdir(parents=True)
    cmd.write_bytes(
        b"/usr/bin/prometheus-node-exporter\0--collector.textfile.directory="
        + str(explicit).encode()
        + b"\0"
    )
    assert discover(proc=proc, default=str(tmp_path / "missing")) == str(explicit)


def test_inference_collector_separates_inventory_from_accelerator(tmp_path):
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from monitoring.inference import collect, publish

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/tags":
                body = json.dumps({"models": [{"name": "one"}, {"name": "two"}]}).encode()
            elif self.path == "/api/version":
                body = b'{"version":"0.5.1"}'
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        metrics = collect(f"http://127.0.0.1:{server.server_port}", timeout=2)
    finally:
        server.shutdown()
    assert metrics["gamehendge_inference_up"] == 1
    assert metrics["gamehendge_inference_inventory_up"] == 1
    assert metrics["gamehendge_inference_models"] == 2
    assert metrics["gamehendge_inference_accelerator_health"] == 0
    publish(tmp_path, metrics)
    text = (tmp_path / "gamehendge_inference.prom").read_text()
    assert "gamehendge_inference_models 2" in text
    assert "accelerator health" in text


def test_filter_hosts():
    h = next(x["host"] for x in t.inventory if x["job"] == "node-exporter")
    d = t.assemble(
        {
            "security": [
                ("authFails", {"host": h}, 0),
                ("reboot", {"host": "unlisted-test"}, 1),
            ]
        },
        1000,
    )
    assert d["stats"][h]["authFails"] == 0 and "unlisted-test" not in d["stats"]
