"""Fleet operating state independent of a single scrape result."""

from ops_maint import record_for_target


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def prometheus_unavailable(snapshot):
    errors = list(snapshot.get("errors") or [])
    targets = snapshot.get("targets") or []
    targets_missing = bool(targets) and all(target.get("state") == "missing" for target in targets)
    return (
        snapshot.get("sourceFailure") == "prometheus"
        or "targets" in errors
        or (targets_missing and bool(errors))
    )


def _node_target(snapshot, host):
    for target in snapshot.get("targets") or []:
        if target.get("host") == host and target.get("job") == "node-exporter":
            return target
    return None


def _hosts(snapshot):
    names = []
    for target in snapshot.get("targets") or []:
        host = target.get("host")
        if host and host not in names:
            names.append(host)
    for host in (snapshot.get("roles") or {}).values():
        if host and host not in names:
            names.append(host)
    return names


def host_state(snapshot, policy, host, maintenance, now):
    expected_offline = set(policy.get("expectedOffline") or [])
    source_down = prometheus_unavailable(snapshot)
    target = _node_target(snapshot, host)
    maint = record_for_target(maintenance, host)
    last_success = ((snapshot.get("lastSuccessfulObservations") or {}).get(host) or {})
    stats = (snapshot.get("stats") or {}).get(host) or {}
    provenance = []

    if host in expected_offline:
        desired = "intentionally-offline"
        provenance.append("policy.expectedOffline")
    elif maint and maint.get("state") in ("planned", "active", "recovery-verification"):
        desired = "planned-maintenance"
        provenance.append(f"maintenance:{maint.get('id')}")
    else:
        desired = "in-service"
        provenance.append("default.in-service")

    if source_down:
        monitoring = "unavailable"
        observed = "unknown"
        provenance.append("prometheus.unavailable")
    elif not target:
        monitoring = "collector-missing"
        observed = "unknown"
        provenance.append("node-exporter.missing")
    elif target.get("state") in ("stale", "missing", "ambiguous"):
        monitoring = "collector-stale" if target.get("state") == "stale" else "collector-missing"
        observed = "unknown"
        provenance.append(f"target.{target.get('state')}")
    elif target.get("state") == "up":
        monitoring = "available"
        observed = "online"
        provenance.append("target.up")
    elif target.get("state") == "down":
        monitoring = "available"
        observed = "unreachable"
        provenance.append("target.down")
    else:
        monitoring = "unknown"
        observed = "unknown"
        provenance.append("target.unknown")

    if desired == "intentionally-offline":
        display = "intentionally-offline"
    elif desired == "planned-maintenance" and maint:
        display = f"maintenance-{maint.get('state')}"
    elif monitoring == "unavailable":
        display = "monitoring-unavailable"
    elif monitoring == "collector-missing":
        display = "collector-missing"
    elif monitoring == "collector-stale":
        display = "collector-stale"
    elif observed == "online":
        display = "observed-online"
    elif observed == "unreachable":
        display = "observed-unreachable"
    else:
        display = "unknown"

    last_at = _num(last_success.get("at") or (target or {}).get("stamp") or snapshot.get("lastSuccessfulAt"))
    current_ok = observed == "online" and monitoring == "available" and not source_down
    return {
        "host": host,
        "desiredState": desired,
        "observedAvailability": observed,
        "monitoringState": monitoring,
        "displayState": display,
        "maintenance": maint,
        "currentMeasurements": "current" if current_ok else "stale" if last_at else "unknown",
        "lastSuccessfulObservation": {
            "at": last_at,
            "ageSeconds": None if last_at is None else max(0, now - last_at),
            "cpu": last_success.get("cpu", stats.get("cpu") if current_ok else last_success.get("cpu")),
            "temp": last_success.get("temp", stats.get("temp") if current_ok else last_success.get("temp")),
        },
        "provenance": provenance,
        "incident": observed == "unreachable" and desired == "in-service" and monitoring == "available",
    }


def fleet_state(snapshot, policy, maintenance=None, now=None):
    now = snapshot.get("at") if now is None else now
    now = now or 0
    maintenance = maintenance or []
    hosts = [host_state(snapshot, policy, host, maintenance, now) for host in _hosts(snapshot)]
    source_down = prometheus_unavailable(snapshot)
    return {
        "schema": "gamehendge.fleet.v1",
        "sourceFailure": "prometheus" if source_down else snapshot.get("sourceFailure"),
        "independentMonitoring": snapshot.get("gatus") or {
            "schema": "gamehendge.gatus.v1",
            "commissioned": False,
            "observations": [],
            "note": "Gatus is not commissioned. Independent availability checks are absent.",
        },
        "hosts": hosts,
        "counts": {
            "observedOnline": sum(1 for row in hosts if row["observedAvailability"] == "online"),
            "observedUnreachable": sum(1 for row in hosts if row["observedAvailability"] == "unreachable"),
            "monitoringUnavailable": sum(1 for row in hosts if row["monitoringState"] == "unavailable"),
            "collectorStale": sum(1 for row in hosts if row["monitoringState"] == "collector-stale"),
            "collectorMissing": sum(1 for row in hosts if row["monitoringState"] == "collector-missing"),
            "intentionallyOffline": sum(1 for row in hosts if row["desiredState"] == "intentionally-offline"),
            "plannedMaintenance": sum(1 for row in hosts if row["desiredState"] == "planned-maintenance"),
            "unknown": sum(1 for row in hosts if row["displayState"] == "unknown"),
        },
    }
