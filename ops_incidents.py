"""Persistent incident lifecycle. Loss of telemetry never resolves an incident."""

import json
import os
import sqlite3
import time
from pathlib import Path

SCHEMA = 1
ACTIVE = ("Pending", "Active", "Recovering", "Unknown")
OUTCOME_FROM_STATE = {
    "Normal": "Normal",
    "Resolved": "Normal",
    "Active": "Violating",
    "Pending": "Violating",
    "Recovering": "Normal",
    "Unknown": "Indeterminate",
    "Not applicable": "Not applicable",
    "Suppressed": "Not applicable",
}


def db_path():
    configured = os.getenv("INCIDENT_DB")
    if configured:
        path = Path(configured)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    system = Path("/var/lib/gamehendge-console")
    if system.is_dir() and os.access(system, os.W_OK):
        return system / "incidents.sqlite"
    fallback = Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state"))
    path = fallback / "gamehendge-console"
    path.mkdir(parents=True, exist_ok=True)
    return path / "incidents.sqlite"


def connect(path=None):
    file = Path(path or db_path())
    file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(file)
    conn.row_factory = sqlite3.Row
    migrate(conn)
    return conn


def migrate(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)"
    )
    row = conn.execute("SELECT version FROM schema_version").fetchone()
    if row is None:
        conn.execute("INSERT INTO schema_version(version) VALUES (0)")
        version = 0
    else:
        version = row["version"]
    if version < 1:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS incidents (
              id TEXT PRIMARY KEY,
              rule_id TEXT NOT NULL,
              resource_id TEXT NOT NULL,
              state TEXT NOT NULL,
              severity TEXT NOT NULL,
              payload TEXT NOT NULL,
              first_observed REAL NOT NULL,
              last_observed REAL NOT NULL,
              last_evaluated REAL NOT NULL,
              resolved_at REAL,
              occurrence_count INTEGER NOT NULL,
              acknowledged INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS events (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              at REAL NOT NULL,
              incident_id TEXT NOT NULL,
              kind TEXT NOT NULL,
              detail TEXT NOT NULL
            );
            """
        )
        conn.execute("UPDATE schema_version SET version=1")
    conn.commit()


def incident_id(rule_id, resource_id):
    return f"{rule_id}:{resource_id}"


def _event(conn, now, ident, kind, detail):
    conn.execute(
        "INSERT INTO events(at, incident_id, kind, detail) VALUES (?,?,?,?)",
        (now, ident, kind, detail),
    )


def load_all(conn):
    rows = []
    for row in conn.execute("SELECT payload FROM incidents"):
        rows.append(json.loads(row["payload"]))
    return rows


def recent_events(conn, limit=40):
    rows = conn.execute(
        "SELECT at, incident_id, kind, detail FROM events ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return [dict(row) for row in rows]


def _outcome(finding):
    outcome = finding.get("outcome")
    if outcome:
        return outcome
    return OUTCOME_FROM_STATE.get(finding.get("state"), "Indeterminate")


def _store(conn, payload):
    conn.execute(
        """
        INSERT INTO incidents(
          id, rule_id, resource_id, state, severity, payload,
          first_observed, last_observed, last_evaluated, resolved_at,
          occurrence_count, acknowledged
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
          state=excluded.state,
          severity=excluded.severity,
          payload=excluded.payload,
          last_observed=excluded.last_observed,
          last_evaluated=excluded.last_evaluated,
          resolved_at=excluded.resolved_at,
          occurrence_count=excluded.occurrence_count,
          acknowledged=excluded.acknowledged
        """,
        (
            payload["id"],
            payload["ruleId"],
            payload["resourceId"],
            payload["state"],
            payload["severity"],
            json.dumps(payload, allow_nan=False),
            payload["firstObserved"],
            payload["lastObserved"],
            payload["lastEvaluated"],
            payload.get("resolvedAt"),
            payload.get("occurrenceCount", 1),
            1 if payload.get("acknowledged") else 0,
        ),
    )


def _base_payload(finding, ident, previous, now, state):
    first = previous.get("firstObserved", now) if previous else now
    occurrence = previous.get("occurrenceCount", 1) if previous else 1
    last_observed = now
    if previous and state == "Unknown":
        last_observed = previous.get("lastObserved", now)
    merged = {**(previous or {}), **finding}
    if previous:
        for key in ("actions", "runbook", "recovery", "completion", "diagnostics", "why", "commands", "runbookTitle"):
            if not merged.get(key) and previous.get(key):
                merged[key] = previous[key]
    payload = {
        **merged,
        "id": ident,
        "state": state,
        "firstObserved": first,
        "lastObserved": last_observed,
        "lastEvaluated": now,
        "occurrenceCount": occurrence,
        "acknowledged": previous.get("acknowledged", False) if previous else False,
        "resolvedAt": None,
        "originalObservation": (previous or {}).get("originalObservation")
        or finding.get("evidence")
        or (previous or {}).get("evidence")
        or [],
    }
    if state != "Unknown":
        payload.pop("unknownReason", None)
        payload.pop("evidenceUncertainty", None)
    return payload


def reconcile(findings, now=None, path=None, retention_days=90, lifecycle=None):
    now = time.time() if now is None else now
    lifecycle = lifecycle or {}
    persist_default = float(lifecycle.get("persistSeconds", 30))
    recover_default = float(lifecycle.get("recoverSeconds", 90))
    conn = connect(path)
    existing = {
        row["id"]: json.loads(row["payload"])
        for row in conn.execute("SELECT id, payload FROM incidents")
    }
    seen = set()
    changed = []
    try:
        conn.execute("BEGIN")
        for finding in findings:
            ident = incident_id(finding["ruleId"], finding["resourceId"])
            seen.add(ident)
            previous = existing.get(ident)
            outcome = _outcome(finding)
            persist_for = float(
                finding.get("persistSeconds")
                if finding.get("persistSeconds") is not None
                else (0 if finding.get("persistRequired") is False else persist_default)
            )
            recover_for = float(
                finding.get("recoverSeconds")
                if finding.get("recoverSeconds") is not None
                else (0 if finding.get("immediateRecovery") else recover_default)
            )
            if finding.get("immediateRecovery"):
                recover_for = 0

            if outcome == "Evaluation error":
                if previous and previous.get("state") in ACTIVE:
                    payload = _base_payload(finding, ident, previous, now, "Unknown")
                    payload["unknownReason"] = "Rule evaluation failed."
                    payload["evidenceUncertainty"] = True
                    _store(conn, payload)
                    _event(conn, now, ident, "evaluation-error", payload.get("title", ident))
                    changed.append(payload)
                elif not previous:
                    payload = _base_payload(finding, ident, None, now, "Unknown")
                    payload["unknownReason"] = "Rule evaluation failed."
                    payload["severity"] = finding.get("severity") or "P3"
                    _store(conn, payload)
                    _event(conn, now, ident, "evaluation-error", payload.get("title", ident))
                    changed.append(payload)
                continue

            if outcome in ("Indeterminate", "Stale"):
                if previous and previous.get("state") in ACTIVE:
                    payload = _base_payload(finding, ident, previous, now, "Unknown")
                    payload["unknownReason"] = (
                        "Evidence is stale."
                        if outcome == "Stale"
                        else "Current evidence is missing or indeterminate."
                    )
                    payload["evidenceUncertainty"] = True
                    _store(conn, payload)
                    if previous.get("state") != "Unknown":
                        _event(conn, now, ident, "unknown", payload["unknownReason"])
                    changed.append(payload)
                continue

            if outcome == "Not applicable":
                if previous and previous.get("state") in ACTIVE:
                    payload = _base_payload(finding, ident, previous, now, "Not applicable")
                    payload["resolvedAt"] = now
                    _store(conn, payload)
                    _event(conn, now, ident, "not-applicable", finding.get("title", ident))
                    changed.append(payload)
                continue

            if outcome == "Normal":
                if not previous or previous.get("state") not in ACTIVE:
                    continue
                if finding.get("recoveryEligible") is False:
                    payload = _base_payload(finding, ident, previous, now, "Recovering")
                    payload["severity"] = previous.get("severity") or finding.get("severity")
                    payload["queue"] = previous.get("queue") or finding.get("queue")
                    payload["recoveringSince"] = previous.get("recoveringSince") or now
                    payload["evidence"] = list(finding.get("evidence") or []) + [
                        "Recovery hysteresis is still in effect."
                    ]
                    _store(conn, payload)
                    if previous.get("state") != "Recovering":
                        _event(conn, now, ident, "recovering", payload.get("title", ident))
                    changed.append(payload)
                    continue
                recovering_since = previous.get("recoveringSince")
                if previous.get("state") != "Recovering":
                    recovering_since = now
                elapsed = now - (recovering_since or now)
                if recover_for > 0 and elapsed < recover_for:
                    payload = _base_payload(finding, ident, previous, now, "Recovering")
                    payload["severity"] = previous.get("severity") or finding.get("severity")
                    payload["queue"] = previous.get("queue") or finding.get("queue")
                    payload["recoveringSince"] = recovering_since
                    payload["recoveryEvidence"] = finding.get("evidence") or []
                    _store(conn, payload)
                    if previous.get("state") != "Recovering":
                        _event(conn, now, ident, "recovering", payload.get("title", ident))
                    changed.append(payload)
                    continue
                payload = {
                    **previous,
                    **finding,
                    "id": ident,
                    "state": "Resolved",
                    "resolvedAt": now,
                    "lastEvaluated": now,
                    "originalObservation": previous.get("originalObservation")
                    or previous.get("evidence")
                    or [],
                    "latestObservation": finding.get("evidence") or [],
                    "resolutionEvidence": finding.get("evidence") or [],
                    "recoveryCriteria": finding.get("recovery")
                    or previous.get("recovery")
                    or "",
                    "recoveryTimestamp": now,
                    "relatedOperatorAction": finding.get("operatorRecord")
                    or previous.get("operatorRecord"),
                    "recoveringSince": None,
                }
                _store(conn, payload)
                _event(conn, now, ident, "resolved", payload.get("title", ident))
                changed.append(payload)
                continue

            if outcome != "Violating":
                continue

            pending_since = previous.get("pendingSince") if previous else None
            if previous and previous.get("state") == "Resolved":
                occurrence = previous.get("occurrenceCount", 1) + 1
                payload = _base_payload(finding, ident, previous, now, "Active")
                payload["occurrenceCount"] = occurrence
                payload["firstObserved"] = now
                payload["relatedIncident"] = previous.get("id")
                payload["recurrenceOf"] = previous.get("resolvedAt")
                _store(conn, payload)
                _event(conn, now, ident, "recurrence", finding.get("title", ident))
                changed.append(payload)
                continue

            if previous and previous.get("state") == "Recovering":
                payload = _base_payload(finding, ident, previous, now, "Active")
                payload["recoveringSince"] = None
                _store(conn, payload)
                _event(conn, now, ident, "reactivated", finding.get("title", ident))
                changed.append(payload)
                continue

            if persist_for > 0 and (not previous or previous.get("state") == "Pending"):
                started = pending_since or (previous.get("firstObserved") if previous else now)
                if not previous:
                    payload = _base_payload(finding, ident, None, now, "Pending")
                    payload["pendingSince"] = now
                    _store(conn, payload)
                    _event(conn, now, ident, "pending", finding.get("title", ident))
                    changed.append(payload)
                    continue
                if now - started < persist_for:
                    payload = _base_payload(finding, ident, previous, now, "Pending")
                    payload["pendingSince"] = started
                    _store(conn, payload)
                    changed.append(payload)
                    continue

            state = "Active"
            if previous:
                if previous.get("severity") != finding.get("severity"):
                    _event(conn, now, ident, "severity", finding.get("severity", ""))
                payload = _base_payload(finding, ident, previous, now, state)
                payload["pendingSince"] = None
            else:
                payload = _base_payload(finding, ident, None, now, state)
                _event(conn, now, ident, "activated", finding.get("title", ident))
            _store(conn, payload)
            changed.append(payload)

        for ident, previous in existing.items():
            if ident in seen:
                continue
            if previous.get("state") in ACTIVE:
                payload = {
                    **previous,
                    "state": "Unknown",
                    "lastEvaluated": now,
                    "unknownReason": "Current evaluation did not return this rule/resource result.",
                    "evidenceUncertainty": True,
                }
                _store(conn, payload)
                _event(conn, now, ident, "unknown", "Evaluation omitted this rule/resource")
        cutoff = now - retention_days * 86400
        conn.execute(
            "DELETE FROM incidents WHERE state='Resolved' AND resolved_at IS NOT NULL AND resolved_at < ?",
            (cutoff,),
        )
        conn.execute("DELETE FROM events WHERE at < ?", (cutoff,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    incidents = load_all(conn)
    events = recent_events(conn)
    conn.close()
    return incidents, events
