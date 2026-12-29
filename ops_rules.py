"""Deterministic operational rules. Every applicable resource returns an explicit evaluation."""

import math

from ops_eval import (
    attach_forecast,
    classify_filesystem,
    classify_sensor,
    counter_trend,
    evaluation,
    fill_why,
    recover_threshold,
    share_name,
    valid_temperature,
)

FAILED_ZFS = {"FAULTED", "UNAVAIL", "OFFLINE", "REMOVED", "DEGRADED", "SUSPENDED"}
BACKUP_ENTITY_MARKERS = ("backup_", ".backup", "backup ")


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _capacity_severity(percent, free, thresholds, policy):
    if percent >= thresholds["critical"] or (
        free is not None
        and free <= policy["capacity"]["criticalFreeBytes"]
        and percent >= thresholds["urgent"]
    ):
        return "P1", "Act now"
    if percent >= thresholds["urgent"] or (
        free is not None
        and free <= policy["capacity"]["urgentFreeBytes"]
        and percent >= thresholds["warning"]
    ):
        return "P2", "Act now"
    if percent >= thresholds["warning"]:
        return "P3", "Investigate"
    if percent >= thresholds["advisory"]:
        return "P4", "Schedule maintenance"
    return None, None


def _capacity_eval(rule, resource, name, host, kind, size, free, policy, extra=None, now=None, measured=None):
    recover_below = recover_threshold("P4", policy, resource)
    if size is None or free is None or size <= 0 or free < 0 or free > size:
        return evaluation(
            ruleId=rule,
            resourceId=resource,
            title=f"{name} capacity unknown",
            category="capacity",
            severity="P4",
            confidence="Unknown",
            outcome="Indeterminate",
            host=host,
            evidence=["Capacity measurements are missing or inconsistent."],
            actions=["Restore fresh size and free measurements before judging capacity."],
            recovery="Fresh size and free measurements return.",
            queue="Improve monitoring",
            runbook="RB.STORAGE.CAPACITY",
            evaluatedAt=now,
            measuredAt=measured,
            freshness="missing",
            persistRequired=False,
        )
    used = size - free
    percent = 100 * used / size
    thresholds = dict(policy["capacity"][kind])
    override = ((policy.get("capacity") or {}).get("resources") or {}).get(resource) or {}
    for key in ("advisory", "warning", "urgent", "critical"):
        if override.get(key) is not None:
            thresholds[key] = override[key]
    severity, queue = _capacity_severity(percent, free, thresholds, policy)
    recover_below = recover_threshold(severity or "P4", policy, resource)
    evidence = [
        f"Used {percent:.1f}% of {size:.0f} bytes",
        f"Available {free:.0f} bytes",
        f"Thresholds advisory {thresholds['advisory']} / warning {thresholds['warning']} / urgent {thresholds['urgent']} / critical {thresholds['critical']}",
    ]
    if extra:
        evidence.extend(extra)
    measurements = {"percent": percent, "free": free, "size": size}
    if severity is None:
        return evaluation(
            ruleId=rule,
            resourceId=resource,
            title=f"{name} capacity normal",
            category="capacity",
            severity="Informational",
            confidence="Confirmed",
            outcome="Normal",
            host=host,
            evidence=evidence,
            recovery=f"Utilization remains below {recover_below:.0f}%.",
            recoverBelow=recover_below,
            percent=percent,
            measurements=measurements,
            thresholds=thresholds,
            evaluatedAt=now,
            measuredAt=measured,
            freshness="fresh",
            recoveryEligible=percent < recover_below,
            immediateRecovery=False,
        )
    return evaluation(
        ruleId=rule,
        resourceId=resource,
        title=f"{name} capacity pressure",
        category="capacity",
        severity=severity,
        confidence="Confirmed",
        outcome="Violating",
        host=host,
        evidence=evidence,
        probableCauses=["Sustained data growth", "Retention or snapshot accumulation"],
        alternatives=["Temporary ingest", "Shared capacity counted on another view"],
        impact="Writes may fail if free space continues to fall.",
        actions=[
            "Inspect the largest consumers and retention policy.",
            "Do not delete data until backups and ownership are confirmed.",
        ],
        diagnostics=[
            "Review the storage drill-down for this resource.",
            "Compare current available bytes with the previous day if history exists.",
        ],
        recovery=f"Utilization falls below {recover_below:.0f}% with fresh measurements.",
        runbook="RB.STORAGE.CAPACITY",
        queue=queue,
        percent=percent,
        recoverBelow=recover_below,
        free=free,
        size=size,
        measurements=measurements,
        thresholds=thresholds,
        evaluatedAt=now,
        measuredAt=measured,
        freshness="fresh",
        why="Capacity pressure can stop writes even when the device still reports online.",
    )


def _hold_capacity(finding, held, policy=None):
    policy = policy or {}
    rank = {"P1": 0, "P2": 1, "P3": 2, "P4": 3, "Informational": 4}
    if (
        finding.get("outcome") == "Violating"
        and held
        and held.get("severity")
        and finding.get("severity")
        and rank.get(finding.get("severity"), 9) > rank.get(held.get("severity"), 9)
    ):
        finding = {
            **finding,
            "evidence": list(finding.get("evidence") or [])
            + [
                f"Severity de-escalated from {held.get('severity')} to {finding.get('severity')}."
            ],
            "deescalatedFrom": held.get("severity"),
        }
    if (
        finding.get("outcome") == "Normal"
        and held
        and held.get("state") in ("Pending", "Active", "Recovering", "Unknown")
        and finding.get("percent") is not None
    ):
        recover_below = recover_threshold(
            held.get("severity") or "P4", policy, finding.get("resourceId")
        )
        finding["recoverBelow"] = recover_below
        finding["recoveryEligible"] = finding["percent"] < recover_below
        finding["recovery"] = (
            f"Utilization falls below {recover_below:.0f}% with fresh measurements."
        )
        if finding["percent"] >= recover_below:
            finding = {
                **finding,
                "state": "Recovering",
                "outcome": "Normal",
                "recoveryEligible": False,
                "severity": held.get("severity") or "P3",
                "title": finding.get("title", "capacity").replace(" normal", " recovering"),
                "queue": held.get("queue") or "Investigate",
            }
            finding["evidence"] = list(finding.get("evidence") or []) + [
                "Recovery hysteresis is still in effect."
            ]
    return finding


def _row_fresh(row, now, limit):
    if row.get("job") == "qnap":
        return True
    stamp = _num(row.get("at"))
    if stamp is None:
        return row.get("kind") in ("Mount", "Filesystem", "Volume")
    return -30 <= now - stamp <= limit


def _host_sensors(snapshot, host):
    rows = []
    for sensor in snapshot.get("sensors") or []:
        if sensor.get("host") != host:
            continue
        value = _num(sensor.get("value"))
        if value is None or not valid_temperature(value):
            continue
        kind = sensor.get("class") or classify_sensor(
            sensor.get("chip"), sensor.get("sensor"), sensor.get("label")
        )
        rows.append({**sensor, "value": value, "class": kind})
    return rows


def _cpu_temperature(sensors):
    package = [row for row in sensors if row["class"] == "cpu-package"]
    cores = [row for row in sensors if row["class"] == "cpu-core"]
    coretemp = [
        row
        for row in package
        if "coretemp" in str(row.get("chip") or "").lower()
        or "k10temp" in str(row.get("chip") or "").lower()
    ]
    chosen = coretemp or package or cores
    if not chosen:
        return None, []
    peak = max(chosen, key=lambda row: row["value"])
    return peak, package or cores


def _near(a, b, rel=0.02):
    if a is None or b is None or a <= 0 or b <= 0:
        return False
    return abs(a - b) / max(a, b) <= rel


