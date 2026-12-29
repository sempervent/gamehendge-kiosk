"""Operational intelligence engine. Evaluation failure must not break monitoring views."""

import json
import logging
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import ops_backup
import ops_brief
import ops_compute
import ops_eval
import ops_fleet
import ops_forecast
import ops_gatus
import ops_incidents
import ops_inventory
import ops_maint
import ops_migration
import ops_observe
import ops_policy
import ops_resources
import ops_rules
import ops_runbooks
from telemetry import PROM

CACHE = {"forecastAt": 0, "forecasts": {}, "historyAt": 0, "history": {}}
SEVERITY_RANK = {"P1": 0, "P2": 1, "P3": 2, "P4": 3, "Informational": 4}
QUEUE_RANK = {
    "Act now": 0,
    "Investigate": 1,
    "Investigate today": 1,
    "Schedule maintenance": 2,
    "Improve monitoring": 3,
    "Improve monitoring coverage": 3,
    "Informational": 4,
    "Monitor": 4,
}
ACTIVE = ("Pending", "Active", "Recovering", "Unknown")


def _range(expr, hours, step):
    end = time.time()
    start = end - hours * 3600
    req = Request(
        PROM + "/api/v1/query_range",
        data=urlencode(
            {"query": expr, "start": f"{start:.0f}", "end": f"{end:.0f}", "step": step}
        ).encode(),
    )
    with urlopen(req, timeout=8) as response:
        result = json.load(response)
    if result.get("status") != "success":
        raise ValueError("range query failed")
    return result["data"]["result"]


def _series_samples(series):
    return [(float(ts), float(val)) for ts, val in series.get("values") or []]


def forecasts(snapshot, policy):
    now = time.time()
    if now - CACHE["forecastAt"] < 600 and CACHE["forecasts"]:
        return CACHE["forecasts"]
    found = {}
    min_samples = policy["freshness"]["forecastMinSamples"]
    min_hours = policy["freshness"]["forecastMinHours"]
    try:
        for series in _range(
            "gamehendge_qnap_volume_size_bytes - gamehendge_qnap_volume_free_bytes",
            30 * 24,
            "1h",
        ):
            metric = series.get("metric") or {}
            host = metric.get("host")
            name = metric.get("qnapVolumeName")
            key = f"volume:{host}:{name}"
            if not ops_eval.valid_forecast_key(key):
                continue
            found[key] = ops_forecast.linear_trend(
                _series_samples(series), min_samples, min_hours, unit="kib"
            )
        for series in _range(
            "gamehendge_kiosk_pool_size_bytes - gamehendge_kiosk_pool_free_bytes",
            7 * 24,
            "30m",
        ):
            metric = series.get("metric") or {}
            host = metric.get("host")
            name = metric.get("pool") or metric.get("zpool")
            key = f"pool:{host}:{name}"
            if not ops_eval.valid_forecast_key(key):
                continue
            found[key] = ops_forecast.linear_trend(
                _series_samples(series), min_samples, min_hours
            )
        for series in _range(
            "node_filesystem_size_bytes - node_filesystem_avail_bytes",
            7 * 24,
            "30m",
        ):
            metric = series.get("metric") or {}
            host = metric.get("host")
            mount = metric.get("mountpoint")
            fstype = metric.get("fstype")
            if ops_eval.classify_filesystem(mount, fstype) in (
                "temporary",
                "virtual",
                "system",
            ):
                continue
            key = f"filesystem:{host}:{mount}"
            if not ops_eval.valid_forecast_key(key):
                continue
            found[key] = ops_forecast.linear_trend(
                _series_samples(series), min_samples, min_hours
            )
        CACHE.update(forecastAt=now, forecasts=found)
        # Drop invalid identities if a query ever emitted them.
        CACHE["forecasts"] = {
            key: value
            for key, value in CACHE["forecasts"].items()
            if key == "error" or ops_eval.valid_forecast_key(key)
        }
    except Exception as error:
        logging.warning("forecast unavailable: %s", error)
        if not CACHE["forecasts"]:
            CACHE["forecasts"] = {
                "error": {"status": "unknown", "reason": "Historical query failed"}
            }
    return CACHE["forecasts"]


