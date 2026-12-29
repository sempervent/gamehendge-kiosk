"""Regression coverage for GH-DASH-1227 operational display semantics."""

import json
from pathlib import Path

import ops
import ops_backup
import ops_fixture
import ops_fleet
import ops_gatus
import ops_inventory
import ops_maint
import ops_policy
import ops_rules
import ops_time
from test_ops import policy, snapshot


def _eval(data, cfg=None, persist=False, db=None):
    cfg = cfg or policy()
    if persist:
        return ops.evaluate(data, persist=True, db=db)
    findings = ops_rules.evaluate(data, cfg)
    return findings


def test_prometheus_recovery_emits_normal_prom_finding():
    findings = ops_rules.evaluate(snapshot(), policy())
    promo = next(row for row in findings if row["ruleId"] == "GH.MON.PROM")
    assert promo["outcome"] == "Normal"
    assert "does not by itself resolve" in " ".join(promo["evidence"])


def test_prometheus_unavailable_does_not_mark_fleet_down():
    data = ops_fixture.scenario("prometheus-unavailable")
    cfg = policy()
    cfg["maintenanceRegister"] = data["maintenanceRegister"]
    fleet = ops_fleet.fleet_state(data, cfg, ops_maint.load_register(cfg, data["at"]), data["at"])
    assert fleet["sourceFailure"] == "prometheus"
    assert all(row["observedAvailability"] == "unknown" for row in fleet["hosts"])
    assert all(row["monitoringState"] == "unavailable" for row in fleet["hosts"])
    findings = ops_rules.evaluate(data, cfg)
    promo = next(row for row in findings if row["ruleId"] == "GH.MON.PROM")
    assert promo["outcome"] == "Violating"
    assert not any(
        row["ruleId"] == "GH.MON.TARGET" and row["outcome"] == "Violating" for row in findings
    )


def test_intentionally_offline_is_not_an_incident():
    data = ops_fixture.scenario("fleet-unknown-offline")
    cfg = policy()
    cfg["expectedOffline"] = data["expectedOffline"]
    fleet = ops_fleet.fleet_state(data, cfg, [], data["at"])
    offline = next(row for row in fleet["hosts"] if row["host"] == "pi-ai")
    stale = next(row for row in fleet["hosts"] if row["host"] == "pi-hole")
    assert offline["desiredState"] == "intentionally-offline"
    assert offline["incident"] is False
    assert stale["monitoringState"] == "collector-stale"
    assert stale["observedAvailability"] == "unknown"


def test_unknown_host_without_collector():
    data = snapshot()
    data["targets"] = [row for row in data["targets"] if row["host"] != "storage-example"]
    fleet = ops_fleet.fleet_state(data, policy(), [], data["at"])
    host = next(row for row in fleet["hosts"] if row["host"] == "storage-example")
    assert host["monitoringState"] == "collector-missing"
    assert host["displayState"] == "collector-missing"


def test_planned_and_active_maintenance_from_register_not_scrapes():
    planned = ops_fixture.scenario("bertha-planned-maintenance")
    cfg = policy()
    cfg["maintenanceRegister"] = planned["maintenanceRegister"]
    records = ops_maint.load_register(cfg, planned["at"])
    assert records[0]["state"] == "planned"
    findings = ops_rules.evaluate(planned, cfg)
    maint = next(row for row in findings if row["ruleId"] == "GH.MAINT.RECORD" and "bertha" in row["title"])
    assert "SYNTHETIC" in " ".join(maint["evidence"])
    assert "Failed scrapes are not treated as planned maintenance." not in " ".join(maint["evidence"])
    down = snapshot(errors=["targets"], targets=[
        {"host": "monitor-example", "job": "node-exporter", "state": "missing", "stamp": 0, "interval": 15},
    ])
    findings = ops_rules.evaluate(down, policy())
    assert not any(row["ruleId"] == "GH.MAINT.RECORD" and row["outcome"] == "Violating" for row in findings)


def test_maintenance_expiration_and_recovery_verification():
    now = 5000
    expired = ops_maint.derive_state(
        {
            "state": "planned",
            "expectedStart": 1000,
            "expectedCompletion": 2000,
            "actualStart": None,
            "actualCompletion": None,
        },
        now,
    )
    assert expired == "expired"
    recovery = ops_maint.derive_state(
        {
            "state": "recovery-verification",
            "expectedStart": 1000,
            "actualStart": 1100,
            "expectedCompletion": 2000,
            "actualCompletion": 2100,
            "recoveryStatus": "in-progress",
        },
        now,
    )
    assert recovery == "recovery-verification"
    data = ops_fixture.scenario("bertha-recovery-verification")
    cfg = policy()
    cfg["maintenanceRegister"] = data["maintenanceRegister"]
    records = ops_maint.load_register(cfg, data["at"])
    assert records[0]["state"] == "recovery-verification"
    assert records[0]["preObservations"]["cpuTemp"] == 83.0
    assert records[0]["postObservations"]["cpuTemp"] == 58.0


