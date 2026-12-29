"""Bounded maintenance-state model. Intent comes from operator evidence only."""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path

STATES = (
    "planned",
    "active",
    "recovery-verification",
    "completed",
    "expired",
    "abandoned",
    "unknown",
)
OPEN_STATES = ("planned", "active", "recovery-verification", "unknown")


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def register_path():
    configured = os.getenv("OPS_MAINTENANCE")
    if configured:
        return Path(configured)
    credentials = os.getenv("CREDENTIALS_DIRECTORY")
    if credentials:
        cred = Path(credentials) / "maintenance.json"
        if cred.is_file():
            return cred
    return (
        Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state"))
        / "gamehendge-console"
        / "maintenance.json"
    )


def _read_file(path):
    file = Path(path)
    if not file.is_file():
        return []
    payload = json.loads(file.read_text())
    if isinstance(payload, dict):
        rows = payload.get("records") or payload.get("maintenance") or []
    else:
        rows = payload
    return rows if isinstance(rows, list) else []


def _legacy_window(window):
    if not isinstance(window, dict) or not window:
        return None
    start = _num(window.get("start"))
    end = _num(window.get("end"))
    if start is None or end is None:
        return None
    target = window.get("resource") or window.get("target") or "monitoring"
    return {
        "id": window.get("id") or f"window:{target}",
        "target": target,
        "reason": window.get("reason") or "Operator maintenance window",
        "state": window.get("state"),
        "expectedStart": start,
        "actualStart": _num(window.get("actualStart")),
        "expectedCompletion": end,
        "actualCompletion": _num(window.get("actualCompletion")),
        "dependencies": list(window.get("dependencies") or []),
        "preObservations": window.get("preObservations") or {},
        "postObservations": window.get("postObservations") or {},
        "recoveryStatus": window.get("recoveryStatus") or "unknown",
        "source": "policy.maintenanceWindow",
        "synthetic": bool(window.get("synthetic")),
    }


def normalize_record(raw, source="operator"):
    if not isinstance(raw, dict):
        return None
    target = str(raw.get("target") or raw.get("resource") or "").strip()
    if not target:
        return None
    record = {
        "id": str(raw.get("id") or f"maint:{target}"),
        "target": target,
        "reason": str(raw.get("reason") or "").strip() or "Operator-provided maintenance",
        "state": raw.get("state"),
        "expectedStart": _num(raw.get("expectedStart") or raw.get("start")),
        "actualStart": _num(raw.get("actualStart")),
        "expectedCompletion": _num(raw.get("expectedCompletion") or raw.get("end")),
        "actualCompletion": _num(raw.get("actualCompletion")),
        "dependencies": [str(item) for item in (raw.get("dependencies") or [])],
        "preObservations": raw.get("preObservations") or {},
        "postObservations": raw.get("postObservations") or {},
        "recoveryStatus": str(raw.get("recoveryStatus") or "unknown"),
        "source": raw.get("source") or source,
        "synthetic": bool(raw.get("synthetic")),
        "note": str(raw.get("note") or ""),
    }
    return record


def derive_state(record, now):
    explicit = str(record.get("state") or "").strip().lower().replace("_", "-")
    if explicit == "recovery verification":
        explicit = "recovery-verification"
    expected_start = record.get("expectedStart")
    expected_end = record.get("expectedCompletion")
    actual_start = record.get("actualStart")
    actual_end = record.get("actualCompletion")

    if explicit in ("abandoned", "completed"):
        return explicit
    if actual_end is not None and explicit not in ("recovery-verification",):
        if record.get("recoveryStatus") in ("pending", "in-progress", "required"):
            return "recovery-verification"
        if explicit == "recovery-verification":
            return "recovery-verification"
        return "completed"
    if explicit == "recovery-verification":
        return "recovery-verification"
    if explicit == "expired":
        return "expired"
    if (
        expected_end is not None
        and now > expected_end
        and actual_end is None
        and explicit in ("", "planned", "active", "unknown")
        and actual_start is None
        and explicit != "active"
    ):
        return "expired"
    if explicit in STATES:
        if (
            explicit in ("planned", "active")
            and expected_end is not None
            and now > expected_end
            and actual_end is None
            and record.get("recoveryStatus") != "in-progress"
        ):
            if explicit == "planned" and actual_start is None:
                return "expired"
        return explicit
    if actual_start is not None and actual_end is None:
        if expected_end is not None and now > expected_end:
            return "recovery-verification" if record.get("recoveryStatus") != "unknown" else "active"
        return "active"
    if expected_start is not None and now < expected_start:
        return "planned"
    if (
        expected_start is not None
        and expected_end is not None
        and expected_start <= now <= expected_end
    ):
        return "planned" if actual_start is None else "active"
    if expected_end is not None and now > expected_end and actual_end is None:
        return "expired"
    return "unknown"


def load_register(policy=None, now=None, path=None):
    policy = policy or {}
    records = []
    seen = set()

    def add(raw, source):
        record = normalize_record(raw, source)
        if not record or record["id"] in seen:
            return
        seen.add(record["id"])
        records.append(record)

    for raw in policy.get("maintenanceRegister") or []:
        add(raw, "policy.maintenanceRegister")
    legacy = _legacy_window(policy.get("maintenanceWindow") or {})
    if legacy:
        add(legacy, "policy.maintenanceWindow")
    file = Path(path) if path else register_path()
    try:
        for raw in _read_file(file):
            add(raw, str(file))
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    evaluated = []
    stamp = 0 if now is None else now
    for record in records:
        row = deepcopy(record)
        row["state"] = derive_state(row, stamp)
        evaluated.append(row)
    return evaluated


def active_records(records, now=None):
    return [row for row in records if row.get("state") in ("planned", "active", "recovery-verification")]


def record_for_target(records, target):
    matches = [
        row
        for row in records
        if row.get("target") in (target, f"host:{target}", "monitoring")
        or str(row.get("target") or "").endswith(f":{target}")
    ]
    open_rows = [row for row in matches if row.get("state") in OPEN_STATES]
    return (open_rows or matches or [None])[0]


def public_view(records):
    visible = []
    for row in records:
        visible.append(
            {
                "id": row.get("id"),
                "target": row.get("target"),
                "reason": row.get("reason"),
                "state": row.get("state"),
                "expectedStart": row.get("expectedStart"),
                "actualStart": row.get("actualStart"),
                "expectedCompletion": row.get("expectedCompletion"),
                "actualCompletion": row.get("actualCompletion"),
                "dependencies": row.get("dependencies") or [],
                "preObservations": row.get("preObservations") or {},
                "postObservations": row.get("postObservations") or {},
                "recoveryStatus": row.get("recoveryStatus"),
                "source": row.get("source"),
                "synthetic": bool(row.get("synthetic")),
                "note": row.get("note") or "",
            }
        )
    return visible