def evaluate(snapshot, policy, forecasts=None, previous=None):
    findings = []
    now = snapshot.get("at") or 0
    roles = snapshot.get("roles") or {}
    disabled = set(policy.get("disabledRules") or [])
    expected_offline = set(policy.get("expectedOffline") or [])
    targets = {(t.get("host"), t.get("job")): t for t in snapshot.get("targets") or []}
    stores = snapshot.get("stores") or []
    stats = snapshot.get("stats") or {}
    forecasts = forecasts or {}
    previous = previous or {}
    history = snapshot.get("history") or {}
    freshness = policy["freshness"]["collectorSeconds"]
    thermal_warn = policy["compute"]["temperatureWarning"]
    thermal_recover = policy["compute"].get(
        "temperatureRecover", max(thermal_warn - 5, 0)
    )

    def enabled(rule):
        return rule not in disabled

    def prior(rule, resource):
        return previous.get(f"{rule}:{resource}")

    def add(row):
        if row.get("ruleId") not in disabled:
            if not isinstance(row.get("evaluatedAt"), (int, float)):
                row["evaluatedAt"] = now
            if row.get("freshness") in (None, "", "unknown"):
                outcome = row.get("outcome")
                if outcome == "Stale":
                    row["freshness"] = "stale"
                elif outcome in ("Indeterminate", "Evaluation error"):
                    row["freshness"] = "missing"
                elif outcome in ("Normal", "Violating", "Not applicable"):
                    row["freshness"] = "fresh"
            findings.append(row)

    errors = list(snapshot.get("errors") or [])
    targets_missing = bool(snapshot.get("targets")) and all(
        (target.get("state") == "missing") for target in snapshot.get("targets") or []
    )
    prometheus_unavailable = "targets" in errors or (targets_missing and bool(errors))
    window = policy.get("maintenanceWindow") or {}
    window_start = _num(window.get("start"))
    window_end = _num(window.get("end"))
    planned_maintenance = (
        window_start is not None
        and window_end is not None
        and window_start <= now <= window_end
    )
    if errors:
        if enabled("GH.MON.QUERY"):
            add(
                evaluation(
                    ruleId="GH.MON.QUERY",
                    resourceId="collector:console:prometheus",
                    title="Console query failure",
                    category="monitoring",
                    severity="P2",
                    confidence="Confirmed",
                    outcome="Violating",
                    evidence=[f"Failed query groups: {', '.join(errors)}"],
                    actions=["Inspect Prometheus availability and console logs."],
                    recovery="All console query groups succeed.",
                    runbook="RB.MONITOR.TARGET",
                    queue="Act now",
                    persistRequired=False,
                    immediateRecovery=True,
                    evaluatedAt=now,
                    freshness="fresh",
                    why="Without query results the console cannot confirm current health.",
                )
            )
        if prometheus_unavailable and enabled("GH.MON.PROM"):
            add(
                evaluation(
                    ruleId="GH.MON.PROM",
                    resourceId="collector:console:prometheus",
                    title="Monitoring unavailable",
                    category="monitoring",
                    severity="P2",
                    outcome="Violating",
                    evidence=[
                        "Prometheus query path is unavailable.",
                        "Monitoring unavailability is not proof that monitored infrastructure failed.",
                        "Existing incidents remain unresolved while measurements are missing.",
                        "Last successful observations remain historical until fresh queries return.",
                    ],
                    actions=["Restore the monitoring path before judging host or storage health."],
                    recovery="Prometheus queries succeed and current measurements return.",
                    runbook="RB.MONITOR.PROM",
                    queue="Act now",
                    persistRequired=False,
                    immediateRecovery=True,
                    why="The console cannot observe current infrastructure while monitoring is unavailable.",
                )
            )
        if planned_maintenance and enabled("GH.MON.MAINT"):
            add(
                evaluation(
                    ruleId="GH.MON.MAINT",
                    resourceId="maintenance:monitoring",
                    title="Planned monitoring maintenance",
                    category="maintenance",
                    severity="P4",
                    outcome="Violating",
                    evidence=[
                        "Operator maintenance window is active.",
                        "Historical measurements remain historical.",
                        "Current measurements are unavailable until monitoring recovers.",
                    ],
                    recovery="Maintenance window ends and fresh measurements return.",
                    runbook="RB.MONITOR.PROM",
                    queue="Schedule maintenance",
                    persistRequired=False,
                )
            )
    elif enabled("GH.MON.QUERY"):
        add(
            evaluation(
                ruleId="GH.MON.QUERY",
                resourceId="collector:console:prometheus",
                title="Console queries succeeded",
                outcome="Normal",
                severity="Informational",
                evidence=["All console query groups succeeded."],
                recovery="All console query groups succeed.",
                immediateRecovery=True,
                persistRequired=False,
                evaluatedAt=now,
                freshness="fresh",
            )
        )
    if enabled("GH.MON.PROM") and not prometheus_unavailable:
        add(
            evaluation(
                ruleId="GH.MON.PROM",
                resourceId="collector:console:prometheus",
                title="Prometheus query path available",
                outcome="Normal",
                severity="Informational",
                evidence=[
                    "Prometheus target queries succeeded.",
                    "Monitoring recovery does not by itself resolve unrelated incidents.",
                ],
                recovery="Prometheus queries succeed and current measurements return.",
                immediateRecovery=True,
                persistRequired=False,
                evaluatedAt=now,
                freshness="fresh",
            )
        )

    down_hosts = set()
    node_hosts = []
    for target in snapshot.get("targets") or []:
        host, job, state = target.get("host"), target.get("job"), target.get("state")
        resource = f"target:{host}:{job}"
        if job == "node-exporter" and host not in node_hosts:
            node_hosts.append(host)
        if host in expected_offline:
            if enabled("GH.HOST.EXPECTED"):
                add(
                    evaluation(
                        ruleId="GH.HOST.EXPECTED",
                        resourceId=resource,
                        title=f"{host} is expected offline",
                        category="maintenance",
                        severity="Informational",
                        outcome="Not applicable",
                        host=host,
                        evidence=["Host is listed in expectedOffline policy."],
                        queue="Informational",
                        persistRequired=False,
                    )
                )
            continue
        if prometheus_unavailable:
            continue
        if not enabled("GH.MON.TARGET"):
            continue
        duration = _num(target.get("seconds"))
        samples = _num(target.get("samples"))
        last_error = str(target.get("error") or target.get("lastError") or "")
        retries = _num((stats.get("nas") or {}).get("retries")) if job == "qnap" else None
        path = "unknown"
        if state == "up":
            path = "healthy"
        elif last_error:
            lowered = last_error.lower()
            if "timeout" in lowered or "deadline" in lowered:
                path = "snmp-timeout" if job == "qnap" else "scrape-timeout"
            elif "auth" in lowered or "401" in lowered or "403" in lowered:
                path = "authentication-failure"
            elif "connection refused" in lowered:
                path = "exporter-unavailable"
            else:
                path = "exporter-error"
        elif state == "down" and duration and duration >= max((target.get("interval") or 15) * 0.8, 10):
            path = "scrape-timeout"
        elif state == "down" and samples == 0:
            path = "exporter-unavailable"
        elif state in ("stale", "missing"):
            path = "target-configuration-or-stale"
        evidence = [
            f"Target state {state}",
            f"Monitoring path classification: {path}",
            "A failed scrape does not by itself prove the monitored resource is unavailable.",
        ]
        if duration is not None:
            evidence.append(f"Scrape duration {duration:.1f}s")
        if samples is not None:
            evidence.append(f"Samples scraped {samples:.0f}")
        if last_error:
            evidence.append("Last scrape error is present; credentials are omitted.")
        if retries:
            evidence.append(f"SNMP packets retried {retries:.0f}")
        if state == "up":
            add(
                evaluation(
                    ruleId="GH.MON.TARGET",
                    resourceId=resource,
                    title=f"{host} {job} reachable",
                    outcome="Normal",
                    severity="Informational",
                    host=host,
                    evidence=evidence,
                    recovery="Target remains up.",
                    immediateRecovery=True,
                    persistRequired=False,
                    measurements={"duration": duration, "samples": samples, "path": path},
                    evaluatedAt=now,
                    measuredAt=target.get("stamp"),
                    freshness="fresh",
                )
            )
        elif state in ("down", "stale", "missing", "ambiguous"):
            if job == "node-exporter":
                down_hosts.add(host)
            diagnostics = [
                "Inspect Prometheus target lastError for this job.",
                "Check exporter process or container health and logs.",
                "Confirm the active module and authentication profile without exposing secrets.",
                "Test the exporter from its host or Docker network.",
                "Determine whether the timeout occurs at the exporter or the monitored target.",
                "Compare current configuration with the last working configuration.",
                "Inspect appliance reachability without assuming storage failure.",
            ]
            add(
                evaluation(
                    ruleId="GH.MON.TARGET",
                    resourceId=resource,
                    title=f"{host} {job} monitoring path {state}",
                    category="monitoring",
                    severity="P2" if job in ("node-exporter", "prometheus", "qnap") else "P3",
                    confidence="Confirmed" if state == "down" else "High",
                    outcome="Violating",
                    host=host,
                    evidence=evidence,
                    probableCauses=[
                        "Exporter unavailable",
                        "Scrape timeout",
                        "SNMP timeout" if job == "qnap" else "Network path failure",
                    ],
                    alternatives=["Authentication failure", "Target configuration failure"],
                    actions=[
                        "Inspect the failed monitoring path before treating the resource as down."
                    ],
                    diagnostics=diagnostics,
                    recovery="Target returns to up with a fresh scrape timestamp.",
                    runbook="RB.MONITOR.TARGET",
                    queue="Act now" if job in ("node-exporter", "qnap") else "Investigate",
                    persistRequired=False,
                    immediateRecovery=True,
                    measurements={"duration": duration, "samples": samples, "path": path},
                    evaluatedAt=now,
                    measuredAt=target.get("stamp"),
                    freshness="fresh" if state == "down" else state,
                    why="A monitoring-path failure hides current health; it is not proof of hardware failure.",
                    scope="resource",
                )
            )

    ssh_expected = []
    ssh_covered = []
    ssh_uncovered = []
    backup_expected = []
    backup_covered = []
    backup_uncovered = []
    restore_uncovered = []

    for host, values in stats.items():
        if host in ("nas", "home", "storage") or not isinstance(values, dict):
            continue
        target = targets.get((host, "node-exporter"))
        if host in expected_offline:
            continue
        if not target or target.get("state") != "up" or host in down_hosts:
            if enabled("GH.HOST.TEMP") and prior("GH.HOST.TEMP", f"host:{host}"):
                add(
                    evaluation(
                        ruleId="GH.HOST.TEMP",
                        resourceId=f"host:{host}",
                        title=f"{host} CPU temperature unknown",
                        outcome="Stale",
                        severity="P3",
                        host=host,
                        evidence=["Host exporter is not currently reporting fresh measurements."],
                        actions=["Restore the host monitoring path before judging temperature."],
                        recovery="Fresh CPU temperature measurements return.",
                        runbook="RB.COMPUTE.THERMAL",
                        queue="Investigate",
                        freshness="stale",
                    )
                )
            continue

        cpu = _num(values.get("cpu"))
        load = _num(values.get("load"))
        cpus = _num(values.get("cpus"))
        ram_used = _num(values.get("ram"))
        iowait = _num(values.get("iowait"))
        throttle = _num(values.get("throttle1h"))
        throttle_seconds = _num(values.get("throttleSeconds1h"))
        throttle_max = _num(values.get("throttleMaxSeconds"))
        throttle_duration_at = _num(values.get("throttleDurationAt"))
        freq = _num(values.get("freq"))
        fan = _num(values.get("fan"))
        sensors = _host_sensors(snapshot, host)
        cpu_sensor, cpu_sensors = _cpu_temperature(sensors)

        if enabled("GH.HOST.MEM"):
            if ram_used is None:
                add(
                    evaluation(
                        ruleId="GH.HOST.MEM",
                        resourceId=f"host:{host}",
                        title=f"{host} memory unknown",
                        outcome="Indeterminate",
                        severity="P4",
                        host=host,
                        evidence=["MemAvailable is missing."],
                        actions=["Restore memory telemetry."],
                        recovery="Fresh available-memory measurements return.",
                        queue="Improve monitoring",
                        runbook="RB.COMPUTE.MEMORY",
                    )
                )
            else:
                available = 100 - ram_used
                if available <= policy["compute"]["memoryAvailableCritical"]:
                    severity, queue, outcome = "P2", "Act now", "Violating"
                elif available <= policy["compute"]["memoryAvailableWarning"]:
                    severity, queue, outcome = "P3", "Investigate", "Violating"
                else:
                    severity, queue, outcome = "Informational", "Informational", "Normal"
                add(
                    evaluation(
                        ruleId="GH.HOST.MEM",
                        resourceId=f"host:{host}",
                        title=f"{host} available memory {available:.1f}%",
                        category="performance",
                        severity=severity,
                        outcome=outcome,
                        host=host,
                        evidence=[
                            f"Available memory {available:.1f}%",
                            "This uses MemAvailable, not unused cache.",
                        ],
                        actions=["Identify memory-heavy services before changing limits."],
                        recovery=f"Available memory stays above {policy['compute']['memoryAvailableWarning']}%.",
                        runbook="RB.COMPUTE.MEMORY",
                        queue=queue,
                        persistRequired=outcome == "Violating",
                    )
                )
        if enabled("GH.HOST.LOAD") and load is not None and cpus:
            ratio = load / cpus
            busy = cpu is not None and cpu >= policy["compute"]["cpuWarning"]
            violating = ratio >= policy["compute"]["loadPerCpuWarning"] and busy
            add(
                evaluation(
                    ruleId="GH.HOST.LOAD",
                    resourceId=f"host:{host}",
                    title=f"{host} load {load:.2f} on {cpus:.0f} CPUs",
                    category="performance",
                    severity="P3" if violating else "Informational",
                    confidence="Moderate",
                    outcome="Violating" if violating else "Normal",
                    host=host,
                    evidence=[
                        f"Load1 {load:.2f}",
                        f"CPU count {cpus:.0f}",
                        f"CPU utilization {cpu if cpu is not None else 'unknown'}",
                        "High CPU alone is not treated as an incident.",
                    ],
                    actions=["Identify busy processes or containers before changing limits."],
                    recovery="Load per CPU falls and CPU utilization is no longer saturated.",
                    runbook="RB.COMPUTE.CPU",
                    queue="Investigate" if violating else "Informational",
                )
            )
        if enabled("GH.HOST.OOM"):
            oom = _num(values.get("oom"))
            if oom:
                add(
                    evaluation(
                        ruleId="GH.HOST.OOM",
                        resourceId=f"host:{host}",
                        title=f"{host} OOM kills in the last hour",
                        category="reliability",
                        severity="P2",
                        outcome="Violating",
                        host=host,
                        evidence=[f"OOM kills {oom}"],
                        actions=["Inspect kernel logs for the killed process and memory pressure."],
                        runbook="RB.COMPUTE.OOM",
                        recovery="No further OOM kills in the observation window.",
                        queue="Act now",
                        persistRequired=False,
                    )
                )
            elif oom == 0:
                add(
                    evaluation(
                        ruleId="GH.HOST.OOM",
                        resourceId=f"host:{host}",
                        title=f"{host} no recent OOM kills",
                        severity="Informational",
                        outcome="Normal",
                        host=host,
                        evidence=["OOM increase over 1h is 0"],
                        recovery="No further OOM kills in the observation window.",
                        immediateRecovery=True,
                        persistRequired=False,
                    )
                )
        if enabled("GH.HOST.READONLY"):
            readonly = values.get("readonly")
            if readonly == 1:
                add(
                    evaluation(
                        ruleId="GH.HOST.READONLY",
                        resourceId=f"filesystem:{host}:/",
                        title=f"{host} root filesystem read-only",
                        category="reliability",
                        severity="P1",
                        outcome="Violating",
                        host=host,
                        evidence=["node_filesystem_readonly for / is 1"],
                        actions=["Inspect kernel logs and filesystem health before remounting."],
                        runbook="RB.FS.READONLY",
                        recovery="Root filesystem is writable again.",
                        queue="Act now",
                        persistRequired=False,
                    )
                )
            elif readonly == 0:
                add(
                    evaluation(
                        ruleId="GH.HOST.READONLY",
                        resourceId=f"filesystem:{host}:/",
                        title=f"{host} root filesystem writable",
                        outcome="Normal",
                        severity="Informational",
                        host=host,
                        evidence=["Root filesystem is writable."],
                        immediateRecovery=True,
                        persistRequired=False,
                    )
                )
        time_policy = policy.get("time") or {}
        future_skew = float(time_policy.get("futureSkewSeconds") or 30)
        if enabled("GH.HOST.CLOCK"):
            clock = values.get("clock")
            if clock is None:
                add(
                    evaluation(
                        ruleId="GH.HOST.CLOCK",
                        resourceId=f"host:{host}",
                        title=f"{host} clock synchronization telemetry missing",
                        category="coverage",
                        severity="P4",
                        outcome="Indeterminate",
                        host=host,
                        evidence=["node_timex_sync_status is missing. Missing time telemetry is not a synchronized clock."],
                        actions=["Restore Node Exporter timex metrics."],
                        runbook="RB.HOST.CLOCK",
                        recovery="Clock synchronization telemetry returns.",
                        queue="Improve monitoring",
                    )
                )
            elif clock == 0:
                add(
                    evaluation(
                        ruleId="GH.HOST.CLOCK",
                        resourceId=f"host:{host}",
                        title=f"{host} clock unsynchronized",
                        category="security",
                        severity="P3",
                        outcome="Violating",
                        host=host,
                        evidence=["node_timex_sync_status is 0"],
                        actions=["Check time synchronization on the host."],
                        runbook="RB.HOST.CLOCK",
                        recovery="Clock synchronization returns to healthy.",
                        queue="Investigate",
                    )
                )
            elif clock == 1:
                add(
                    evaluation(
                        ruleId="GH.HOST.CLOCK",
                        resourceId=f"host:{host}",
                        title=f"{host} clock synchronized",
                        outcome="Normal",
                        severity="Informational",
                        host=host,
                        evidence=["node_timex_sync_status is 1"],
                        immediateRecovery=True,
                        persistRequired=False,
                    )
                )
        if enabled("GH.HOST.CLOCK.OFFSET"):
            offset = _num(values.get("clockOffset"))
            acceptable = float(time_policy.get("offsetAcceptableSeconds") or 0.1)
            significant = float(time_policy.get("offsetSignificantSeconds") or 1.0)
            urgent = float(time_policy.get("offsetUrgentSeconds") or 5.0)
            persist = policy.get("lifecycle", {}).get("clockPersistSeconds", 120)
            recover = policy.get("lifecycle", {}).get("clockRecoverSeconds", 180)
            if offset is None:
                add(
                    evaluation(
                        ruleId="GH.HOST.CLOCK.OFFSET",
                        resourceId=f"host:{host}",
                        title=f"{host} clock offset telemetry missing",
                        category="coverage",
                        severity="P4",
                        outcome="Indeterminate",
                        host=host,
                        evidence=["node_timex_offset_seconds is missing."],
                        runbook="RB.HOST.CLOCK",
                        queue="Improve monitoring",
                        recovery="Clock offset telemetry returns.",
                    )
                )
            elif offset > acceptable:
                severity = "P2" if offset > urgent else "P3" if offset > significant else "P4"
                add(
                    evaluation(
                        ruleId="GH.HOST.CLOCK.OFFSET",
                        resourceId=f"host:{host}",
                        title=f"{host} clock offset {offset:.3f}s",
                        category="security",
                        severity=severity,
                        outcome="Violating",
                        host=host,
                        evidence=[
                            f"Absolute kernel clock offset {offset:.6f}s",
                            "A timezone difference is not clock drift.",
                            "One sample is not treated as a sustained clock problem.",
                        ],
                        actions=["Inspect the host time source and offset before correcting the clock."],
                        runbook="RB.HOST.CLOCK",
                        recovery=f"Clock offset remains at or below {acceptable:.3f}s.",
                        persistRequired=True,
                        persistSeconds=persist,
                        recoverSeconds=recover,
                        queue="Investigate" if offset > significant else "Improve monitoring",
                        measurements={"clockOffset": offset},
                        thresholds={
                            "acceptable": acceptable,
                            "significant": significant,
                            "urgent": urgent,
                        },
                    )
                )
            else:
                add(
                    evaluation(
                        ruleId="GH.HOST.CLOCK.OFFSET",
                        resourceId=f"host:{host}",
                        title=f"{host} clock offset acceptable",
                        outcome="Normal",
                        severity="Informational",
                        host=host,
                        evidence=[f"Absolute kernel clock offset {offset:.6f}s"],
                        persistRequired=True,
                        recoverSeconds=recover,
                    )
                )
        node_time = _num(values.get("nodeTime"))
        stamp = _num((target or {}).get("stamp"))
        skew_limit = float(time_policy.get("skewSeconds") or 5)
        if enabled("GH.HOST.CLOCK.SKEW"):
            offset = _num(values.get("clockOffset"))
            scrape_seconds = _num((target or {}).get("seconds"))
            if node_time is None or stamp is None:
                if prior("GH.HOST.CLOCK.SKEW", f"host:{host}"):
                    add(
                        evaluation(
                            ruleId="GH.HOST.CLOCK.SKEW",
                            resourceId=f"host:{host}",
                            title=f"{host} scrape-time comparison unavailable",
                            category="coverage",
                            severity="P4",
                            outcome="Stale",
                            host=host,
                            evidence=[
                                "node_time_seconds or the Prometheus scrape timestamp is missing.",
                                "A missing comparison is not confirmed clock drift.",
                            ],
                            runbook="RB.HOST.CLOCK",
                            recovery="Host clock and scrape timestamps are both present.",
                            queue="Improve monitoring",
                            freshness="stale",
                        )
                    )
            else:
                skew = abs(node_time - stamp)
                evidence = [
                    f"Host clock differs from Prometheus scrape time by {skew:.1f}s",
                    "node_time_seconds is the exporter sample time, not an independent NTP measurement.",
                    "This comparison uses UTC sample time, not local timezone.",
                    f"Clock synchronization status {values.get('clock') if values.get('clock') is not None else 'unknown'}",
                ]
                if offset is not None:
                    evidence.append(f"Kernel clock offset {offset:.6f}s")
                if scrape_seconds is not None:
                    evidence.append(f"Scrape duration {scrape_seconds:.3f}s")
                confirmed_drift = (
                    values.get("clock") == 0
                    or (offset is not None and offset > float(time_policy.get("offsetSignificantSeconds") or 1.0))
                )
                if skew > skew_limit:
                    if not confirmed_drift:
                        evidence.extend(
                            [
                                "A scrape-time discrepancy is not necessarily actual clock drift.",
                                "Synchronized timex status with a small kernel offset does not confirm a clock fault.",
                            ]
                        )
                    else:
                        evidence.append(
                            "Timex evidence supports investigating a clock fault separately from timezone."
                        )
                    evidence.append(
                        "A clock discontinuity can invalidate historical analysis until timestamps agree again."
                    )
                    add(
                        evaluation(
                            ruleId="GH.HOST.CLOCK.SKEW",
                            resourceId=f"host:{host}",
                            title=(
                                f"{host} clock disagrees with scrape time"
                                if confirmed_drift
                                else f"{host} scrape-time comparison disagrees"
                            ),
                            category="security",
                            severity="P3",
                            confidence="High" if confirmed_drift else "Moderate",
                            outcome="Violating",
                            host=host,
                            evidence=evidence,
                            runbook="RB.HOST.CLOCK",
                            recovery=f"Host clock and scrape timestamps agree within {skew_limit:.0f} seconds.",
                            persistRequired=True,
                            persistSeconds=policy.get("lifecycle", {}).get("clockPersistSeconds", 120),
                            queue="Investigate",
                            measurements={
                                "skewSeconds": skew,
                                "clockOffset": offset,
                                "scrapeSeconds": scrape_seconds,
                                "confirmedDrift": confirmed_drift,
                            },
                        )
                    )
                else:
                    add(
                        evaluation(
                            ruleId="GH.HOST.CLOCK.SKEW",
                            resourceId=f"host:{host}",
                            title=f"{host} scrape-time comparison within policy",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=evidence,
                            immediateRecovery=True,
                            persistRequired=True,
                            recoverSeconds=policy.get("lifecycle", {}).get("clockRecoverSeconds", 180),
                        )
                    )
        timezone_match = values.get("timezoneMatch")
        timezone_at = _num(values.get("timezoneAt"))
        if enabled("GH.HOST.TIMEZONE"):
            if timezone_match is None or timezone_at is None or now - timezone_at > freshness:
                add(
                    evaluation(
                        ruleId="GH.HOST.TIMEZONE",
                        resourceId=f"host:{host}",
                        title=f"{host} timezone unverified",
                        category="coverage",
                        severity="P4",
                        outcome="Violating",
                        host=host,
                        evidence=[
                            "Timezone inventory is not currently collected.",
                            "A UTC system clock can still be synchronized.",
                            "Timezone unverified is not clock drift.",
                        ],
                        runbook="RB.HOST.TIMEZONE",
                        queue="Improve monitoring",
                        recovery="Fresh timezone inventory reports America/New_York.",
                    )
                )
            elif float(timezone_match) == 1:
                add(
                    evaluation(
                        ruleId="GH.HOST.TIMEZONE",
                        resourceId=f"host:{host}",
                        title=f"{host} timezone matches America/New_York",
                        outcome="Normal",
                        severity="Informational",
                        host=host,
                        evidence=[
                            "Timezone policy match is 1.",
                            "Effective timezone and configured metadata are evaluated separately when both exist.",
                        ],
                        immediateRecovery=True,
                        persistRequired=False,
                    )
                )
            else:
                zone_offset = _num(values.get("timezoneOffset"))
                evidence = [
                    "Timezone policy match is 0.",
                    "This is a configuration discrepancy, not proof that the effective runtime timezone is incorrect.",
                    "Timezone inconsistency is not clock drift.",
                    "Stale /etc/timezone metadata is not treated as the effective timezone.",
                ]
                if zone_offset is not None:
                    evidence.append(f"Collector timezone offset {zone_offset:.0f}s")
                add(
                    evaluation(
                        ruleId="GH.HOST.TIMEZONE",
                        resourceId=f"host:{host}",
                        title=f"{host} timezone metadata disagrees with America/New_York",
                        category="maintenance",
                        severity="P4",
                        outcome="Violating",
                        host=host,
                        evidence=evidence,
                        actions=["Compare effective timezone, configured metadata and clock synchronization before changing time configuration."],
                        runbook="RB.HOST.TIMEZONE",
                        recovery="Timezone inventory reports America/New_York.",
                        queue="Schedule maintenance",
                    )
                )
        for stamp_key, label in (
            ("authAt", "SSH collector"),
            ("backupAt", "backup"),
            ("restoreAt", "restore"),
            ("inferenceAt", "inference"),
        ):
            stamp_value = _num(values.get(stamp_key))
            if stamp_value is not None and stamp_value - now > future_skew and enabled("GH.MON.FUTURE"):
                add(
                    evaluation(
                        ruleId="GH.MON.FUTURE",
                        resourceId=f"collector:{host}:{stamp_key}",
                        title=f"{host} {label} timestamp is in the future",
                        category="monitoring",
                        severity="P3",
                        outcome="Violating",
                        host=host,
                        evidence=[
                            f"{label} timestamp {stamp_value}",
                            "Future-dated collector evidence is not treated as fresh success.",
                        ],
                        runbook="RB.HOST.CLOCK",
                        recovery="Collector timestamps return to the observation window.",
                        queue="Investigate",
                    )
                )
        if enabled("GH.MON.TEXTFILE"):
            file_error = values.get("fileError")
            if file_error == 1:
                add(
                    evaluation(
                        ruleId="GH.MON.TEXTFILE",
                        resourceId=f"collector:{host}:textfile",
                        title=f"{host} textfile collector error",
                        category="monitoring",
                        severity="P3",
                        outcome="Violating",
                        host=host,
                        evidence=["node_textfile_scrape_error is 1"],
                        actions=["Check textfile ownership and permissions."],
                        runbook="RB.MONITOR.TEXTFILE",
                        recovery="Textfile scrape error returns to 0.",
                        queue="Investigate",
                    )
                )
            elif file_error == 0:
                add(
                    evaluation(
                        ruleId="GH.MON.TEXTFILE",
                        resourceId=f"collector:{host}:textfile",
                        title=f"{host} textfile collector healthy",
                        outcome="Normal",
                        severity="Informational",
                        host=host,
                        evidence=["node_textfile_scrape_error is 0"],
                        immediateRecovery=True,
                        persistRequired=False,
                    )
                )
        if enabled("GH.NET.ERR"):
            errors = _num(values.get("linkErrors"))
            if errors:
                add(
                    evaluation(
                        ruleId="GH.NET.ERR",
                        resourceId=f"host:{host}",
                        title=f"{host} network interface errors",
                        category="reliability",
                        severity="P3",
                        outcome="Violating",
                        host=host,
                        evidence=[f"Interface error increase over 1h: {errors}"],
                        actions=["Inspect interface error counters on the host."],
                        runbook="RB.NETWORK.ERRORS",
                        recovery="Error counters stop increasing.",
                        queue="Investigate",
                    )
                )
            elif errors == 0:
                add(
                    evaluation(
                        ruleId="GH.NET.ERR",
                        resourceId=f"host:{host}",
                        title=f"{host} no recent interface errors",
                        outcome="Normal",
                        severity="Informational",
                        host=host,
                        evidence=["Interface error increase over 1h is 0"],
                        immediateRecovery=True,
                        persistRequired=False,
                    )
                )

        if enabled("GH.HOST.TEMP"):
            hist = (history.get("thermal") or {}).get(host) or {}
            if not cpu_sensor:
                add(
                    evaluation(
                        ruleId="GH.HOST.TEMP",
                        resourceId=f"host:{host}",
                        title=f"{host} CPU temperature unclassified",
                        outcome="Indeterminate",
                        severity="P4",
                        host=host,
                        evidence=[
                            "No classified CPU package or core sensor is available.",
                            "The maximum hwmon value is not treated as CPU temperature.",
                        ],
                        actions=["Identify CPU thermal sensors from hwmon labels."],
                        recovery="A classified CPU temperature sensor reports fresh values.",
                        runbook="RB.COMPUTE.THERMAL",
                        queue="Improve monitoring",
                        limitations=["Unclassified sensors are excluded from the CPU rule."],
                    )
                )
            else:
                temp = cpu_sensor["value"]
                evidence = [
                    f"CPU {cpu_sensor['class']} {cpu_sensor.get('label') or cpu_sensor.get('sensor')} on {cpu_sensor.get('chip')} is {temp:.1f} C",
                    f"Operator policy warning {thermal_warn} C; recovery below {thermal_recover} C",
                    "Thresholds are operator policy, not a universal CPU maximum.",
                ]
                if cpu is not None:
                    evidence.append(f"CPU utilization {cpu:.1f}%")
                if load is not None:
                    evidence.append(f"Load1 {load:.2f}")
                if iowait is not None:
                    evidence.append(f"I/O wait {iowait:.1f}%")
                if throttle is not None and throttle < 0:
                    evidence.append("Package throttle counter reset detected.")
                    evidence.append(
                        "A counter reset is not treated as a negative throttle rate."
                    )
                elif throttle is not None:
                    evidence.append(f"Thermal throttle increase 1h {throttle:.0f}")
                    evidence.append(
                        "Throttle increase uses the package counter, not duplicated per-core copies."
                    )
                    evidence.append(
                        "Throttle event count is distinct from elapsed throttling duration."
                    )
                if (
                    throttle_seconds is not None
                    and throttle_duration_at
                    and now - throttle_duration_at <= freshness
                ):
                    percent = 100.0 * throttle_seconds / 3600.0
                    evidence.append(
                        f"Package throttle duration 1h {throttle_seconds:.1f}s ({percent:.2f}% of the observation window)"
                    )
                    evidence.append(
                        "Throttle duration is time spent throttled, not lost computational throughput."
                    )
                    if throttle_max is not None:
                        evidence.append(
                            f"Longest recorded package throttle event {throttle_max:.3f}s"
                        )
                else:
                    evidence.append(
                        "Package throttle duration is not currently collected."
                    )
                if freq is not None:
                    evidence.append(f"Average CPU frequency {freq / 1e6:.0f} MHz")
                if fan is not None:
                    evidence.append(f"Fan RPM {fan:.0f}")
                else:
                    evidence.append(
                        "Fan RPM is not reported for this host. Absent fan telemetry is not proof of fan failure."
                    )
                if hist:
                    evidence.append(
                        f"6h peak {hist.get('peak', temp):.1f} C, {hist.get('minutesAbove', 0):.0f} min >= {thermal_warn} C, {hist.get('excursions', 0)} excursions"
                    )
                measurements = {
                    "cpuTemp": temp,
                    "sensor": cpu_sensor.get("label") or cpu_sensor.get("sensor"),
                    "chip": cpu_sensor.get("chip"),
                    "class": cpu_sensor["class"],
                    "cpu": cpu,
                    "load": load,
                    "iowait": iowait,
                    "throttle1h": throttle,
                    "throttleSeconds1h": throttle_seconds,
                    "throttlePercent1h": (
                        100.0 * throttle_seconds / 3600.0
                        if throttle_seconds is not None
                        else None
                    ),
                    "freq": freq,
                }
                if temp >= thermal_warn:
                    add(
                        evaluation(
                            ruleId="GH.HOST.TEMP",
                            resourceId=f"host:{host}",
                            title=f"{host} CPU temperature {temp:.1f} C",
                            category="environmental",
                            severity="P2" if temp >= thermal_warn + 10 else "P3",
                            outcome="Violating",
                            host=host,
                            evidence=evidence,
                            probableCauses=["Sustained CPU load", "Restricted airflow or cooling"],
                            alternatives=["Transient compile or backup workload"],
                            actions=[
                                "Inspect current workload and classified CPU sensors before changing cooling."
                            ],
                            diagnostics=[
                                "Compare package and core sensors.",
                                "Check CPU utilization, I/O wait and throttle counters.",
                            ],
                            recovery=f"CPU temperature remains below {thermal_recover:.0f} C with fresh measurements.",
                            runbook="RB.COMPUTE.THERMAL",
                            queue="Investigate",
                            persistRequired=True,
                            persistSeconds=policy.get("lifecycle", {}).get("thermalPersistSeconds", 120),
                            recoverSeconds=policy.get("lifecycle", {}).get("thermalRecoverSeconds", 180),
                            measurements=measurements,
                            thresholds={"warning": thermal_warn, "recover": thermal_recover},
                            why="Sustained CPU temperature above operator policy can cause throttling or instability.",
                            evaluatedAt=now,
                            freshness="fresh",
                        )
                    )
                else:
                    eligible = temp < thermal_recover
                    add(
                        evaluation(
                            ruleId="GH.HOST.TEMP",
                            resourceId=f"host:{host}",
                            title=f"{host} CPU temperature {temp:.1f} C",
                            category="environmental",
                            severity="Informational",
                            outcome="Normal",
                            host=host,
                            evidence=evidence,
                            recovery=f"CPU temperature remains below {thermal_recover:.0f} C.",
                            runbook="RB.COMPUTE.THERMAL",
                            recoveryEligible=eligible,
                            recoverSeconds=policy.get("lifecycle", {}).get("thermalRecoverSeconds", 180),
                            measurements=measurements,
                            thresholds={"warning": thermal_warn, "recover": thermal_recover},
                            evaluatedAt=now,
                            freshness="fresh",
                        )
                    )
                if (
                    enabled("GH.HOST.TEMP.HIST")
                    and hist
                    and hist.get("excursions", 0) >= 3
                ):
                    hist_evidence = list(evidence)
                    if temp < thermal_warn:
                        hist_evidence.extend(
                            [
                                "Current CPU temperature is within policy.",
                                "Historical excursions are a maintenance finding, not a currently active thermal incident.",
                            ]
                        )
                    else:
                        hist_evidence.append(
                            "Historical excursions remain significant while the current CPU temperature is also above policy."
                        )
                    add(
                        evaluation(
                            ruleId="GH.HOST.TEMP.HIST",
                            resourceId=f"host:{host}",
                            title=f"{host} historical CPU thermal excursions",
                            category="maintenance",
                            severity="P4",
                            outcome="Violating",
                            host=host,
                            evidence=hist_evidence,
                            actions=[
                                "Review cooling, workload and throttle history during a maintenance window."
                            ],
                            completion="Operator records the thermal review and confirms current temperature remains in range.",
                            recovery="Operator records the thermal review. Current temperature recovery is evaluated separately.",
                            runbook="RB.COMPUTE.THERMAL",
                            queue="Schedule maintenance",
                            persistRequired=False,
                            recoveryMode="manual",
                            why="Repeated excursions can indicate cooling or workload issues even after temperature recovers.",
                        )
                    )
                elif enabled("GH.HOST.TEMP.HIST"):
                    add(
                        evaluation(
                            ruleId="GH.HOST.TEMP.HIST",
                            resourceId=f"host:{host}",
                            title=f"{host} no significant historical thermal excursions",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=["Historical CPU excursions are below the maintenance threshold."],
                            immediateRecovery=True,
                            persistRequired=False,
                        )
                    )

        ssh_expected.append(host)
        auth_at = _num(values.get("authAt"))
        fails = _num(values.get("authFails"))
        if auth_at is None or fails is None:
            ssh_uncovered.append(host)
        else:
            ssh_covered.append(host)
            if enabled("GH.SEC.SSH") and now - auth_at <= 300 and fails >= 5:
                add(
                    evaluation(
                        ruleId="GH.SEC.SSH",
                        resourceId=f"host:{host}",
                        title=f"{host} SSH failure burst",
                        category="security",
                        severity="P3",
                        outcome="Violating",
                        host=host,
                        evidence=[
                            f"{fails:.0f} failures in 15m",
                            "Failed logins do not prove compromise.",
                        ],
                        actions=["Review authentication logs without copying secrets to the kiosk."],
                        runbook="RB.SECURITY.SSH",
                        recovery="Failure count falls below 5 with a fresh collector.",
                        queue="Investigate",
                    )
                )
            elif enabled("GH.SEC.SSH"):
                add(
                    evaluation(
                        ruleId="GH.SEC.SSH",
                        resourceId=f"host:{host}",
                        title=f"{host} SSH failures normal",
                        outcome="Normal",
                        severity="Informational",
                        host=host,
                        evidence=[f"SSH failures in 15m: {fails:.0f}"],
                        immediateRecovery=True,
                        persistRequired=False,
                    )
                )

        backup_expected.append(host)
        backup = _num(values.get("backupAt"))
        restore = _num(values.get("restoreAt"))
        if backup is None:
            backup_uncovered.append(host)
        else:
            backup_covered.append(host)
            if enabled("GH.BKP.OVERDUE") and now - backup > 36 * 3600:
                add(
                    evaluation(
                        ruleId="GH.BKP.OVERDUE",
                        resourceId=f"host:{host}",
                        title=f"{host} backup overdue",
                        category="protection",
                        severity="P3",
                        outcome="Violating",
                        host=host,
                        evidence=[f"Backup age {(now - backup) / 3600:.1f}h"],
                        actions=["Inspect backup job logs. RAID is not a backup."],
                        runbook="RB.BACKUP.OVERDUE",
                        recovery="A fresh backup completion timestamp is observed.",
                        queue="Schedule maintenance",
                    )
                )
            elif enabled("GH.BKP.OVERDUE"):
                add(
                    evaluation(
                        ruleId="GH.BKP.OVERDUE",
                        resourceId=f"host:{host}",
                        title=f"{host} backup age acceptable",
                        outcome="Normal",
                        severity="Informational",
                        host=host,
                        evidence=[f"Backup age {(now - backup) / 3600:.1f}h"],
                        immediateRecovery=True,
                    )
                )
        if restore is None:
            restore_uncovered.append(host)
        elif enabled("GH.BKP.RESTORE") and now - restore > 90 * 86400:
            add(
                evaluation(
                    ruleId="GH.BKP.RESTORE",
                    resourceId=f"host:{host}",
                    title=f"{host} restore verification overdue",
                    category="protection",
                    severity="P3",
                    outcome="Violating",
                    host=host,
                    evidence=[f"Restore verification age {(now - restore) / 86400:.1f}d"],
                    actions=["Confirm the last restore test record."],
                    runbook="RB.BACKUP.RESTORE",
                    recovery="A restore verification timestamp is observed.",
                    queue="Schedule maintenance",
                )
            )
        elif enabled("GH.BKP.RESTORE") and restore is not None:
            add(
                evaluation(
                    ruleId="GH.BKP.RESTORE",
                    resourceId=f"host:{host}",
                    title=f"{host} restore verification current",
                    outcome="Normal",
                    severity="Informational",
                    host=host,
                    evidence=[f"Restore verification age {(now - restore) / 86400:.1f}d"],
                    immediateRecovery=True,
                )
            )

    if enabled("GH.SEC.SSH.COVERAGE") and ssh_expected:
        if ssh_uncovered:
            add(
                evaluation(
                    ruleId="GH.SEC.SSH.COVERAGE",
                    resourceId="coverage:ssh",
                    title=f"SSH authentication telemetry: {len(ssh_covered)} of {len(ssh_expected)} expected hosts covered",
                    category="coverage",
                    severity="P4",
                    outcome="Violating",
                    host="",
                    hosts=ssh_expected,
                    scope="infrastructure",
                    evidence=[
                        f"Expected hosts: {', '.join(ssh_expected)}",
                        f"Covered hosts: {', '.join(ssh_covered) or 'none'}",
                        f"Uncovered hosts: {', '.join(ssh_uncovered)}",
                    ],
                    affected=ssh_uncovered,
                    actions=["Install or repair the SSH evidence collector on each uncovered host."],
                    recovery="Valid SSH collector measurements become available on every expected host.",
                    runbook="RB.SECURITY.SSH.COVERAGE",
                    queue="Improve monitoring",
                    persistRequired=False,
                    why="Missing SSH telemetry is a coverage gap, not an authentication burst.",
                )
            )
        else:
            add(
                evaluation(
                    ruleId="GH.SEC.SSH.COVERAGE",
                    resourceId="coverage:ssh",
                    title="SSH authentication telemetry covers every expected host",
                    outcome="Normal",
                    severity="Informational",
                    scope="infrastructure",
                    hosts=ssh_expected,
                    evidence=[f"Covered hosts: {', '.join(ssh_covered)}"],
                    immediateRecovery=True,
                    persistRequired=False,
                )
            )
        for ident, row in previous.items():
            if ident.startswith("GH.SEC.SSH:host:") or ident == "GH.SEC.SSH:coverage:GH.SEC.SSH":
                add(
                    evaluation(
                        ruleId=row.get("ruleId") or "GH.SEC.SSH",
                        resourceId=row.get("resourceId"),
                        title="Superseded SSH coverage identity",
                        outcome="Not applicable",
                        severity="Informational",
                        evidence=["Coverage is now evaluated as an infrastructure-wide finding."],
                        persistRequired=False,
                    )
                )

    if enabled("GH.BKP.EVIDENCE") and backup_expected:
        if backup_uncovered:
            add(
                evaluation(
                    ruleId="GH.BKP.EVIDENCE",
                    resourceId="coverage:backup",
                    title=f"Backup evidence: {len(backup_covered)} of {len(backup_expected)} expected hosts covered",
                    category="coverage",
                    severity="P4",
                    outcome="Violating",
                    hosts=backup_expected,
                    scope="infrastructure",
                    evidence=[
                        f"Expected hosts: {', '.join(backup_expected)}",
                        f"Covered hosts: {', '.join(backup_covered) or 'none'}",
                        f"Uncovered hosts: {', '.join(backup_uncovered)}",
                        "Missing evidence is not a successful backup.",
                    ],
                    affected=backup_uncovered,
                    actions=[
                        "Install or repair the backup evidence collector on each uncovered host.",
                        "Record whether backups are not configured, scheduled, attempted or completed.",
                        "Do not treat a checksum as restore verification.",
                    ],
                    recovery="Valid backup timestamps become available on every expected host.",
                    runbook="RB.BACKUP.EVIDENCE",
                    queue="Improve monitoring",
                    persistRequired=False,
                )
            )
        else:
            add(
                evaluation(
                    ruleId="GH.BKP.EVIDENCE",
                    resourceId="coverage:backup",
                    title="Backup evidence covers every expected host",
                    outcome="Normal",
                    severity="Informational",
                    hosts=backup_expected,
                    evidence=[f"Covered hosts: {', '.join(backup_covered)}"],
                    immediateRecovery=True,
                    persistRequired=False,
                )
            )
        for ident, row in previous.items():
            if ident.startswith("GH.BKP.EVIDENCE:host:") or ident == "GH.BKP.EVIDENCE:coverage:GH.BKP.EVIDENCE":
                add(
                    evaluation(
                        ruleId="GH.BKP.EVIDENCE",
                        resourceId=row.get("resourceId"),
                        title="Superseded backup coverage identity",
                        outcome="Not applicable",
                        severity="Informational",
                        evidence=["Coverage is now evaluated as an infrastructure-wide finding."],
                        persistRequired=False,
                    )
                )

    if enabled("GH.BKP.RESTORE.MISSING") and backup_expected:
        if restore_uncovered:
            add(
                evaluation(
                    ruleId="GH.BKP.RESTORE.MISSING",
                    resourceId="coverage:restore",
                    title=f"Restore verification evidence: {len(backup_expected) - len(restore_uncovered)} of {len(backup_expected)} expected hosts covered",
                    category="coverage",
                    severity="P4",
                    outcome="Violating",
                    hosts=backup_expected,
                    scope="infrastructure",
                    evidence=[
                        f"Uncovered hosts: {', '.join(restore_uncovered)}",
                        "Missing restore evidence is not a successful restore test.",
                    ],
                    affected=restore_uncovered,
                    actions=["Install or repair restore-verification evidence on each uncovered host."],
                    recovery="Valid restore verification timestamps become available.",
                    runbook="RB.BACKUP.RESTORE.MISSING",
                    queue="Improve monitoring",
                    persistRequired=False,
                    why="Missing restore verification evidence means restore readiness cannot be confirmed.",
                )
            )
        else:
            add(
                evaluation(
                    ruleId="GH.BKP.RESTORE.MISSING",
                    resourceId="coverage:restore",
                    title="Restore verification evidence covers every expected host",
                    outcome="Normal",
                    severity="Informational",
                    immediateRecovery=True,
                    persistRequired=False,
                    evidence=["Restore timestamps are present."],
                )
            )

    vendor_hosts = set()
    qnap_health = {"pool": False, "raid": False, "disk": False}
    pools = {}
    disks = {}
    members = {}
    mounts = []
    volumes = []
    for row in stores:
        host = row.get("host")
        kind = row.get("kind")
        fields = row.get("fields") or {}
        name = row.get("name")
        extra = row.get("extra") or ""
        job = row.get("job")
        target = targets.get((host, job))
        if host in expected_offline or host in down_hosts:
            continue
        if not target or target.get("state") != "up":
            continue
        if kind == "Source" and row.get("job") == "node-exporter":
            stamp = _num(row.get("at"))
            source = row.get("source")
            limit = policy["freshness"]["collectorSeconds"]
            future_skew = float((policy.get("time") or {}).get("futureSkewSeconds") or 30)
            if enabled("GH.MON.COLLECTOR"):
                if stamp is None or now - stamp > limit or now < stamp - future_skew:
                    add(
                        evaluation(
                            ruleId="GH.MON.COLLECTOR",
                            resourceId=f"collector:{host}:{source or name}",
                            title=f"{host} {name} collector stale",
                            category="monitoring",
                            severity="P3",
                            outcome="Violating",
                            host=host,
                            evidence=[
                                "Exporter scrape is up",
                                f"Collector timestamp {stamp}",
                                "Collector timestamp is in the future."
                                if stamp is not None and stamp - now > future_skew
                                else "Stale collector data is not a hardware failure.",
                            ],
                            actions=["Repair the collector timer or service."],
                            runbook="RB.STORAGE.COLLECTOR",
                            recovery="Collector completion timestamp advances.",
                            queue="Investigate",
                        )
                    )
                else:
                    add(
                        evaluation(
                            ruleId="GH.MON.COLLECTOR",
                            resourceId=f"collector:{host}:{source or name}",
                            title=f"{host} {name} collector fresh",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=[f"Collector age {now - stamp:.0f}s"],
                            immediateRecovery=True,
                            persistRequired=False,
                        )
                    )
            continue
        if not _row_fresh(row, now, freshness):
            continue
        if kind == "Volume" and extra.startswith("QNAP"):
            vendor_hosts.add(host)
            volumes.append(row)
            size, free = _num(fields.get("size")), _num(fields.get("free"))
            finding = _capacity_eval(
                "GH.CAP.VOLUME",
                f"volume:{host}:{name}",
                name,
                host,
                "volume",
                size,
                free,
                policy,
                extra=[f"Reported state {fields.get('state') or 'unknown'}"],
                now=now,
            )
            attach_forecast(finding, forecasts, f"volume:{host}:{name}")
            if enabled("GH.CAP.VOLUME"):
                add(_hold_capacity(finding, prior("GH.CAP.VOLUME", f"volume:{host}:{name}"), policy))
            state = str(fields.get("state") or "").upper()
            if enabled("GH.QNAP.STATE"):
                if state in ("WARNING", "WARN"):
                    add(
                        evaluation(
                            ruleId="GH.QNAP.STATE",
                            resourceId=f"volume:{host}:{name}",
                            title=f"{name} reported WARNING",
                            category="reliability",
                            severity="P2",
                            outcome="Violating",
                            host=host,
                            evidence=[
                                f"Vendor volume state {fields.get('state')}",
                                "This is an appliance-reported volume state, not RAID health.",
                                "Capacity pressure is related evidence. The vendor WARNING cause is not independently confirmed.",
                            ],
                            probableCauses=["Capacity threshold on the appliance"],
                            alternatives=["Vendor health condition not exposed by current tables"],
                            related=[f"GH.CAP.VOLUME:volume:{host}:{name}"],
                            why="A vendor WARNING can hide an independent appliance condition and must be inspected with current evidence.",
                            actions=["Inspect the appliance volume state and capacity evidence."],
                            runbook="RB.STORAGE.CAPACITY",
                            recovery="Appliance reports a non-warning volume state.",
                            queue="Act now",
                            persistRequired=False,
                        )
                    )
                elif state:
                    add(
                        evaluation(
                            ruleId="GH.QNAP.STATE",
                            resourceId=f"volume:{host}:{name}",
                            title=f"{name} reported {state}",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=[f"Vendor volume state {fields.get('state')}"],
                            immediateRecovery=True,
                            persistRequired=False,
                        )
                    )
        if kind == "Pool" and row.get("job") == "qnap":
            qnap_health["pool"] = True
        if kind == "RAID":
            qnap_health["raid"] = True
        if kind == "Disk" and row.get("job") == "qnap":
            qnap_health["disk"] = True
        if kind == "Pool" and row.get("job") != "qnap":
            pools[(host, name)] = row
            size, free = _num(fields.get("size")), _num(fields.get("free"))
            finding = _capacity_eval(
                "GH.CAP.POOL",
                f"pool:{host}:{name}",
                name,
                host,
                "pool",
                size,
                free,
                policy,
                now=now,
                measured=row.get("at"),
            )
            attach_forecast(finding, forecasts, f"pool:{host}:{name}")
            if enabled("GH.CAP.POOL"):
                add(_hold_capacity(finding, prior("GH.CAP.POOL", f"pool:{host}:{name}"), policy))
            state = str(fields.get("state") or "").upper()
            if enabled("GH.ZFS.POOL"):
                if not state:
                    outcome, severity, pool_state = "Indeterminate", "P3", "Unknown"
                elif state == "ONLINE":
                    outcome, severity, pool_state = "Normal", "Informational", "Normal"
                elif state in FAILED_ZFS or "DEGRAD" in state:
                    outcome, severity, pool_state = "Violating", "P1" if state != "DEGRADED" else "P2", "Active"
                else:
                    outcome, severity, pool_state = "Violating", "P2", "Active"
                add(
                    evaluation(
                        ruleId="GH.ZFS.POOL",
                        resourceId=f"pool:{host}:{name}",
                        title=f"Pool {name} {state or 'unknown'}",
                        category="reliability",
                        severity=severity,
                        outcome=outcome,
                        state=pool_state if outcome != "Normal" else "Normal",
                        host=host,
                        pool=name,
                        evidence=[
                            f"Pool state {state or 'missing'}",
                            f"Topology {fields.get('topology') or 'unreported'}",
                        ],
                        actions=["Inspect zpool status and protect data before any replacement."],
                        runbook="RB.ZFS.DEGRADED",
                        recovery="Pool returns to ONLINE with fresh collector data.",
                        queue="Act now" if outcome == "Violating" else "Informational",
                        persistRequired=False,
                    )
                )
        if kind == "Member":
            members[(host, name)] = row
            checksum = _num(fields.get("checksum")) or 0
            rise = _num(fields.get("checksumRise")) or 0
            read = _num(fields.get("read")) or 0
            write = _num(fields.get("write")) or 0
            member_state = str(fields.get("state") or fields.get("memberState") or "").upper()
            trend = counter_trend(((history.get("checksum") or {}).get(f"{host}:{name}") or []))
            if enabled("GH.ZFS.MEMBER"):
                if member_state and member_state != "ONLINE":
                    add(
                        evaluation(
                            ruleId="GH.ZFS.MEMBER",
                            resourceId=f"disk:{host}:{name}",
                            title=f"Member {name} {member_state}",
                            category="reliability",
                            severity="P1",
                            outcome="Violating",
                            host=host,
                            evidence=[f"Member state {member_state}"],
                            actions=["Inspect pool membership and protect data."],
                            runbook="RB.ZFS.DEGRADED",
                            recovery="Member returns to ONLINE.",
                            queue="Act now",
                            persistRequired=False,
                        )
                    )
                elif member_state == "ONLINE":
                    add(
                        evaluation(
                            ruleId="GH.ZFS.MEMBER",
                            resourceId=f"disk:{host}:{name}",
                            title=f"Member {name} ONLINE",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=["Member state ONLINE"],
                            immediateRecovery=True,
                            persistRequired=False,
                        )
                    )
            if enabled("GH.ZFS.ERROR.RISE"):
                if rise > 0 or trend.get("kind") == "increasing":
                    add(
                        evaluation(
                            ruleId="GH.ZFS.ERROR.RISE",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} ZFS errors increasing",
                            category="reliability",
                            severity="P2",
                            outcome="Violating",
                            host=host,
                            pool=extra or row.get("pool") or "",
                            evidence=[
                                f"Checksum increase 1h {rise}",
                                f"Read counter {read}",
                                f"Write counter {write}",
                                f"Historical trend {trend.get('kind')}",
                            ],
                            actions=["Verify backups and inspect the device path."],
                            runbook="RB.ZFS.ERRORS",
                            recovery="Error counters stop increasing.",
                            queue="Act now",
                            persistRequired=False,
                        )
                    )
                else:
                    add(
                        evaluation(
                            ruleId="GH.ZFS.ERROR.RISE",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} ZFS errors not increasing",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=[f"Checksum increase 1h {rise}"],
                            immediateRecovery=True,
                            persistRequired=False,
                        )
                    )
            if enabled("GH.ZFS.ERROR.HIST"):
                if checksum > 0 or read > 0 or write > 0:
                    kind_trend = trend.get("kind") or "unknown"
                    add(
                        evaluation(
                            ruleId="GH.ZFS.ERROR.HIST",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} historical ZFS errors",
                            category="reliability",
                            severity="P3",
                            outcome="Violating",
                            host=host,
                            pool=extra or row.get("pool") or "",
                            evidence=[
                                f"Checksum counter {checksum:.0f}",
                                f"Read counter {read:.0f}",
                                f"Write counter {write:.0f}",
                                f"Historical checksum trend {kind_trend} from {trend.get('samples', 0)} samples",
                                "Historical errors are not an active disk failure.",
                                "A counter reset is not treated as a successful repair.",
                            ],
                            probableCauses=["Past transient I/O or path errors"],
                            alternatives=["Counter has not been cleared after an earlier event"],
                            actions=[
                                "Record the historical counter and confirm it remains stable."
                            ],
                            runbook="RB.ZFS.ERRORS",
                            recovery="Operator records the historical counter and confirms it remains stable.",
                            completion="Operator records the historical counter and confirms it remains stable.",
                            queue="Schedule maintenance",
                            persistRequired=False,
                            recoveryMode="manual",
                            measurements={"checksum": checksum, "trend": kind_trend},
                        )
                    )
                else:
                    add(
                        evaluation(
                            ruleId="GH.ZFS.ERROR.HIST",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} no historical ZFS errors",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=["Checksum, read and write counters are 0"],
                            immediateRecovery=True,
                            persistRequired=False,
                        )
                    )
        if kind == "Disk" and row.get("job") != "qnap":
            disks[(host, name)] = row
            smart = fields.get("smart")
            pending = _num(fields.get("pending")) or 0
            realloc = _num(fields.get("reallocated")) or 0
            uncorr = _num(fields.get("uncorrectable")) or 0
            crc = _num(fields.get("crc")) or 0
            temp = _num(fields.get("hot"))
            hours = _num(fields.get("hours"))
            crc_trend = counter_trend(((history.get("crc") or {}).get(f"{host}:{name}") or []))
            if enabled("GH.SMART.HEALTH"):
                if smart == 0:
                    add(
                        evaluation(
                            ruleId="GH.SMART.HEALTH",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} SMART health failed",
                            category="reliability",
                            severity="P1",
                            outcome="Violating",
                            host=host,
                            evidence=["SMART overall health did not pass"],
                            actions=["Confirm backups and follow the replacement procedure."],
                            runbook="RB.SMART.HEALTH",
                            recovery="SMART overall health passes on a fresh collection.",
                            queue="Act now",
                            persistRequired=False,
                        )
                    )
                elif smart == 1:
                    add(
                        evaluation(
                            ruleId="GH.SMART.HEALTH",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} SMART health passed",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=["SMART overall health passed"],
                            immediateRecovery=True,
                            persistRequired=False,
                        )
                    )
            if enabled("GH.SMART.MEDIA"):
                if pending or realloc or uncorr:
                    add(
                        evaluation(
                            ruleId="GH.SMART.MEDIA",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} media error counters present",
                            category="reliability",
                            severity="P2",
                            outcome="Violating",
                            host=host,
                            evidence=[
                                f"Pending {pending:.0f}",
                                f"Reallocated {realloc:.0f}",
                                f"Uncorrectable {uncorr:.0f}",
                            ],
                            actions=["Confirm backups and inspect SMART media counters."],
                            runbook="RB.SMART.HEALTH",
                            recovery="Media counters remain stable and SMART health passes.",
                            queue="Act now",
                        )
                    )
                else:
                    add(
                        evaluation(
                            ruleId="GH.SMART.MEDIA",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} no media error counters",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=["Pending, reallocated and uncorrectable counters are 0"],
                            immediateRecovery=True,
                            persistRequired=False,
                        )
                    )
            if enabled("GH.SMART.CRC"):
                if crc > 0:
                    trend_kind = crc_trend.get("kind") or "unknown"
                    add(
                        evaluation(
                            ruleId="GH.SMART.CRC",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} SATA CRC errors",
                            category="reliability",
                            severity="P2" if trend_kind == "increasing" else "P3",
                            outcome="Violating",
                            host=host,
                            evidence=[
                                f"UDMA CRC counter {crc:.0f}",
                                f"CRC trend {trend_kind} from {crc_trend.get('samples', 0)} samples",
                                "CRC is stored as a gauge; trend uses sample deltas, not Prometheus counter functions.",
                                "CRC errors indicate a transport problem, not proven media failure.",
                                "A counter reset is not treated as a successful repair.",
                            ],
                            probableCauses=["SATA cable, backplane or connector errors"],
                            alternatives=["Historical counter that is no longer increasing"],
                            actions=[
                                "Inspect the SATA transport path during a maintenance window."
                            ],
                            runbook="RB.SMART.CRC",
                            recovery="CRC counter remains stable and the operator inspects the path.",
                            completion="Operator records the CRC inspection.",
                            queue="Schedule maintenance" if trend_kind != "increasing" else "Investigate",
                            persistRequired=False,
                            measurements={"crc": crc, "trend": trend_kind},
                        )
                    )
                else:
                    add(
                        evaluation(
                            ruleId="GH.SMART.CRC",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} no SATA CRC errors",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=["UDMA CRC counter 0"],
                            immediateRecovery=True,
                            persistRequired=False,
                        )
                    )
            if enabled("GH.SMART.TEMP"):
                if temp is not None and temp >= policy["smart"]["temperatureWarning"]:
                    add(
                        evaluation(
                            ruleId="GH.SMART.TEMP",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} temperature {temp:.0f} C",
                            category="environmental",
                            severity="P2" if temp >= policy["smart"]["temperatureCritical"] else "P3",
                            outcome="Violating",
                            host=host,
                            evidence=[f"Disk temperature {temp:.0f} C"],
                            actions=["Compare disk temperature with recent collections and chassis airflow."],
                            runbook="RB.DISK.TEMP",
                            recovery="Temperature falls below the warning threshold.",
                            queue="Investigate",
                        )
                    )
                elif temp is not None:
                    add(
                        evaluation(
                            ruleId="GH.SMART.TEMP",
                            resourceId=f"disk:{host}:{name}",
                            title=f"{name} temperature {temp:.0f} C",
                            outcome="Normal",
                            severity="Informational",
                            host=host,
                            evidence=[f"Disk temperature {temp:.0f} C"],
                            recovery="Temperature falls below the warning threshold.",
                            persistRequired=False,
                        )
                    )
        if kind in ("Mount", "Filesystem") and row.get("job") == "node-exporter":
            mounts.append(row)
            if fields.get("readonly") == 1 and enabled("GH.HOST.READONLY"):
                add(
                    evaluation(
                        ruleId="GH.HOST.READONLY",
                        resourceId=f"filesystem:{host}:{name}",
                        title=f"{host} {name} read-only",
                        category="reliability",
                        severity="P2",
                        outcome="Violating",
                        host=host,
                        evidence=["Filesystem readonly flag is 1"],
                        actions=["Inspect kernel logs and filesystem health."],
                        runbook="RB.FS.READONLY",
                        recovery="Filesystem is writable.",
                        queue="Act now",
                        persistRequired=False,
                    )
                )

    # Aging disks aggregated by pool or host.
    if enabled("GH.SMART.AGE"):
        grouped = {}
        for (host, name), row in disks.items():
            hours = _num((row.get("fields") or {}).get("hours"))
            if hours is None:
                continue
            pool = None
            member = members.get((host, name))
            if member:
                pool = member.get("pool") or member.get("extra")
            key = (host, pool or host)
            grouped.setdefault(key, []).append((name, hours, row))
        for (host, scope), rows in grouped.items():
            aged = [
                (name, hours, row)
                for name, hours, row in rows
                if hours >= policy["smart"]["powerOnHoursAdvisory"]
            ]
            resource = f"pool:{host}:{scope}" if scope != host else f"host:{host}"
            if aged:
                hours_list = [hours for _, hours, _ in aged]
                evidence = [
                    f"{len(aged)} disks exceed the operator age policy of {policy['smart']['powerOnHoursAdvisory']} hours",
                    f"Power-on hours min {min(hours_list):.0f} / max {max(hours_list):.0f}",
                    "Age alone does not mean a disk has failed or will fail imminently.",
                ]
                for name, hours, row in aged:
                    smart = (row.get("fields") or {}).get("smart")
                    evidence.append(f"{name}: {hours:.0f} h, SMART {'pass' if smart == 1 else smart}")
                pool_row = pools.get((host, scope))
                if pool_row:
                    evidence.append(f"Pool {scope} state {(pool_row.get('fields') or {}).get('state')}")
                add(
                    evaluation(
                        ruleId="GH.SMART.AGE",
                        resourceId=resource,
                        title=f"{scope} aging disk maintenance",
                        category="maintenance",
                        severity="P4",
                        outcome="Violating",
                        host=host,
                        pool=scope if scope != host else "",
                        scope="resource-group",
                        evidence=evidence,
                        actions=[
                            "Plan staged replacement using age, redundancy and backup readiness."
                        ],
                        completion="Replacement planning is recorded; health remains independently evaluated.",
                        recovery="Replacement planning is recorded; health remains independently evaluated.",
                        runbook="RB.SMART.AGE",
                        queue="Schedule maintenance",
                        persistRequired=False,
                        recoveryMode="manual",
                        why="Aging disks increase maintenance planning need without proving current failure.",
                    )
                )
            else:
                add(
                    evaluation(
                        ruleId="GH.SMART.AGE",
                        resourceId=resource,
                        title=f"{scope} disks within age policy",
                        outcome="Normal",
                        severity="Informational",
                        host=host,
                        evidence=["No disk exceeds the operator age policy."],
                        immediateRecovery=True,
                        persistRequired=False,
                    )
                )
            for ident, row in previous.items():
                if ident.startswith("GH.SMART.AGE:disk:"):
                    add(
                        evaluation(
                            ruleId="GH.SMART.AGE",
                            resourceId=row.get("resourceId"),
                            title="Superseded per-disk aging identity",
                            outcome="Not applicable",
                            severity="Informational",
                            evidence=["Aging disks are now grouped at pool or host scope."],
                            persistRequired=False,
                        )
                    )

    # Correlate checksum and CRC on the same disk identity.
    if enabled("GH.DISK.MAINT"):
        for (host, name), disk in disks.items():
            crc = _num((disk.get("fields") or {}).get("crc")) or 0
            member = members.get((host, name))
            checksum = _num(((member or {}).get("fields") or {}).get("checksum")) or 0
            pool = (member or {}).get("pool") or (member or {}).get("extra") or ""
            crc_trend = counter_trend(((history.get("crc") or {}).get(f"{host}:{name}") or []))
            checksum_trend = counter_trend(
                ((history.get("checksum") or {}).get(f"{host}:{name}") or [])
            )
            if crc > 0 and checksum > 0:
                add(
                    evaluation(
                        ruleId="GH.DISK.MAINT",
                        resourceId=f"disk:{host}:{name}",
                        title=f"{name} related checksum and CRC evidence",
                        category="maintenance",
                        severity="P3",
                        outcome="Violating",
                        host=host,
                        pool=pool,
                        disk=name,
                        evidence=[
                            f"ZFS checksum counter {checksum:.0f}",
                            f"Checksum trend {checksum_trend.get('kind') or 'unknown'} from {checksum_trend.get('samples', 0)} samples",
                            f"UDMA CRC counter {crc:.0f}",
                            f"CRC trend {crc_trend.get('kind') or 'unknown'} from {crc_trend.get('samples', 0)} samples",
                            "CRC is stored as a gauge; trend uses sample deltas, not Prometheus counter functions.",
                            "Both counters refer to the same disk identity.",
                            "This does not establish that SATA transport errors caused the checksum errors.",
                            "A counter reset is not treated as a successful repair.",
                        ],
                        related=["GH.ZFS.ERROR.HIST", "GH.SMART.CRC"],
                        actions=[
                            "Verify backup readiness, inspect both trends, and identify the physical disk."
                        ],
                        completion="Operator records the inspection and confirms both counters remain stable.",
                        recovery="Operator records the inspection and confirms both counters remain stable.",
                        runbook="RB.DISK.MAINT",
                        queue="Schedule maintenance",
                        persistRequired=False,
                        recoveryMode="manual",
                    )
                )
            else:
                add(
                    evaluation(
                        ruleId="GH.DISK.MAINT",
                        resourceId=f"disk:{host}:{name}",
                        title=f"{name} no combined checksum and CRC finding",
                        outcome="Normal",
                        severity="Informational",
                        host=host,
                        evidence=["Checksum and CRC are not both present."],
                        immediateRecovery=True,
                        persistRequired=False,
                    )
                )

    # Filesystem capacity, including non-root mounts, with overlap suppression.
    if enabled("GH.CAP.FS"):
        seen_fs = []
        pool_caps = []
        for (host, name), row in pools.items():
            fields = row.get("fields") or {}
            pool_caps.append((host, _num(fields.get("size")), _num(fields.get("free")), f"pool {name}"))
        for row in volumes:
            fields = row.get("fields") or {}
            pool_caps.append(
                (row.get("host"), _num(fields.get("size")), _num(fields.get("free")), f"volume {row.get('name')}")
            )
        classified = []
        for row in mounts:
            klass = classify_filesystem(row.get("name"), row.get("extra"))
            if klass in ("temporary", "virtual", "system"):
                continue
            classified.append((row, klass))
        classified.sort(key=lambda item: (0 if item[1] == "local-root" else 1, item[0].get("name") or ""))
        for row, klass in classified:
            host, name = row.get("host"), row.get("name")
            fields = row.get("fields") or {}
            size, free = _num(fields.get("size")), _num(fields.get("available"))
            overlap = None
            extra_text = str(row.get("extra") or "")
            for (pool_host, pool_name), _pool in pools.items():
                if pool_host == host and pool_name and (
                    pool_name == str(name).strip("/")
                    or pool_name in extra_text
                    or pool_name in str(name)
                ):
                    overlap = f"pool {pool_name}"
                    break
            if overlap is None:
                for other_host, other_size, other_free, label in pool_caps:
                    if other_host == host and _near(size, other_size) and _near(free, other_free):
                        overlap = label
                        break
            duplicate = None
            for prev_host, prev_name, prev_size, prev_free in seen_fs:
                if prev_host == host and _near(size, prev_size) and _near(free, prev_free):
                    duplicate = prev_name
                    break
            resource = f"filesystem:{host}:{name}"
            if overlap and klass != "local-root":
                add(
                    evaluation(
                        ruleId="GH.CAP.FS",
                        resourceId=resource,
                        title=f"{host} {name} overlaps {overlap}",
                        outcome="Not applicable",
                        severity="Informational",
                        host=host,
                        evidence=[
                            f"Filesystem class {klass}",
                            f"Capacity matches {overlap} on the same host; the representations are not summed.",
                        ],
                        persistRequired=False,
                    )
                )
                continue
            if duplicate:
                add(
                    evaluation(
                        ruleId="GH.CAP.FS",
                        resourceId=resource,
                        title=f"{host} {name} duplicates {duplicate}",
                        outcome="Not applicable",
                        severity="Informational",
                        host=host,
                        evidence=[
                            f"Same host, size and available bytes as {duplicate}.",
                            "Overlapping representations are not evaluated twice.",
                        ],
                        persistRequired=False,
                    )
                )
                continue
            extra = [f"Filesystem class {klass}", f"Type {row.get('extra') or 'unknown'}"]
            extra_text_share = str(row.get("extra") or "")
            share_source = extra_text_share.split(" · ", 1)[-1] if " · " in extra_text_share else extra_text_share
            share = share_name(row.get("device") or share_source)
            if share:
                extra.append(f"Remote share name {share}")
            extra.append(f"Measurement provenance {klass} on {host}")
            possible = []
            for other_host, other_size, other_free, label in pool_caps:
                if other_host != host and (
                    _near(free, other_free, 0.001)
                    or (_near(size, other_size, 0.05) and _near(free, other_free, 0.02))
                ):
                    possible.append(f"{other_host} {label}")
            if possible:
                extra.append(
                    "Possible shared storage with "
                    + ", ".join(possible)
                    + "; relationship is not configured, so findings stay independent and are not summed."
                )
            finding = _capacity_eval(
                "GH.CAP.FS",
                resource,
                f"{host} {name}",
                host,
                "filesystem",
                size,
                free,
                policy,
                extra=extra,
                now=now,
            )
            finding["filesystemClass"] = klass
            finding["provenance"] = f"{klass} measurement on {host}"
            if klass in ("cifs", "nfs"):
                finding.setdefault("limitations", []).append(
                    "A network mount measurement does not establish remote RAID health."
                )
            attach_forecast(finding, forecasts, f"filesystem:{host}:{name}")
            add(_hold_capacity(finding, prior("GH.CAP.FS", resource), policy))
            seen_fs.append((host, name, size, free))

    nas = roles.get("nas")
    nas_target = targets.get((nas, "qnap"))
    if enabled("GH.QNAP.COVERAGE") and nas and (not nas_target or nas_target.get("state") != "up"):
        add(
            evaluation(
                ruleId="GH.QNAP.COVERAGE",
                resourceId=f"appliance:{nas}",
                title=f"{nas} RAID and disk telemetry unknown",
                category="coverage",
                severity="P4",
                outcome="Stale",
                host=nas,
                evidence=[
                    "QNAP monitoring path is not up.",
                    "Missing RAID telemetry is not healthy RAID.",
                    "Last-known vendor tables are not treated as current coverage.",
                ],
                actions=["Restore the QNAP monitoring path before judging RAID coverage."],
                runbook="RB.QNAP.COVERAGE",
                recovery="Pool, RAID and disk tables return measurements.",
                queue="Improve monitoring",
                persistRequired=False,
                freshness="stale",
                why="Missing RAID and disk tables leave appliance health unknown.",
            )
        )
        volume_ids = []
        for row in stores:
            if row.get("host") == nas and row.get("kind") == "Volume":
                volume_ids.append(row.get("name"))
        for ident, row in previous.items():
            resource = row.get("resourceId") or ""
            if resource.startswith(f"volume:{nas}:"):
                volume_ids.append(resource.split(":")[-1])
        names = sorted({item for item in volume_ids if item})
        if not names and enabled("GH.QNAP.STATE"):
            add(
                evaluation(
                    ruleId="GH.QNAP.STATE",
                    resourceId=f"appliance:{nas}",
                    title=f"{nas} vendor state unknown",
                    category="reliability",
                    severity="P3",
                    outcome="Stale",
                    host=nas,
                    evidence=[
                        "QNAP monitoring path is not up.",
                        "Vendor state is unknown when vendor evidence is stale.",
                        "Unknown vendor state is not a confirmed RAID fault.",
                    ],
                    actions=["Restore the QNAP monitoring path before judging vendor volume state."],
                    runbook="RB.STORAGE.CAPACITY",
                    recovery="Appliance reports a current volume state.",
                    queue="Investigate",
                    persistRequired=False,
                    freshness="stale",
                )
            )
        for name in names:
            if enabled("GH.CAP.VOLUME"):
                add(
                    evaluation(
                        ruleId="GH.CAP.VOLUME",
                        resourceId=f"volume:{nas}:{name}",
                        title=f"{name} capacity unknown",
                        category="capacity",
                        severity="P2",
                        outcome="Stale",
                        host=nas,
                        evidence=[
                            "QNAP monitoring path is not up.",
                            "Last-known volume values are not treated as current capacity.",
                        ],
                        actions=["Restore the QNAP monitoring path or use a confirmed related mount measurement."],
                        runbook="RB.STORAGE.CAPACITY",
                        recovery="Fresh size and free measurements return.",
                        queue="Investigate",
                        persistRequired=False,
                        freshness="stale",
                        why="Capacity pressure can stop writes even when the device still reports online.",
                    )
                )
            if enabled("GH.QNAP.STATE"):
                add(
                    evaluation(
                        ruleId="GH.QNAP.STATE",
                        resourceId=f"volume:{nas}:{name}",
                        title=f"{name} vendor state unknown",
                        category="reliability",
                        severity="P2",
                        outcome="Stale",
                        host=nas,
                        evidence=[
                            "QNAP monitoring path is not up.",
                            "Last-known vendor WARNING is not treated as a current appliance state.",
                        ],
                        actions=["Restore the QNAP monitoring path before judging vendor volume state."],
                        runbook="RB.STORAGE.CAPACITY",
                        recovery="Appliance reports a current volume state.",
                        queue="Investigate",
                        persistRequired=False,
                        freshness="stale",
                        why="A vendor WARNING can hide an independent appliance condition and must be inspected with current evidence.",
                    )
                )
    elif enabled("GH.QNAP.COVERAGE") and nas_target and nas_target.get("state") == "up":
        missing = [name for name, present in qnap_health.items() if not present]
        if missing:
            add(
                evaluation(
                    ruleId="GH.QNAP.COVERAGE",
                    resourceId=f"appliance:{nas}",
                    title=f"{nas} RAID and disk telemetry unavailable",
                    category="coverage",
                    severity="P4",
                    outcome="Violating",
                    host=nas,
                    evidence=[
                        "SNMP scrape is up",
                        f"Missing vendor tables: {', '.join(missing)}",
                        "Successful SNMP collection does not establish healthy RAID.",
                    ],
                    actions=["Inspect the appliance MIB and SNMP helper output."],
                    runbook="RB.QNAP.COVERAGE",
                    recovery="Pool, RAID and disk tables return measurements.",
                    queue="Improve monitoring",
                    persistRequired=False,
                )
            )
        else:
            add(
                evaluation(
                    ruleId="GH.QNAP.COVERAGE",
                    resourceId=f"appliance:{nas}",
                    title=f"{nas} RAID and disk telemetry present",
                    outcome="Normal",
                    severity="Informational",
                    host=nas,
                    evidence=["Pool, RAID and disk tables returned measurements."],
                    immediateRecovery=True,
                    persistRequired=False,
                )
            )

    storage = roles.get("storage")
    writer = _num((stats.get("storage") or {}).get("storageAt"))
    kiosk = _num((stats.get("storage") or {}).get("kioskAt"))
    smart = _num((stats.get("storage") or {}).get("kioskSmartAt"))
    if enabled("GH.MON.WRITER"):
        replacement_fresh = (
            kiosk
            and smart
            and now - kiosk <= policy["freshness"]["collectorSeconds"]
            and now - smart <= policy["freshness"]["collectorSeconds"]
        )
        writer_stale = writer and now - writer > policy["freshness"]["collectorSeconds"]
        if writer_stale and replacement_fresh:
            add(
                evaluation(
                    ruleId="GH.MON.WRITER",
                    resourceId=f"collector:{storage}:storage-writer",
                    title=f"{storage} legacy storage writer ready for retirement review",
                    category="monitoring",
                    severity="P4",
                    outcome="Violating",
                    host=storage,
                    evidence=[
                        f"Legacy writer age {now - writer:.0f}s",
                        f"Dedicated ZFS collector age {now - kiosk:.0f}s",
                        f"Dedicated SMART collector age {now - smart:.0f}s",
                        "Replacement collectors currently supply pool, member and SMART measurements.",
                        "This is configuration cleanup, not a loss of storage observability.",
                    ],
                    actions=[
                        "Verify replacement coverage, document rollback, and retire the legacy writer only after operator review."
                    ],
                    completion="Operator records retirement or the legacy writer timestamp advances.",
                    recovery="Replacement collectors remain fresh.",
                    runbook="RB.STORAGE.WRITER",
                    queue="Improve monitoring",
                    persistRequired=False,
                    recoveryMode="manual",
                )
            )
        elif writer_stale:
            add(
                evaluation(
                    ruleId="GH.MON.WRITER",
                    resourceId=f"collector:{storage}:storage-writer",
                    title=f"{storage} legacy storage writer stale",
                    category="monitoring",
                    severity="P3",
                    outcome="Violating",
                    host=storage,
                    evidence=[
                        f"Legacy writer age {now - writer:.0f}s",
                        "Replacement collector coverage is incomplete.",
                    ],
                    actions=["Restore replacement collector coverage before retiring the legacy writer."],
                    runbook="RB.STORAGE.COLLECTOR",
                    recovery="Collector completion timestamp advances.",
                    queue="Investigate",
                )
            )
        elif writer:
            add(
                evaluation(
                    ruleId="GH.MON.WRITER",
                    resourceId=f"collector:{storage}:storage-writer",
                    title=f"{storage} storage writer current",
                    outcome="Normal",
                    severity="Informational",
                    host=storage,
                    evidence=["Legacy writer timestamp is fresh."],
                    immediateRecovery=True,
                    persistRequired=False,
                )
            )

    home = stats.get("home") or {}
    entities = snapshot.get("haEntities") or []
    ha = targets.get((roles.get("automation"), "homeassistant"))
    if enabled("GH.IOT.ENTITY") and ha:
        if ha.get("state") != "up":
            add(
                evaluation(
                    ruleId="GH.IOT.ENTITY",
                    resourceId=f"service:{roles.get('automation')}:homeassistant",
                    title="Home Assistant monitoring path unavailable",
                    outcome="Stale",
                    severity="P3",
                    host=roles.get("automation"),
                    evidence=["Home Assistant scrape is not up."],
                    actions=["Inspect the Home Assistant monitoring path."],
                    recovery="Home Assistant scrape returns to up.",
                    runbook="RB.MONITOR.TARGET",
                    queue="Investigate",
                )
            )
        elif not entities:
            available = _num(home.get("available"))
            total = _num(home.get("entities"))
            add(
                evaluation(
                    ruleId="GH.IOT.ENTITY",
                    resourceId=f"service:{roles.get('automation')}:homeassistant",
                    title="Home Assistant entity identities unavailable",
                    outcome="Indeterminate",
                    severity="P4",
                    host=roles.get("automation"),
                    evidence=[
                        f"Aggregate availability {available} of {total}"
                        if available is not None and total
                        else "Entity-level measurements are missing.",
                        "Unavailable entities are not treated as an application outage without identities.",
                    ],
                    actions=["Collect entity identity, domain and availability before classifying impact."],
                    recovery="Entity-level Home Assistant measurements return.",
                    runbook="RB.HA.BACKUP",
                    queue="Improve monitoring",
                )
            )
        else:
            unavailable = [row for row in entities if _num(row.get("available")) == 0]
            backup_missing = [
                row
                for row in unavailable
                if any(
                    marker in str(row.get("entity") or "").lower()
                    or marker in str(row.get("friendlyName") or "").lower()
                    for marker in BACKUP_ENTITY_MARKERS
                )
            ]
            manager = next(
                (
                    row
                    for row in entities
                    if "backup_manager" in str(row.get("entity") or "")
                ),
                None,
            )
            optional = [
                row
                for row in unavailable
                if row not in backup_missing
            ]
            add(
                evaluation(
                    ruleId="GH.IOT.ENTITY",
                    resourceId=f"service:{roles.get('automation')}:homeassistant",
                    title="Home Assistant service scrape healthy",
                    outcome="Normal",
                    severity="Informational",
                    host=roles.get("automation"),
                    evidence=[
                        f"{len(entities) - len(unavailable)} available of {len(entities)} entities",
                        "Unavailable entities are classified separately from service health.",
                    ],
                    immediateRecovery=True,
                    persistRequired=False,
                )
            )
            if enabled("GH.IOT.BACKUP"):
                if backup_missing:
                    evidence = [
                        f"Unavailable backup sensors: {', '.join(row.get('entity') or '?' for row in backup_missing)}",
                        "Home Assistant scrape is up.",
                    ]
                    if manager:
                        evidence.append(
                            f"Backup manager entity available={manager.get('available')}"
                        )
                        if manager.get("updatedAt"):
                            evidence.append(
                                f"Backup manager last update age {now - manager['updatedAt']:.0f}s"
                            )
                    for row in backup_missing:
                        if row.get("updatedAt"):
                            evidence.append(
                                f"{row.get('entity')} last update age {now - row['updatedAt']:.0f}s"
                            )
                    evidence.append(
                        "Unavailable backup sensors do not by themselves prove backup failure."
                    )
                    add(
                        evaluation(
                            ruleId="GH.IOT.BACKUP",
                            resourceId=f"service:{roles.get('automation')}:backup",
                            title="Home Assistant backup evidence unavailable",
                            category="protection",
                            severity="P3",
                            outcome="Violating",
                            host=roles.get("automation"),
                            evidence=evidence,
                            actions=[
                                "Inspect the Home Assistant backup integration and confirm whether backups are configured.",
                                "Unavailable backup sensors do not prove Home Assistant itself is unavailable.",
                            ],
                            diagnostics=[
                                "Open the backup manager entity and integration status.",
                                "Compare last successful backup evidence with the unavailable sensors.",
                            ],
                            recovery="Backup evidence sensors become available or the operator records that automatic backups are not configured.",
                            completion="Operator records backup configuration and evidence status.",
                            runbook="RB.HA.BACKUP",
                            queue="Investigate",
                            persistRequired=False,
                            limitations=[
                                "The backup manager state value is not exported as a numeric metric.",
                                "Missing backup evidence is not a confirmed backup failure.",
                            ],
                            why="Without backup evidence, recovery readiness for Home Assistant cannot be confirmed.",
                        )
                    )
                else:
                    add(
                        evaluation(
                            ruleId="GH.IOT.BACKUP",
                            resourceId=f"service:{roles.get('automation')}:backup",
                            title="Home Assistant backup evidence available",
                            outcome="Normal",
                            severity="Informational",
                            host=roles.get("automation"),
                            evidence=["Backup sensors are available or not present."],
                            immediateRecovery=True,
                            persistRequired=False,
                        )
                    )
            if optional:
                add(
                    evaluation(
                        ruleId="GH.IOT.OPTIONAL",
                        resourceId=f"service:{roles.get('automation')}:optional",
                        title="Optional Home Assistant entities unavailable",
                        category="coverage",
                        severity="Informational",
                        outcome="Violating",
                        host=roles.get("automation"),
                        evidence=[
                            f"Optional unavailable entities: {', '.join(row.get('entity') or '?' for row in optional)}"
                        ],
                        actions=["Review whether these entities are expected to be available."],
                        recovery="Optional entities become available or are excluded by policy.",
                        queue="Informational",
                        persistRequired=False,
                    )
                )

    ai = roles.get("ai")
    if enabled("GH.AI.COVERAGE") and ai:
        inference_up = _num((stats.get(ai) or {}).get("inferenceUp"))
        inference_at = _num((stats.get(ai) or {}).get("inferenceAt"))
        inference_inventory = _num((stats.get(ai) or {}).get("inferenceInventory"))
        inference_models = _num((stats.get(ai) or {}).get("inferenceModels"))
        inference_accelerator = _num((stats.get(ai) or {}).get("inferenceAccelerator"))
        if inference_up == 1 and inference_at and now - inference_at <= freshness:
            evidence = [
                "Inference collector reports the HTTP service reachable.",
                "This is coverage evidence, not a synthetic inference benchmark.",
            ]
            if inference_inventory == 1:
                evidence.append(
                    f"Model inventory is available ({int(inference_models or 0)} models)."
                )
            elif inference_inventory == 0:
                evidence.append("HTTP service responded, but model inventory was not established.")
            if inference_accelerator == 1:
                evidence.append("Accelerator health probe is established.")
            else:
                evidence.append(
                    "Accelerator health remains unknown. HTTP reachability is not accelerator failure."
                )
            add(
                evaluation(
                    ruleId="GH.AI.COVERAGE",
                    resourceId=f"service:{ai}:inference",
                    title=f"{ai} inference telemetry present",
                    outcome="Normal",
                    severity="Informational",
                    host=ai,
                    evidence=evidence,
                    immediateRecovery=True,
                    persistRequired=False,
                    limitations=[
                        "HTTP reachability and model inventory do not prove accelerator health or successful inference."
                    ],
                )
            )
        else:
            add(
                evaluation(
                    ruleId="GH.AI.COVERAGE",
                    resourceId=f"service:{ai}:inference",
                    title=f"{ai} inference telemetry unavailable",
                    category="coverage",
                    severity="P4",
                    outcome="Violating",
                    host=ai,
                    evidence=[
                        "Only host metrics are collected for the AI role."
                        if inference_up is None
                        else "Inference collector is missing, stale or reports the service unreachable.",
                        "Missing inference telemetry is not a confirmed service outage.",
                    ],
                    actions=["Add inference service metrics if that coverage is required."],
                    runbook="RB.MONITOR.COVERAGE",
                    recovery="Inference service metrics are collected.",
                    queue="Improve monitoring",
                    persistRequired=False,
                    why="Without inference telemetry, service health and model availability stay unknown.",
                )
            )

    findings = _apply_relationships(findings, policy)
    findings = _apply_maintenance(findings, policy, snapshot, now, enabled, add)
    findings = _relate_storage(findings)
    findings = _apply_completions(findings, policy, now)
    return [fill_why(row) for row in findings if row.get("ruleId") not in disabled]