def test_queue_semantics_do_not_add_overlapping_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "forecasts", lambda snapshot, policy: {})
    monkeypatch.setattr(ops, "history", lambda snapshot, policy: snapshot.get("history") or {})
    result = ops.evaluate(snapshot(), persist=True, db=tmp_path / "incidents.sqlite")
    counts = result["counts"]
    assert counts["total"] == result["queueTotal"] == len(result["queue"])
    assert (
        counts["actNow"] + counts["investigate"] + counts["maintenance"] + counts["coverage"]
        == counts["total"]
    )
    assert counts["active"] + counts["recovering"] + counts["unknown"] == counts["total"]
    assert "not additional incidents" in result["queueSemantics"]["note"]
    assert counts["urgent"] <= counts["total"]


def test_tela_capacity_independent_of_snmp_failure():
    data = ops_fixture.scenario("tela-capacity-snmp-unavailable")
    findings = ops_rules.evaluate(data, policy())
    mount = next(
        row
        for row in findings
        if row["ruleId"] == "GH.CAP.FS" and row.get("resourceId") == "filesystem:bertha:/mnt/tela"
    )
    coverage = next(row for row in findings if row["ruleId"] == "GH.QNAP.COVERAGE")
    vendor = next(row for row in findings if row["ruleId"] == "GH.QNAP.STATE")
    assert mount["outcome"] == "Violating"
    assert coverage["freshness"] == "stale" or coverage["outcome"] in ("Stale", "Violating")
    assert vendor["outcome"] in ("Stale", "Unknown") or vendor.get("freshness") == "stale"
    text = " ".join(vendor.get("evidence") or [])
    assert "RAID" not in vendor["title"] or "not" in text.lower()
    assert "confirmed RAID fault" in " ".join(vendor.get("evidence") or []) or "unknown" in vendor["title"].lower()


def test_missing_backup_evidence_and_ha_sensors():
    data = ops_fixture.scenario("backup-evidence-missing")
    findings = ops_rules.evaluate(data, policy())
    backup = next(row for row in findings if row["ruleId"] == "GH.BKP.EVIDENCE")
    ha = next(row for row in findings if row["ruleId"] == "GH.IOT.BACKUP")
    classified = ops_backup.classify_host({}, data["at"])
    home = ops_backup.classify_home_assistant(data["haEntities"], True)
    assert "0 of" in backup["title"]
    assert classified["state"] == "evidence-unavailable"
    assert classified["checksumProvesRestore"] is False
    assert home["homeAssistant"] == "online"
    assert home["backupEvidence"] == "evidence-unavailable"
    assert "do not prove Home Assistant itself is unavailable" in home["note"]
    assert "do not by themselves prove backup failure" in " ".join(ha["evidence"])


def test_checksum_is_not_restore_verification():
    row = ops_backup.classify_host({"backupAt": 1000, "backupIntegrity": 1}, 1100)
    assert row["state"] == "integrity-verified"
    assert row["recoverable"] is False
    assert "checksum is not a restore test" in row["nextAction"].lower()


def test_clock_skew_without_timex_fault_is_not_confirmed_drift():
    data = snapshot()
    data["stats"]["monitor-example"]["nodeTime"] = 1985
    data["stats"]["monitor-example"]["clock"] = 1
    data["stats"]["monitor-example"]["clockOffset"] = 0.004
    data["targets"][0]["seconds"] = 0.2
    findings = ops_rules.evaluate(data, policy())
    skew = next(row for row in findings if row["ruleId"] == "GH.HOST.CLOCK.SKEW" and row["host"] == "monitor-example")
    text = " ".join(skew["evidence"])
    assert skew["outcome"] == "Violating"
    assert "not necessarily actual clock drift" in text
    assert "confirmedDrift" in (skew.get("measurements") or {})
    assert skew["measurements"]["confirmedDrift"] is False


def test_clock_skew_normal_when_within_policy():
    data = snapshot()
    data["stats"]["monitor-example"]["nodeTime"] = 2000
    findings = ops_rules.evaluate(data, policy())
    skew = next(row for row in findings if row["ruleId"] == "GH.HOST.CLOCK.SKEW" and row["host"] == "monitor-example")
    assert skew["outcome"] == "Normal"


