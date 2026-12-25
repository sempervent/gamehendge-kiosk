import time

import ops
import ops_forecast
import ops_incidents
import ops_policy
import ops_rules
import ops_runbooks


def policy():
    return ops_policy.load("/no/such/policy.json")


def snapshot(**extra):
    now = extra.pop("at", 2000)
    data = {
        "at": now,
        "roles": {
            "monitor": "monitor-example",
            "storage": "storage-example",
            "nas": "nas-example",
            "automation": "automation-example",
            "ai": "ai-example",
            "secondary": "secondary-example",
        },
        "targets": [
            {"host": "monitor-example", "job": "node-exporter", "state": "up", "stamp": now, "interval": 15},
            {"host": "storage-example", "job": "node-exporter", "state": "up", "stamp": now, "interval": 15},
            {"host": "nas-example", "job": "qnap", "state": "up", "stamp": now, "interval": 120},
            {"host": "automation-example", "job": "homeassistant", "state": "up", "stamp": now, "interval": 60},
        ],
        "stats": {
            "monitor-example": {"cpu": 20, "ram": 40, "load": 0.4, "cpus": 4, "oom": 0, "readonly": 0, "clock": 1, "fileError": 0, "linkErrors": 0, "temp": 45},
            "storage-example": {"cpu": 10, "ram": 50, "load": 0.2, "cpus": 4, "oom": 0, "readonly": 0, "clock": 1, "fileError": 0, "linkErrors": 0, "temp": 40},
            "home": {"available": 7, "entities": 11},
            "storage": {"kioskAt": now - 60, "storageAt": now - 80000},
        },
        "stores": [
            {"host": "nas-example", "job": "qnap", "kind": "Volume", "name": "data", "extra": "QNAP 1", "fields": {"size": 10 * 1024**4, "free": int(0.087 * 10 * 1024**4), "state": "WARNING"}},
            {"host": "storage-example", "job": "node-exporter", "kind": "Pool", "name": "tank", "extra": "", "at": now - 60, "fields": {"size": 10 * 1024**4, "free": int(0.21 * 10 * 1024**4), "state": "ONLINE", "topology": "raidz1-0"}},
            {"host": "storage-example", "job": "node-exporter", "kind": "Member", "name": "wwn-aaa", "extra": "tank", "pool": "tank", "at": now - 60, "fields": {"state": "ONLINE", "checksum": 8, "checksumRise": 0, "read": 0, "write": 0}},
            {"host": "storage-example", "job": "node-exporter", "kind": "Disk", "name": "wwn-aaa", "extra": "", "at": now - 60, "fields": {"smart": 1, "crc": 143, "pending": 0, "reallocated": 0, "uncorrectable": 0, "hot": 31, "hours": 64000}},
            {"host": "storage-example", "job": "node-exporter", "kind": "Source", "name": "ZFS collector", "extra": "", "source": "kioskAt", "at": now - 60, "fields": {}},
            {"host": "monitor-example", "job": "node-exporter", "kind": "Mount", "name": "/", "extra": "ext4", "fields": {"size": 2 * 1024**4, "available": int(0.14 * 2 * 1024**4), "readonly": 0}},
        ],
        "errors": [],
    }
    data.update(extra)
    return data


def test_policy_rejects_contradictory_thresholds(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"capacity":{"volume":{"advisory":90,"warning":80,"urgent":70,"critical":60}}}')
    try:
        ops_policy.load(path)
        assert False
    except ValueError:
        pass


def test_capacity_uses_percent_and_free_bytes():
    findings = ops_rules.evaluate(snapshot(), policy())
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    assert volume["state"] == "Active"
    assert volume["severity"] == "P2"
    assert any(item.startswith("Available ") for item in volume["evidence"])
    root = next(row for row in findings if row["ruleId"] == "GH.CAP.FS")
    assert root["severity"] == "P3"


