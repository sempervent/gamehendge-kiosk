"""Deterministic operational rules. Missing measurements stay unknown."""

import math

FAILED_ZFS = {"FAULTED", "UNAVAIL", "OFFLINE", "REMOVED", "DEGRADED", "SUSPENDED"}


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _finding(**kwargs):
    kwargs.setdefault("confidence", "High")
    kwargs.setdefault("category", "availability")
    kwargs.setdefault("probableCauses", [])
    kwargs.setdefault("alternatives", [])
    kwargs.setdefault("actions", [])
    kwargs.setdefault("diagnostics", [])
    kwargs.setdefault("recovery", "")
    kwargs.setdefault("runbook", "")
    kwargs.setdefault("affected", [])
    kwargs.setdefault("evidence", [])
    kwargs.setdefault("queue", "Investigate today")
    return kwargs


def _capacity_severity(percent, free, thresholds, policy):
    if percent >= thresholds["critical"] or (
        free is not None and free <= policy["capacity"]["criticalFreeBytes"] and percent >= thresholds["urgent"]
    ):
        return "P1", "Act now"
    if percent >= thresholds["urgent"] or (
        free is not None and free <= policy["capacity"]["urgentFreeBytes"] and percent >= thresholds["warning"]
    ):
        return "P2", "Act now"
    if percent >= thresholds["warning"]:
        return "P3", "Investigate today"
    if percent >= thresholds["advisory"]:
        return "P4", "Schedule maintenance"
    return None, None


def _capacity_finding(rule, resource, name, host, kind, size, free, policy, extra=None):
    if size is None or free is None or size <= 0 or free < 0 or free > size:
        return _finding(
            ruleId=rule,
            resourceId=resource,
            title=f"{name} capacity unknown",
            category="capacity",
            severity="Informational",
            confidence="Unknown",
            state="Unknown",
            host=host,
            evidence=["Capacity measurements are missing or inconsistent."],
            recovery="Fresh size and free measurements return.",
            queue="Improve monitoring coverage",
        )
    used = size - free
    percent = 100 * used / size
    thresholds = policy["capacity"][kind]
    severity, queue = _capacity_severity(percent, free, thresholds, policy)
    hysteresis = policy["capacity"]["recoverHysteresis"]
    evidence = [
        f"Used {percent:.1f}% of {size:.0f} bytes",
        f"Available {free:.0f} bytes",
        f"Thresholds advisory {thresholds['advisory']} / warning {thresholds['warning']} / urgent {thresholds['urgent']} / critical {thresholds['critical']}",
    ]
    if extra:
        evidence.extend(extra)
    recover_below = max(thresholds["advisory"] - hysteresis, 0)
    if severity is None:
        return _finding(
            ruleId=rule,
            resourceId=resource,
            title=f"{name} capacity normal",
            category="capacity",
            severity="Informational",
            confidence="Confirmed",
            state="Normal",
            host=host,
            evidence=evidence,
            recovery=f"Utilization remains below {recover_below:.0f}%.",
            percent=percent,
            recoverBelow=recover_below,
        )
    return _finding(
        ruleId=rule,
        resourceId=resource,
        title=f"{name} capacity pressure",
        category="capacity",
        severity=severity,
        confidence="Confirmed",
        state="Active",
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
    )


def _hold_capacity(finding, held):
    if (
        finding.get("state") == "Normal"
        and held
        and held.get("state") in ("Pending", "Active", "Recovering", "Unknown")
        and finding.get("percent") is not None
        and finding["percent"] >= finding.get("recoverBelow", 0)
    ):
        held_finding = {
            **finding,
            "state": "Recovering",
            "severity": held.get("severity") or "P3",
            "title": finding.get("title", "capacity").replace(" normal", " recovering"),
            "queue": held.get("queue") or "Investigate today",
        }
        held_finding["evidence"] = list(finding.get("evidence") or []) + [
            "Recovery hysteresis is still in effect."
        ]
        return held_finding
    return finding