def test_timezone_metadata_disagreement_is_not_effective_timezone_proof():
    data = snapshot()
    data["stats"]["monitor-example"]["timezoneMatch"] = 0
    data["stats"]["monitor-example"]["timezoneAt"] = 2000
    data["stats"]["monitor-example"]["timezoneOffset"] = -18000
    findings = ops_rules.evaluate(data, policy())
    zone = next(row for row in findings if row["ruleId"] == "GH.HOST.TIMEZONE" and row["host"] == "monitor-example")
    text = " ".join(zone["evidence"])
    assert "not proof that the effective runtime timezone is incorrect" in text
    assert "not clock drift" in text


def test_package_sensor_disagreement_keeps_coretemp_and_records_conflict(monkeypatch):
    monkeypatch.setattr(ops, "forecasts", lambda snapshot, policy: {})
    monkeypatch.setattr(ops, "history", lambda snapshot, policy: snapshot.get("history") or {})
    data = snapshot()
    data["sensors"] = [
        {
            "host": "monitor-example",
            "chip": "platform_coretemp_0",
            "sensor": "temp1",
            "label": "Package id 0",
            "value": 63.0,
            "class": "cpu-package",
        },
        {
            "host": "monitor-example",
            "chip": "thermal_zone_3",
            "sensor": "3",
            "label": "x86_pkg_temp",
            "value": 84.0,
            "class": "cpu-package",
        },
        {
            "host": "monitor-example",
            "chip": "thermal_zone_0",
            "sensor": "0",
            "label": "acpitz",
            "value": -263.2,
            "class": "board",
        },
    ]
    thermal = ops._thermal_visibility(data, policy(), [])
    row = next(item for item in thermal["hosts"] if item["host"] == "monitor-example")
    assert row["currentC"] == 63.0
    assert row["sensor"] == "Package id 0"
    assert row["packageConflict"] is True
    assert row["alternatePackage"][0]["value"] == 84.0


def test_dst_transitions_use_america_new_york():
    spring = 1772953200  # 2026-03-08 07:00:00 UTC = 02:00 EST before jump? verify via helper
    # Use explicit known instants.
    before_spring = 1772949600  # 2026-03-08 06:00 UTC = 01:00 EST
    after_spring = 1772953200  # 2026-03-08 07:00 UTC = 03:00 EDT
    before_fall = 1793512800  # 2026-11-01 06:00 UTC = 01:00 EST? check
    assert ops_time.eastern_offset_hours(before_spring) == -5
    assert ops_time.eastern_offset_hours(after_spring) == -4
    fall_before = 1793509200  # 2026-11-01 05:00 UTC = 01:00 EDT
    fall_after = 1793516400  # 2026-11-01 07:00 UTC = 02:00 EST
    assert ops_time.eastern_offset_hours(fall_before) == -4
    assert ops_time.eastern_offset_hours(fall_after) == -5
    assert "UTC-05:00" in ops_time.format_eastern(before_spring)
    assert "UTC-04:00" in ops_time.format_eastern(after_spring)


def test_butter_receipt_fixture_is_labeled_synthetic(tmp_path):
    path = tmp_path / "receipts.json"
    path.write_text(
        json.dumps(
            {
                "schema": "gamehendge.inventory.receipt.v1",
                "fixture": True,
                "receipts": [
                    {
                        "resourceId": "host:forbin",
                        "hostId": "forbin",
                        "hardwareModel": "unknown",
                        "architecture": "aarch64",
                        "intendedRole": "secondary",
                        "observedAvailability": "unknown",
                        "observedAt": 2000,
                        "capability": "system.identity",
                        "capabilityVersion": "0",
                        "receiptId": "fixture-1",
                        "verificationStatus": "unverified",
                        "provenance": "synthetic-butter-fixture",
                        "unsupportedFields": ["serial"],
                    },
                    {
                        "resourceId": "host:forbin",
                        "hostId": "forbin",
                        "hardwareModel": "other",
                        "architecture": "aarch64",
                        "observedAvailability": "online",
                        "observedAt": 2001,
                        "capability": "system.identity",
                        "capabilityVersion": "0",
                        "receiptId": "fixture-2",
                        "verificationStatus": "unverified",
                        "provenance": "synthetic-butter-fixture",
                    },
                ],
            }
        )
    )
    loaded = ops_inventory.load(path)
    assert loaded["fixture"] is True
    assert "Not live" in loaded["note"]
    assert loaded["conflicts"]
    assert any(row.get("field") == "serial" for row in loaded["unsupported"])