def _thermal_summary(samples, warning):
    rows = [(ts, val) for ts, val in samples if ops_eval.valid_temperature(val)]
    if not rows:
        return {}
    peak = max(val for _, val in rows)
    above = [val for _, val in rows if val >= warning]
    excursions = 0
    active = False
    for _, val in rows:
        if val >= warning and not active:
            excursions += 1
            active = True
        elif val < warning:
            active = False
    step = (rows[-1][0] - rows[0][0]) / max(len(rows) - 1, 1)
    return {
        "peak": peak,
        "latest": rows[-1][1],
        "samples": len(rows),
        "minutesAbove": len(above) * step / 60,
        "excursions": excursions,
        "hours": (rows[-1][0] - rows[0][0]) / 3600,
    }


def history(snapshot, policy):
    if snapshot.get("history") is not None:
        return snapshot.get("history") or {}
    now = time.time()
    if now - CACHE["historyAt"] < 300 and CACHE["history"]:
        return CACHE["history"]
    found = {"thermal": {}, "crc": {}, "checksum": {}}
    warning = policy["compute"]["temperatureWarning"]
    try:
        for series in _range(
            'node_hwmon_temp_celsius{chip=~".*coretemp.*",sensor="temp1"}',
            6,
            "60",
        ):
            host = (series.get("metric") or {}).get("host")
            if host:
                found["thermal"][host] = _thermal_summary(_series_samples(series), warning)
        for series in _range("gamehendge_kiosk_smart_udma_crc_errors", 7 * 24, "1h"):
            metric = series.get("metric") or {}
            host = metric.get("host")
            disk = metric.get("disk") or metric.get("device")
            if host and disk:
                found["crc"][f"{host}:{disk}"] = _series_samples(series)
        for series in _range("gamehendge_kiosk_device_checksum_errors", 7 * 24, "1h"):
            metric = series.get("metric") or {}
            host = metric.get("host")
            disk = metric.get("device") or metric.get("disk") or metric.get("vdev")
            if host and disk:
                found["checksum"][f"{host}:{disk}"] = _series_samples(series)
        CACHE.update(historyAt=now, history=found)
    except Exception as error:
        logging.warning("history unavailable: %s", error)
        if not CACHE["history"]:
            CACHE["history"] = found
    return CACHE["history"]


def attach_runbooks(findings):
    books = {book["id"]: book for book in ops_runbooks.load_library()}
    for finding in findings:
        book = books.get(finding.get("runbook"))
        resource = finding.get("resourceId") or ""
        identities = {
            "host": finding.get("host") or "",
            "pool": finding.get("pool")
            or (resource.split(":")[2] if resource.startswith("pool:") else ""),
            "disk": finding.get("disk")
            or (resource.split(":")[2] if resource.startswith("disk:") else ""),
        }
        if book:
            try:
                finding["commands"] = ops_runbooks.render_commands(
                    book.get("diagnostics") or [], identities
                )
            except ValueError:
                finding["commands"] = [
                    {
                        "command": command,
                        "rendered": None,
                        "note": "Unsafe identifier omitted.",
                    }
                    for command in book.get("diagnostics") or []
                ]
            finding["runbookTitle"] = book["title"]
            finding["recovery"] = finding.get("recovery") or book.get("verification")
            if not finding.get("diagnostics"):
                finding["diagnostics"] = list(book.get("diagnostics") or [])
        ops_eval.fill_actions(finding, list(books.values()))
        ops_eval.fill_why(finding)
        ops_brief.enrich(finding)
    return findings


def prioritize(incidents):
    active = [row for row in incidents if row.get("state") in ACTIVE]
    primary = {
        row.get("resourceId")
        for row in active
        if row.get("ruleId") == "GH.DISK.MAINT"
    }
    visible = []
    for row in active:
        if row.get("severity") == "Informational" or row.get("queue") == "Informational":
            continue
        if (
            row.get("ruleId") in ("GH.ZFS.ERROR.HIST", "GH.SMART.CRC")
            and row.get("resourceId") in primary
        ):
            continue
        visible.append(row)
    visible.sort(
        key=lambda row: (
            QUEUE_RANK.get(row.get("queue"), 9),
            SEVERITY_RANK.get(row.get("severity"), 9),
            row.get("firstObserved") or 0,
        )
    )
    return visible


def _ident(row):
    return row.get("id") or f"{row.get('ruleId')}:{row.get('resourceId')}"