def _row_fresh(row, now, limit):
    if row.get("job") == "qnap":
        return True
    stamp = _num(row.get("at"))
    if stamp is None:
        return row.get("kind") in ("Mount", "Filesystem", "Volume")
    return -30 <= now - stamp <= limit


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
    freshness = policy["freshness"]["collectorSeconds"]

    def enabled(rule):
        return rule not in disabled

    def prior(rule, resource):
        return previous.get(f"{rule}:{resource}")

    if snapshot.get("errors"):
        if enabled("GH.MON.QUERY"):
            findings.append(
                _finding(
                    ruleId="GH.MON.QUERY",
                    resourceId="collector:console:prometheus",
                    title="Console query failure",
                    category="monitoring",
                    severity="P2",
                    confidence="Confirmed",
                    state="Active",
                    evidence=[f"Failed query groups: {', '.join(snapshot['errors'])}"],
                    actions=["Inspect Prometheus availability and console logs."],
                    recovery="All console query groups succeed.",
                    runbook="RB.MONITOR.TARGET",
                    queue="Act now",
                )
            )

    down_hosts = set()
    for target in snapshot.get("targets") or []:
        host, job, state = target.get("host"), target.get("job"), target.get("state")
        resource = f"target:{host}:{job}"
        if host in expected_offline:
            if enabled("GH.HOST.EXPECTED"):
                findings.append(
                    _finding(
                        ruleId="GH.HOST.EXPECTED",
                        resourceId=resource,
                        title=f"{host} is expected offline",
                        category="maintenance",
                        severity="Informational",
                        confidence="Confirmed",
                        state="Not applicable",
                        host=host,
                        evidence=["Host is listed in expectedOffline policy."],
                        queue="Monitor",
                    )
                )
            continue
        if not enabled("GH.MON.TARGET"):
            continue
        if state == "up":
            findings.append(
                _finding(
                    ruleId="GH.MON.TARGET",
                    resourceId=resource,
                    title=f"{host} {job} reachable",
                    category="availability",
                    severity="Informational",
                    confidence="Confirmed",
                    state="Normal",
                    host=host,
                    evidence=[f"Scrape state up, age {now - (target.get('stamp') or now):.0f}s"],
                    recovery="Target remains up.",
                )
            )
        elif state in ("down", "stale", "missing", "ambiguous"):
            if job == "node-exporter":
                down_hosts.add(host)
            findings.append(
                _finding(
                    ruleId="GH.MON.TARGET",
                    resourceId=resource,
                    title=f"{host} {job} {state}",
                    category="availability",
                    severity="P2" if job in ("node-exporter", "prometheus", "qnap") else "P3",
                    confidence="Confirmed" if state == "down" else "High",
                    state="Active",
                    host=host,
                    evidence=[
                        f"Target state {state}",
                        "A failed scrape does not by itself prove hardware failure.",
                    ],
                    probableCauses=["Exporter stopped", "Network path failure", "Host powered off"],
                    alternatives=["Prometheus scrape timeout", "Label mismatch"],
                    actions=["Check the exporter process and scrape path."],
                    diagnostics=["systemctl status for the exporter", "Prometheus target page"],
                    recovery="Target returns to up with a fresh scrape timestamp.",
                    runbook="RB.MONITOR.TARGET",
                    queue="Act now" if job in ("node-exporter", "qnap") else "Investigate today",
                )
            )

    for host, values in stats.items():
        if host in ("nas", "home", "storage") or not isinstance(values, dict):
            continue
        target = targets.get((host, "node-exporter"))
        if not target or target.get("state") != "up" or host in expected_offline:
            continue
        cpu = _num(values.get("cpu"))
        load = _num(values.get("load"))
        cpus = _num(values.get("cpus"))
        ram_used = _num(values.get("ram"))
        temp = _num(values.get("temp"))
        if enabled("GH.HOST.MEM") and ram_used is not None:
            available = 100 - ram_used
            if available <= policy["compute"]["memoryAvailableCritical"]:
                severity, queue, state = "P2", "Act now", "Active"
            elif available <= policy["compute"]["memoryAvailableWarning"]:
                severity, queue, state = "P3", "Investigate today", "Active"
            else:
                severity, queue, state = "Informational", "Monitor", "Normal"
            findings.append(
                _finding(
                    ruleId="GH.HOST.MEM",
                    resourceId=f"host:{host}",
                    title=f"{host} available memory {available:.1f}%",
                    category="performance",
                    severity=severity,
                    confidence="High",
                    state=state,
                    host=host,
                    evidence=[
                        f"Available memory {available:.1f}%",
                        "This uses MemAvailable, not unused cache.",
                    ],
                    actions=["Identify memory-heavy services before changing limits."],
                    recovery=f"Available memory stays above {policy['compute']['memoryAvailableWarning']}%.",
                    runbook="RB.COMPUTE.MEMORY",
                    queue=queue,
                )
            )
        if enabled("GH.HOST.LOAD") and load is not None and cpus:
            ratio = load / cpus
            busy = cpu is not None and cpu >= policy["compute"]["cpuWarning"]
            if ratio >= policy["compute"]["loadPerCpuWarning"] and busy:
                state, severity, queue = "Active", "P3", "Investigate today"
            else:
                state, severity, queue = "Normal", "Informational", "Monitor"
            findings.append(
                _finding(
                    ruleId="GH.HOST.LOAD",
                    resourceId=f"host:{host}",
                    title=f"{host} load {load:.2f} on {cpus:.0f} CPUs",
                    category="performance",
                    severity=severity,
                    confidence="Moderate",
                    state=state,
                    host=host,
                    evidence=[
                        f"Load1 {load:.2f}",
                        f"CPU count {cpus:.0f}",
                        f"CPU utilization {cpu if cpu is not None else 'unknown'}",
                        "High CPU alone is not treated as an incident.",
                    ],
                    recovery="Load per CPU falls and CPU utilization is no longer saturated.",
                    runbook="RB.COMPUTE.CPU",
                    queue=queue,
                )
            )
        if enabled("GH.HOST.OOM") and _num(values.get("oom")):
            findings.append(
                _finding(
                    ruleId="GH.HOST.OOM",
                    resourceId=f"host:{host}",
                    title=f"{host} OOM kills in the last hour",
                    category="reliability",
                    severity="P2",
                    confidence="Confirmed",
                    state="Active",
                    host=host,
                    evidence=[f"OOM kills {values.get('oom')}"],
                    runbook="RB.COMPUTE.OOM",
                    recovery="No further OOM kills in the observation window.",
                    queue="Act now",
                )
            )
        elif enabled("GH.HOST.OOM") and _num(values.get("oom")) == 0:
            findings.append(
                _finding(
                    ruleId="GH.HOST.OOM",
                    resourceId=f"host:{host}",
                    title=f"{host} no recent OOM kills",
                    severity="Informational",
                    state="Normal",
                    host=host,
                    evidence=["OOM increase over 1h is 0"],
                )
            )
        if enabled("GH.HOST.READONLY") and values.get("readonly") == 1:
            findings.append(
                _finding(
                    ruleId="GH.HOST.READONLY",
                    resourceId=f"filesystem:{host}:/",
                    title=f"{host} root filesystem read-only",
                    category="reliability",
                    severity="P1",
                    confidence="Confirmed",
                    state="Active",
                    host=host,
                    evidence=["node_filesystem_readonly for / is 1"],
                    runbook="RB.FS.READONLY",
                    recovery="Root filesystem is writable again.",
                    queue="Act now",
                )
            )
        if enabled("GH.HOST.CLOCK") and values.get("clock") == 0:
            findings.append(
                _finding(
                    ruleId="GH.HOST.CLOCK",
                    resourceId=f"host:{host}",
                    title=f"{host} clock unsynchronized",
                    category="security",
                    severity="P3",
                    confidence="High",
                    state="Active",
                    host=host,
                    evidence=["node_timex_sync_status is 0"],
                    runbook="RB.HOST.CLOCK",
                    recovery="Clock synchronization returns to healthy.",
                    queue="Investigate today",
                )
            )
        if enabled("GH.MON.TEXTFILE") and values.get("fileError") == 1:
            findings.append(
                _finding(
                    ruleId="GH.MON.TEXTFILE",
                    resourceId=f"collector:{host}:textfile",
                    title=f"{host} textfile collector error",
                    category="monitoring",
                    severity="P3",
                    confidence="Confirmed",
                    state="Active",
                    host=host,
                    evidence=["node_textfile_scrape_error is 1"],
                    runbook="RB.MONITOR.TEXTFILE",
                    recovery="Textfile scrape error returns to 0.",
                    queue="Investigate today",
                )
            )
        if enabled("GH.NET.ERR") and _num(values.get("linkErrors")):
            findings.append(
                _finding(
                    ruleId="GH.NET.ERR",
                    resourceId=f"host:{host}",
                    title=f"{host} network interface errors",
                    category="reliability",
                    severity="P3",
                    confidence="High",
                    state="Active",
                    host=host,
                    evidence=[f"Interface error increase over 1h: {values.get('linkErrors')}"],
                    runbook="RB.NETWORK.ERRORS",
                    recovery="Error counters stop increasing.",
                    queue="Investigate today",
                )
            )
        if enabled("GH.HOST.TEMP") and temp is not None and temp >= policy["compute"]["temperatureWarning"]:
            findings.append(
                _finding(
                    ruleId="GH.HOST.TEMP",
                    resourceId=f"host:{host}",
                    title=f"{host} temperature {temp:.1f} C",
                    category="environmental",
                    severity="P3",
                    confidence="High",
                    state="Active",
                    host=host,
                    evidence=[f"Peak hwmon sensor {temp:.1f} C"],
                    runbook="RB.DISK.TEMP",
                    recovery="Temperature falls below the warning threshold.",
                    queue="Investigate today",
                )
            )
        if enabled("GH.SEC.SSH"):
            auth_at = _num(values.get("authAt"))
            fails = _num(values.get("authFails"))
            if auth_at is None or fails is None:
                findings.append(
                    _finding(
                        ruleId="GH.SEC.SSH",
                        resourceId=f"host:{host}",
                        title=f"{host} SSH evidence unavailable",
                        category="coverage",
                        severity="P4",
                        confidence="Confirmed",
                        state="Active",
                        host=host,
                        evidence=["SSH collector metrics are absent or stale."],
                        runbook="RB.SECURITY.SSH",
                        queue="Improve monitoring coverage",
                    )
                )
            elif now - auth_at <= 300 and fails >= 5:
                findings.append(
                    _finding(
                        ruleId="GH.SEC.SSH",
                        resourceId=f"host:{host}",
                        title=f"{host} SSH failure burst",
                        category="security",
                        severity="P3",
                        confidence="High",
                        state="Active",
                        host=host,
                        evidence=[f"{fails:.0f} failures in 15m", "Failed logins do not prove compromise."],
                        runbook="RB.SECURITY.SSH",
                        recovery="Failure count falls below 5 with a fresh collector.",
                        queue="Investigate today",
                    )
                )
        if enabled("GH.BKP.EVIDENCE"):
            backup = _num(values.get("backupAt"))
            restore = _num(values.get("restoreAt"))
            if backup is None or restore is None:
                findings.append(
                    _finding(
                        ruleId="GH.BKP.EVIDENCE",
                        resourceId=f"host:{host}",
                        title=f"{host} backup evidence missing",
                        category="protection",
                        severity="P4",
                        confidence="Confirmed",
                        state="Active",
                        host=host,
                        evidence=[
                            "Backup or restore timestamps are absent.",
                            "Missing evidence is not a successful backup.",
                        ],
                        runbook="RB.BACKUP.OVERDUE",
                        queue="Improve monitoring coverage",
                    )
                )
            else:
                if now - backup > 36 * 3600:
                    findings.append(
                        _finding(
                            ruleId="GH.BKP.OVERDUE",
                            resourceId=f"host:{host}",
                            title=f"{host} backup overdue",
                            category="protection",
                            severity="P3",
                            confidence="High",
                            state="Active",
                            host=host,
                            evidence=[f"Backup age {(now - backup) / 3600:.1f}h"],
                            runbook="RB.BACKUP.OVERDUE",
                            recovery="A fresh backup completion timestamp is observed.",
                            queue="Schedule maintenance",
                        )
                    )
                if now - restore > 90 * 86400:
                    findings.append(
                        _finding(
                            ruleId="GH.BKP.RESTORE",
                            resourceId=f"host:{host}",
                            title=f"{host} restore verification overdue",
                            category="protection",
                            severity="P3",
                            confidence="High",
                            state="Active",
                            host=host,
                            evidence=[f"Restore verification age {(now - restore) / 86400:.1f}d"],
                            runbook="RB.BACKUP.RESTORE",
                            recovery="A restore verification timestamp is observed.",
                            queue="Schedule maintenance",
                        )
                    )

    vendor_hosts = set()
    qnap_health = {"pool": False, "raid": False, "disk": False}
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
            if enabled("GH.MON.COLLECTOR"):
                if stamp is None or now - stamp > limit or now < stamp - 30:
                    findings.append(
                        _finding(
                            ruleId="GH.MON.COLLECTOR",
                            resourceId=f"collector:{host}:{source or name}",
                            title=f"{host} {name} collector stale",
                            category="monitoring",
                            severity="P3",
                            confidence="High",
                            state="Active",
                            host=host,
                            evidence=[
                                "Exporter scrape is up",
                                f"Collector timestamp {stamp}",
                                "Stale collector data is not a hardware failure.",
                            ],
                            runbook="RB.STORAGE.COLLECTOR",
                            recovery="Collector completion timestamp advances.",
                            queue="Investigate today",
                        )
                    )
            continue
        if not _row_fresh(row, now, freshness):
            continue
        if kind == "Volume" and extra.startswith("QNAP"):
            vendor_hosts.add(host)
            size, free = _num(fields.get("size")), _num(fields.get("free"))
            finding = _capacity_finding(
                "GH.CAP.VOLUME",
                f"volume:{host}:{name}",
                name,
                host,
                "volume",
                size,
                free,
                policy,
                extra=[f"Reported state {fields.get('state') or 'unknown'}"],
            )
            forecast = forecasts.get(f"volume:{host}:{name}")
            if forecast:
                finding["forecast"] = forecast
                if forecast.get("status") != "ok":
                    finding["evidence"].append(
                        "Capacity forecast withheld: " + forecast.get("reason", "insufficient history")
                    )
            if enabled("GH.CAP.VOLUME"):
                findings.append(
                    _hold_capacity(finding, prior("GH.CAP.VOLUME", f"volume:{host}:{name}"))
                )
            state = str(fields.get("state") or "").upper()
            if enabled("GH.QNAP.STATE") and state in ("WARNING", "WARN"):
                findings.append(
                    _finding(
                        ruleId="GH.QNAP.STATE",
                        resourceId=f"volume:{host}:{name}",
                        title=f"{name} reported WARNING",
                        category="reliability",
                        severity="P2",
                        confidence="Confirmed",
                        state="Active",
                        host=host,
                        evidence=[f"Vendor volume state {fields.get('state')}"],
                        probableCauses=["Capacity threshold on the appliance"],
                        alternatives=["Vendor health condition not exposed by current tables"],
                        runbook="RB.STORAGE.CAPACITY",
                        recovery="Appliance reports a non-warning volume state.",
                        queue="Act now",
                    )
                )
        if kind == "Pool" and row.get("job") == "qnap":
            qnap_health["pool"] = True
        if kind == "RAID":
            qnap_health["raid"] = True
        if kind == "Disk" and row.get("job") == "qnap":
            qnap_health["disk"] = True
        if kind == "Pool" and row.get("job") != "qnap":
            size, free = _num(fields.get("size")), _num(fields.get("free"))
            if enabled("GH.CAP.POOL"):
                findings.append(
                    _hold_capacity(
                        _capacity_finding(
                            "GH.CAP.POOL",
                            f"pool:{host}:{name}",
                            name,
                            host,
                            "pool",
                            size,
                            free,
                            policy,
                        ),
                        prior("GH.CAP.POOL", f"pool:{host}:{name}"),
                    )
                )
            state = str(fields.get("state") or "").upper()
            if enabled("GH.ZFS.POOL"):
                if not state:
                    pool_state = "Unknown"
                    severity = "P3"
                elif state == "ONLINE":
                    pool_state = "Normal"
                    severity = "Informational"
                elif state in FAILED_ZFS or "DEGRAD" in state:
                    pool_state = "Active"
                    severity = "P1" if state != "DEGRADED" else "P2"
                else:
                    pool_state = "Active"
                    severity = "P2"
                findings.append(
                    _finding(
                        ruleId="GH.ZFS.POOL",
                        resourceId=f"pool:{host}:{name}",
                        title=f"Pool {name} {state or 'unknown'}",
                        category="reliability",
                        severity=severity,
                        confidence="Confirmed" if state else "Unknown",
                        state=pool_state,
                        host=host,
                        pool=name,
                        evidence=[
                            f"Pool state {state or 'missing'}",
                            f"Topology {fields.get('topology') or 'unreported'}",
                        ],
                        runbook="RB.ZFS.DEGRADED",
                        recovery="Pool returns to ONLINE with fresh collector data.",
                        queue="Act now" if pool_state == "Active" else "Monitor",
                    )
                )
        if kind == "Member":
            checksum = _num(fields.get("checksum")) or 0
            rise = _num(fields.get("checksumRise")) or 0
            read = _num(fields.get("read")) or 0
            write = _num(fields.get("write")) or 0
            member_state = str(fields.get("state") or fields.get("memberState") or "").upper()
            if enabled("GH.ZFS.MEMBER") and member_state and member_state != "ONLINE":
                findings.append(
                    _finding(
                        ruleId="GH.ZFS.MEMBER",
                        resourceId=f"disk:{host}:{name}",
                        title=f"Member {name} {member_state}",
                        category="reliability",
                        severity="P1",
                        confidence="Confirmed",
                        state="Active",
                        host=host,
                        evidence=[f"Member state {member_state}"],
                        runbook="RB.ZFS.DEGRADED",
                        recovery="Member returns to ONLINE.",
                        queue="Act now",
                    )
                )
            if enabled("GH.ZFS.ERROR.RISE") and rise > 0:
                findings.append(
                    _finding(
                        ruleId="GH.ZFS.ERROR.RISE",
                        resourceId=f"disk:{host}:{name}",
                        title=f"{name} ZFS errors increasing",
                        category="reliability",
                        severity="P2",
                        confidence="High",
                        state="Active",
                        host=host,
                        pool=extra or row.get("pool") or "",
                        evidence=[
                            f"Checksum increase 1h {rise}",
                            f"Read counter {read}",
                            f"Write counter {write}",
                        ],
                        runbook="RB.ZFS.ERRORS",
                        recovery="Error counters stop increasing.",
                        queue="Act now",
                    )
                )
            elif enabled("GH.ZFS.ERROR.HIST") and (checksum > 0 or read > 0 or write > 0):
                findings.append(
                    _finding(
                        ruleId="GH.ZFS.ERROR.HIST",
                        resourceId=f"disk:{host}:{name}",
                        title=f"{name} historical ZFS errors",
                        category="reliability",
                        severity="P3",
                        confidence="Confirmed",
                        state="Active",
                        host=host,
                        pool=extra or row.get("pool") or "",
                        evidence=[
                            f"Checksum counter {checksum:.0f}",
                            f"Read counter {read:.0f}",
                            f"Write counter {write:.0f}",
                            "The checksum counter is not increasing in the last hour.",
                            "Historical errors are not an active disk failure.",
                        ],
                        probableCauses=["Past transient I/O or path errors"],
                        alternatives=["Counter has not been cleared after an earlier event"],
                        runbook="RB.ZFS.ERRORS",
                        recovery="Operator records the historical counter and confirms it remains stable.",
                        queue="Schedule maintenance",
                    )
                )
        if kind == "Disk" and row.get("job") != "qnap":
            smart = fields.get("smart")
            pending = _num(fields.get("pending")) or 0
            realloc = _num(fields.get("reallocated")) or 0
            uncorr = _num(fields.get("uncorrectable")) or 0
            crc = _num(fields.get("crc")) or 0
            temp = _num(fields.get("hot"))
            hours = _num(fields.get("hours"))
            if enabled("GH.SMART.HEALTH") and smart == 0:
                findings.append(
                    _finding(
                        ruleId="GH.SMART.HEALTH",
                        resourceId=f"disk:{host}:{name}",
                        title=f"{name} SMART health failed",
                        category="reliability",
                        severity="P1",
                        confidence="Confirmed",
                        state="Active",
                        host=host,
                        evidence=["SMART overall health did not pass"],
                        runbook="RB.SMART.HEALTH",
                        recovery="SMART overall health passes on a fresh collection.",
                        queue="Act now",
                    )
                )
            if enabled("GH.SMART.MEDIA") and (pending or realloc or uncorr):
                findings.append(
                    _finding(
                        ruleId="GH.SMART.MEDIA",
                        resourceId=f"disk:{host}:{name}",
                        title=f"{name} media error counters present",
                        category="reliability",
                        severity="P2",
                        confidence="High",
                        state="Active",
                        host=host,
                        evidence=[
                            f"Pending {pending:.0f}",
                            f"Reallocated {realloc:.0f}",
                            f"Uncorrectable {uncorr:.0f}",
                        ],
                        runbook="RB.SMART.HEALTH",
                        recovery="Media counters remain stable and SMART health passes.",
                        queue="Act now",
                    )
                )
            if enabled("GH.SMART.CRC") and crc > 0:
                findings.append(
                    _finding(
                        ruleId="GH.SMART.CRC",
                        resourceId=f"disk:{host}:{name}",
                        title=f"{name} SATA CRC errors",
                        category="reliability",
                        severity="P3",
                        confidence="Confirmed",
                        state="Active",
                        host=host,
                        evidence=[
                            f"UDMA CRC counter {crc:.0f}",
                            "CRC errors indicate a transport problem, not proven media failure.",
                        ],
                        probableCauses=["SATA cable, backplane or connector errors"],
                        alternatives=["Historical counter that is no longer increasing"],
                        runbook="RB.SMART.CRC",
                        recovery="CRC counter remains stable and the operator inspects the path.",
                        queue="Schedule maintenance",
                    )
                )
            if enabled("GH.SMART.TEMP") and temp is not None and temp >= policy["smart"]["temperatureWarning"]:
                findings.append(
                    _finding(
                        ruleId="GH.SMART.TEMP",
                        resourceId=f"disk:{host}:{name}",
                        title=f"{name} temperature {temp:.0f} C",
                        category="environmental",
                        severity="P2" if temp >= policy["smart"]["temperatureCritical"] else "P3",
                        confidence="High",
                        state="Active",
                        host=host,
                        evidence=[f"Disk temperature {temp:.0f} C"],
                        runbook="RB.DISK.TEMP",
                        recovery="Temperature falls below the warning threshold.",
                        queue="Investigate today",
                    )
                )
            if enabled("GH.SMART.AGE") and hours is not None and hours >= policy["smart"]["powerOnHoursAdvisory"]:
                findings.append(
                    _finding(
                        ruleId="GH.SMART.AGE",
                        resourceId=f"disk:{host}:{name}",
                        title=f"{name} aging disk",
                        category="maintenance",
                        severity="P4",
                        confidence="High",
                        state="Active",
                        host=host,
                        evidence=[
                            f"Power-on hours {hours:.0f}",
                            "Age alone does not mean the disk has failed.",
                        ],
                        runbook="RB.SMART.HEALTH",
                        recovery="Replacement planning is recorded; health remains independently evaluated.",
                        queue="Schedule maintenance",
                    )
                )
        if kind in ("Mount", "Filesystem") and row.get("job") == "node-exporter":
            size, free = _num(fields.get("size")), _num(fields.get("available"))
            if name == "/" or (kind == "Mount" and name and not str(name).startswith("/snap")):
                if enabled("GH.CAP.FS") and name == "/":
                    findings.append(
                        _hold_capacity(
                            _capacity_finding(
                                "GH.CAP.FS",
                                f"filesystem:{host}:{name}",
                                f"{host} {name}",
                                host,
                                "filesystem",
                                size,
                                free,
                                policy,
                            ),
                            prior("GH.CAP.FS", f"filesystem:{host}:{name}"),
                        )
                    )
            if fields.get("readonly") == 1 and enabled("GH.HOST.READONLY"):
                findings.append(
                    _finding(
                        ruleId="GH.HOST.READONLY",
                        resourceId=f"filesystem:{host}:{name}",
                        title=f"{host} {name} read-only",
                        category="reliability",
                        severity="P2",
                        confidence="Confirmed",
                        state="Active",
                        host=host,
                        evidence=["Filesystem readonly flag is 1"],
                        runbook="RB.FS.READONLY",
                        recovery="Filesystem is writable.",
                        queue="Act now",
                    )
                )
    nas = roles.get("nas")
    nas_target = targets.get((nas, "qnap"))
    if enabled("GH.QNAP.COVERAGE") and nas_target and nas_target.get("state") == "up":
        missing = [name for name, present in qnap_health.items() if not present]
        if missing:
            findings.append(
                _finding(
                    ruleId="GH.QNAP.COVERAGE",
                    resourceId=f"appliance:{nas}",
                    title=f"{nas} RAID and disk telemetry unavailable",
                    category="coverage",
                    severity="P4",
                    confidence="Confirmed",
                    state="Active",
                    host=nas,
                    evidence=[
                        "SNMP scrape is up",
                        f"Missing vendor tables: {', '.join(missing)}",
                        "Successful SNMP collection does not establish healthy RAID.",
                    ],
                    actions=["Inspect the appliance MIB and SNMP helper output."],
                    runbook="RB.QNAP.COVERAGE",
                    recovery="Pool, RAID and disk tables return measurements.",
                    queue="Improve monitoring coverage",
                )
            )

    storage = roles.get("storage")
    writer = _num((stats.get("storage") or {}).get("storageAt"))
    kiosk = _num((stats.get("storage") or {}).get("kioskAt"))
    if enabled("GH.MON.WRITER") and writer and kiosk and now - writer > policy["freshness"]["collectorSeconds"] and now - kiosk <= policy["freshness"]["collectorSeconds"]:
        findings.append(
            _finding(
                ruleId="GH.MON.WRITER",
                resourceId=f"collector:{storage}:storage-writer",
                title=f"{storage} legacy storage writer stale",
                category="monitoring",
                severity="P4",
                confidence="Confirmed",
                state="Active",
                host=storage,
                evidence=[
                    f"Legacy writer age {now - writer:.0f}s",
                    f"Dedicated ZFS collector age {now - kiosk:.0f}s",
                    "The dedicated collector remains the freshness source for pool measurements.",
                ],
                runbook="RB.STORAGE.COLLECTOR",
                recovery="Legacy writer timestamp advances or the writer is retired from policy.",
                queue="Improve monitoring coverage",
            )
        )

    home = stats.get("home") or {}
    available = _num(home.get("available"))
    entities = _num(home.get("entities"))
    ha = targets.get((roles.get("automation"), "homeassistant"))
    if enabled("GH.IOT.ENTITY") and ha and ha.get("state") == "up" and available is not None and entities:
        missing = entities - available
        if missing > 0:
            findings.append(
                _finding(
                    ruleId="GH.IOT.ENTITY",
                    resourceId=f"service:{roles.get('automation')}:homeassistant",
                    title="Home Assistant entities unavailable",
                    category="availability",
                    severity="P3",
                    confidence="High",
                    state="Active",
                    host=roles.get("automation"),
                    evidence=[f"{available:.0f} available of {entities:.0f} entities"],
                    runbook="RB.SERVICE.UNAVAILABLE",
                    recovery="Unavailable entity count returns to zero.",
                    queue="Investigate today",
                )
            )

    ai = roles.get("ai")
    if enabled("GH.AI.COVERAGE") and ai:
        findings.append(
            _finding(
                ruleId="GH.AI.COVERAGE",
                resourceId=f"service:{ai}:inference",
                title=f"{ai} inference telemetry unavailable",
                category="coverage",
                severity="P4",
                confidence="Confirmed",
                state="Active",
                host=ai,
                evidence=["Only host metrics are collected for the AI role."],
                runbook="RB.MONITOR.COVERAGE",
                recovery="Inference service metrics are collected.",
                queue="Improve monitoring coverage",
            )
        )

    return [row for row in findings if row.get("ruleId") not in disabled]