def _butter_observation(**overrides):
    payload = {
        "schema_version": "butter.observation.v1",
        "receipt_schema": "butter.receipt.v1",
        "capability_id": "host.inventory",
        "capability_version": "1.0.0",
        "stable_host_identity": {
            "hostname": "olesteamy",
            "machine_id": None,
            "status": "unresolved",
        },
        "execution_host": "errand-wolfe",
        "observed_host": "olesteamy",
        "utc_observation_timestamp": "2026-12-27T16:00:00Z",
        "verification_status": "passed",
        "data_provenance": {
            "mode": "verified-remote-receipt",
            "source_task_id": "fixture-task",
            "transport": "openssh",
        },
        "unsupported_observations": ["serial"],
        "conflicting_evidence": [],
        "observation_freshness": {"age_s": 1.0, "max_age_s": 60},
        "authorization_outcome": {"allowed": True, "reason": "authorized R1 remote observation"},
        "fixture": True,
    }
    payload.update(overrides)
    return payload


def test_unsigned_live_butter_observation_is_not_trusted():
    unsigned = _butter_observation(fixture=False)
    loaded = ops_inventory.load_payload(unsigned)
    assert loaded["receipts"] == []
    assert loaded["source"] == "untrusted"
    wrapped = ops_inventory.load_payload(
        {
            "schema": "butter.observation.v1",
            "fixture": False,
            "observations": [_butter_observation(fixture=False)],
        }
    )
    assert wrapped["receipts"] == []
    assert wrapped["source"] == "untrusted"
    accepted = ops_inventory.load_payload(
        {
            "schema": "butter.observation.v1",
            "fixture": False,
            "collector": {
                "authenticated": True,
                "producer_id": "butter-preview-producer",
                "verification_boundary": "butter-collector-outside-kiosk",
                "preview_only": True,
            },
            "observations": [_butter_observation(fixture=False)],
        }
    )
    assert len(accepted["receipts"]) == 1


def test_butter_observation_adapter_accepts_verified_fixture():
    loaded = ops_inventory.load_payload(
        {"schema": "butter.observation.v1", "fixture": True, "observations": [_butter_observation()]}
    )
    assert loaded["fixture"] is True
    assert "Not live" in loaded["note"]
    assert len(loaded["receipts"]) == 1
    receipt = loaded["receipts"][0]
    assert receipt["capability"] == "host.inventory"
    assert receipt["verificationStatus"] == "passed"
    assert receipt["hostId"] == "olesteamy"
    assert "serial" in receipt["unsupportedFields"]
    assert "stable_host_identity" in receipt["unsupportedFields"]
    assert receipt["provenance"]["executionHost"] == "errand-wolfe"


def test_butter_observation_adapter_rejects_unverified_unauthorized_and_stale():
    unverified = ops_inventory.load_payload(_butter_observation(verification_status="failed"))
    unauthorized = ops_inventory.load_payload(
        _butter_observation(authorization_outcome={"allowed": False, "reason": "denied"})
    )
    still_current = ops_inventory.load_payload(
        _butter_observation(observation_freshness={"age_s": 120, "max_age_s": 60})
    )
    stale = ops_inventory.load_payload(
        _butter_observation(observation_freshness={"age_s": 8000, "max_age_s": 60})
    )
    health_current = ops_inventory.load_payload(
        _butter_observation(
            capability_id="host.health",
            observation_freshness={"age_s": 120, "max_age_s": 60},
        )
    )
    health_stale = ops_inventory.load_payload(
        _butter_observation(
            capability_id="host.health",
            observation_freshness={"age_s": 2000, "max_age_s": 60},
        )
    )
    malformed = ops_inventory.load_payload({"schema_version": "butter.observation.v0"})
    assert still_current["receipts"]
    assert still_current["receipts"][0]["freshness"] == "current"
    assert still_current["receipts"][0]["capabilityCurrentAgeS"] == 7200.0
    assert health_current["receipts"]
    assert health_current["receipts"][0]["freshness"] == "current"
    for loaded in (unverified, unauthorized, stale, health_stale, malformed):
        assert loaded["receipts"] == []
        assert loaded["unsupported"]
    assert stale["staleReceipts"]
    assert health_stale["staleReceipts"]


