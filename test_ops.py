import os
import time
from pathlib import Path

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
            "monitor-example": {"cpu": 20, "ram": 40, "load": 0.4, "cpus": 4, "oom": 0, "readonly": 0, "clock": 1, "fileError": 0, "linkErrors": 0, "temp": 45, "iowait": 1, "throttle1h": 0},
            "storage-example": {"cpu": 10, "ram": 50, "load": 0.2, "cpus": 4, "oom": 0, "readonly": 0, "clock": 1, "fileError": 0, "linkErrors": 0, "temp": 40, "iowait": 0, "throttle1h": 0},
            "home": {"available": 7, "entities": 11},
            "storage": {"kioskAt": now - 60, "kioskSmartAt": now - 50, "storageAt": now - 80000},
        },
        "stores": [
            {"host": "nas-example", "job": "qnap", "kind": "Volume", "name": "data", "extra": "QNAP 1", "fields": {"size": 10 * 1024**4, "free": int(0.087 * 10 * 1024**4), "state": "WARNING"}},
            {"host": "storage-example", "job": "node-exporter", "kind": "Pool", "name": "tank", "extra": "", "at": now - 60, "fields": {"size": 10 * 1024**4, "free": int(0.21 * 10 * 1024**4), "state": "ONLINE", "topology": "raidz1-0"}},
            {"host": "storage-example", "job": "node-exporter", "kind": "Member", "name": "wwn-aaa", "extra": "tank", "pool": "tank", "at": now - 60, "fields": {"state": "ONLINE", "checksum": 8, "checksumRise": 0, "read": 0, "write": 0}},
            {"host": "storage-example", "job": "node-exporter", "kind": "Disk", "name": "wwn-aaa", "extra": "", "at": now - 60, "fields": {"smart": 1, "crc": 143, "pending": 0, "reallocated": 0, "uncorrectable": 0, "hot": 31, "hours": 64000}},
            {"host": "storage-example", "job": "node-exporter", "kind": "Source", "name": "ZFS collector", "extra": "", "source": "kioskAt", "at": now - 60, "fields": {}},
            {"host": "monitor-example", "job": "node-exporter", "kind": "Mount", "name": "/", "extra": "ext4", "fields": {"size": 2 * 1024**4, "available": int(0.14 * 2 * 1024**4), "readonly": 0}},
            {"host": "monitor-example", "job": "node-exporter", "kind": "Mount", "name": "/mnt/tela", "extra": "cifs", "fields": {"size": 10 * 1024**4, "available": int(0.087 * 10 * 1024**4), "readonly": 0}},
        ],
        "sensors": [
            {"host": "monitor-example", "chip": "platform_coretemp_0", "sensor": "temp1", "label": "Package id 0", "value": 45, "class": "cpu-package"},
            {"host": "monitor-example", "chip": "nvme_nvme0", "sensor": "temp1", "label": "Composite", "value": 38, "class": "storage"},
            {"host": "storage-example", "chip": "platform_coretemp_0", "sensor": "temp1", "label": "Package id 0", "value": 40, "class": "cpu-package"},
        ],
        "haEntities": [
            {"host": "automation-example", "entity": "sensor.backup_backup_manager_state", "friendlyName": "Backup Backup Manager state", "domain": "sensor", "available": 1, "updatedAt": now - 60},
            {"host": "automation-example", "entity": "sensor.backup_last_successful_automatic_backup", "friendlyName": "Backup Last successful automatic backup", "domain": "sensor", "available": 0, "updatedAt": now - 90000},
            {"host": "automation-example", "entity": "sensor.bedroom_left_side_power", "friendlyName": "Bedroom Left Side Power", "domain": "sensor", "available": 1, "updatedAt": now - 30},
        ],
        "history": {
            "thermal": {"monitor-example": {"peak": 92, "minutesAbove": 40, "excursions": 6, "samples": 120}},
            "crc": {"storage-example:wwn-aaa": [(1000, 143), (4600, 143), (8200, 143)]},
            "checksum": {"storage-example:wwn-aaa": [(1000, 8), (4600, 8), (8200, 8)]},
        },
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


def test_unreadable_policy_raises_clear_error(tmp_path):
    path = tmp_path / "ops-policy.json"
    path.write_text('{"retentionDays": 90}')
    path.chmod(0)
    try:
        if os.access(path, os.R_OK):
            return
        try:
            ops_policy.load(path)
            assert False
        except PermissionError as error:
            assert "Cannot read operational policy" in str(error)
    finally:
        path.chmod(0o644)


def test_manage_installs_readable_policy():
    text = (Path(__file__).resolve().parent / "manage.sh").read_text()
    unit = (Path(__file__).resolve().parent / "gamehendge-console.service").read_text()
    assert "install -m 600 ops-policy.json" in text
    assert "LoadCredential=ops-policy.json:" in unit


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
    assert not any(row["ruleId"] == "GH.ZFS.ERROR.RISE" and row["outcome"] == "Violating" for row in findings)
    data = snapshot()
    data["stores"][2]["fields"]["read"] = 4
    findings = ops_rules.evaluate(data, policy())
    assert not any(row["ruleId"] == "GH.ZFS.ERROR.RISE" and row["outcome"] == "Violating" for row in findings)
    hist = next(row for row in findings if row["ruleId"] == "GH.ZFS.ERROR.HIST")
    assert "Read counter 4" in " ".join(hist["evidence"])