def test_historical_errors_are_not_active_failures():
    findings = ops_rules.evaluate(snapshot(), policy())
    hist = next(row for row in findings if row["ruleId"] == "GH.ZFS.ERROR.HIST")
    crc = next(row for row in findings if row["ruleId"] == "GH.SMART.CRC")
    assert hist["severity"] == "P3"
    assert "not an active disk failure" in " ".join(hist["evidence"])
    assert "not proven media failure" in " ".join(crc["evidence"])
    assert not any(row["ruleId"] == "GH.ZFS.ERROR.RISE" for row in findings)
    data = snapshot()
    data["stores"][2]["fields"]["read"] = 4
    findings = ops_rules.evaluate(data, policy())
    assert not any(row["ruleId"] == "GH.ZFS.ERROR.RISE" for row in findings)
    hist = next(row for row in findings if row["ruleId"] == "GH.ZFS.ERROR.HIST")
    assert "Read counter 4" in " ".join(hist["evidence"])


def test_missing_qnap_health_is_coverage_not_healthy():
    findings = ops_rules.evaluate(snapshot(), policy())
    coverage = next(row for row in findings if row["ruleId"] == "GH.QNAP.COVERAGE")
    assert coverage["queue"] == "Improve monitoring coverage"
    assert "does not establish healthy RAID" in " ".join(coverage["evidence"])


def test_stale_writer_does_not_fail_hardware():
    findings = ops_rules.evaluate(snapshot(), policy())
    writer = next(row for row in findings if row["ruleId"] == "GH.MON.WRITER")
    assert writer["severity"] == "P4"
    assert "not a hardware failure" not in writer["title"].lower()
    assert "Dedicated ZFS collector" in " ".join(writer["evidence"])


def test_down_or_stale_storage_is_not_current_health():
    data = snapshot()
    data["targets"][2]["state"] = "down"
    findings = ops_rules.evaluate(data, policy())
    assert not any(row["ruleId"] == "GH.CAP.VOLUME" for row in findings)
    assert not any(row["ruleId"] == "GH.QNAP.COVERAGE" for row in findings)
    assert any(row["ruleId"] == "GH.MON.TARGET" and row.get("host") == "nas-example" and row["state"] == "Active" for row in findings)
    stale = snapshot()
    stale["stores"][1]["at"] = 1
    stale["stores"][2]["at"] = 1
    stale["stores"][4]["at"] = 1
    findings = ops_rules.evaluate(stale, policy())
    assert not any(row["ruleId"] == "GH.ZFS.ERROR.HIST" for row in findings)
    collector = next(row for row in findings if row["ruleId"] == "GH.MON.COLLECTOR")
    assert "not a hardware failure" in " ".join(collector["evidence"])


def test_capacity_hysteresis_holds_recovery():
    data = snapshot()
    data["stores"][0]["fields"] = {"size": 10 * 1024**4, "free": int(0.27 * 10 * 1024**4), "state": "Ready"}
    previous = {
        "GH.CAP.VOLUME:volume:nas-example:data": {
            "state": "Active",
            "severity": "P2",
            "queue": "Act now",
        }
    }
    findings = ops_rules.evaluate(data, policy(), previous=previous)
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    assert volume["state"] == "Recovering"
    data["stores"][0]["fields"] = {"size": 10 * 1024**4, "free": int(0.29 * 10 * 1024**4), "state": "Ready"}
    findings = ops_rules.evaluate(data, policy(), previous=previous)
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    assert volume["state"] == "Normal"


def test_expected_offline_is_not_an_outage():
    data = snapshot()
    data["targets"].append({"host": "offline-example", "job": "node-exporter", "state": "down", "stamp": 1, "interval": 15})
    cfg = policy()
    cfg["expectedOffline"] = ["offline-example"]
    findings = ops_rules.evaluate(data, cfg)
    expected = next(row for row in findings if row["resourceId"] == "target:offline-example:node-exporter")
    assert expected["state"] == "Not applicable"
    assert not any(row["ruleId"] == "GH.MON.TARGET" and row.get("host") == "offline-example" and row["state"] == "Active" for row in findings)


