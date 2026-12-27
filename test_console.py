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


def test_thermal_throttle_collector_deduplicates_package_counters(tmp_path):
    from monitoring.thermal_throttle import collect, publish

    root = tmp_path / "cpu"
    for cpu, core in (("cpu0", "0"), ("cpu1", "0"), ("cpu2", "1"), ("cpu3", "1")):
        base = root / cpu
        (base / "topology").mkdir(parents=True)
        (base / "thermal_throttle").mkdir()
        (base / "topology" / "physical_package_id").write_text("0\n")
        (base / "topology" / "core_id").write_text(core + "\n")
        (base / "thermal_throttle" / "package_throttle_count").write_text("10\n")
        (base / "thermal_throttle" / "package_throttle_total_time_ms").write_text("2500\n")
        (base / "thermal_throttle" / "package_throttle_max_time_ms").write_text("272\n")
        (base / "thermal_throttle" / "core_throttle_count").write_text("4\n")
        (base / "thermal_throttle" / "core_throttle_total_time_ms").write_text("800\n")
        (base / "thermal_throttle" / "core_throttle_max_time_ms").write_text("200\n")
    metrics = collect(root)
    package_counts = [
        row for row in metrics if row[0] == "gamehendge_cpu_package_throttles_total"
    ]
    core_durations = [
        row for row in metrics if row[0] == "gamehendge_cpu_core_throttle_seconds_total"
    ]
    assert len(package_counts) == 1
    assert package_counts[0][2] == 10
    assert len(core_durations) == 2
    duration = next(
        row for row in metrics if row[0] == "gamehendge_cpu_package_throttle_seconds_total"
    )
    assert duration[2] == 2.5
    out = tmp_path / "textfile"
    out.mkdir()
    publish(out, metrics)
    text = (out / "gamehendge_thermal_throttle.prom").read_text()
    assert "not lost computational throughput" in text
    assert text.count("gamehendge_cpu_package_throttles_total{") == 1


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
    assert metrics["gamehendge_inference_accelerator_established"] == 0
    assert "gamehendge_inference_accelerator_health" not in metrics
    publish(tmp_path, metrics)
    text = (tmp_path / "gamehendge_inference.prom").read_text()
    assert "gamehendge_inference_models 2" in text
    assert "accelerator health" in text
    assert "gamehendge_inference_accelerator_health" not in text


def test_timezone_collector_reports_policy_match(tmp_path):
    from monitoring.timezone import collect, publish

    metrics = collect(zone="America/New_York", now=1768482000)
    assert metrics["policy_match"] == 1
    other = collect(zone="Etc/UTC", now=1768482000)
    assert other["policy_match"] == 0
    publish(tmp_path, metrics)
    text = (tmp_path / "gamehendge_timezone.prom").read_text()
    assert "gamehendge_timezone_policy_match 1" in text
    assert 'zone="America/New_York"' in text


def test_credentials_policy_path(monkeypatch, tmp_path):
    import ops_policy

    cred = tmp_path / "creds"
    cred.mkdir()
    policy = cred / "ops-policy.json"
    policy.write_text('{"retentionDays": 30, "relationships": []}')
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(cred))
    monkeypatch.delenv("OPS_POLICY", raising=False)
    loaded = ops_policy.load()
    assert loaded["retentionDays"] == 30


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
