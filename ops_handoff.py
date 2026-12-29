"""Restricted Gatus receipt publication and validation.

The production kiosk must not receive operator SSH credentials, a Docker socket,
or a LAN path to Gatus. This module only reads and writes bounded receipt files.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "gamehendge.gatus.receipt.v1"
OBSERVATION_SCHEMA = "gamehendge.gatus.v1"
MAX_OBSERVATIONS = 16
MAX_AGE_S = 300
ALLOWED_PROVENANCE = {
    "gatus-live",
    "independent-collector",
    "operator-mediated-file",
    "preview-operator-fetch",
    "fixture",
}
FAILURE_STATES = (
    "missing",
    "invalid",
    "untrusted-provenance",
    "stale",
    "unavailable",
    "empty",
)


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def unix_to_utc(stamp):
    if stamp is None:
        return None
    try:
        return datetime.fromtimestamp(float(stamp), timezone.utc).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OSError):
        return None


def empty(state="missing", note=None):
    return {
        "schema": SCHEMA,
        "observationSchema": OBSERVATION_SCHEMA,
        "state": state,
        "commissioned": False,
        "fixture": False,
        "observations": [],
        "note": note or "Independent Gatus receipt is absent.",
        "failure": state,
    }


def validate(payload, *, now=None, max_age=MAX_AGE_S):
    if not isinstance(payload, dict):
        return empty("invalid", "Gatus receipt must be an object.")
    schema = payload.get("schema")
    if schema == OBSERVATION_SCHEMA:
        return _from_observation_payload(payload, now=now, max_age=max_age)
    if schema != SCHEMA:
        return empty("invalid", "Unsupported Gatus receipt schema.")
    provenance = str(payload.get("provenance") or "")
    if provenance not in ALLOWED_PROVENANCE:
        return empty("untrusted-provenance", "Gatus receipt provenance is not trusted.")
    if payload.get("sourceBind") not in (None, "127.0.0.1:8080"):
        return empty("untrusted-provenance", "Gatus receipt source bind is not the loopback listener.")
    observations = payload.get("observations")
    if not isinstance(observations, list):
        return empty("invalid", "Gatus receipt observations must be a list.")
    if len(observations) > MAX_OBSERVATIONS:
        return empty("invalid", "Gatus receipt exceeds the bounded observation count.")
    cleaned = []
    for row in observations:
        if not isinstance(row, dict):
            continue
        resource = str(row.get("resourceId") or row.get("host") or "").strip()
        if not resource:
            continue
        cleaned.append(
            {
                "resourceId": resource,
                "host": row.get("host") or resource,
                "check": row.get("check") or "availability",
                "status": row.get("status") or "unknown",
                "observedAt": row.get("observedAt"),
                "observedAtUtc": row.get("observedAtUtc") or unix_to_utc(row.get("observedAt")),
                "provenance": row.get("provenance") or provenance,
                "fixture": bool(payload.get("fixture") or row.get("fixture")),
                "note": row.get("note") or "Endpoint availability is not application correctness.",
            }
        )
    fixture = bool(payload.get("fixture"))
    state = "ok"
    failure = None
    note = payload.get("note") or "Independent Gatus receipt."
    if not cleaned:
        state = "empty"
        failure = "empty"
        note = "Gatus receipt contains no usable observations."
    stamps = [row.get("observedAt") for row in cleaned if row.get("observedAt") is not None]
    if now is not None and stamps:
        try:
            age = now - max(float(stamp) for stamp in stamps)
        except (TypeError, ValueError):
            state = "invalid"
            failure = "invalid"
            note = "Gatus receipt timestamps are invalid."
        else:
            if age > max_age:
                state = "stale"
                failure = "stale"
                note = "Independent Gatus receipt is older than the freshness limit."
    return {
        "schema": SCHEMA,
        "observationSchema": OBSERVATION_SCHEMA,
        "state": state,
        "failure": failure,
        "commissioned": bool(payload.get("commissioned")) and not fixture and state == "ok",
        "source": payload.get("source") or provenance,
        "provenance": provenance,
        "collectorId": payload.get("collectorId"),
        "sourceHost": payload.get("sourceHost"),
        "sourceBind": payload.get("sourceBind") or "127.0.0.1:8080",
        "publishedAtUtc": payload.get("publishedAtUtc"),
        "fetchedAtUtc": payload.get("fetchedAtUtc"),
        "retention": payload.get("retention") or {"maxReceipts": 2, "keep": "last-success-and-last-failure"},
        "observations": cleaned,
        "note": note,
        "fixture": fixture,
    }


def as_observation_payload(receipt):
    receipt = receipt or empty()
    commissioned = bool(receipt.get("commissioned")) and receipt.get("state") == "ok"
    source = receipt.get("source") or ("absent" if receipt.get("state") in FAILURE_STATES else "gatus")
    if receipt.get("state") in ("missing", "unavailable", "invalid", "untrusted-provenance", "empty"):
        source = "absent"
    return {
        "schema": OBSERVATION_SCHEMA,
        "commissioned": commissioned,
        "source": source if not receipt.get("fixture") else "fixture",
        "observations": receipt.get("observations") or [],
        "note": receipt.get("note"),
        "fixture": bool(receipt.get("fixture")),
        "receiptState": receipt.get("state"),
        "receiptFailure": receipt.get("failure"),
        "publishedAtUtc": receipt.get("publishedAtUtc"),
        "sourceHost": receipt.get("sourceHost"),
        "sourceBind": receipt.get("sourceBind"),
        "provenance": receipt.get("provenance"),
    }


def wrap_observations(payload, *, collector_id, source_host, provenance, fetched_at=None, source_bind="127.0.0.1:8080"):
    payload = payload or {}
    published = utc_now()
    observations = []
    for row in payload.get("observations") or []:
        item = dict(row)
        item["observedAtUtc"] = item.get("observedAtUtc") or unix_to_utc(item.get("observedAt"))
        observations.append(item)
    return {
        "schema": SCHEMA,
        "observationSchema": OBSERVATION_SCHEMA,
        "commissioned": bool(payload.get("commissioned")) and not payload.get("fixture"),
        "source": payload.get("source") or provenance,
        "provenance": provenance,
        "collectorId": collector_id,
        "sourceHost": source_host,
        "sourceBind": source_bind,
        "publishedAtUtc": published,
        "fetchedAtUtc": unix_to_utc(fetched_at) or published,
        "retention": {"maxReceipts": 2, "keep": "last-success-and-last-failure"},
        "observations": observations[:MAX_OBSERVATIONS],
        "note": payload.get("note") or "Independent Gatus receipt.",
        "fixture": bool(payload.get("fixture")),
        "state": "ok" if observations else "empty",
    }


def publish_atomic(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return path


def load(path=None, *, now=None):
    configured = path or os.getenv("GATUS_OBSERVATIONS")
    if not configured:
        return empty("missing", "Gatus is not commissioned. Independent availability checks are absent.")
    file = Path(configured)
    if not file.is_file():
        return empty("unavailable", "Configured Gatus observation file is missing.")
    try:
        payload = json.loads(file.read_text())
    except (OSError, ValueError, json.JSONDecodeError) as error:
        return empty("invalid", f"Gatus observations unavailable: {error}")
    return validate(payload, now=now)


def _from_observation_payload(payload, *, now=None, max_age=MAX_AGE_S):
    wrapped = wrap_observations(
        payload,
        collector_id=payload.get("collectorId") or "legacy-observation-file",
        source_host=payload.get("sourceHost") or "unknown",
        provenance=payload.get("provenance")
        or ("fixture" if payload.get("fixture") else payload.get("source") or "gatus-live"),
        fetched_at=payload.get("fetchedAt"),
    )
    wrapped["publishedAtUtc"] = payload.get("publishedAtUtc") or wrapped["publishedAtUtc"]
    return validate(wrapped, now=now, max_age=max_age)