def test_unknown_does_not_resolve_active_incident(tmp_path):
    db = tmp_path / "incidents.sqlite"
    first = [
        {
            "ruleId": "GH.CAP.VOLUME",
            "resourceId": "volume:nas-example:data",
            "title": "data capacity pressure",
            "severity": "P2",
            "state": "Active",
            "evidence": ["Used 91%"],
        }
    ]
    ops_incidents.reconcile(first, 1000, db)
    unknown = [{**first[0], "state": "Unknown", "evidence": ["Capacity measurements missing"]}]
    incidents, _ = ops_incidents.reconcile(unknown, 1100, db)
    row = next(item for item in incidents if item["id"].startswith("GH.CAP.VOLUME"))
    assert row["state"] == "Unknown"
    recovered = [{**first[0], "state": "Normal", "evidence": ["Used 70%"]}]
    incidents, _ = ops_incidents.reconcile(recovered, 1200, db)
    row = next(item for item in incidents if item["id"].startswith("GH.CAP.VOLUME"))
    assert row["state"] == "Resolved"
    conn = ops_incidents.connect(db)
    conn.close()
    incidents, _ = ops_incidents.reconcile(recovered, 1300, db)
    row = next(item for item in incidents if item["id"].startswith("GH.CAP.VOLUME"))
    assert row["state"] == "Resolved"


def test_stable_identity_and_recurrence(tmp_path):
    db = tmp_path / "incidents.sqlite"
    finding = {
        "ruleId": "GH.MON.TARGET",
        "resourceId": "target:nas-example:qnap",
        "title": "nas down",
        "severity": "P2",
        "state": "Active",
        "evidence": ["down"],
    }
    ops_incidents.reconcile([finding], 1000, db)
    ops_incidents.reconcile([finding], 1015, db)
    incidents, _ = ops_incidents.reconcile([{**finding, "state": "Normal"}], 1030, db)
    row = next(item for item in incidents if item["ruleId"] == "GH.MON.TARGET")
    assert row["occurrenceCount"] == 1
    incidents, events = ops_incidents.reconcile([finding], 2000, db)
    row = next(item for item in incidents if item["ruleId"] == "GH.MON.TARGET")
    assert row["occurrenceCount"] == 2
    assert any(event["kind"] == "recurrence" for event in events)


def test_forecast_requires_history_and_detects_flat_and_growth():
    short = ops_forecast.linear_trend([(0, 1), (60, 2)], 8, 6)
    assert short["status"] == "insufficient"
    growing = [(i * 3600, 100 + i * 10) for i in range(12)]
    trend = ops_forecast.linear_trend(growing, 8, 6)
    assert trend["status"] == "ok" and trend["kind"] == "increasing"
    flat = [(i * 3600, 100) for i in range(12)]
    assert ops_forecast.linear_trend(flat, 8, 6)["kind"] == "flat"
    falling = [(i * 3600, 200 - i * 5) for i in range(12)]
    assert ops_forecast.linear_trend(falling, 8, 6)["kind"] == "decreasing"
    assert ops_forecast.time_to_threshold(100, 200, 0) is None


def test_runbooks_validate_and_reject_unsafe_labels():
    books = ops_runbooks.load_library()
    assert len(books) >= 24
    rendered = ops_runbooks.render_commands(["zpool status {pool}"], {"pool": "tank"})
    assert rendered[0]["rendered"] == "zpool status tank"
    try:
        ops_runbooks.safe_value("tank; rm -rf /")
        assert False
    except ValueError:
        pass
    missing = ops_runbooks.render_commands(["zpool status {pool}"], {})
    assert missing[0]["rendered"] is None


def test_engine_survives_and_prioritizes(tmp_path, monkeypatch):
    monkeypatch.setenv("INCIDENT_DB", str(tmp_path / "incidents.sqlite"))
    monkeypatch.setattr(ops, "forecasts", lambda snapshot, policy: {})
    result = ops.evaluate(snapshot(), persist=True, db=tmp_path / "incidents.sqlite")
    assert result["engine"]["state"] == "ok"
    assert result["assessment"] == "Action required"
    assert result["queue"][0]["severity"] in ("P1", "P2")
    assert any(row["ruleId"] == "GH.QNAP.COVERAGE" for row in result["queue"])
    coverage = [row for row in result["queue"] if row["ruleId"] == "GH.SEC.SSH"]
    assert len(coverage) == 1


def test_engine_failure_does_not_raise(monkeypatch):
    monkeypatch.setattr(ops.ops_policy, "load", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    result = ops.evaluate(snapshot(), persist=False)
    assert result["engine"]["state"] == "failed"
    assert result["queue"] == []
