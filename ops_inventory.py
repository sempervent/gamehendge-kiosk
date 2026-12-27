"""Read-only inventory receipt consumer. The kiosk does not execute errands."""

from __future__ import annotations

import json
import os
from pathlib import Path

SCHEMA = "gamehendge.inventory.receipt.v1"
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


def validate_receipt(raw):
    if not isinstance(raw, dict):
        return None, ["receipt is not an object"]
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
    rows = raw.get("receipts") if isinstance(raw, dict) else raw
    fixture = bool(isinstance(raw, dict) and raw.get("fixture"))
    return _assemble(rows, fixture)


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
            unsupported.append({"reason": "invalid receipt", "missing": missing})
            continue
        if missing:
            receipt["verificationStatus"] = "incomplete"
            receipt["unsupportedFields"] = list(receipt["unsupportedFields"]) + missing
        receipt["fixture"] = receipt["fixture"] or fixture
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