def summarize(incidents, findings, resources, events, engine):
    for row in incidents:
        row.setdefault("id", _ident(row))
    active = prioritize(incidents)
    unique = {_ident(row): row for row in active}
    rows = list(unique.values())
    counts = {
        "critical": sum(1 for row in rows if row.get("severity") == "P1"),
        "urgent": sum(1 for row in rows if row.get("severity") == "P2"),
        "actNow": sum(1 for row in rows if row.get("queue") == "Act now"),
        "investigate": sum(1 for row in rows if row.get("queue") == "Investigate"),
        "maintenance": sum(1 for row in rows if row.get("queue") == "Schedule maintenance"),
        "coverage": sum(1 for row in rows if row.get("queue") == "Improve monitoring"),
        "recovering": sum(1 for row in rows if row.get("state") == "Recovering"),
        "unknown": sum(1 for row in rows if row.get("state") == "Unknown"),
        "active": sum(1 for row in rows if row.get("state") in ("Pending", "Active")),
        "total": len(rows),
    }
    if counts["critical"] or counts["actNow"] or counts["urgent"]:
        assessment = "Action required"
    elif counts["investigate"] or counts["unknown"]:
        assessment = "Investigation required"
    elif counts["coverage"] or counts["maintenance"]:
        assessment = "Observed operation with limitations"
    else:
        assessment = "Normal observed operation"
    return {
        "schema": "gamehendge.operations.v1",
        "engine": engine,
        "assessment": assessment,
        "counts": counts,
        "queue": rows,
        "queueTotal": len(rows),
        "queueSemantics": {
            "uniqueUnresolved": len(rows),
            "byAction": {
                "actNow": counts["actNow"],
                "investigate": counts["investigate"],
                "maintenance": counts["maintenance"],
                "coverage": counts["coverage"],
            },
            "byState": {
                "active": counts["active"],
                "recovering": counts["recovering"],
                "unknown": counts["unknown"],
            },
            "bySeverity": {
                "critical": counts["critical"],
                "urgent": counts["urgent"],
            },
            "note": "Action categories partition the unique unresolved set. Severity and state counts describe that same set and are not additional incidents.",
        },
        "incidents": incidents,
        "resources": resources,
        "events": events,
        "forecasts": CACHE.get("forecasts") or {},
        "limitations": [
            "RAID health is unknown unless vendor RAID tables report.",
            "Forecasts are withheld when history is insufficient.",
            "Missing telemetry is not treated as healthy.",
            "Absence of a finding is not evidence of recovery.",
            "Queryable Prometheus history currently supports about one day, not 7-day or 30-day forecasts.",
            "Action totals count unique incidents. Severity counts are not added to that total.",
        ],
        "reconciliation": _reconciliation(incidents, rows, engine.get("evaluatedAt")),
    }


def _reconciliation(incidents, queue, now):
    now = now or time.time()
    resolved = [
        row
        for row in incidents
        if row.get("state") == "Resolved" and row.get("resolvedAt")
    ]
    resolved.sort(key=lambda row: row.get("resolvedAt") or 0, reverse=True)
    return {
        "newlyDetected": [
            _ident(row)
            for row in queue
            if now - (row.get("firstObserved") or now) <= 6 * 3600
        ],
        "investigating": [
            _ident(row)
            for row in queue
            if row.get("queue") == "Investigate"
        ],
        "recovering": [
            _ident(row)
            for row in queue
            if row.get("state") == "Recovering"
        ],
        "recentlyResolved": [
            {
                "id": row.get("id"),
                "title": row.get("title"),
                "resolvedAt": row.get("resolvedAt"),
                "originalObservation": row.get("originalObservation") or [],
                "latestObservation": row.get("resolutionEvidence")
                or row.get("latestObservation")
                or [],
                "recovery": row.get("recovery"),
                "operatorRecord": row.get("operatorRecord"),
            }
            for row in resolved[:8]
        ],
        "maintenance": [
            _ident(row)
            for row in queue
            if row.get("queue") == "Schedule maintenance"
        ],
        "coverage": [
            _ident(row)
            for row in queue
            if row.get("queue") in ("Improve monitoring", "Improve monitoring coverage")
        ],
    }