def test_system_identity_maps_installed_capacity_and_local_hostname():
    raw = {
        "schema_name": "butter.receipt.v1",
        "fixture": True,
        "task_id": "identity-local",
        "completed_at": "2026-12-29T00:29:17Z",
        "request": {
            "capability_name": "system.identity",
            "capability_version": "1.0.0",
            "target": "local",
        },
        "context": {"requesting_identity": "local:sempervent:uid=1000@olesteamy", "target": "local"},
        "authorization": {"allowed": True, "reason": "authorized R0 local observation"},
        "verification": {"passed": True},
        "execution": {
            "payload": {
                "hostname": "olesteamy",
                "machine_id": "188120187515478f9565ee146f265435",
                "architecture": "x86_64",
                "cpu_count": 4,
                "logical_cpu_count": 4,
                "mem_total_kib": 16215756,
                "collected_at": "2026-12-29T00:29:17Z",
            }
        },
    }
    loaded = ops_inventory.load_payload(
        raw,
        now=ops_inventory._unix("2026-12-29T00:40:00Z"),
    )
    assert len(loaded["receipts"]) == 1
    receipt = loaded["receipts"][0]
    assert receipt["observedHost"] == "olesteamy"
    assert receipt["cpuCount"] == 4
    assert receipt["architecture"] == "x86_64"
    assert receipt["memTotalKib"] == 16215756
    assert receipt["memTotalBytes"] == 16215756 * 1024
    assert receipt["capabilityCurrentAgeS"] == 7200.0
    assert "60-second producer window" in receipt["freshnessSemantics"]


def test_gatus_proposed_fixture_is_not_commissioned():
    loaded = ops_gatus.validate(ops_gatus.proposed_fixture(now=1))
    assert loaded["fixture"] is True
    assert loaded["commissioned"] is False
    assert {row["check"] for row in loaded["observations"]} >= {
        "connectivity",
        "prometheus-ready",
        "console-api",
        "dns-resolution",
    }


def test_gatus_fixture_is_not_commissioned(tmp_path):
    path = tmp_path / "gatus.json"
    path.write_text(
        json.dumps(
            {
                "schema": "gamehendge.gatus.v1",
                "fixture": True,
                "commissioned": True,
                "observations": [
                    {"resourceId": "host:olesteamy", "status": "up", "observedAt": 1}
                ],
            }
        )
    )
    loaded = ops_gatus.load(path)
    assert loaded["fixture"] is True
    assert loaded["commissioned"] is False
    missing = ops_gatus.load(tmp_path / "absent.json")
    assert missing["commissioned"] is False
    assert missing["observations"] == []


def test_policy_credentials_still_load(monkeypatch, tmp_path):
    cred = tmp_path / "creds"
    cred.mkdir()
    policy_file = cred / "ops-policy.json"
    policy_file.write_text('{"retentionDays": 21, "maintenanceRegister": []}')
    policy_file.chmod(0o600)
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(cred))
    monkeypatch.delenv("OPS_POLICY", raising=False)
    loaded = ops_policy.load()
    assert loaded["retentionDays"] == 21


def test_incident_persistence_and_recovery_across_unknown(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "forecasts", lambda snapshot, policy: {})
    monkeypatch.setattr(ops, "history", lambda snapshot, policy: snapshot.get("history") or {})
    db = tmp_path / "incidents.sqlite"
    first = ops.evaluate(snapshot(), persist=True, db=db)
    ident = first["queue"][0]["id"]
    degraded = snapshot(errors=["targets", "compute"])
    unknown = ops.evaluate(degraded, persist=True, db=db)
    kept = next(row for row in unknown["incidents"] if row["id"] == ident)
    assert kept["state"] in ("Unknown", "Active", "Recovering", "Pending")
    recovered = ops.evaluate(snapshot(), persist=True, db=db)
    promo = next(row for row in recovered["incidents"] if row["ruleId"] == "GH.MON.PROM")
    assert promo["state"] in ("Resolved", "Normal", "Recovering")


def test_stale_observations_are_not_current():
    data = ops_fixture.scenario("prometheus-unavailable")
    fleet = ops_fleet.fleet_state(
        data, policy(), ops_maint.load_register({"maintenanceRegister": data["maintenanceRegister"]}, data["at"]), data["at"]
    )
    bertha = next(row for row in fleet["hosts"] if row["host"] == "bertha")
    assert bertha["currentMeasurements"] in ("stale", "unknown")
    assert bertha["lastSuccessfulObservation"]["ageSeconds"] == 180


def test_fixture_scenarios_are_labeled():
    for name in ops_fixture.SCENARIOS:
        data = ops_fixture.scenario(name)
        assert data["synthetic"] is True
        assert "SYNTHETIC" in data["fixtureLabel"]


def test_incident_brief_classifies_capacity_and_coverage():
    import ops_brief

    capacity = ops_brief.enrich(
        {
            "ruleId": "GH.CAP.VOLUME",
            "title": "tela capacity pressure",
            "host": "tela",
            "resourceId": "volume:tela:tela",
            "evidence": ["Used 91.3%"],
            "actions": ["Inspect the largest consumers"],
            "why": "Free space can exhaust.",
            "recovery": "Utilization falls below recovery.",
            "severity": "P2",
            "queue": "Act now",
            "state": "Active",
        }
    )
    coverage = ops_brief.enrich(
        {
            "ruleId": "GH.QNAP.COVERAGE",
            "title": "tela RAID telemetry unavailable",
            "host": "tela",
            "queue": "Improve monitoring",
            "state": "Active",
            "evidence": ["SNMP scrape is up"],
        }
    )
    assert capacity["classification"] == "CAPACITY RISK"
    assert capacity["what"] == "tela capacity pressure"
    assert capacity["where"] == "tela"
    assert "does not execute" in capacity["remediationNote"]
    assert coverage["classification"] == "MISSING COVERAGE"


