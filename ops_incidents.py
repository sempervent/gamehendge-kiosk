"""Persistent incident lifecycle. Loss of telemetry never resolves an incident."""

import json
import os
import sqlite3
import time
from pathlib import Path

SCHEMA = 1
ACTIVE = ("Pending", "Active", "Recovering", "Unknown")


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


def reconcile(findings, now=None, path=None, retention_days=90):
    now = time.time() if now is None else now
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
            state = finding["state"]
            if previous and previous.get("state") in ACTIVE and state == "Unknown":
                state = "Unknown"
                finding = {**finding, "state": "Unknown"}
            if state in ("Normal", "Not applicable") and not previous:
                continue
            if state in ("Normal", "Resolved") and previous:
                if previous.get("state") in ACTIVE or previous.get("state") == "Recovering":
                    payload = {
                        **previous,
                        **finding,
                        "id": ident,
                        "state": "Resolved",
                        "resolvedAt": now,
                        "lastEvaluated": now,
                        "resolutionEvidence": finding.get("evidence") or [],
                    }
                    _store(conn, payload)
                    _event(conn, now, ident, "resolved", payload.get("title", ident))
                    changed.append(payload)
                continue
            if state in ("Not applicable", "Suppressed") and previous and previous.get("state") in ACTIVE:
                payload = {**previous, **finding, "id": ident, "state": state, "lastEvaluated": now}
                _store(conn, payload)
                changed.append(payload)
                continue
            if state not in ACTIVE and state != "Suppressed":
                continue
            if previous:
                occurrence = previous.get("occurrenceCount", 1)
                first = previous.get("firstObserved", now)
                if previous.get("state") == "Resolved":
                    occurrence += 1
                    first = now
                    _event(conn, now, ident, "recurrence", finding.get("title", ident))
                elif previous.get("severity") != finding.get("severity"):
                    _event(conn, now, ident, "severity", finding.get("severity", ""))
                payload = {
                    **previous,
                    **finding,
                    "id": ident,
                    "firstObserved": first,
                    "lastObserved": now if state != "Unknown" else previous.get("lastObserved", now),
                    "lastEvaluated": now,
                    "occurrenceCount": occurrence,
                    "acknowledged": previous.get("acknowledged", False),
                    "resolvedAt": None,
                }
            else:
                payload = {
                    **finding,
                    "id": ident,
                    "firstObserved": now,
                    "lastObserved": now,
                    "lastEvaluated": now,
                    "occurrenceCount": 1,
                    "acknowledged": False,
                    "resolvedAt": None,
                }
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
                    "unknownReason": "Current evaluation did not return this finding.",
                }
                _store(conn, payload)
                _event(conn, now, ident, "unknown", "Telemetry or evaluation missing")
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
