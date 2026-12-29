"""Read-only inventory receipt consumer. The kiosk does not execute errands."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "gamehendge.inventory.receipt.v1"
BUTTER_SCHEMA = "butter.observation.v1"
BUTTER_RECEIPT_SCHEMA = "butter.receipt.v1"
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
RECEIPT_VERIFICATION_WINDOW_S = 60.0
CAPABILITY_CURRENT_AGE_S = {
    "host.health": 1800.0,
    "time.status": 1800.0,
    "host.inventory": 7200.0,
    "system.identity": 7200.0,
}
CAPABILITY_LAST_SUCCESSFUL_USEFUL_S = {
    "host.health": 3600.0,
    "time.status": 3600.0,
    "host.inventory": 86400.0,
    "system.identity": 86400.0,
}
FRESHNESS_NOTE = (
    "Current uses the capability observation window measured from the observation "
    "timestamp. The 60-second producer window remains the live remote receipt "
    "verification limit and is not the kiosk current/stale display policy. "
    "Last-successful identity evidence stays labeled stale after its current window "
    "and is not treated as live CPU or memory demand."
)
BUTTER_REQUIRED = (
    "schema_version",
    "capability_id",
    "capability_version",
    "observed_host",
    "execution_host",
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
        "staleReceipts": [],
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


def capability_current_age(capability):
    return CAPABILITY_CURRENT_AGE_S.get(capability, RECEIPT_VERIFICATION_WINDOW_S)


def _positive(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number <= 0:
        return None
    return number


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
    capability = raw.get("capability_id")
    current_age = capability_current_age(capability)
    age = freshness.get("age_s")
    if now is not None and observed_at is not None:
        try:
            if now - observed_at > current_age:
                reasons.append("stale")
        except (TypeError, ValueError):
            reasons.append("invalid freshness")
    elif age is not None:
        try:
            if float(age) > current_age:
                reasons.append("stale")
        except (TypeError, ValueError):
            reasons.append("invalid freshness")
    stale = "stale" in reasons
    blocking = [reason for reason in reasons if reason != "stale"]
    if blocking:
        return None, blocking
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
        "freshness": "stale" if stale else "current",
        "observedHost": host,
        "executionHost": raw.get("execution_host"),
        "note": "Adapted from butter.observation.v1. Not a replacement for Prometheus telemetry.",
    }
    payload = raw.get("payload") if isinstance(raw.get("payload"), dict) else {}
    if payload.get("architecture"):
        receipt["architecture"] = payload.get("architecture")
    logical = _positive(payload.get("logical_cpu_count"))
    if logical is None:
        logical = _positive(payload.get("cpu_count"))
    if logical is not None:
        receipt["cpuCount"] = logical
        receipt["logicalCpus"] = logical
    physical = _positive(payload.get("physical_core_count"))
    if physical is not None:
        receipt["physicalCores"] = physical
    memory_kib = _positive(payload.get("mem_total_kib"))
    if memory_kib is not None:
        receipt["memTotalKib"] = memory_kib
        receipt["memTotalBytes"] = memory_kib * 1024.0
    receipt["capabilityCurrentAgeS"] = current_age
    receipt["receiptVerificationWindowS"] = RECEIPT_VERIFICATION_WINDOW_S
    receipt["producerMaxAgeS"] = freshness.get("max_age_s")
    receipt["lastSuccessfulUsefulS"] = CAPABILITY_LAST_SUCCESSFUL_USEFUL_S.get(capability, 3600.0)
    receipt["freshnessSemantics"] = FRESHNESS_NOTE
    if raw.get("capability_id") == "host.health" and raw.get("verification_status") == "passed":
        receipt["observedAvailability"] = "online"
        receipt["note"] = (
            "Remote health observation succeeded. This is not application correctness."
        )
    if stale:
        return receipt, ["stale"]
    if isinstance(identity, dict) and identity.get("status") in ("unresolved", "unknown"):
        receipt["unsupportedFields"] = list(receipt["unsupportedFields"]) + ["stable_host_identity"]
    return receipt, []


def receipt_to_observation(raw, *, identity=None, execution_host=None, now=None):
    if not isinstance(raw, dict):
        return None, ["receipt is not an object"]
    if raw.get("schema_name") != BUTTER_RECEIPT_SCHEMA:
        return None, ["unsupported schema"]
    request = raw.get("request") if isinstance(raw.get("request"), dict) else {}
    authorization = raw.get("authorization") if isinstance(raw.get("authorization"), dict) else {}
    verification = raw.get("verification") if isinstance(raw.get("verification"), dict) else {}
    execution = raw.get("execution") if isinstance(raw.get("execution"), dict) else {}
    payload = execution.get("payload") if isinstance(execution.get("payload"), dict) else {}
    context = raw.get("context") if isinstance(raw.get("context"), dict) else {}
    observed_host = request.get("target") or context.get("target") or payload.get("target")
    if observed_host in (None, "", "local"):
        observed_host = payload.get("hostname") or observed_host
    host_identity = identity or {
        "hostname": payload.get("hostname") or observed_host,
        "machine_id": payload.get("machine_id"),
        "serial": payload.get("serial"),
        "status": "observed" if payload.get("machine_id") or payload.get("serial") else "unresolved",
    }
    unsupported = []
    for key in ("serial", "board_model", "throttled_hex"):
        if key in payload and payload.get(key) in (None, "", []):
            unsupported.append(key)
    for key, value in payload.items():
        if key.endswith("_status") and value in {"unsupported", "unavailable"}:
            unsupported.append(key[: -len("_status")])
    conflicts = []
    if payload.get("timezone_conflict"):
        conflicts.append(str(payload.get("timezone_conflict_detail") or "timezone conflict"))
    completed = raw.get("completed_at") or payload.get("collected_at")
    observed_at = _unix(completed)
    age_s = None if now is None or observed_at is None else max(0.0, now - observed_at)
    capability = request.get("capability_name") or context.get("capability_name")
    source_task = payload.get("source_task_id") or raw.get("task_id")
    provenance_mode = (
        "verified-remote-receipt" if payload.get("source_receipt_state") else "verified-local-receipt"
    )
    observation = {
        "schema_version": BUTTER_SCHEMA,
        "receipt_schema": BUTTER_RECEIPT_SCHEMA,
        "capability_id": capability,
        "capability_version": request.get("capability_version") or context.get("capability_version"),
        "stable_host_identity": host_identity,
        "execution_host": execution_host
        or _execution_host(context.get("requesting_identity") or payload.get("execution_identity")),
        "observed_host": observed_host,
        "utc_observation_timestamp": completed,
        "verification_status": "passed" if verification.get("passed") is True else "failed",
        "data_provenance": {
            "mode": provenance_mode,
            "source_task_id": source_task,
            "transport": "openssh" if provenance_mode == "verified-remote-receipt" else "local",
            "receipt_task_id": raw.get("task_id"),
            "execution_identity": payload.get("execution_identity") or context.get("requesting_identity"),
            "limitations": list(payload.get("limitations") or []),
        },
        "unsupported_observations": unsupported,
        "conflicting_evidence": conflicts,
        "observation_freshness": {
            "age_s": age_s,
            "max_age_s": capability_current_age(capability),
            "receipt_verification_max_age_s": RECEIPT_VERIFICATION_WINDOW_S,
            "source": "observation-timestamp-and-capability-policy",
        },
        "authorization_outcome": {
            "allowed": authorization.get("allowed") is True,
            "reason": authorization.get("reason"),
        },
        "payload": payload,
        "fixture": bool(raw.get("fixture")),
    }
    return observation, []


def _execution_host(identity):
    text = str(identity or "")
    if "@" in text:
        return text.rsplit("@", 1)[-1]
    return text or None


def validate_receipt(raw, now=None):
    if not isinstance(raw, dict):
        return None, ["receipt is not an object"]
    if raw.get("schema_version") == BUTTER_SCHEMA:
        return adapt_butter(raw, now=now)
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
        "freshness": raw.get("freshness") or "unknown",
        "note": raw.get("note") or "",
    }
    return receipt, missing


def _collector_provenance(raw):
    if not isinstance(raw, dict):
        return False
    if raw.get("fixture") is True:
        return True
    collector = raw.get("collector") if isinstance(raw.get("collector"), dict) else {}
    return (
        collector.get("authenticated") is True
        and bool(collector.get("producer_id"))
        and bool(collector.get("verification_boundary"))
    )


def _unsigned_live_rejected():
    payload = empty()
    payload["source"] = "untrusted"
    payload["note"] = (
        "Unsigned live BUTTER observations are not trusted. "
        "verification_status is not authenticated provenance. "
        "The kiosk does not hold an HMAC signing key. Production ingestion remains disabled."
    )
    payload["unsupported"] = [{"reason": "unsigned live observation"}]
    return payload


def load_payload(raw, now=None):
    if not isinstance(raw, dict) and not isinstance(raw, list):
        return empty()
    if isinstance(raw, dict):
        schema = raw.get("schema") or raw.get("schema_version") or raw.get("schema_name")
        if schema in (BUTTER_SCHEMA, BUTTER_RECEIPT_SCHEMA) and not _collector_provenance(raw):
            return _unsigned_live_rejected()
    if isinstance(raw, dict) and raw.get("schema_name") == BUTTER_RECEIPT_SCHEMA:
        observation, reasons = receipt_to_observation(raw, now=now)
        if observation is None:
            payload = empty()
            payload["unsupported"] = [{"reason": "rejected receipt", "missing": reasons}]
            return payload
        return _assemble([observation], bool(raw.get("fixture")), now=now)
    if isinstance(raw, dict) and raw.get("schema") == BUTTER_RECEIPT_SCHEMA:
        rows = []
        identities = {}
        rejected = []
        for item in raw.get("receipts") or []:
            observation, reasons = receipt_to_observation(item, now=now)
            if observation is None:
                rejected.append({"reason": "rejected receipt", "missing": reasons})
                continue
            identity = observation.get("stable_host_identity") or {}
            if identity.get("machine_id") or identity.get("serial"):
                identities[observation.get("observed_host")] = identity
            rows.append(observation)
        for observation in rows:
            host = observation.get("observed_host")
            identity = observation.get("stable_host_identity") or {}
            if host in identities and not (identity.get("machine_id") or identity.get("serial")):
                observation["stable_host_identity"] = identities[host]
        loaded = _assemble(rows, bool(raw.get("fixture")), now=now)
        loaded["unsupported"] = list(loaded.get("unsupported") or []) + rejected
        return loaded
    if isinstance(raw, dict) and raw.get("schema_version") == BUTTER_SCHEMA:
        rows = [raw]
        fixture = bool(raw.get("fixture"))
    elif isinstance(raw, dict) and (
        raw.get("schema") == BUTTER_SCHEMA or raw.get("schema_version") == BUTTER_SCHEMA
    ):
        rows = [dict(row) if isinstance(row, dict) else row for row in (raw.get("observations") or raw.get("receipts") or [])]
        identities = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            identity = row.get("stable_host_identity") or {}
            if identity.get("machine_id") or identity.get("serial"):
                identities[row.get("observed_host")] = identity
        for row in rows:
            if not isinstance(row, dict):
                continue
            identity = row.get("stable_host_identity") or {}
            host = row.get("observed_host")
            if host in identities and not (identity.get("machine_id") or identity.get("serial")):
                row["stable_host_identity"] = identities[host]
        fixture = bool(raw.get("fixture"))
    elif isinstance(raw, dict) and (raw.get("schema_version") or raw.get("schema_name")):
        payload = empty()
        payload["unsupported"] = [
            {
                "reason": "unsupported schema",
                "schema": raw.get("schema_version") or raw.get("schema_name"),
            }
        ]
        payload["note"] = "Incompatible inventory receipt schema."
        return payload
    else:
        rows = raw.get("receipts") if isinstance(raw, dict) else raw
        fixture = bool(isinstance(raw, dict) and raw.get("fixture"))
    return _assemble(rows, fixture, now=now)


def compare_prometheus(payload, snapshot):
    payload = dict(payload or empty())
    conflicts = list(payload.get("conflicts") or [])
    hosts = {}
    for target in (snapshot or {}).get("targets") or []:
        if target.get("job") == "node-exporter":
            hosts[target.get("host")] = target.get("state")
    for receipt in list(payload.get("receipts") or []) + list(payload.get("staleReceipts") or []):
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
        for detail in receipt.get("conflictingObservations") or []:
            conflicts.append(
                {
                    "resourceId": receipt.get("resourceId"),
                    "capability": receipt.get("capability"),
                    "sources": {"butter": detail},
                    "note": "BUTTER preserved conflicting observation evidence.",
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
    return load_payload(raw, now=__import__("time").time())


def _assemble(rows, fixture, now=None):
    receipts = []
    stale = []
    unsupported = []
    by_key = {}
    conflicts = []
    for item in rows or []:
        if isinstance(item, dict) and item.get("schema_name") == BUTTER_RECEIPT_SCHEMA:
            item, mapped = receipt_to_observation(item, now=now)
            if item is None:
                unsupported.append({"reason": "rejected receipt", "missing": mapped})
                continue
        if now is not None and isinstance(item, dict) and item.get("schema_version") == BUTTER_SCHEMA:
            item = dict(item)
            freshness = dict(item.get("observation_freshness") or {})
            observed_at = _unix(item.get("utc_observation_timestamp"))
            if observed_at is not None:
                freshness["age_s"] = max(0.0, now - observed_at)
                item["observation_freshness"] = freshness
        receipt, missing = validate_receipt(item, now=now)
        if receipt is None:
            unsupported.append({"reason": "rejected receipt", "missing": missing})
            continue
        if missing == ["stale"]:
            receipt["freshness"] = "stale"
            stale.append(receipt)
            unsupported.append({"reason": "stale receipt", "receiptId": receipt.get("receiptId")})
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
        "staleReceipts": stale,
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