def test_gatus_interpretation_distinguishes_prometheus_and_absence():
    absent = ops_gatus.interpret(ops_gatus.empty())
    assert absent["state"] == "GATUS UNAVAILABLE"
    online = ops_gatus.interpret(
        {
            "schema": "gamehendge.gatus.v1",
            "observations": [
                {"check": "connectivity", "status": "up", "observedAt": 100},
                {"check": "prometheus-ready", "status": "up", "observedAt": 100},
            ],
        },
        now=110,
    )
    degraded = ops_gatus.interpret(
        {
            "schema": "gamehendge.gatus.v1",
            "observations": [
                {"check": "connectivity", "status": "up", "observedAt": 100},
                {"check": "prometheus-ready", "status": "down", "observedAt": 100},
            ],
        },
        now=110,
    )
    stale = ops_gatus.interpret(
        {
            "schema": "gamehendge.gatus.v1",
            "observations": [{"check": "connectivity", "status": "up", "observedAt": 1}],
        },
        now=1000,
        max_age=30,
    )
    assert online["state"] == "BERTHA ONLINE / PROMETHEUS ONLINE"
    assert degraded["state"] == "BERTHA ONLINE / PROMETHEUS UNAVAILABLE"
    assert stale["state"] == "OBSERVATION STALE"


def test_replayed_receipts_are_rejected():
    payload = {
        "schema": "gamehendge.inventory.receipt.v1",
        "fixture": True,
        "receipts": [
            {
                "resourceId": "host:olesteamy",
                "hostId": "olesteamy",
                "observedAt": 1,
                "capability": "host.inventory",
                "capabilityVersion": "1",
                "receiptId": "same",
                "verificationStatus": "passed",
                "provenance": "fixture",
            },
            {
                "resourceId": "host:olesteamy",
                "hostId": "olesteamy",
                "observedAt": 2,
                "capability": "host.health",
                "capabilityVersion": "1",
                "receiptId": "same",
                "verificationStatus": "passed",
                "provenance": "fixture",
            },
        ],
    }
    loaded = ops_inventory.load_payload(payload)
    assert len(loaded["receipts"]) == 1
    assert any(row.get("reason") == "replayed receipt" for row in loaded["unsupported"])


def test_failed_receipt_fixture_is_not_live_inventory():
    data = ops_fixture.scenario("failed-receipt")
    loaded = ops_inventory.load_payload(data["inventoryReceipts"])
    assert loaded["receipts"] == []
    assert loaded["unsupported"]
    assert data["synthetic"] is True


def test_gatus_statuses_map_to_contract_and_keep_application_unverified():
    rows = [
        {
            "name": "bertha-reachability",
            "results": [{"success": True, "timestamp": "2026-12-28T23:25:58.942710411Z"}],
        },
        {
            "name": "prometheus-ready",
            "results": [{"success": True, "timestamp": "2026-12-28T23:25:59.16600215Z"}],
        },
        {
            "name": "olesteamy-reachability",
            "results": [{"success": True, "timestamp": "2026-12-28T23:25:59.386755316Z"}],
        },
        {"name": "unknown-check", "results": [{"success": True, "timestamp": 1}]},
    ]
    live = ops_gatus.from_statuses(rows, commissioned=True, source="gatus-live", fixture=False)
    assert live["schema"] == "gamehendge.gatus.v1"
    assert live["commissioned"] is True
    assert live["fixture"] is False
    assert {row["check"] for row in live["observations"]} == {
        "connectivity",
        "prometheus-ready",
    }
    ole = next(row for row in live["observations"] if row["host"] == "olesteamy")
    assert "unverified" in ole["note"]
    interpreted = ops_gatus.interpret(live, now=live["observations"][0]["observedAt"] + 10)
    assert interpreted["state"] == "BERTHA ONLINE / PROMETHEUS ONLINE"
    assert interpreted["applicationHealth"] == "unverified"
    fixture = ops_gatus.from_statuses(rows, commissioned=True, source="fixture", fixture=True)
    assert fixture["commissioned"] is False
    assert fixture["fixture"] is True