def _apply_maintenance(findings, policy, snapshot, now, enabled, add):
    from ops_maint import load_register
    from ops_time import format_eastern

    records = load_register(policy, now)
    if not enabled("GH.MAINT.RECORD"):
        return findings
    if not records:
        add(
            evaluation(
                ruleId="GH.MAINT.RECORD",
                resourceId="maintenance:register",
                title="No operator maintenance records",
                outcome="Normal",
                severity="Informational",
                evidence=[
                    "Maintenance intent is absent.",
                    "Failed scrapes are not treated as planned maintenance.",
                ],
                immediateRecovery=True,
                persistRequired=False,
            )
        )
        return findings
    for record in records:
        state = record.get("state") or "unknown"
        evidence = [
            f"Target {record.get('target')}",
            f"Operator reason: {record.get('reason')}",
            f"Maintenance state {state}",
            f"Source {record.get('source')}",
            "Maintenance intent comes from operator evidence, not failed scrapes.",
        ]
        if record.get("synthetic"):
            evidence.append("SYNTHETIC maintenance record. Not an actual completed maintenance operation.")
        for label, key in (
            ("Expected start", "expectedStart"),
            ("Actual start", "actualStart"),
            ("Expected completion", "expectedCompletion"),
            ("Actual completion", "actualCompletion"),
        ):
            stamp = record.get(key)
            if stamp:
                evidence.append(f"{label} {format_eastern(stamp)}")
        if record.get("dependencies"):
            evidence.append("Affected dependencies: " + ", ".join(record.get("dependencies") or []))
        if record.get("preObservations"):
            evidence.append("Pre-maintenance observations are recorded.")
        if record.get("postObservations"):
            evidence.append("Post-maintenance observations are recorded.")
        evidence.append(f"Recovery verification {record.get('recoveryStatus') or 'unknown'}")
        if record.get("note"):
            evidence.append(str(record.get("note")))
        violating = state in ("planned", "active", "recovery-verification", "expired", "abandoned", "unknown")
        add(
            evaluation(
                ruleId="GH.MAINT.RECORD",
                resourceId=f"maintenance:{record.get('id')}",
                title=f"{record.get('target')} maintenance {state}",
                category="maintenance",
                severity="P3" if state in ("active", "recovery-verification", "expired") else "P4",
                outcome="Violating" if violating else "Normal",
                host=record.get("target") if record.get("target") not in ("monitoring",) else "",
                evidence=evidence,
                actions=["Follow the recorded maintenance plan. The kiosk does not shut down or restart hosts."],
                recovery="Operator records completion and recovery verification.",
                runbook="RB.MONITOR.PROM",
                queue="Schedule maintenance" if violating else "Informational",
                persistRequired=False,
                immediateRecovery=not violating,
            )
        )
    return findings


