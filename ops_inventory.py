"""Read-only inventory receipt consumer. The kiosk does not execute errands."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "gamehendge.inventory.receipt.v1"
BUTTER_SCHEMA = "butter.observation.v1"
REQUIRED = (
    "resourceId",
    "hostId",
    "observedAt",
    "capability",
    "capabilityVersion",
    "receiptId",
    "verificationStatus",
    "provenance",
)
BUTTER_REQUIRED = (
    "schema_version",
    "capability_id",
    "capability_version",
    "observed_host",
    "utc_observation_timestamp",
    "verification_status",
    "data_provenance",
    "authorization_outcome",
)


def empty():
    return {
        "schema": SCHEMA,
        "source": "absent",
        "fixture": False,
        "receipts": [],
        "conflicts": [],
        "unsupported": [],
        "note": "No authoritative inventory receipts are available.",
    }


def _conflict_key(row):
    return (row.get("resourceId"), row.get("capability"))


def _unix(value):
    if isinstance(value, (int, float)) and value == value:
        return float(value)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.timestamp()


def _host_id(identity, observed_host):
    if isinstance(identity, dict):
        for key in ("machine_id", "serial", "hostname"):
            value = identity.get(key)
            if value:
                return str(value)
        status = identity.get("status")
        if status:
            return str(observed_host or status)
    return str(observed_host or "")


def adapt_butter(raw, now=None):
    if not isinstance(raw, dict):
        return None, ["receipt is not an object"]
    if raw.get("schema_version") != BUTTER_SCHEMA:
        return None, ["unsupported schema"]
    missing = [field for field in BUTTER_REQUIRED if raw.get(field) in (None, "", [])]
    auth = raw.get("authorization_outcome") if isinstance(raw.get("authorization_outcome"), dict) else {}
    freshness = raw.get("observation_freshness") if isinstance(raw.get("observation_freshness"), dict) else {}
    observed_at = _unix(raw.get("utc_observation_timestamp"))
    reasons = list(missing)
    if raw.get("verification_status") != "passed":
        reasons.append("unverified")
    if auth.get("allowed") is not True:
        reasons.append("unauthorized")
    if observed_at is None:
        reasons.append("invalid timestamp")
    max_age = freshness.get("max_age_s")
    age = freshness.get("age_s")
    if now is not None and observed_at is not None and max_age is not None:
        try:
            if now - observed_at > float(max_age):
                reasons.append("stale")
        except (TypeError, ValueError):
            reasons.append("invalid freshness")
    elif age is not None and max_age is not None:
        try:
            if float(age) > float(max_age):
                reasons.append("stale")
        except (TypeError, ValueError):
            reasons.append("invalid freshness")
    if reasons:
        return None, reasons
    identity = raw.get("stable_host_identity")
    host = str(raw.get("observed_host"))
    receipt = {
        "resourceId": f"host:{host}",
        "hostId": _host_id(identity, host),
        "hardwareModel": None,
        "architecture": None,
        "intendedRole": None,
        "observedAvailability": "unknown",
        "observedAt": observed_at,
        "capability": raw.get("capability_id"),
        "capabilityVersion": raw.get("capability_version"),
        "receiptId": raw.get("receipt_id")
        or (raw.get("data_provenance") or {}).get("source_task_id")
        or f"{host}:{raw.get('capability_id')}:{observed_at}",
        "verificationStatus": "passed",
        "provenance": {
            "schema": BUTTER_SCHEMA,
            "executionHost": raw.get("execution_host"),
            "observedHost": host,
            "authorization": auth,
            "freshness": freshness,
            "source": raw.get("data_provenance"),
        },
        "unsupportedFields": list(raw.get("unsupported_observations") or []),
        "conflictingObservations": list(raw.get("conflicting_evidence") or []),
        "fixture": bool(raw.get("fixture")),
        "note": "Adapted from butter.observation.v1. Not a replacement for Prometheus telemetry.",
    }
    if isinstance(identity, dict) and identity.get("status") in ("unresolved", "unknown"):
        receipt["unsupportedFields"] = list(receipt["unsupportedFields"]) + ["stable_host_identity"]
    return receipt, []


def validate_receipt(raw):
    if not isinstance(raw, dict):
        return None, ["receipt is not an object"]
    if raw.get("schema_version") == BUTTER_SCHEMA:
        return adapt_butter(raw)
    missing = [field for field in REQUIRED if not raw.get(field)]
    unsupported = [
        key
        for key in raw
        if key
        not in (
            *REQUIRED,
            "hardwareModel",
            "architecture",
            "intendedRole",
            "observedAvailability",
            "unsupportedFields",
            "conflictingObservations",
            "fixture",
            "note",
        )
    ]
    receipt = {
        "resourceId": raw.get("resourceId"),
        "hostId": raw.get("hostId"),
        "hardwareModel": raw.get("hardwareModel"),
        "architecture": raw.get("architecture"),
        "intendedRole": raw.get("intendedRole"),
        "observedAvailability": raw.get("observedAvailability") or "unknown",
        "observedAt": raw.get("observedAt"),
        "capability": raw.get("capability"),
        "capabilityVersion": raw.get("capabilityVersion"),
        "receiptId": raw.get("receiptId"),
        "verificationStatus": raw.get("verificationStatus") or "unknown",
        "provenance": raw.get("provenance"),
        "unsupportedFields": list(raw.get("unsupportedFields") or []) + unsupported,
        "conflictingObservations": list(raw.get("conflictingObservations") or []),
        "fixture": bool(raw.get("fixture")),
        "note": raw.get("note") or "",
    }
    return receipt, missing


def load_payload(raw):
    if not isinstance(raw, dict) and not isinstance(raw, list):
        return empty()
    if isinstance(raw, dict) and raw.get("schema_version") == BUTTER_SCHEMA:
        rows = [raw]
        fixture = bool(raw.get("fixture"))
    elif isinstance(raw, dict) and (
        raw.get("schema") == BUTTER_SCHEMA or raw.get("schema_version") == BUTTER_SCHEMA
    ):
        rows = raw.get("observations") or raw.get("receipts") or []
        fixture = bool(raw.get("fixture"))
    elif isinstance(raw, dict) and raw.get("schema_version"):
        payload = empty()
        payload["unsupported"] = [{"reason": "unsupported schema", "schema": raw.get("schema_version")}]
        payload["note"] = "Incompatible inventory receipt schema."
        return payload
    else:
        rows = raw.get("receipts") if isinstance(raw, dict) else raw
        fixture = bool(isinstance(raw, dict) and raw.get("fixture"))
    return _assemble(rows, fixture)


def compare_prometheus(payload, snapshot):
    payload = dict(payload or empty())
    conflicts = list(payload.get("conflicts") or [])
    hosts = {}
    for target in (snapshot or {}).get("targets") or []:
        if target.get("job") == "node-exporter":
            hosts[target.get("host")] = target.get("state")
    for receipt in payload.get("receipts") or []:
        host = str(receipt.get("resourceId") or "").removeprefix("host:")
        observed = receipt.get("observedAvailability")
        prom = hosts.get(host)
        if observed in ("online", "offline", "up", "down") and prom in ("up", "down"):
            mapped = "online" if prom == "up" else "offline"
            observed_norm = "online" if observed in ("online", "up") else "offline"
            if observed_norm != mapped:
                conflicts.append(
                    {
                        "resourceId": receipt.get("resourceId"),
                        "capability": receipt.get("capability"),
                        "sources": {
                            "butter": observed_norm,
                            "prometheus": mapped,
                        },
                        "note": "BUTTER and Prometheus disagree. Neither source is selected silently.",
                    }
                )
    payload["conflicts"] = conflicts
    return payload


def load(path=None):
    configured = path or os.getenv("INVENTORY_RECEIPTS")
    if not configured:
        return empty()
    file = Path(configured)
    if not file.is_file():
        payload = empty()
        payload["note"] = "Configured inventory receipt file is missing."
        return payload
    try:
        raw = json.loads(file.read_text())
    except (OSError, ValueError, json.JSONDecodeError) as error:
        payload = empty()
        payload["note"] = f"Inventory receipts unavailable: {error}"
        return payload
    return load_payload(raw)


def _assemble(rows, fixture):
    receipts = []
    unsupported = []
    by_key = {}
    conflicts = []
    for item in rows or []:
        receipt, missing = validate_receipt(item)
        if receipt is None:
            unsupported.append({"reason": "rejected receipt", "missing": missing})
            continue
        if missing:
            unsupported.append({"reason": "rejected receipt", "missing": missing})
            continue
        receipt["fixture"] = receipt["fixture"] or fixture
        receipt_id = receipt.get("receiptId")
        if receipt_id and any(row.get("receiptId") == receipt_id for row in receipts):
            unsupported.append({"reason": "replayed receipt", "receiptId": receipt_id})
            continue
        receipts.append(receipt)
        key = _conflict_key(receipt)
        previous = by_key.get(key)
        if previous and (
            previous.get("hardwareModel") != receipt.get("hardwareModel")
            or previous.get("architecture") != receipt.get("architecture")
            or previous.get("observedAvailability") != receipt.get("observedAvailability")
        ):
            conflicts.append(
                {
                    "resourceId": receipt.get("resourceId"),
                    "capability": receipt.get("capability"),
                    "receipts": [previous.get("receiptId"), receipt.get("receiptId")],
                }
            )
        by_key[key] = receipt
        unsupported.extend(
            {"receiptId": receipt.get("receiptId"), "field": field}
            for field in receipt.get("unsupportedFields") or []
        )
    return {
        "schema": SCHEMA,
        "source": "fixture" if fixture else "receipts",
        "fixture": fixture,
        "receipts": receipts,
        "conflicts": conflicts,
        "unsupported": unsupported,
        "note": (
            "Synthetic BUTTER receipt fixture. Not live infrastructure inventory."
            if fixture
            else "Authoritative inventory receipts."
            if receipts
            else "No authoritative inventory receipts are available."
        ),
    }