def test_gatus_fixture_states_are_distinct(monkeypatch):
    monkeypatch.setattr(ops, "forecasts", lambda snapshot, policy: {})
    monkeypatch.setattr(ops, "history", lambda snapshot, policy: snapshot.get("history") or {})
    expected = {
        "gatus-bertha-prometheus-online": "BERTHA ONLINE / PROMETHEUS ONLINE",
        "gatus-prometheus-unavailable": "BERTHA ONLINE / PROMETHEUS UNAVAILABLE",
        "gatus-bertha-unreachable": "BERTHA UNREACHABLE",
        "gatus-bertha-intentional-offline": "BERTHA INTENTIONALLY OFFLINE",
        "gatus-unavailable": "GATUS UNAVAILABLE",
        "gatus-stale": "OBSERVATION STALE",
        "gatus-application-unverified": "BERTHA ONLINE / PROMETHEUS ONLINE",
    }
    for name, state in expected.items():
        data = ops_fixture.scenario(name)
        result = ops.evaluate(data, persist=False)
        assert result["gatus"]["fixture"] is True
        assert result["gatus"]["commissioned"] is False
        assert result["gatus"]["interpretation"]["state"] == state
        assert result["gatus"]["interpretation"]["applicationHealth"] == "unverified"
        assert "SYNTHETIC" in result["fixtureLabel"]


def test_absolute_capacity_change_is_not_dismissed_as_flat():
    import ops_forecast

    # Large volume, small relative daily change, but ~60 GiB lost over the window.
    samples = []
    start = 10 * (1 << 40)
    for hour in range(12):
        samples.append((hour * 3600, start + hour * (5 * (1 << 30))))
    trend = ops_forecast.linear_trend(samples, 8, 6, unit="bytes")
    assert trend["status"] == "ok"
    assert trend["absoluteSignificant"] is True
    assert trend["kind"] != "flat"
    kib_samples = [(hour * 3600, 10_667_119_704 - hour * 800_000) for hour in range(12)]
    kib = ops_forecast.linear_trend(kib_samples, 8, 6, unit="kib")
    assert kib["absoluteSignificant"] is True
    assert kib["kind"] != "flat"


def test_migration_and_backup_inventory_do_not_claim_completion():
    import ops_backup
    import ops_migration

    migration = ops_migration.current()
    assert migration["state"] == "planned"
    assert migration["complete"] is False
    assert migration["originalRetained"] is True
    assert migration["backupEvidence"] == "missing"
    inventory = ops_backup.asset_inventory()
    assert inventory["covered"] == 0
    assert inventory["required"] == 13
    assert all(row["backupExists"] is False for row in inventory["assets"])
    assert all(row["restoreDemonstrated"] is False for row in inventory["assets"])
    assert all(row["destinationIndependent"] is False for row in inventory["assets"])
    assert all(row["coverage"] == "missing" for row in inventory["assets"])
    assert all(row["restoreTestKnown"] is False for row in inventory["assets"])
    contract = inventory["statusContract"]
    assert contract["capability"] == "backup.status"
    assert contract["implemented"] is False
    assert contract["execute"] is False
    assert "restore demonstrated" in contract["requiredDistinctions"]


def test_butter_prometheus_conflict_is_shown(monkeypatch):
    monkeypatch.setattr(ops, "forecasts", lambda snapshot, policy: {})
    monkeypatch.setattr(ops, "history", lambda snapshot, policy: snapshot.get("history") or {})
    data = ops_fixture.scenario("conflicting-butter-prometheus")
    result = ops.evaluate(data, persist=False)
    assert result["inventory"]["fixture"] is True
    assert result["inventory"]["conflicts"]
    conflict = result["inventory"]["conflicts"][0]
    assert conflict["sources"]["butter"] == "offline"
    assert conflict["sources"]["prometheus"] == "online"
    assert "silently" in conflict["note"]
    assert result["independent"]["conflictCount"] >= 1
    assert result["independent"]["applicationCorrectness"] == "unverified"


def test_gatus_receipt_handoff_is_bounded_and_fail_closed(tmp_path):
    import ops_handoff

    rows = [
        {
            "name": "bertha-reachability",
            "results": [{"success": True, "timestamp": "2026-12-28T23:40:58.942807404Z"}],
        },
        {
            "name": "prometheus-ready",
            "results": [{"success": True, "timestamp": "2026-12-28T23:40:59.165744459Z"}],
        },
    ]
    observations = ops_gatus.from_statuses(rows, commissioned=True, source="gatus-live", fixture=False)
    receipt = ops_handoff.wrap_observations(
        observations,
        collector_id="test-collector",
        source_host="errand-wolfe",
        provenance="independent-collector",
    )
    path = tmp_path / "gatus-receipt.json"
    ops_handoff.publish_atomic(path, receipt)
    loaded = ops_handoff.load(path, now=ops_gatus.from_statuses(rows)["observations"][0]["observedAt"] + 10)
    assert loaded["schema"] == "gamehendge.gatus.receipt.v1"
    assert loaded["state"] == "ok"
    assert loaded["sourceBind"] == "127.0.0.1:8080"
    untrusted = dict(receipt)
    untrusted["provenance"] = "lan-anonymous"
    assert ops_handoff.validate(untrusted)["state"] == "untrusted-provenance"
    missing = ops_handoff.load(tmp_path / "absent.json")
    assert missing["state"] == "unavailable"