def test_missing_qnap_health_is_coverage_not_healthy():
    findings = ops_rules.evaluate(snapshot(), policy())
    coverage = next(row for row in findings if row["ruleId"] == "GH.QNAP.COVERAGE")
    assert coverage["queue"] == "Improve monitoring"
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
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    coverage = next(row for row in findings if row["ruleId"] == "GH.QNAP.COVERAGE")
    assert volume["outcome"] == "Stale"
    assert coverage["outcome"] == "Stale"
    assert "not treated as current capacity" in " ".join(volume["evidence"])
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
    assert volume["outcome"] == "Normal"
    assert volume["recoveryEligible"] is True
    previous["GH.CAP.VOLUME:volume:nas-example:data"]["severity"] = "P4"
    previous["GH.CAP.VOLUME:volume:nas-example:data"]["queue"] = "Schedule maintenance"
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
    recovered = [{**first[0], "state": "Normal", "outcome": "Normal", "evidence": ["Used 70%"], "immediateRecovery": True}]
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
    finding = {**finding, "immediateRecovery": True, "persistRequired": False}
    ops_incidents.reconcile([finding], 1000, db)
    ops_incidents.reconcile([finding], 1015, db)
    incidents, _ = ops_incidents.reconcile([{**finding, "state": "Normal", "outcome": "Normal"}], 1030, db)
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
    monkeypatch.setattr(ops, "history", lambda snapshot, policy: snapshot.get("history") or {})
    result = ops.evaluate(snapshot(), persist=True, db=tmp_path / "incidents.sqlite")
    assert result["engine"]["state"] == "ok"
    assert result["assessment"] == "Action required"
    assert result["queue"][0]["severity"] in ("P1", "P2")
    assert any(row["ruleId"] == "GH.QNAP.COVERAGE" for row in result["queue"])
    coverage = [row for row in result["queue"] if row["ruleId"] == "GH.SEC.SSH.COVERAGE"]
    assert len(coverage) == 1
    assert "0 of" in coverage[0]["title"]
    assert coverage[0]["runbook"] == "RB.SECURITY.SSH.COVERAGE"


