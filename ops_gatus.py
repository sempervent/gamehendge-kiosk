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


STATES = (
    "BERTHA ONLINE / PROMETHEUS ONLINE",
    "BERTHA ONLINE / PROMETHEUS UNAVAILABLE",
    "BERTHA UNREACHABLE",
    "BERTHA INTENTIONALLY OFFLINE",
    "GATUS UNAVAILABLE",
    "OBSERVATION STALE",
    "OBSERVATION UNKNOWN",
)

APPLICATION_UNVERIFIED = (
    "Application health is unverified. Host or service checks are not console correctness."
)


def _status_map(observations):
    found = {}
    for row in observations or []:
        found[row.get("check") or row.get("resourceId")] = str(row.get("status") or "unknown").lower()
    return found


def _with_application(result):
    result = dict(result)
    result["applicationHealth"] = "unverified"
    result["applicationNote"] = APPLICATION_UNVERIFIED
    return result


def interpret(payload, *, desired_bertha="in-service", now=None, max_age=300):
    payload = payload or empty()
    if not payload.get("observations") and payload.get("source") in (None, "absent", "fixture"):
        return _with_application(
            {
                "state": "GATUS UNAVAILABLE",
                "note": "Independent monitor observations are absent. This is not proof that Bertha is down.",
            }
        )
    observations = payload.get("observations") or []
    stamps = [row.get("observedAt") for row in observations if row.get("observedAt") is not None]
    if now is not None and stamps:
        try:
            age = now - max(float(stamp) for stamp in stamps)
        except (TypeError, ValueError):
            return _with_application(
                {"state": "OBSERVATION UNKNOWN", "note": "Independent observation timestamps are invalid."}
            )
        if age > max_age:
            return _with_application(
                {
                    "state": "OBSERVATION STALE",
                    "note": "Independent observations are older than the freshness limit.",
                }
            )
    statuses = _status_map(observations)
    bertha = statuses.get("connectivity") or statuses.get("host:bertha") or "unknown"
    prometheus = statuses.get("prometheus-ready") or statuses.get("service:prometheus") or "unknown"
    if desired_bertha == "intentionally-offline":
        return _with_application(
            {
                "state": "BERTHA INTENTIONALLY OFFLINE",
                "note": "Desired state is intentionally offline. Reachability checks are interpreted against that intent.",
            }
        )
    if bertha in ("unknown", ""):
        return _with_application({"state": "OBSERVATION UNKNOWN", "note": "Bertha connectivity is unknown."})
    if bertha in ("down", "fail", "failed", "unreachable"):
        return _with_application(
            {"state": "BERTHA UNREACHABLE", "note": "Independent check reports Bertha unreachable."}
        )
    if prometheus in ("down", "fail", "failed", "unavailable"):
        return _with_application(
            {
                "state": "BERTHA ONLINE / PROMETHEUS UNAVAILABLE",
                "note": "Host connectivity succeeded. Prometheus readiness failed.",
            }
        )
    if bertha in ("up", "ok", "success", "healthy") and prometheus in ("up", "ok", "success", "healthy"):
        return _with_application(
            {
                "state": "BERTHA ONLINE / PROMETHEUS ONLINE",
                "note": "Independent checks report Bertha reachable and Prometheus ready. Console application health remains unverified.",
            }
        )
    return _with_application({"state": "OBSERVATION UNKNOWN", "note": "Independent observations are incomplete."})


def with_interpretation(payload, **kwargs):
    loaded = dict(payload or empty())
    loaded["interpretation"] = interpret(loaded, **kwargs)
    return loaded


CHECK_MAP = {
    "bertha-reachability": ("host:bertha", "bertha", "connectivity"),
    "prometheus-ready": ("service:prometheus", "bertha", "prometheus-ready"),
    "olesteamy-reachability": ("host:olesteamy", "olesteamy", "connectivity"),
    "pihole-dns": ("service:pihole-dns", "pi-hole", "dns-resolution"),
    "home-assistant-http": ("service:home-assistant", "multibeast", "http-availability"),
    "tela-smb": ("host:tela", "tela", "reachability"),
    "mcgrupp-ssh": ("host:mcgrupp", "mcgrupp", "reachability"),
    "gateway-reachability": ("network:gateway", "gateway", "connectivity"),
}


def from_statuses(rows, *, commissioned=True, source="gatus-live", fixture=False, fetched_at=None):
    observations = []
    for row in rows or []:
        name = row.get("name")
        mapped = CHECK_MAP.get(name)
        if not mapped:
            continue
        results = row.get("results") or []
        last = results[-1] if results else {}
        stamp = last.get("timestamp") or fetched_at
        unix = None
        if isinstance(stamp, (int, float)):
            unix = float(stamp)
        elif isinstance(stamp, str) and stamp:
            try:
                from datetime import datetime

                unix = datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
            except ValueError:
                unix = None
        success = last.get("success")
        status = "unknown" if success is None else ("up" if success else "down")
        resource, host, check = mapped
        note = "Endpoint availability is not application correctness."
        if name == "olesteamy-reachability":
            note = "OleSteamy SSH reachability. Console application health is unverified because production binds loopback only."
        elif name == "home-assistant-http":
            note = "Home Assistant HTTP availability. Automation correctness is unverified."
        elif name == "tela-smb":
            note = "Tela SMB reachability. QNAP vendor health is unverified by this check."
        elif name == "mcgrupp-ssh":
            note = "McGrupp SSH reachability. ZFS health is unverified by this check."
        elif name.endswith("reachability"):
            note = "Host-level reachability. Application health is unverified."
        observations.append(
            {
                "resourceId": resource,
                "host": host,
                "check": check,
                "status": status,
                "observedAt": unix,
                "provenance": source,
                "fixture": fixture,
                "note": note,
            }
        )
    payload = {
        "schema": SCHEMA,
        "commissioned": bool(commissioned) and not fixture,
        "source": source,
        "fixture": fixture,
        "observations": observations,
        "note": (
            "Synthetic Gatus fixture. Not live independent monitoring."
            if fixture
            else "Live Gatus observations fetched over the trusted operations path."
        ),
    }
    return validate(payload)


def load(path=None):
    import ops_handoff

    receipt = ops_handoff.load(path)
    loaded = ops_handoff.as_observation_payload(receipt)
    if loaded.get("fixture"):
        loaded["commissioned"] = False
        loaded["note"] = "Synthetic Gatus fixture. Not live independent monitoring."
    if receipt.get("state") in ("missing", "unavailable", "invalid", "untrusted-provenance", "empty"):
        return empty(receipt.get("note"))
    validated = validate(loaded)
    validated["receiptState"] = receipt.get("state")
    validated["sourceHost"] = receipt.get("sourceHost")
    validated["sourceBind"] = receipt.get("sourceBind")
    validated["provenance"] = receipt.get("provenance")
    return validated
