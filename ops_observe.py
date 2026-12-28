"""Independent observation summary. Remaining evidence stays useful when one source fails."""

from __future__ import annotations

SCHEMA = "gamehendge.independent.observation.v1"


def _age(now, stamp):
    if now is None or stamp is None:
        return None
    try:
        return max(0.0, float(now) - float(stamp))
    except (TypeError, ValueError):
        return None


def _gatus_status(observations, check=None, host=None):
    for row in observations or []:
        if check and row.get("check") == check:
            return str(row.get("status") or "unknown")
        if host and row.get("host") == host and not check:
            return str(row.get("status") or "unknown")
    return "unknown"


def summarize(snapshot, gatus, inventory, *, now=None):
    snapshot = snapshot or {}
    gatus = gatus or {}
    inventory = inventory or {}
    now = now if now is not None else snapshot.get("at")
    observations = gatus.get("observations") or []
    interpretation = gatus.get("interpretation") or {}
    prometheus_down = bool(snapshot.get("degraded") or snapshot.get("sourceFailure"))
    gatus_state = interpretation.get("state") or (
        "GATUS UNAVAILABLE" if not observations else "OBSERVATION UNKNOWN"
    )
    last_gatus = None
    stamps = [row.get("observedAt") for row in observations if row.get("observedAt") is not None]
    if stamps:
        try:
            last_gatus = max(float(stamp) for stamp in stamps)
        except (TypeError, ValueError):
            last_gatus = None
    receipts = list(inventory.get("receipts") or [])
    stale_receipts = list(inventory.get("staleReceipts") or [])
    last_butter = None
    identities = []
    for receipt in receipts + stale_receipts:
        stamp = receipt.get("observedAt")
        if stamp is not None:
            try:
                last_butter = max(last_butter or 0, float(stamp))
            except (TypeError, ValueError):
                pass
        host_id = receipt.get("hostId")
        if host_id and host_id not in identities:
            identities.append(host_id)
    conflicts = list(inventory.get("conflicts") or [])
    hosts = []
    for host, reach_check in (
        ("bertha", "connectivity"),
        ("olesteamy", "connectivity"),
        ("mcgrupp", "reachability"),
        ("tela", "reachability"),
        ("gateway", "connectivity"),
    ):
        reach = _gatus_status(observations, check=reach_check, host=host)
        if host == "bertha":
            reach = _gatus_status(observations, check="connectivity", host="bertha")
        hosts.append(
            {
                "host": host,
                "reachability": reach if observations else "unverified",
                "applicationReadiness": "unverified",
                "applicationCorrectness": "unverified",
            }
        )
    prometheus_ready = _gatus_status(observations, check="prometheus-ready")
    ha_ready = _gatus_status(observations, check="http-availability", host="multibeast")
    dns_ready = _gatus_status(observations, check="dns-resolution", host="pi-hole")
    remaining = []
    if observations and gatus_state not in ("GATUS UNAVAILABLE",):
        remaining.append("gatus")
    if receipts or stale_receipts:
        remaining.append("butter")
    if not prometheus_down:
        remaining.append("prometheus")
    note = (
        "Independent observations distinguish reachability, readiness, and correctness. "
        "Missing Prometheus does not mark every host failed."
    )
    if snapshot.get("synthetic") or gatus.get("fixture") or inventory.get("fixture"):
        note = "SYNTHETIC independent-observation view. Not live infrastructure evidence. " + note
    return {
        "schema": SCHEMA,
        "synthetic": bool(snapshot.get("synthetic") or gatus.get("fixture") or inventory.get("fixture")),
        "prometheus": {
            "available": not prometheus_down,
            "state": "unavailable" if prometheus_down else "available",
            "lastSuccessfulAt": snapshot.get("lastSuccessfulAt"),
            "ageSeconds": _age(now, snapshot.get("lastSuccessfulAt")),
        },
        "gatus": {
            "available": bool(observations) and gatus_state != "GATUS UNAVAILABLE",
            "state": gatus_state,
            "freshness": "stale" if gatus_state == "OBSERVATION STALE" else ("current" if observations else "absent"),
            "lastSuccessfulAt": last_gatus,
            "ageSeconds": _age(now, last_gatus),
            "sourceHost": gatus.get("sourceHost"),
            "receiptState": gatus.get("receiptState"),
        },
        "butter": {
            "available": bool(receipts or stale_receipts),
            "currentReceipts": len(receipts),
            "staleReceipts": len(stale_receipts),
            "freshness": "current" if receipts else ("stale" if stale_receipts else "absent"),
            "lastSuccessfulAt": last_butter,
            "ageSeconds": _age(now, last_butter),
            "verifiedHostIds": identities,
        },
        "reachability": {
            "bertha": _gatus_status(observations, check="connectivity", host="bertha") if observations else "unverified",
            "prometheusReady": prometheus_ready if observations else "unverified",
            "homeAssistantHttp": ha_ready if observations else "unverified",
            "piholeDns": dns_ready if observations else "unverified",
        },
        "applicationReadiness": {
            "prometheus": prometheus_ready if observations else "unverified",
            "homeAssistantHttp": ha_ready if observations else "unverified",
            "console": "unverified",
        },
        "applicationCorrectness": "unverified",
        "hosts": hosts,
        "conflicts": conflicts,
        "conflictCount": len(conflicts),
        "remainingSources": remaining,
        "unverified": [
            "application correctness",
            "console health",
            "QNAP vendor health",
            "ZFS health",
        ],
        "note": note,
    }