def test_engine_failure_does_not_raise(monkeypatch):
    monkeypatch.setattr(ops.ops_policy, "load", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    result = ops.evaluate(snapshot(), persist=False)
    assert result["engine"]["state"] == "failed"
    assert result["queue"] == []


def _life(**extra):
    data = {"persistSeconds": 30, "recoverSeconds": 90}
    data.update(extra)
    return data


def test_temperature_violation_then_fresh_normal_recovers(tmp_path):
    db = tmp_path / "incidents.sqlite"
    hot = {
        "ruleId": "GH.HOST.TEMP",
        "resourceId": "host:bertha-example",
        "title": "CPU temperature 91 C",
        "severity": "P3",
        "state": "Active",
        "outcome": "Violating",
        "persistRequired": False,
        "evidence": ["CPU package 91 C"],
    }
    ops_incidents.reconcile([hot], 1000, db, lifecycle=_life())
    normal = {**hot, "state": "Normal", "outcome": "Normal", "recoveryEligible": True, "evidence": ["CPU package 52 C"]}
    incidents, _ = ops_incidents.reconcile([normal], 1030, db, lifecycle=_life())
    row = next(item for item in incidents if item["ruleId"] == "GH.HOST.TEMP")
    assert row["state"] == "Recovering"
    incidents, _ = ops_incidents.reconcile([normal], 1130, db, lifecycle=_life())
    row = next(item for item in incidents if item["ruleId"] == "GH.HOST.TEMP")
    assert row["state"] == "Resolved"


def test_temperature_violation_then_missing_stays_unknown(tmp_path):
    db = tmp_path / "incidents.sqlite"
    hot = {
        "ruleId": "GH.HOST.TEMP",
        "resourceId": "host:bertha-example",
        "title": "CPU temperature 91 C",
        "severity": "P3",
        "outcome": "Violating",
        "persistRequired": False,
        "evidence": ["CPU package 91 C"],
    }
    ops_incidents.reconcile([hot], 1000, db, lifecycle=_life())
    missing = {**hot, "outcome": "Stale", "state": "Unknown", "evidence": ["CPU sensor missing"]}
    incidents, _ = ops_incidents.reconcile([missing], 1100, db, lifecycle=_life())
    row = next(item for item in incidents if item["ruleId"] == "GH.HOST.TEMP")
    assert row["state"] == "Unknown"
    omitted, _ = ops_incidents.reconcile([], 1200, db, lifecycle=_life())
    row = next(item for item in omitted if item["ruleId"] == "GH.HOST.TEMP")
    assert row["state"] == "Unknown"


def test_recovery_interrupted_by_renewed_violation(tmp_path):
    db = tmp_path / "incidents.sqlite"
    hot = {
        "ruleId": "GH.HOST.TEMP",
        "resourceId": "host:bertha-example",
        "title": "CPU temperature 91 C",
        "severity": "P3",
        "outcome": "Violating",
        "persistRequired": False,
        "evidence": ["hot"],
    }
    ops_incidents.reconcile([hot], 1000, db, lifecycle=_life())
    normal = {**hot, "outcome": "Normal", "recoveryEligible": True, "evidence": ["cool"]}
    ops_incidents.reconcile([normal], 1030, db, lifecycle=_life())
    incidents, events = ops_incidents.reconcile([hot], 1060, db, lifecycle=_life())
    row = next(item for item in incidents if item["ruleId"] == "GH.HOST.TEMP")
    assert row["state"] == "Active"
    assert row["id"] == "GH.HOST.TEMP:host:bertha-example"
    assert any(event["kind"] == "reactivated" for event in events)


def test_incident_persistence_during_recovery(tmp_path):
    db = tmp_path / "incidents.sqlite"
    hot = {
        "ruleId": "GH.HOST.TEMP",
        "resourceId": "host:bertha-example",
        "title": "CPU temperature 91 C",
        "severity": "P3",
        "outcome": "Violating",
        "persistRequired": False,
        "evidence": ["hot"],
    }
    ops_incidents.reconcile([hot], 1000, db, lifecycle=_life())
    normal = {**hot, "outcome": "Normal", "recoveryEligible": True, "evidence": ["cool"]}
    ops_incidents.reconcile([normal], 1030, db, lifecycle=_life())
    conn = ops_incidents.connect(db)
    stored = ops_incidents.load_all(conn)
    conn.close()
    leftover = next(item for item in stored if item["ruleId"] == "GH.HOST.TEMP")
    leftover["unknownReason"] = "Current evaluation did not return this finding."
    leftover["state"] = "Unknown"
    conn = ops_incidents.connect(db)
    ops_incidents._store(conn, leftover)
    conn.commit()
    conn.close()
    incidents, _ = ops_incidents.reconcile([normal], 1060, db, lifecycle=_life())
    row = next(item for item in incidents if item["ruleId"] == "GH.HOST.TEMP")
    assert row["state"] == "Recovering"
    assert "unknownReason" not in row


def test_historical_thermal_excursions_with_current_normal():
    data = snapshot()
    data["sensors"][0]["value"] = 52
    findings = ops_rules.evaluate(data, policy())
    current = next(row for row in findings if row["ruleId"] == "GH.HOST.TEMP" and row["host"] == "monitor-example")
    hist = next(row for row in findings if row["ruleId"] == "GH.HOST.TEMP.HIST" and row["host"] == "monitor-example")
    assert current["outcome"] == "Normal"
    assert hist["outcome"] == "Violating"
    assert hist["runbook"] == "RB.COMPUTE.THERMAL"
    assert "not a currently active thermal incident" in " ".join(hist["evidence"])
    hot = snapshot()
    hot["sensors"][0]["value"] = 91
    hot_findings = ops_rules.evaluate(hot, policy())
    hot_hist = next(row for row in hot_findings if row["ruleId"] == "GH.HOST.TEMP.HIST" and row["host"] == "monitor-example")
    assert hot_hist["outcome"] == "Violating"
    assert "remain significant" in " ".join(hot_hist["evidence"])


def test_cpu_temperature_is_not_disk_or_max_hwmon():
    data = snapshot()
    data["sensors"] = [
        {"host": "monitor-example", "chip": "platform_coretemp_0", "sensor": "temp1", "label": "Package id 0", "value": 62, "class": "cpu-package"},
        {"host": "monitor-example", "chip": "nvme_nvme0", "sensor": "temp1", "label": "Composite", "value": 91, "class": "storage"},
        {"host": "monitor-example", "chip": "thermal_thermal_zone0", "sensor": "temp0", "label": "acpitz", "value": -263.2, "class": "board"},
    ]
    findings = ops_rules.evaluate(data, policy())
    current = next(row for row in findings if row["ruleId"] == "GH.HOST.TEMP" and row["host"] == "monitor-example")
    assert current["outcome"] == "Normal"
    assert current["runbook"] == "RB.COMPUTE.THERMAL"
    assert "62.0 C" in current["title"]
    assert current["measurements"]["class"] == "cpu-package"


def test_ha_backup_sensors_unavailable_while_service_healthy():
    findings = ops_rules.evaluate(snapshot(), policy())
    service = next(row for row in findings if row["ruleId"] == "GH.IOT.ENTITY")
    backup = next(row for row in findings if row["ruleId"] == "GH.IOT.BACKUP")
    assert service["outcome"] == "Normal"
    assert backup["outcome"] == "Violating"
    assert backup["runbook"] == "RB.HA.BACKUP"
    assert "do not by themselves prove backup failure" in " ".join(backup["evidence"])
    assert "sensor.backup_last_successful_automatic_backup" in " ".join(backup["evidence"])


def test_optional_ha_entities_unavailable():
    data = snapshot()
    data["haEntities"].append(
        {"host": "automation-example", "entity": "sensor.optional_lamp", "friendlyName": "Optional lamp", "domain": "sensor", "available": 0, "updatedAt": 1}
    )
    findings = ops_rules.evaluate(data, policy())
    optional = next(row for row in findings if row["ruleId"] == "GH.IOT.OPTIONAL")
    assert "sensor.optional_lamp" in " ".join(optional["evidence"])
    backup = next(row for row in findings if row["ruleId"] == "GH.IOT.BACKUP")
    assert "sensor.optional_lamp" not in " ".join(backup["evidence"])


def test_aggregated_ssh_coverage_across_hosts():
    findings = ops_rules.evaluate(snapshot(), policy())
    coverage = next(row for row in findings if row["ruleId"] == "GH.SEC.SSH.COVERAGE")
    assert coverage["scope"] == "infrastructure"
    assert "monitor-example" in coverage["hosts"]
    assert "storage-example" in coverage["hosts"]
    assert coverage["resourceId"] == "coverage:ssh"
    assert coverage.get("host") in ("", None)


def test_aggregated_backup_coverage_across_hosts():
    findings = ops_rules.evaluate(snapshot(), policy())
    coverage = next(row for row in findings if row["ruleId"] == "GH.BKP.EVIDENCE")
    assert coverage["resourceId"] == "coverage:backup"
    assert len(coverage["hosts"]) >= 2
    assert coverage["runbook"] == "RB.BACKUP.EVIDENCE"


def test_coverage_specific_recovery_text():
    findings = ops_rules.evaluate(snapshot(), policy())
    ssh = next(row for row in findings if row["ruleId"] == "GH.SEC.SSH.COVERAGE")
    backup = next(row for row in findings if row["ruleId"] == "GH.BKP.EVIDENCE")
    assert "SSH collector" in ssh["recovery"]
    assert "authentication burst" not in ssh["recovery"].lower()
    assert "backup timestamps" in backup["recovery"]
    assert ssh["runbook"] != "RB.SECURITY.SSH"


def test_aging_disks_grouped_by_pool():
    data = snapshot()
    data["stores"].extend(
        [
            {"host": "storage-example", "job": "node-exporter", "kind": "Disk", "name": "wwn-bbb", "extra": "", "at": 1940, "fields": {"smart": 1, "crc": 0, "pending": 0, "reallocated": 0, "uncorrectable": 0, "hot": 30, "hours": 61000}},
            {"host": "storage-example", "job": "node-exporter", "kind": "Member", "name": "wwn-bbb", "extra": "tank", "pool": "tank", "at": 1940, "fields": {"state": "ONLINE", "checksum": 0, "checksumRise": 0, "read": 0, "write": 0}},
        ]
    )
    findings = ops_rules.evaluate(data, policy())
    aged = [row for row in findings if row["ruleId"] == "GH.SMART.AGE" and row["outcome"] == "Violating"]
    assert len(aged) == 1
    assert aged[0]["resourceId"] == "pool:storage-example:tank"
    assert "2 disks" in " ".join(aged[0]["evidence"])
    assert "does not mean a disk has failed" in " ".join(aged[0]["evidence"])


def test_stable_historical_crc_counter():
    findings = ops_rules.evaluate(snapshot(), policy())
    crc = next(row for row in findings if row["ruleId"] == "GH.SMART.CRC" and row["outcome"] == "Violating")
    assert "CRC trend stable" in " ".join(crc["evidence"])
    assert "gauge" in " ".join(crc["evidence"])


def test_increasing_crc_counter():
    data = snapshot()
    data["history"]["crc"]["storage-example:wwn-aaa"] = [(1000, 10), (4600, 20), (8200, 40)]
    findings = ops_rules.evaluate(data, policy())
    crc = next(row for row in findings if row["ruleId"] == "GH.SMART.CRC" and "wwn-aaa" in row["resourceId"])
    assert "CRC trend increasing" in " ".join(crc["evidence"])
    assert crc["severity"] == "P2"


def test_crc_counter_reset():
    data = snapshot()
    data["history"]["crc"]["storage-example:wwn-aaa"] = [(1000, 143), (4600, 143), (8200, 2)]
    findings = ops_rules.evaluate(data, policy())
    crc = next(row for row in findings if row["ruleId"] == "GH.SMART.CRC" and "wwn-aaa" in row["resourceId"])
    assert "CRC trend reset" in " ".join(crc["evidence"])
    assert "not treated as a successful repair" in " ".join(crc["evidence"])


def test_related_checksum_and_crc_evidence():
    findings = ops_rules.evaluate(snapshot(), policy())
    related = next(row for row in findings if row["ruleId"] == "GH.DISK.MAINT" and row["outcome"] == "Violating")
    evidence = " ".join(related["evidence"])
    assert "does not establish that SATA transport errors caused" in evidence
    assert "CRC trend stable" in evidence
    assert "Checksum trend stable" in evidence
    assert related["runbook"] == "RB.DISK.MAINT"
    assert related.get("pool") == "tank"


def test_non_root_filesystem_capacity_pressure():
    findings = ops_rules.evaluate(snapshot(), policy())
    mount = next(row for row in findings if row["ruleId"] == "GH.CAP.FS" and row["resourceId"].endswith("/mnt/tela"))
    assert mount["outcome"] == "Violating"
    assert mount["severity"] == "P2"
    assert mount.get("filesystemClass") == "cifs"


def test_cifs_capacity_available_while_snmp_unavailable():
    data = snapshot()
    data["targets"][2]["state"] = "down"
    findings = ops_rules.evaluate(data, policy())
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    assert volume["outcome"] == "Stale"
    mount = next(row for row in findings if row["ruleId"] == "GH.CAP.FS" and "/mnt/tela" in row["resourceId"])
    assert mount["outcome"] == "Violating"
    assert "does not establish remote RAID health" in " ".join(mount.get("limitations") or [])


def test_duplicate_nas_and_network_mount_capacity_representations():
    data = snapshot()
    data["stores"].append(
        {"host": "nas-example", "job": "node-exporter", "kind": "Mount", "name": "/share", "extra": "cifs", "fields": {"size": 10 * 1024**4, "available": int(0.087 * 10 * 1024**4), "readonly": 0}}
    )
    data["targets"].append({"host": "nas-example", "job": "node-exporter", "state": "up", "stamp": 2000, "interval": 15})
    data["stats"]["nas-example"] = {"cpu": 5, "ram": 20, "load": 0.1, "cpus": 2, "oom": 0, "readonly": 0, "clock": 1, "fileError": 0, "linkErrors": 0}
    data["sensors"].append({"host": "nas-example", "chip": "platform_coretemp_0", "sensor": "temp1", "label": "Package id 0", "value": 40, "class": "cpu-package"})
    findings = ops_rules.evaluate(data, policy())
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    mount = next(row for row in findings if row["resourceId"] == "filesystem:nas-example:/share")
    assert volume["outcome"] == "Violating"
    assert mount["outcome"] == "Not applicable"
    remote = next(row for row in findings if row["resourceId"] == "filesystem:monitor-example:/mnt/tela")
    assert remote["outcome"] == "Violating"
    assert "not summed" in " ".join(remote["evidence"]) or "Possible shared storage" in " ".join(remote["evidence"])


def test_invalid_forecast_resource_identity():
    from ops_eval import valid_forecast_key, attach_forecast
    assert not valid_forecast_key("filesystem:None:/")
    assert not valid_forecast_key("filesystem::/")
    finding = {"evidence": []}
    attach_forecast(finding, {}, "filesystem:None:/")
    assert finding["forecast"]["status"] == "invalid"


def test_insufficient_forecast_history():
    short = ops_forecast.linear_trend([(0, 1), (60, 2), (120, 3)], 8, 6)
    assert short["status"] == "insufficient"
    finding = {"evidence": []}
    from ops_eval import attach_forecast
    attach_forecast(finding, {"filesystem:monitor-example:/": short}, "filesystem:monitor-example:/")
    assert "Forecast unavailable" in " ".join(finding["evidence"])


def test_forecast_attached_to_capacity_finding():
    forecasts = {
        "volume:nas-example:data": {"status": "ok", "kind": "increasing", "hours": 24, "samples": 24, "dailyChange": 10},
        "filesystem:monitor-example:/mnt/tela": {"status": "insufficient", "reason": "Not enough historical samples", "samples": 3},
    }
    findings = ops_rules.evaluate(snapshot(), policy(), forecasts)
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    mount = next(row for row in findings if row["resourceId"] == "filesystem:monitor-example:/mnt/tela")
    assert volume["forecast"]["status"] == "ok"
    assert mount["forecast"]["status"] == "insufficient"


def test_actionable_finding_with_missing_action_downgraded():
    from ops_eval import fill_actions
    finding = fill_actions({"state": "Active", "severity": "P3", "queue": "Investigate", "actions": [], "runbook": ""})
    assert finding["actionable"] is False
    assert finding["severity"] == "Informational"
    assert finding["incomplete"] is True


def test_correct_runbook_selection():
    findings = ops_rules.evaluate(snapshot(), policy())
    temp = next(row for row in findings if row["ruleId"] == "GH.HOST.TEMP" and row.get("host") == "monitor-example")
    assert temp["runbook"] == "RB.COMPUTE.THERMAL"
    books = {book["id"]: book for book in ops_runbooks.load_library()}
    assert "GH.HOST.TEMP" in books["RB.COMPUTE.THERMAL"]["rules"]
    assert "GH.HOST.TEMP" not in books["RB.DISK.TEMP"]["rules"]
    restore_missing = next(row for row in findings if row["ruleId"] == "GH.BKP.RESTORE.MISSING")
    assert restore_missing["runbook"] == "RB.BACKUP.RESTORE.MISSING"
    assert "GH.BKP.RESTORE.MISSING" in books["RB.BACKUP.RESTORE.MISSING"]["rules"]
    assert "GH.BKP.RESTORE.MISSING" not in books["RB.BACKUP.RESTORE"]["rules"]
    crc = next(row for row in findings if row["ruleId"] == "GH.SMART.CRC" and row["outcome"] == "Violating")
    assert crc["runbook"] == "RB.SMART.CRC"


def test_queue_count_consistency(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "forecasts", lambda snapshot, policy: {})
    monkeypatch.setattr(ops, "history", lambda snapshot, policy: snapshot.get("history") or {})
    result = ops.evaluate(snapshot(), persist=True, db=tmp_path / "incidents.sqlite")
    ids = [row["id"] for row in result["queue"]]
    assert len(ids) == len(set(ids))
    assert result["counts"]["total"] == len(result["queue"])
    assert result["counts"]["coverage"] == sum(1 for row in result["queue"] if row["queue"] == "Improve monitoring")
    assert result["counts"]["actNow"] == sum(1 for row in result["queue"] if row["queue"] == "Act now")
    assert (
        result["counts"]["actNow"]
        + result["counts"]["investigate"]
        + result["counts"]["maintenance"]
        + result["counts"]["coverage"]
        == result["counts"]["total"]
    )
    assert result["counts"]["active"] + result["counts"]["recovering"] + result["counts"]["unknown"] == result["counts"]["total"]


def test_recovery_and_resolution_across_backend_restarts(tmp_path):
    db = tmp_path / "incidents.sqlite"
    hot = {
        "ruleId": "GH.HOST.TEMP",
        "resourceId": "host:bertha-example",
        "title": "CPU temperature 91 C",
        "severity": "P3",
        "outcome": "Violating",
        "persistRequired": False,
        "evidence": ["hot"],
    }
    ops_incidents.reconcile([hot], 1000, db, lifecycle=_life())
    normal = {**hot, "outcome": "Normal", "recoveryEligible": True, "evidence": ["cool"]}
    ops_incidents.reconcile([normal], 1030, db, lifecycle=_life())
    conn = ops_incidents.connect(db)
    stored = ops_incidents.load_all(conn)
    conn.close()
    assert next(row for row in stored if row["ruleId"] == "GH.HOST.TEMP")["state"] == "Recovering"
    incidents, _ = ops_incidents.reconcile([normal], 1200, db, lifecycle=_life())
    recovered = next(row for row in incidents if row["ruleId"] == "GH.HOST.TEMP")
    assert recovered["state"] == "Resolved"
    assert "unknownReason" not in recovered


def test_legacy_collector_stale_with_complete_replacement_coverage():
    data = snapshot()
    data["stats"]["storage"] = {"kioskAt": 1940, "kioskSmartAt": 1930, "storageAt": 100}
    findings = ops_rules.evaluate(data, policy())
    writer = next(row for row in findings if row["ruleId"] == "GH.MON.WRITER")
    assert "retirement review" in writer["title"]
    assert "not a loss of storage observability" in " ".join(writer["evidence"])
    assert writer["runbook"] == "RB.STORAGE.WRITER"


def test_legacy_collector_stale_with_incomplete_replacement_coverage():
    data = snapshot()
    data["stats"]["storage"] = {"kioskAt": 100, "kioskSmartAt": 100, "storageAt": 100}
    findings = ops_rules.evaluate(data, policy())
    writer = next(row for row in findings if row["ruleId"] == "GH.MON.WRITER")
    assert "incomplete" in " ".join(writer["evidence"])
    assert writer["severity"] == "P3"


def test_every_evaluation_has_explicit_outcome():
    findings = ops_rules.evaluate(snapshot(), policy())
    assert findings
    for row in findings:
        assert row["outcome"] in ("Normal", "Violating", "Indeterminate", "Stale", "Not applicable", "Evaluation error")
        assert row["ruleId"]
        assert row["resourceId"]
        assert "None" not in row["resourceId"]
        if row.get("actionable"):
            assert row.get("why")
            assert row["why"] != "This condition needs operator review."


def test_capacity_severity_deescalates_without_losing_identity():
    data = snapshot()
    previous = {
        "GH.CAP.VOLUME:volume:nas-example:data": {
            "state": "Active",
            "severity": "P2",
            "queue": "Act now",
        }
    }
    data["stores"][0]["fields"] = {
        "size": 10 * 1024**4,
        "free": int(0.14 * 10 * 1024**4),
        "state": "WARNING",
    }
    findings = ops_rules.evaluate(data, policy(), previous=previous)
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    assert volume["severity"] == "P3"
    assert volume["resourceId"] == "volume:nas-example:data"
    assert "de-escalated" in " ".join(volume["evidence"]).lower()


def test_resource_specific_hysteresis_override():
    cfg = policy()
    cfg["capacity"]["resources"] = {
        "volume:nas-example:data": {"recoverBelow": 73}
    }
    data = snapshot()
    data["stores"][0]["fields"] = {
        "size": 10 * 1024**4,
        "free": int(0.265 * 10 * 1024**4),
        "state": "Ready",
    }
    previous = {
        "GH.CAP.VOLUME:volume:nas-example:data": {
            "state": "Active",
            "severity": "P4",
            "queue": "Schedule maintenance",
        }
    }
    findings = ops_rules.evaluate(data, cfg, previous=previous)
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    assert volume["state"] == "Recovering"
    assert volume["recoverBelow"] == 73


def test_confirmed_shared_storage_consolidates_duplicate_capacity():
    cfg = policy()
    cfg["relationships"] = [
        {
            "kind": "mount-represents-volume",
            "mount": "filesystem:monitor-example:/mnt/tela",
            "volume": "volume:nas-example:data",
            "confirmed": True,
        }
    ]
    findings = ops_rules.evaluate(snapshot(), cfg)
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    mount = next(row for row in findings if row["resourceId"] == "filesystem:monitor-example:/mnt/tela")
    warning = next(row for row in findings if row["ruleId"] == "GH.QNAP.STATE")
    assert volume["outcome"] == "Violating"
    assert "Supporting CIFS observation" in " ".join(volume["evidence"])
    assert mount["outcome"] == "Not applicable"
    assert warning["outcome"] == "Violating"
    assert "cause is not independently confirmed" in " ".join(warning["evidence"])


def test_unconfirmed_shared_storage_keeps_independent_findings():
    findings = ops_rules.evaluate(snapshot(), policy())
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    mount = next(row for row in findings if row["resourceId"] == "filesystem:monitor-example:/mnt/tela")
    assert volume["outcome"] == "Violating"
    assert mount["outcome"] == "Violating"


def test_stale_qnap_keeps_cifs_as_primary_when_relationship_confirmed():
    cfg = policy()
    cfg["relationships"] = [
        {
            "kind": "mount-represents-volume",
            "mount": "filesystem:monitor-example:/mnt/tela",
            "volume": "volume:nas-example:data",
            "confirmed": True,
        }
    ]
    data = snapshot()
    data["targets"][2]["state"] = "down"
    findings = ops_rules.evaluate(data, cfg)
    volume = next(row for row in findings if row["ruleId"] == "GH.CAP.VOLUME")
    mount = next(row for row in findings if row["resourceId"] == "filesystem:monitor-example:/mnt/tela")
    assert volume["outcome"] == "Stale"
    assert mount["outcome"] == "Violating"
    assert "remains the capacity action" in " ".join(mount["evidence"])


def test_thermal_throttle_uses_package_counter_semantics():
    data = snapshot()
    data["sensors"][0]["value"] = 91
    findings = ops_rules.evaluate(data, policy())
    temp = next(row for row in findings if row["ruleId"] == "GH.HOST.TEMP" and row["host"] == "monitor-example")
    assert "package counter" in " ".join(temp["evidence"])
    assert "duplicated per-core" in " ".join(temp["evidence"])
    assert "duration is not currently collected" in " ".join(temp["evidence"])
    assert "not proof of fan failure" in " ".join(temp["evidence"])


def test_thermal_duration_evidence_uses_window_percentage():
    data = snapshot()
    data["sensors"][0]["value"] = 91
    data["stats"]["monitor-example"]["throttleSeconds1h"] = 180
    data["stats"]["monitor-example"]["throttleMaxSeconds"] = 0.272
    data["stats"]["monitor-example"]["throttleDurationAt"] = 1990
    data["stats"]["monitor-example"]["freq"] = 2.1e9
    findings = ops_rules.evaluate(data, policy())
    temp = next(row for row in findings if row["ruleId"] == "GH.HOST.TEMP" and row["host"] == "monitor-example")
    text = " ".join(temp["evidence"])
    assert "180.0s (5.00% of the observation window)" in text
    assert "not lost computational throughput" in text
    assert "0.272s" in text
    hist = next(row for row in findings if row["ruleId"] == "GH.HOST.TEMP.HIST")
    assert "Package throttle duration 1h" in " ".join(hist["evidence"])
    assert sum(1 for row in findings if row["ruleId"] == "GH.HOST.TEMP" and row["host"] == "monitor-example") == 1


def test_inference_coverage_does_not_claim_accelerator_health():
    data = snapshot()
    data["stats"]["ai-example"] = {
        "inferenceUp": 1,
        "inferenceInventory": 1,
        "inferenceModels": 5,
        "inferenceAccelerator": 0,
        "inferenceAt": 1990,
    }
    findings = ops_rules.evaluate(data, policy())
    coverage = next(row for row in findings if row["ruleId"] == "GH.AI.COVERAGE")
    text = " ".join(coverage["evidence"] + coverage.get("limitations", []))
    assert coverage["outcome"] == "Normal"
    assert "5 models" in text
    assert "Accelerator health remains unknown" in text
    assert "successful inference" in text


def test_partial_ssh_coverage_lists_uncovered_hosts():
    data = snapshot()
    data["stats"]["monitor-example"]["authAt"] = 1990
    data["stats"]["monitor-example"]["authFails"] = 0
    findings = ops_rules.evaluate(data, policy())
    coverage = next(row for row in findings if row["ruleId"] == "GH.SEC.SSH.COVERAGE")
    assert "storage-example" in " ".join(coverage["evidence"])
    assert coverage["outcome"] == "Violating"


def test_legacy_writer_retirement_requires_replacement_coverage():
    data = snapshot()
    data["stats"]["storage"] = {"kioskAt": 1940, "kioskSmartAt": 1930, "storageAt": 100}
    findings = ops_rules.evaluate(data, policy())
    writer = next(row for row in findings if row["ruleId"] == "GH.MON.WRITER")
    assert "retirement review" in writer["title"]
    data["stats"]["storage"] = {"kioskAt": 100, "kioskSmartAt": 1930, "storageAt": 100}
    findings = ops_rules.evaluate(data, policy())
    writer = next(row for row in findings if row["ruleId"] == "GH.MON.WRITER")
    assert writer["severity"] == "P3"


def test_manual_completion_does_not_hide_thermal_recurrence():
    cfg = policy()
    cfg["completions"] = {
        "GH.HOST.TEMP.HIST:host:monitor-example": {
            "status": "investigation-completed",
            "note": "reviewed",
        }
    }
    findings = ops_rules.evaluate(snapshot(), cfg)
    hist = next(row for row in findings if row["ruleId"] == "GH.HOST.TEMP.HIST" and row["host"] == "monitor-example")
    assert hist["outcome"] == "Violating"
    assert "remain evaluated from telemetry" in " ".join(hist["evidence"])


def test_utc_persistence_and_eastern_presentation():
    import ops_time

    winter = 1768496400  # 2026-01-15 17:00:00 UTC
    summer = 1784131200  # 2026-07-15 16:00:00 UTC
    assert ops_time.utc_datetime(winter).tzinfo is not None
    assert ops_time.format_eastern(winter).endswith("UTC-05:00")
    assert "12:00:00" in ops_time.format_eastern(winter)
    assert ops_time.format_eastern(summer).endswith("UTC-04:00")
    assert ops_time.eastern_offset_hours(winter) == -5
    assert ops_time.eastern_offset_hours(summer) == -4
    spring = 1772953200  # 2026-03-08 07:00:00 UTC = 03:00 EDT
    assert "03:00:00" in ops_time.format_eastern(spring)
    assert ops_time.eastern_offset_hours(spring) == -4
    autumn_edt = 1793511000  # 2026-11-01 05:30:00 UTC = 01:30 EDT
    autumn_est = 1793514600  # 2026-11-01 06:30:00 UTC = 01:30 EST
    assert "01:30:00" in ops_time.format_eastern(autumn_edt)
    assert ops_time.format_eastern(autumn_edt).endswith("UTC-04:00")
    assert "01:30:00" in ops_time.format_eastern(autumn_est)
    assert ops_time.format_eastern(autumn_est).endswith("UTC-05:00")


def test_missing_sync_metrics_are_not_healthy():
    data = snapshot()
    data["stats"]["monitor-example"].pop("clock")
    findings = ops_rules.evaluate(data, policy())
    clock = next(row for row in findings if row["ruleId"] == "GH.HOST.CLOCK" and row["host"] == "monitor-example")
    assert clock["outcome"] == "Indeterminate"
    assert "not a synchronized clock" in " ".join(clock["evidence"])
    offset = next(row for row in findings if row["ruleId"] == "GH.HOST.CLOCK.OFFSET" and row["host"] == "monitor-example")
    assert offset["outcome"] == "Indeterminate"


def test_sustained_clock_offset_uses_policy_thresholds():
    data = snapshot()
    data["stats"]["monitor-example"]["clockOffset"] = 1.5
    findings = ops_rules.evaluate(data, policy())
    offset = next(row for row in findings if row["ruleId"] == "GH.HOST.CLOCK.OFFSET" and row["host"] == "monitor-example")
    assert offset["outcome"] == "Violating"
    assert offset["severity"] == "P3"
    assert offset["persistRequired"] is True
    assert "timezone difference is not clock drift" in " ".join(offset["evidence"])


def test_future_collector_timestamp_is_not_fresh_success():
    data = snapshot()
    data["stats"]["monitor-example"]["authAt"] = 2100
    data["stats"]["monitor-example"]["authFails"] = 0
    findings = ops_rules.evaluate(data, policy())
    future = next(row for row in findings if row["ruleId"] == "GH.MON.FUTURE")
    assert future["outcome"] == "Violating"
    assert "not treated as fresh success" in " ".join(future["evidence"])


def test_prometheus_outage_does_not_claim_infrastructure_failure():
    data = snapshot(errors=["targets", "compute"], targets=[
        {"host": "monitor-example", "job": "node-exporter", "state": "missing", "stamp": 0, "interval": 15},
        {"host": "storage-example", "job": "node-exporter", "state": "missing", "stamp": 0, "interval": 15},
    ])
    findings = ops_rules.evaluate(data, policy())
    promo = next(row for row in findings if row["ruleId"] == "GH.MON.PROM")
    text = " ".join(promo["evidence"])
    assert "not proof that monitored infrastructure failed" in text
    assert "remain unresolved" in text
    assert not any(row["ruleId"] == "GH.MON.TARGET" and row["outcome"] == "Violating" for row in findings)


def test_planned_maintenance_window_requires_operator_bounds():
    cfg = policy()
    cfg["maintenanceWindow"] = {"start": 1900, "end": 2100, "resource": "monitor-example"}
    data = snapshot(errors=["targets"], targets=[
        {"host": "monitor-example", "job": "node-exporter", "state": "missing", "stamp": 0, "interval": 15},
    ])
    findings = ops_rules.evaluate(data, cfg)
    planned = next(row for row in findings if row["ruleId"] == "GH.MON.MAINT")
    assert "maintenance window is active" in " ".join(planned["evidence"])
    findings = ops_rules.evaluate(data, policy())
    assert not any(row["ruleId"] == "GH.MON.MAINT" for row in findings)


def test_timezone_unverified_is_not_clock_drift():
    findings = ops_rules.evaluate(snapshot(), policy())
    zone = next(row for row in findings if row["ruleId"] == "GH.HOST.TIMEZONE" and row["host"] == "monitor-example")
    assert zone["outcome"] == "Violating"
    assert zone["queue"] == "Improve monitoring"
    assert "UTC system clock can still be synchronized" in " ".join(zone["evidence"])
    assert "not clock drift" in " ".join(zone["evidence"])


def test_clock_discontinuity_is_not_timezone_difference():
    data = snapshot()
    data["stats"]["monitor-example"]["nodeTime"] = 1900
    findings = ops_rules.evaluate(data, policy())
    skew = next(row for row in findings if row["ruleId"] == "GH.HOST.CLOCK.SKEW" and row["host"] == "monitor-example")
    text = " ".join(skew["evidence"])
    assert skew["outcome"] == "Violating"
    assert "UTC sample time" in text
    assert "clock discontinuity" in text
    assert "timezone" not in skew["title"].lower()


def test_cross_host_timestamps_share_eastern_presentation():
    import ops_time

    event = 1768496400
    left = ops_time.format_eastern(event)
    right = ops_time.format_eastern(event)
    assert left == right
    assert left.endswith("UTC-05:00")
    assert ops_time.utc_datetime(event).timestamp() == event


def test_monitoring_recovery_does_not_falsely_resolve_incidents(tmp_path):
    db = tmp_path / "incidents.sqlite"
    hot = {
        "ruleId": "GH.HOST.TEMP",
        "resourceId": "host:monitor-example",
        "title": "CPU temperature 91 C",
        "severity": "P3",
        "outcome": "Violating",
        "persistRequired": False,
        "evidence": ["CPU package 91 C"],
    }
    ops_incidents.reconcile([hot], 1000, db, lifecycle=_life())
    missing = {**hot, "outcome": "Stale", "state": "Unknown", "evidence": ["Monitoring unavailable"]}
    incidents, _ = ops_incidents.reconcile([missing], 1100, db, lifecycle=_life())
    row = next(item for item in incidents if item["ruleId"] == "GH.HOST.TEMP")
    assert row["state"] == "Unknown"
    recovered = {**hot, "outcome": "Violating", "evidence": ["CPU package 91 C"]}
    incidents, _ = ops_incidents.reconcile([recovered], 1200, db, lifecycle=_life())
    row = next(item for item in incidents if item["ruleId"] == "GH.HOST.TEMP")
    assert row["state"] == "Active"
    assert row["firstObserved"] == 1000
    resolved = [item for item in incidents if item.get("state") == "Resolved"]
    assert not any(item["ruleId"] == "GH.HOST.TEMP" for item in resolved)


def test_thermal_counter_reset_does_not_use_cumulative_duration():
    data = snapshot()
    data["sensors"][0]["value"] = 91
    data["stats"]["monitor-example"]["throttleSeconds1h"] = 12
    data["stats"]["monitor-example"]["throttleDurationAt"] = 1990
    findings = ops_rules.evaluate(data, policy())
    temp = next(row for row in findings if row["ruleId"] == "GH.HOST.TEMP" and row["host"] == "monitor-example")
    text = " ".join(temp["evidence"])
    assert "12.0s" in text
    assert "0.33%" in text
    data["stats"]["monitor-example"].pop("throttleDurationAt")
    findings = ops_rules.evaluate(data, policy())
    temp = next(row for row in findings if row["ruleId"] == "GH.HOST.TEMP" and row["host"] == "monitor-example")
    assert "duration is not currently collected" in " ".join(temp["evidence"])


def test_reconciliation_evidence_on_resolution(tmp_path):
    db = tmp_path / "incidents.sqlite"
    hot = {
        "ruleId": "GH.HOST.TEMP",
        "resourceId": "host:bertha-example",
        "title": "CPU temperature 91 C",
        "severity": "P3",
        "outcome": "Violating",
        "persistRequired": False,
        "evidence": ["CPU package 91 C"],
        "recovery": "CPU temperature remains below 75 C.",
    }
    ops_incidents.reconcile([hot], 1000, db, lifecycle=_life())
    normal = {**hot, "outcome": "Normal", "recoveryEligible": True, "evidence": ["CPU package 52 C"]}
    ops_incidents.reconcile([normal], 1030, db, lifecycle=_life())
    incidents, _ = ops_incidents.reconcile([normal], 1200, db, lifecycle=_life())
    row = next(item for item in incidents if item["ruleId"] == "GH.HOST.TEMP")
    assert row["state"] == "Resolved"
    assert row["originalObservation"] == ["CPU package 91 C"]
    assert row["latestObservation"] == ["CPU package 52 C"]
    assert row["recoveryTimestamp"] == 1200
    assert "75 C" in row["recoveryCriteria"]


def test_http_500_monitoring_path_is_not_exporter_unavailable():
    data = snapshot()
    data["targets"][2].update(
        {"state": "down", "seconds": 27, "samples": 0, "lastError": "server returned HTTP status 500"}
    )
    findings = ops_rules.evaluate(data, policy())
    path = next(row for row in findings if row["ruleId"] == "GH.MON.TARGET" and row.get("host") == "nas-example")
    assert "exporter-error" in " ".join(path["evidence"])
    assert "exporter-unavailable" not in " ".join(path["evidence"])