def _relate_storage(findings):
    groups = {}
    for row in findings:
        host = row.get("host")
        if not host:
            continue
        if row.get("ruleId") in (
            "GH.CAP.VOLUME",
            "GH.CAP.FS",
            "GH.QNAP.STATE",
            "GH.QNAP.COVERAGE",
            "GH.MON.TARGET",
        ):
            groups.setdefault(host, []).append(row)
    for host, rows in groups.items():
        ids = [f"{row.get('ruleId')}:{row.get('resourceId')}" for row in rows]
        for row in rows:
            related = [ident for ident in ids if ident != f"{row.get('ruleId')}:{row.get('resourceId')}"]
            if related:
                row.setdefault("related", [])
                for ident in related:
                    if ident not in row["related"]:
                        row["related"].append(ident)
                if row.get("ruleId") == "GH.QNAP.STATE" and row.get("freshness") == "stale":
                    row.setdefault("evidence", []).append(
                        "Vendor state is unknown while vendor evidence is stale. This is not a confirmed RAID fault."
                    )
                if row.get("ruleId") == "GH.QNAP.COVERAGE":
                    row.setdefault("evidence", []).append(
                        "RAID health remains unknown without actual RAID or disk evidence."
                    )
    return findings


def _apply_relationships(findings, policy):
    confirmed = [row for row in (policy.get("relationships") or []) if row.get("confirmed")]
    index = {(row.get("ruleId"), row.get("resourceId")): row for row in findings}
    for rel in confirmed:
        kind = rel.get("kind")
        if kind == "mount-represents-volume":
            mount = index.get(("GH.CAP.FS", rel.get("mount")))
            volume = index.get(("GH.CAP.VOLUME", rel.get("volume")))
            if not mount:
                continue
            volume_fresh = (
                volume
                and volume.get("outcome") in ("Violating", "Normal")
                and volume.get("freshness") == "fresh"
            )
            if volume_fresh and mount.get("outcome") == "Violating":
                percent = mount.get("percent")
                support = (
                    f"Supporting CIFS observation {rel.get('mount')}"
                    + (f" used {percent:.1f}%" if percent is not None else "")
                )
                volume.setdefault("evidence", []).append(support)
                volume.setdefault("evidence", []).append(
                    "Confirmed relationship: the remote mount represents this logical volume. Measurements are not summed."
                )
                volume.setdefault("related", []).append(rel.get("mount"))
                volume.setdefault("supporting", []).append(
                    {
                        "resourceId": rel.get("mount"),
                        "provenance": mount.get("provenance") or "cifs",
                        "percent": percent,
                        "free": mount.get("free"),
                    }
                )
                mount["outcome"] = "Not applicable"
                mount["state"] = "Not applicable"
                mount["severity"] = "Informational"
                mount["actionable"] = False
                mount["queue"] = "Informational"
                mount["title"] = f"{mount.get('host')} mount supports {rel.get('volume')}"
                mount["evidence"] = list(mount.get("evidence") or []) + [
                    "Confirmed relationship: this mount represents the logical volume.",
                    "One primary capacity action is kept on the volume finding.",
                ]
            elif mount.get("outcome") == "Violating":
                mount.setdefault("related", []).append(rel.get("volume"))
                mount.setdefault("evidence", []).append(
                    "Confirmed related volume is not a fresh primary observation; this mount remains the capacity action."
                )
        elif kind == "mount-related-pool":
            mount = index.get(("GH.CAP.FS", rel.get("mount")))
            pool = index.get(("GH.CAP.POOL", rel.get("pool")))
            note_mount = (
                "Related pool uses raw allocation; this mount uses usable filesystem capacity. Values are not summed."
            )
            note_pool = (
                "Related remote mount uses usable filesystem capacity; raw pool allocation is evaluated separately."
            )
            if mount:
                mount.setdefault("related", []).append(rel.get("pool"))
                mount.setdefault("evidence", []).append(note_mount)
            if pool:
                pool.setdefault("related", []).append(rel.get("mount"))
                pool.setdefault("evidence", []).append(note_pool)
        elif kind == "vendor-status-corroborates-capacity" and rel.get("causeConfirmed"):
            state = index.get(("GH.QNAP.STATE", rel.get("volume")))
            volume = index.get(("GH.CAP.VOLUME", rel.get("volume")))
            if state and volume and state.get("outcome") == "Violating":
                state.setdefault("related", []).append(volume.get("id") or rel.get("volume"))
                state.setdefault("evidence", []).append(
                    "Operator-confirmed: vendor WARNING corroborates the capacity finding."
                )
    return findings