def _backup_visibility(snapshot, policy):
    now = snapshot.get("at") or time.time()
    freshness = policy["freshness"]["collectorSeconds"]
    hosts = []
    for target in snapshot.get("targets") or []:
        if target.get("job") != "node-exporter":
            continue
        host = target.get("host")
        if host in hosts:
            continue
        hosts.append(host)
    rows = []
    for host in hosts:
        classified = ops_backup.classify_host(
            (snapshot.get("stats") or {}).get(host) or {}, now, freshness
        )
        classified["host"] = host
        rows.append(classified)
    ha_target = next(
        (
            target
            for target in snapshot.get("targets") or []
            if target.get("job") == "homeassistant"
        ),
        None,
    )
    home = ops_backup.classify_home_assistant(
        snapshot.get("haEntities") or [],
        bool(ha_target and ha_target.get("state") == "up" and not snapshot.get("sourceFailure")),
    )
    covered = sum(1 for row in rows if row["state"] in ("completed", "integrity-verified", "restore-tested"))
    restore = sum(1 for row in rows if row["state"] == "restore-tested")
    return {
        "schema": "gamehendge.backup.v1",
        "hosts": rows,
        "homeAssistant": home,
        "backupEvidence": f"{covered} of {len(rows)}",
        "restoreVerification": f"{restore} of {len(rows)}",
        "checksumProvesRestore": False,
    }


def _thermal_visibility(snapshot, policy, maintenance):
    warning = policy["compute"]["temperatureWarning"]
    recover = policy["compute"].get("temperatureRecover", max(warning - 5, 0))
    history = (snapshot.get("history") or {}).get("thermal") or {}
    rows = []
    hosts = []
    for sensor in snapshot.get("sensors") or []:
        host = sensor.get("host")
        if host and host not in hosts:
            hosts.append(host)
    for host in hosts:
        sensors = [
            row
            for row in snapshot.get("sensors") or []
            if row.get("host") == host and ops_eval.valid_temperature(row.get("value"))
        ]
        classified = []
        for row in sensors:
            kind = row.get("class") or ops_eval.classify_sensor(
                row.get("chip"), row.get("sensor"), row.get("label")
            )
            classified.append({**row, "class": kind})
        current, package = ops_rules._cpu_temperature(classified)
        alternates = []
        if current:
            for row in package or []:
                if row is current:
                    continue
                if abs(float(row["value"]) - float(current["value"])) >= 5:
                    alternates.append(
                        {
                            "sensor": row.get("label") or row.get("sensor"),
                            "value": row.get("value"),
                        }
                    )
        stats = (snapshot.get("stats") or {}).get(host) or {}
        hist = history.get(host) or {}
        throttle = stats.get("throttle1h")
        duration = stats.get("throttleSeconds1h")
        duration_at = stats.get("throttleDurationAt")
        now = snapshot.get("at") or 0
        freshness = policy["freshness"]["collectorSeconds"]
        maint = ops_maint.record_for_target(maintenance, host)
        stale = bool(snapshot.get("degraded") or snapshot.get("sourceFailure"))
        rows.append(
            {
                "host": host,
                "currentC": None if current is None or stale else current.get("value"),
                "sensor": None if current is None else current.get("label") or current.get("sensor"),
                "packageConflict": bool(alternates) and not stale,
                "alternatePackage": [] if stale else alternates,
                "peakC": hist.get("peak"),
                "minutesAbove": hist.get("minutesAbove"),
                "cpu": None if stale else stats.get("cpu"),
                "throttleEvents1h": None if throttle is None or (isinstance(throttle, (int, float)) and throttle < 0) else throttle,
                "throttleReset": isinstance(throttle, (int, float)) and throttle < 0,
                "throttleSeconds1h": duration
                if duration is not None and duration_at and now - duration_at <= freshness
                else None,
                "durationAvailable": bool(
                    duration is not None and duration_at and now - duration_at <= freshness
                ),
                "fanRpm": stats.get("fan"),
                "fanAvailable": stats.get("fan") is not None,
                "freshness": "stale" if stale else "fresh" if current else "unknown",
                "warningC": warning,
                "recoverC": recover,
                "preMaintenance": (maint or {}).get("preObservations") or {},
                "postMaintenance": (maint or {}).get("postObservations") or {},
                "note": "Throttle duration percentage is not measured performance loss.",
            }
        )
    return {"schema": "gamehendge.thermal.v1", "hosts": rows}


