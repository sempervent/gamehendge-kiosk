"""Operational intelligence engine. Evaluation failure must not break monitoring views."""

import json
import logging
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import ops_forecast
import ops_incidents
import ops_policy
import ops_resources
import ops_rules
import ops_runbooks
from telemetry import PROM

CACHE = {"forecastAt": 0, "forecasts": {}}
SEVERITY_RANK = {"P1": 0, "P2": 1, "P3": 2, "P4": 3, "Informational": 4}
QUEUE_RANK = {
    "Act now": 0,
    "Investigate today": 1,
    "Schedule maintenance": 2,
    "Monitor": 3,
    "Improve monitoring coverage": 4,
}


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


def forecasts(snapshot, policy):
    now = time.time()
    if now - CACHE["forecastAt"] < 600 and CACHE["forecasts"]:
        return CACHE["forecasts"]
    found = {}
    min_samples = policy["freshness"]["forecastMinSamples"]
    min_hours = policy["freshness"]["forecastMinHours"]
    try:
        for series in _range("gamehendge_qnap_volume_size_bytes - gamehendge_qnap_volume_free_bytes", 30 * 24, "1h"):
            metric = series.get("metric") or {}
            host = metric.get("host")
            name = metric.get("qnapVolumeName")
            samples = [(float(ts), float(val)) for ts, val in series.get("values") or []]
            # Vendor units may be 1024-byte blocks; trend direction is still valid.
            trend = ops_forecast.linear_trend(samples, min_samples, min_hours)
            found[f"volume:{host}:{name}"] = trend
        for series in _range(
            'node_filesystem_size_bytes{mountpoint="/"} - node_filesystem_avail_bytes{mountpoint="/"}',
            7 * 24,
            "30m",
        ):
            metric = series.get("metric") or {}
            host = metric.get("host")
            samples = [(float(ts), float(val)) for ts, val in series.get("values") or []]
            found[f"filesystem:{host}:/"] = ops_forecast.linear_trend(
                samples, min_samples, min_hours
            )
        CACHE.update(forecastAt=now, forecasts=found)
    except Exception as error:
        logging.warning("forecast unavailable: %s", error)
        if not CACHE["forecasts"]:
            CACHE["forecasts"] = {
                "error": {"status": "unknown", "reason": "Historical query failed"}
            }
    return CACHE["forecasts"]


def collapse_coverage(findings):
    grouped = {}
    kept = []
    for finding in findings:
        if finding.get("ruleId") in ("GH.SEC.SSH", "GH.BKP.EVIDENCE") and finding.get("queue") == "Improve monitoring coverage":
            grouped.setdefault(finding["ruleId"], []).append(finding)
        else:
            kept.append(finding)
    titles = {
        "GH.SEC.SSH": "SSH evidence unavailable",
        "GH.BKP.EVIDENCE": "Backup evidence missing",
    }
    for rule, rows in grouped.items():
        hosts = sorted({row.get("host") for row in rows if row.get("host")})
        sample = dict(rows[0])
        sample["resourceId"] = f"coverage:{rule}"
        sample["title"] = titles[rule]
        sample["evidence"] = [f"Hosts without current evidence: {', '.join(hosts)}"] + list(
            sample.get("evidence") or []
        )
        kept.append(sample)
    return kept


def attach_runbooks(findings):
    books = {book["id"]: book for book in ops_runbooks.load_library()}
    for finding in findings:
        book = books.get(finding.get("runbook"))
        if not book:
            continue
        resource = finding.get("resourceId") or ""
        identities = {
            "host": finding.get("host") or "",
            "pool": finding.get("pool")
            or (resource.split(":")[2] if resource.startswith("pool:") else ""),
            "disk": resource.split(":")[2] if resource.startswith("disk:") else "",
        }
        try:
            finding["commands"] = ops_runbooks.render_commands(book.get("diagnostics") or [], identities)
        except ValueError:
            finding["commands"] = [
                {"command": command, "rendered": None, "note": "Unsafe identifier omitted."}
                for command in book.get("diagnostics") or []
            ]
        finding["runbookTitle"] = book["title"]
        finding["recovery"] = finding.get("recovery") or book.get("verification")
    return findings


def prioritize(incidents):
    active = [
        row
        for row in incidents
        if row.get("state") in ("Pending", "Active", "Recovering", "Unknown")
    ]
    active.sort(
        key=lambda row: (
            QUEUE_RANK.get(row.get("queue"), 9),
            SEVERITY_RANK.get(row.get("severity"), 9),
            row.get("firstObserved") or 0,
        )
    )
    return active


def summarize(incidents, findings, resources, events, engine):
    active = prioritize(incidents)
    counts = {
        "critical": sum(1 for row in active if row.get("severity") == "P1"),
        "urgent": sum(1 for row in active if row.get("severity") == "P2"),
        "investigate": sum(1 for row in active if row.get("severity") == "P3"),
        "maintenance": sum(1 for row in active if row.get("queue") == "Schedule maintenance"),
        "coverage": sum(1 for row in active if row.get("queue") == "Improve monitoring coverage"),
    }
    if counts["critical"] or counts["urgent"]:
        assessment = "Action required"
    elif counts["investigate"]:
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
        "queue": active[:20],
        "incidents": incidents,
        "resources": resources,
        "events": events,
        "forecasts": CACHE.get("forecasts") or {},
        "limitations": [
            "RAID health is unknown unless vendor RAID tables report.",
            "Forecasts are withheld when history is insufficient.",
            "Missing telemetry is not treated as healthy.",
        ],
    }


def evaluate(snapshot, persist=True, db=None):
    started = time.time()
    engine = {"state": "ok", "evaluatedAt": started, "error": None}
    try:
        policy = ops_policy.load()
        forecast = forecasts(snapshot, policy)
        previous = {}
        if persist:
            conn = ops_incidents.connect(db)
            previous = {row["id"]: row for row in ops_incidents.load_all(conn)}
            conn.close()
        findings = ops_rules.evaluate(snapshot, policy, forecast, previous)
        findings = collapse_coverage(findings)
        findings = attach_runbooks(findings)
        resources = ops_resources.inventory(snapshot, policy)
        if persist:
            incidents, events = ops_incidents.reconcile(
                findings, snapshot.get("at") or started, db, policy["retentionDays"]
            )
        else:
            incidents, events = findings, []
        engine["durationMs"] = round((time.time() - started) * 1000, 1)
        engine["findingCount"] = len(findings)
        return summarize(incidents, findings, resources, events, engine)
    except Exception as error:
        logging.warning("operations engine failed: %s", error)
        engine.update(state="failed", error=str(error), durationMs=round((time.time() - started) * 1000, 1))
        return {
            "schema": "gamehendge.operations.v1",
            "engine": engine,
            "assessment": "Intelligence evaluation failed",
            "counts": {"critical": 0, "urgent": 0, "investigate": 0, "maintenance": 0, "coverage": 0},
            "queue": [],
            "incidents": [],
            "resources": [],
            "events": [],
            "forecasts": {},
            "limitations": ["Existing monitoring views remain available."],
        }