def _apply_completions(findings, policy, now):
    completions = dict(policy.get("completions") or {})
    for finding in findings:
        ident = f"{finding.get('ruleId')}:{finding.get('resourceId')}"
        record = completions.get(ident)
        if not isinstance(record, dict):
            continue
        finding["operatorRecord"] = record
        finding.setdefault("evidence", []).append(
            f"Operator record {record.get('status') or 'unspecified'}"
        )
        if finding.get("ruleId") == "GH.HOST.TEMP.HIST":
            finding.setdefault("evidence", []).append(
                "Operator review is recorded. Recurring excursions remain evaluated from telemetry."
            )
            continue
        if (
            finding.get("recoveryMode") == "manual"
            and record.get("status") in ("investigation-completed", "maintenance-completed")
            and finding.get("outcome") == "Violating"
            and finding.get("ruleId") in ("GH.DISK.MAINT", "GH.ZFS.ERROR.HIST", "GH.SMART.CRC", "GH.SMART.AGE")
        ):
            finding["outcome"] = "Normal"
            finding["state"] = "Normal"
            finding["severity"] = "Informational"
            finding["recoveryEligible"] = True
            finding["immediateRecovery"] = True
            finding["evidence"].append(
                "Manual completion recorded. Increasing counters or failed health remain independently evaluated."
            )
    return findings