def evaluate(snapshot, persist=True, db=None):
    started = time.time()
    engine = {"state": "ok", "evaluatedAt": started, "error": None}
    try:
        policy = ops_policy.load()
        if snapshot.get("maintenanceRegister"):
            policy = {
                **policy,
                "maintenanceRegister": list(policy.get("maintenanceRegister") or [])
                + list(snapshot.get("maintenanceRegister") or []),
            }
        if snapshot.get("expectedOffline"):
            policy = {
                **policy,
                "expectedOffline": list(
                    dict.fromkeys(
                        list(policy.get("expectedOffline") or [])
                        + list(snapshot.get("expectedOffline") or [])
                    )
                ),
            }
        forecast = forecasts(snapshot, policy)
        hist = snapshot.get("history") or history(snapshot, policy)
        snapshot = {**snapshot, "history": hist}
        previous = {}
        if persist:
            conn = ops_incidents.connect(db)
            previous = {row["id"]: row for row in ops_incidents.load_all(conn)}
            conn.close()
        findings = ops_rules.evaluate(snapshot, policy, forecast, previous)
        findings = attach_runbooks(findings)
        resources = ops_resources.inventory(snapshot, policy)
        maintenance = ops_maint.load_register(policy, snapshot.get("at"))
        fleet = ops_fleet.fleet_state(snapshot, policy, maintenance, snapshot.get("at"))
        gatus = (
            ops_gatus.validate(snapshot["gatus"])
            if snapshot.get("gatus")
            else ops_gatus.load()
        )
        inventory = (
            ops_inventory.load_payload(snapshot["inventoryReceipts"], now=snapshot.get("at"))
            if snapshot.get("inventoryReceipts")
            else ops_inventory.load()
        )
        backup = _backup_visibility(snapshot, policy)
        thermal = _thermal_visibility(snapshot, policy, maintenance)
        if persist:
            incidents, events = ops_incidents.reconcile(
                findings,
                snapshot.get("at") or started,
                db,
                policy["retentionDays"],
                policy.get("lifecycle") or {},
            )
        else:
            incidents, events = findings, []
        incidents = ops_brief.enrich_all(incidents)
        engine["durationMs"] = round((time.time() - started) * 1000, 1)
        engine["findingCount"] = len(findings)
        engine["evaluationCount"] = len(findings)
        result = summarize(incidents, findings, resources, events, engine)
        result["fleet"] = fleet
        result["maintenance"] = ops_maint.public_view(maintenance)
        result["backup"] = backup
        result["backupInventory"] = ops_backup.asset_inventory()
        result["thermal"] = thermal
        desired_bertha = "in-service"
        bertha = next((row for row in (fleet.get("hosts") or []) if row.get("host") == "bertha"), None)
        if bertha and bertha.get("desiredState") == "intentionally-offline":
            desired_bertha = "intentionally-offline"
        result["gatus"] = ops_gatus.with_interpretation(
            gatus, desired_bertha=desired_bertha, now=snapshot.get("at")
        )
        result["inventory"] = ops_inventory.compare_prometheus(inventory, snapshot)
        result["compute"] = ops_compute.aggregate(
            snapshot,
            policy,
            fleet,
            inventory=result["inventory"],
            thermal=thermal,
            now=snapshot.get("at"),
        )
        result["independent"] = ops_observe.summarize(
            snapshot, result["gatus"], result["inventory"], now=snapshot.get("at")
        )
        result["migration"] = ops_migration.current()
        result["degraded"] = bool(snapshot.get("degraded") or snapshot.get("sourceFailure"))
        result["sourceFailure"] = snapshot.get("sourceFailure")
        result["lastSuccessfulAt"] = snapshot.get("lastSuccessfulAt")
        result["synthetic"] = bool(snapshot.get("synthetic"))
        result["fixtureLabel"] = snapshot.get("fixtureLabel")
        result["scenario"] = snapshot.get("scenario")
        if snapshot.get("degraded") or snapshot.get("sourceFailure"):
            result["limitations"] = list(result.get("limitations") or []) + [
                "Prometheus is unavailable. Current measurements are unknown or stale.",
                "Last successful observations remain visible with their age.",
                "The fleet is not marked confirmed down from a monitoring-source failure.",
            ]
            if result.get("assessment") == "Normal observed operation":
                result["assessment"] = "Monitoring unavailable"
        return result
    except Exception as error:
        logging.warning("operations engine failed: %s", error)
        engine.update(
            state="failed",
            error=str(error),
            durationMs=round((time.time() - started) * 1000, 1),
        )
        return {
            "schema": "gamehendge.operations.v1",
            "engine": engine,
            "assessment": "Intelligence evaluation failed",
            "counts": {
                "critical": 0,
                "urgent": 0,
                "investigate": 0,
                "maintenance": 0,
                "coverage": 0,
                "actNow": 0,
                "recovering": 0,
                "unknown": 0,
                "active": 0,
                "total": 0,
            },
            "queue": [],
            "incidents": [],
            "resources": [],
            "events": [],
            "forecasts": {},
            "limitations": ["Existing monitoring views remain available."],
        }
