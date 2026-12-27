"""Versioned Gatus observation interface. Fixtures only until Gatus is commissioned."""

from __future__ import annotations

import json
import os
from pathlib import Path

SCHEMA = "gamehendge.gatus.v1"


PROPOSED_CHECKS = (
    {"resourceId": "host:bertha", "host": "bertha", "check": "connectivity"},
    {"resourceId": "service:prometheus", "host": "bertha", "check": "prometheus-ready"},
    {"resourceId": "service:gamehendge-console", "host": "olesteamy", "check": "console-api"},
    {"resourceId": "service:pihole-dns", "host": "pi-hole", "check": "dns-resolution"},
    {"resourceId": "service:home-assistant", "host": "multibeast", "check": "http-availability"},
    {"resourceId": "host:tela", "host": "tela", "check": "reachability"},
    {"resourceId": "host:mcgrupp", "host": "mcgrupp", "check": "reachability"},
    {"resourceId": "network:gateway", "host": "gateway", "check": "connectivity"},
)


def proposed_fixture(now=None):
    stamp = now
    return {
        "schema": SCHEMA,
        "commissioned": False,
        "source": "fixture",
        "fixture": True,
        "observations": [
            {
                **row,
                "status": "unknown",
                "observedAt": stamp,
                "provenance": "synthetic-gatus-fixture",
                "fixture": True,
                "note": "Endpoint availability is not application correctness.",
            }
            for row in PROPOSED_CHECKS
        ],
        "note": "Synthetic Gatus fixture. Not live independent monitoring.",
    }


def empty(note=None):
    return {
        "schema": SCHEMA,
        "commissioned": False,
        "source": "absent",
        "observations": [],
        "note": note
        or "Gatus is not commissioned. Independent availability checks are absent.",
        "fixture": False,
    }


def validate(payload):
    if not isinstance(payload, dict):
        raise ValueError("Gatus payload must be an object")
    if payload.get("schema") != SCHEMA:
        raise ValueError("Unsupported Gatus schema")
    rows = payload.get("observations")
    if not isinstance(rows, list):
        raise ValueError("Gatus observations must be a list")
    cleaned = []
    for row in rows:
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
                "provenance": row.get("provenance") or "gatus",
                "fixture": bool(payload.get("fixture") or row.get("fixture")),
                "note": row.get("note")
                or "Endpoint availability is not application correctness.",
            }
        )
    return {
        "schema": SCHEMA,
        "commissioned": bool(payload.get("commissioned")),
        "source": payload.get("source") or ("fixture" if payload.get("fixture") else "gatus"),
        "observations": cleaned,
        "note": payload.get("note")
        or (
            "Synthetic Gatus fixture. Not live independent monitoring."
            if payload.get("fixture")
            else "Independent Gatus observations."
        ),
        "fixture": bool(payload.get("fixture")),
    }


def load(path=None):
    configured = path or os.getenv("GATUS_OBSERVATIONS")
    if not configured:
        return empty()
    file = Path(configured)
    if not file.is_file():
        return empty("Configured Gatus observation file is missing.")
    try:
        payload = json.loads(file.read_text())
        loaded = validate(payload)
        if loaded["fixture"]:
            loaded["commissioned"] = False
            loaded["note"] = "Synthetic Gatus fixture. Not live independent monitoring."
        return loaded
    except (OSError, ValueError, json.JSONDecodeError) as error:
        return empty(f"Gatus observations unavailable: {error}")