def test_verified_butter_receipt_maps_and_preserves_conflict():
    raw = {
        "schema_name": "butter.receipt.v1",
        "task_id": "live-time",
        "completed_at": "2026-12-28T23:41:48.260484Z",
        "request": {
            "capability_name": "time.status",
            "capability_version": "1.0.0",
            "target": "olesteamy",
        },
        "context": {"requesting_identity": "local:sempervent:uid=1000@errand-wolfe", "target": "olesteamy"},
        "authorization": {"allowed": True, "reason": "authorized R1 remote observation"},
        "verification": {"passed": True},
        "execution": {
            "payload": {
                "timezone_conflict": True,
                "timezone_conflict_detail": "timedatectl=America/New_York, localtime=America/New_York, etc_timezone=Etc/UTC",
                "collected_at": "2026-12-28T23:41:48.211162Z",
            }
        },
    }
    loaded = ops_inventory.load_payload(
        {
            "schema": "butter.receipt.v1",
            "collector": {
                "authenticated": True,
                "producer_id": "butter-preview-producer",
                "verification_boundary": "butter-collector-outside-kiosk",
            },
            "receipts": [raw],
        },
        now=ops_inventory._unix("2026-12-28T23:41:50Z"),
    )
    assert len(loaded["receipts"]) == 1
    receipt = loaded["receipts"][0]
    assert receipt["capability"] == "time.status"
    assert receipt["executionHost"] == "errand-wolfe"
    assert receipt["observedHost"] == "olesteamy"
    assert receipt["conflictingObservations"]
    compared = ops_inventory.compare_prometheus(loaded, {"targets": []})
    assert compared["conflicts"]
    still_current = ops_inventory.load_payload(
        {
            "schema": "butter.receipt.v1",
            "collector": {
                "authenticated": True,
                "producer_id": "butter-preview-producer",
                "verification_boundary": "butter-collector-outside-kiosk",
            },
            "receipts": [raw],
        },
        now=ops_inventory._unix("2026-12-28T23:50:00Z"),
    )
    assert len(still_current["receipts"]) == 1
    stale = ops_inventory.load_payload(
        {
            "schema": "butter.receipt.v1",
            "collector": {
                "authenticated": True,
                "producer_id": "butter-preview-producer",
                "verification_boundary": "butter-collector-outside-kiosk",
            },
            "receipts": [raw],
        },
        now=ops_inventory._unix("2026-12-29T00:15:00Z"),
    )
    assert stale["receipts"] == []
    assert stale["staleReceipts"]
    replay = ops_inventory.load_payload(
        {
            "schema": "butter.receipt.v1",
            "collector": {
                "authenticated": True,
                "producer_id": "butter-preview-producer",
                "verification_boundary": "butter-collector-outside-kiosk",
            },
            "receipts": [raw, raw],
        },
        now=ops_inventory._unix("2026-12-28T23:41:50Z"),
    )
    assert len(replay["receipts"]) == 1
    assert any(row.get("reason") == "replayed receipt" for row in replay["unsupported"])


def test_independent_view_keeps_gatus_when_prometheus_unavailable(monkeypatch):
    monkeypatch.setattr(ops, "forecasts", lambda snapshot, policy: {})
    monkeypatch.setattr(ops, "history", lambda snapshot, policy: snapshot.get("history") or {})
    data = ops_fixture.scenario("gatus-prometheus-unavailable")
    data["sourceFailure"] = "prometheus"
    data["degraded"] = True
    result = ops.evaluate(data, persist=False)
    assert result["independent"]["prometheus"]["state"] == "unavailable"
    assert result["independent"]["gatus"]["available"] is True
    assert result["gatus"]["interpretation"]["state"] == "BERTHA ONLINE / PROMETHEUS UNAVAILABLE"
    assert "prometheus" not in result["independent"]["remainingSources"]
    assert "gatus" in result["independent"]["remainingSources"]
    assert result["independent"]["synthetic"] is True
    assert "SYNTHETIC" in result["independent"]["note"]
