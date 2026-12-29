"""Capacity-weighted fleet CPU and memory aggregation.

Primary CPU utilization is non-idle logical CPU time divided by eligible
observed logical CPU capacity. Host percentages are never averaged.

Primary memory utilization is estimated used usable memory divided by
eligible observed usable memory. Swap is excluded from RAM capacity.
"""

from __future__ import annotations

import math
import time

SCHEMA = "gamehendge.compute.v1"
CPU_WINDOW = "2m"
CPU_DEFINITION = (
    "Non-idle logical CPU time / eligible observed logical CPU capacity. "
    "Non-idle = 1 - idle. I/O wait and steal are occupied capacity and are "
    "also reported separately. Active execution = non-idle - iowait - steal. "
    "Guest time is already included in user/nice and is not added again."
)
MEMORY_DEFINITION = (
    "Estimated used memory = MemTotal - MemAvailable. "
    "Fleet utilization = sum(used) / sum(MemTotal) over hosts with matching "
    "fresh total and availability observations. Swap is not physical RAM."
)
NAS_UNSUPPORTED = (
    "QNAP/SNMP memory and CPU semantics are not mixed with Linux node-exporter "
    "definitions without separate validation."
)
COVERAGE_NOTE = (
    "COMPLETE means every commissioned participating Linux node-exporter host "
    "has fresh CPU or memory observations. It is observed-cohort coverage, not "
    "complete physical Gamehendge inventory coverage. Offline, unmonitored, NAS, "
    "and unenrolled hosts are not treated as zero demand."
)


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _finite_nonneg(value):
    number = _num(value)
    if number is None or number < 0:
        return None
    return number


def _rate_ok(value):
    number = _num(value)
    if number is None or number < -0.001 or number > 1.05:
        return None
    return min(1.0, max(0.0, number))


def _pct_to_rate(value):
    number = _num(value)
    if number is None:
        return None
    return _rate_ok(number / 100.0)


def _node_targets(snapshot):
    found = {}
    duplicates = set()
    for target in snapshot.get("targets") or []:
        if target.get("job") != "node-exporter":
            continue
        host = target.get("host")
        if not host:
            continue
        if host in found:
            duplicates.add(host)
        found[host] = target
    return found, duplicates


def _expected_hosts(snapshot, policy):
    names = []
    for target in snapshot.get("targets") or []:
        host = target.get("host")
        if host and host not in names:
            names.append(host)
    for host in (snapshot.get("roles") or {}).values():
        if host and host not in names:
            names.append(host)
    expected_offline = set(policy.get("expectedOffline") or [])
    return names, expected_offline


def _inventory_memory_bytes(receipt):
    total = _finite_nonneg(receipt.get("memTotalBytes"))
    if total:
        return total
    kib = _finite_nonneg(receipt.get("memTotalKib"))
    if kib:
        return kib * 1024.0
    return None


def _inventory_capacity(inventory):
    known_cpus = {}
    known_memory = {}
    conflicts = []
    for receipt in list((inventory or {}).get("receipts") or []) + list(
        (inventory or {}).get("staleReceipts") or []
    ):
        host = None
        resource = str(receipt.get("resourceId") or "")
        if resource.startswith("host:"):
            host = resource.split(":", 1)[1]
        host = host or receipt.get("observedHost") or receipt.get("host")
        cpus = _num(receipt.get("cpuCount") or receipt.get("logicalCpus"))
        memory = _inventory_memory_bytes(receipt)
        if host and cpus and cpus > 0:
            previous = known_cpus.get(host)
            if previous and previous["cpus"] != cpus:
                conflicts.append(
                    {
                        "host": host,
                        "sources": {
                            "previous": previous,
                            "receipt": {
                                "cpus": cpus,
                                "freshness": receipt.get("freshness") or "current",
                                "receiptId": receipt.get("receiptId"),
                            },
                        },
                        "note": "BUTTER inventory CPU count conflict preserved.",
                    }
                )
            known_cpus[host] = {
                "cpus": cpus,
                "freshness": receipt.get("freshness") or "current",
                "receiptId": receipt.get("receiptId"),
                "architecture": receipt.get("architecture"),
            }
        if host and memory:
            previous_mem = known_memory.get(host)
            if previous_mem and abs(previous_mem["bytes"] - memory) > 1024:
                conflicts.append(
                    {
                        "host": host,
                        "sources": {
                            "previous": previous_mem,
                            "receipt": {
                                "bytes": memory,
                                "freshness": receipt.get("freshness") or "current",
                                "receiptId": receipt.get("receiptId"),
                            },
                        },
                        "note": "BUTTER inventory memory conflict preserved.",
                    }
                )
            known_memory[host] = {
                "bytes": memory,
                "freshness": receipt.get("freshness") or "current",
                "receiptId": receipt.get("receiptId"),
            }
    for conflict in (inventory or {}).get("conflicts") or []:
        conflicts.append(conflict)
    return known_cpus, known_memory, conflicts


def _host_cpu(stats):
    cpus = _finite_nonneg(stats.get("cpus"))
    idle = _rate_ok(stats.get("cpuIdle"))
    if idle is None:
        idle = _pct_to_rate(None if stats.get("cpu") is None else 100.0 - float(stats.get("cpu")))
        if idle is None and _num(stats.get("cpu")) is not None:
            busy = _pct_to_rate(stats.get("cpu"))
            idle = None if busy is None else 1.0 - busy
    iowait = _rate_ok(stats.get("cpuIowait"))
    if iowait is None:
        iowait = _pct_to_rate(stats.get("iowait"))
    steal = _rate_ok(stats.get("cpuSteal"))
    if steal is None:
        steal = _pct_to_rate(stats.get("steal"))
    if cpus is None or cpus <= 0 or idle is None:
        return None
    non_idle = 1.0 - idle
    active = non_idle
    if iowait is not None:
        active -= iowait
    if steal is not None:
        active -= steal
    active = max(0.0, active)
    return {
        "logicalCpus": cpus,
        "idleRate": idle,
        "nonIdleRate": non_idle,
        "iowaitRate": iowait,
        "stealRate": steal,
        "activeRate": active,
        "busyEquivalents": non_idle * cpus,
        "idleEquivalents": idle * cpus,
        "iowaitEquivalents": None if iowait is None else iowait * cpus,
        "stealEquivalents": None if steal is None else steal * cpus,
        "activeEquivalents": active * cpus,
        "utilizationPct": non_idle * 100.0,
    }


def _host_memory(stats):
    total = _finite_nonneg(stats.get("memTotal"))
    available = _finite_nonneg(stats.get("memAvailable"))
    if total is None or available is None:
        ram_pct = _num(stats.get("ram"))
        if ram_pct is None:
            return None
        return None
    if total <= 0 or available > total + 1:
        return {"invalid": True, "totalBytes": total, "availableBytes": available}
    used = total - available
    swap_total = _finite_nonneg(stats.get("swapTotal"))
    swap_free = _finite_nonneg(stats.get("swapFree"))
    swap_used = None
    if swap_total is not None and swap_free is not None and swap_free <= swap_total + 1:
        swap_used = max(0.0, swap_total - swap_free)
    return {
        "totalBytes": total,
        "availableBytes": available,
        "usedBytes": used,
        "utilizationPct": 100.0 * used / total,
        "swapTotalBytes": swap_total,
        "swapUsedBytes": swap_used,
        "pgmajfaultRate": _num(stats.get("pgmajfault")),
        "pswpinRate": _num(stats.get("pswpin")),
        "pswpoutRate": _num(stats.get("pswpout")),
        "pressureWaiting": _num(stats.get("memoryPressure")),
    }


def _target_state(target, now):
    if not target:
        return None
    state = target.get("state")
    stamp = _num(target.get("stamp"))
    interval = _num(target.get("interval")) or 15.0
    if state == "up" and stamp is not None and now is not None:
        age = now - stamp
        if not -30 <= age <= 2 * interval + 30:
            return "stale"
    return state


def _exclusion(host, target, desired, source_down, nas_host, duplicate, now=None):
    if host == nas_host:
        return "unsupported-nas-metrics", NAS_UNSUPPORTED
    if duplicate:
        return "duplicate-exporter", "Multiple node-exporter targets share this host label."
    if desired == "intentionally-offline":
        return "intentionally-offline", "Operator policy marks this host intentionally offline."
    if source_down:
        return "prometheus-unavailable", "Prometheus is unavailable. Last-known values are not live demand."
    if not target:
        return "unmonitored", "No node-exporter target is configured."
    state = _target_state(target, now)
    if state == "down":
        return "offline", "Node exporter reports the host down."
    if state in ("stale", "missing", "ambiguous"):
        return state, f"Collector state is {state}."
    if state != "up":
        return "unmonitored", f"Collector state is {state or 'unknown'}."
    return None, None


def _coverage_state(eligible, expected, observed_capacity, known_capacity):
    if eligible <= 0 or not observed_capacity:
        return "UNKNOWN"
    if expected and eligible < expected:
        return "PARTIAL"
    if known_capacity and observed_capacity + 1e-9 < known_capacity:
        return "PARTIAL"
    return "COMPLETE"


def _display_pct(value, state):
    if state == "UNKNOWN" or value is None:
        return None
    if state == "PARTIAL":
        return round(value, 0)
    return round(value, 1)


def aggregate(snapshot, policy=None, fleet=None, inventory=None, thermal=None, now=None):
    policy = policy or {}
    now = now if now is not None else snapshot.get("at") or time.time()
    source_down = bool(
        snapshot.get("sourceFailure") == "prometheus"
        or snapshot.get("degraded")
        or "targets" in (snapshot.get("errors") or [])
        or "compute" in (snapshot.get("errors") or [])
    )
    roles = snapshot.get("roles") or {}
    nas_host = roles.get("nas")
    expected_names, expected_offline = _expected_hosts(snapshot, policy)
    node_targets, duplicates = _node_targets(snapshot)
    known_cpus, known_memory, inventory_conflicts = _inventory_capacity(inventory)
    fleet_hosts = {
        row.get("host"): row for row in ((fleet or {}).get("hosts") or []) if row.get("host")
    }
    thermal_hosts = {
        row.get("host"): row for row in ((thermal or {}).get("hosts") or []) if row.get("host")
    }

    hosts = []
    cpu_eligible = []
    mem_eligible = []
    excluded = []
    participating = []

    for host in expected_names:
        stats = (snapshot.get("stats") or {}).get(host) or {}
        target = node_targets.get(host)
        fleet_row = fleet_hosts.get(host) or {}
        desired = fleet_row.get("desiredState") or (
            "intentionally-offline" if host in expected_offline else "in-service"
        )
        reason, note = _exclusion(
            host, target, desired, source_down, nas_host, host in duplicates, now
        )
        cpu = None if reason else _host_cpu(stats)
        memory = None if reason else _host_memory(stats)
        inventory_cpu = known_cpus.get(host)
        inventory_mem = known_memory.get(host)
        if inventory_cpu and cpu and abs(inventory_cpu["cpus"] - cpu["logicalCpus"]) > 0.1:
            inventory_conflicts.append(
                {
                    "host": host,
                    "sources": {
                        "prometheusLogicalCpus": cpu["logicalCpus"],
                        "butter": inventory_cpu,
                    },
                    "note": "Prometheus observed logical CPUs conflict with BUTTER inventory.",
                }
            )
        if (
            inventory_mem
            and memory
            and not memory.get("invalid")
            and abs(inventory_mem["bytes"] - memory["totalBytes"]) > 1024 * 1024
        ):
            inventory_conflicts.append(
                {
                    "host": host,
                    "sources": {
                        "prometheusMemTotalBytes": memory["totalBytes"],
                        "butter": inventory_mem,
                    },
                    "note": "Prometheus observed usable memory conflicts with BUTTER inventory.",
                }
            )
        stamp = None if not target else _num(target.get("stamp"))
        age = None if stamp is None else max(0.0, now - stamp)
        participating_host = bool(target) and host not in expected_offline and host != nas_host
        row = {
            "host": host,
            "desiredState": desired,
            "participating": participating_host,
            "monitored": bool(target),
            "collectorState": None if not target else _target_state(target, now),
            "metricAgeSeconds": age,
            "metricFreshness": (
                "unmonitored"
                if not target
                else "unavailable"
                if source_down
                else _target_state(target, now) or "unknown"
            ),
            "exclusionReason": reason,
            "exclusionNote": note,
            "cpu": cpu,
            "memory": None if memory and memory.get("invalid") else memory,
            "memoryInvalid": bool(memory and memory.get("invalid")),
            "inventoryLogicalCpus": None if not inventory_cpu else inventory_cpu.get("cpus"),
            "inventoryMemoryBytes": None if not inventory_mem else inventory_mem.get("bytes"),
            "inventoryFreshness": None
            if not inventory_cpu and not inventory_mem
            else (inventory_cpu or inventory_mem).get("freshness"),
            "architecture": None if not inventory_cpu else inventory_cpu.get("architecture"),
            "thermalC": (thermal_hosts.get(host) or {}).get("currentC"),
            "throttleEvents1h": (thermal_hosts.get(host) or {}).get("throttleEvents1h"),
        }
        if host in node_targets and host not in expected_offline and host != nas_host:
            participating.append(host)
        if reason:
            excluded.append({"host": host, "reason": reason, "note": note})
        elif cpu:
            cpu_eligible.append(row)
        elif host != nas_host:
            excluded.append(
                {
                    "host": host,
                    "reason": "cpu-unavailable",
                    "note": "Fresh logical CPU count and idle observations are required.",
                }
            )
        if not reason and memory and not memory.get("invalid"):
            mem_eligible.append(row)
        elif not reason and host != nas_host:
            excluded.append(
                {
                    "host": host,
                    "reason": "memory-unavailable" if not (memory and memory.get("invalid")) else "memory-invalid",
                    "note": "Matching fresh MemTotal and MemAvailable are required.",
                }
            )
        hosts.append(row)

    cpu_busy = sum(row["cpu"]["busyEquivalents"] for row in cpu_eligible)
    cpu_observed = sum(row["cpu"]["logicalCpus"] for row in cpu_eligible)
    cpu_idle = sum(row["cpu"]["idleEquivalents"] for row in cpu_eligible)
    cpu_iowait_vals = [row["cpu"]["iowaitEquivalents"] for row in cpu_eligible]
    cpu_steal_vals = [row["cpu"]["stealEquivalents"] for row in cpu_eligible]
    cpu_active = sum(row["cpu"]["activeEquivalents"] for row in cpu_eligible)
    cpu_iowait = None if any(v is None for v in cpu_iowait_vals) else sum(cpu_iowait_vals)
    cpu_steal = None if any(v is None for v in cpu_steal_vals) else sum(cpu_steal_vals)
    cpu_util = None if cpu_observed <= 0 else 100.0 * cpu_busy / cpu_observed

    known_cpu_values = []
    unknown_cpu_hosts = []
    inventory_cpu_hosts = []
    for host in participating:
        inv = known_cpus.get(host)
        if inv:
            known_cpu_values.append(inv["cpus"])
            inventory_cpu_hosts.append(host)
        else:
            unknown_cpu_hosts.append(host)
    known_cpu_capacity = sum(known_cpu_values) if known_cpu_values else None
    cpu_missing = None
    if known_cpu_capacity is not None and not unknown_cpu_hosts:
        cpu_missing = max(0.0, known_cpu_capacity - cpu_observed)
    cpu_state = _coverage_state(
        len(cpu_eligible),
        len([h for h in participating if h in node_targets or True]),
        cpu_observed,
        known_cpu_capacity,
    )
    expected_cpu_hosts = [
        host
        for host in node_targets
        if host not in expected_offline and host != nas_host
    ]
    if len(cpu_eligible) == 0:
        cpu_state = "UNKNOWN"
    elif len(cpu_eligible) < len(expected_cpu_hosts):
        cpu_state = "PARTIAL"

    mem_used = sum(row["memory"]["usedBytes"] for row in mem_eligible)
    mem_total = sum(row["memory"]["totalBytes"] for row in mem_eligible)
    mem_avail = sum(row["memory"]["availableBytes"] for row in mem_eligible)
    mem_util = None if mem_total <= 0 else 100.0 * mem_used / mem_total
    expected_mem_hosts = list(expected_cpu_hosts)
    known_mem_values = []
    unknown_mem_hosts = []
    inventory_mem_hosts = []
    for host in participating:
        inv = known_memory.get(host)
        if inv:
            known_mem_values.append(inv["bytes"])
            inventory_mem_hosts.append(host)
        else:
            unknown_mem_hosts.append(host)
    known_mem_capacity = sum(known_mem_values) if known_mem_values else None
    mem_missing = None
    if known_mem_capacity is not None and not unknown_mem_hosts:
        mem_missing = max(0.0, known_mem_capacity - mem_total)
    mem_state = "UNKNOWN" if not mem_eligible or mem_total <= 0 else (
        "PARTIAL" if len(mem_eligible) < len(expected_mem_hosts) else "COMPLETE"
    )
    if mem_state == "COMPLETE" and known_mem_capacity and mem_total + 1e-9 < known_mem_capacity:
        mem_state = "PARTIAL"

    def _host_cpu_share(row):
        if not row.get("cpu") or cpu_busy <= 0:
            return None
        return 100.0 * row["cpu"]["busyEquivalents"] / cpu_busy

    def _host_mem_share(row):
        if not row.get("memory") or mem_used <= 0:
            return None
        return 100.0 * row["memory"]["usedBytes"] / mem_used

    distribution = []
    for row in hosts:
        cpu = row.get("cpu")
        memory = row.get("memory")
        distribution.append(
            {
                "host": row["host"],
                "cpuUtilizationPct": None if not cpu else cpu["utilizationPct"],
                "busyEquivalents": None if not cpu else cpu["busyEquivalents"],
                "logicalCpus": None if not cpu else cpu["logicalCpus"],
                "cpuContributionPct": _host_cpu_share(row),
                "cpuHeadroom": None if not cpu else cpu["idleEquivalents"],
                "memoryUtilizationPct": None if not memory else memory["utilizationPct"],
                "usedBytes": None if not memory else memory["usedBytes"],
                "totalBytes": None if not memory else memory["totalBytes"],
                "availableBytes": None if not memory else memory["availableBytes"],
                "memoryContributionPct": _host_mem_share(row),
                "exclusionReason": row.get("exclusionReason"),
                "thermalC": row.get("thermalC"),
                "throttleEvents1h": row.get("throttleEvents1h"),
                "metricAgeSeconds": row.get("metricAgeSeconds"),
                "metricFreshness": row.get("metricFreshness"),
                "participating": row.get("participating"),
                "monitored": row.get("monitored"),
            }
        )

    findings = _findings(cpu_eligible, mem_eligible, cpu_util, mem_util, thermal_hosts, cpu_iowait)
    if unknown_cpu_hosts or unknown_mem_hosts:
        findings.append(
            {
                "id": "compute.inventory.incomplete",
                "severity": "info",
                "title": "Installed inventory receipts do not cover the observed cohort",
                "detail": "Observed Prometheus capacity is not installed inventory. Missing receipts are not zero demand.",
            }
        )
    constraints = _host_constraints(hosts, thermal_hosts, snapshot, nas_host)
    findings.extend(_constraint_findings(constraints))
    findings.sort(key=lambda row: {"warn": 0, "unknown": 1, "info": 2, "ok": 3}.get(row.get("severity"), 4))
    recommendations = _placement(cpu_eligible, mem_eligible, thermal_hosts)

    return {
        "schema": SCHEMA,
        "calculatedAt": now,
        "observationWindow": CPU_WINDOW,
        "source": "prometheus-unavailable" if source_down else "prometheus-node-exporter",
        "cpuDefinition": CPU_DEFINITION,
        "memoryDefinition": MEMORY_DEFINITION,
        "cpu": {
            "state": cpu_state,
            "utilizationPct": cpu_util,
            "displayPct": _display_pct(cpu_util, cpu_state),
            "busyEquivalents": None if cpu_state == "UNKNOWN" else cpu_busy,
            "idleEquivalents": None if cpu_state == "UNKNOWN" else cpu_idle,
            "activeEquivalents": None if cpu_state == "UNKNOWN" else cpu_active,
            "iowaitEquivalents": None if cpu_state == "UNKNOWN" else cpu_iowait,
            "stealEquivalents": None if cpu_state == "UNKNOWN" else cpu_steal,
            "observedLogicalCpus": None if cpu_state == "UNKNOWN" else cpu_observed,
            "headroomEquivalents": None if cpu_state == "UNKNOWN" else cpu_idle,
            "eligibleHosts": len(cpu_eligible),
            "expectedHosts": len(expected_cpu_hosts),
            "knownInventoryLogicalCpus": known_cpu_capacity,
            "unknownCapacityHosts": unknown_cpu_hosts,
            "missingLogicalCpus": cpu_missing,
            "capacityCoveragePct": None
            if unknown_cpu_hosts or not known_cpu_capacity
            else 100.0 * cpu_observed / known_cpu_capacity,
            "hostCoverage": f"{len(cpu_eligible)}/{len(expected_cpu_hosts)}",
            "inventoryHostCoverage": f"{len(inventory_cpu_hosts)}/{len(participating)}",
            "coverageScope": "observed-commissioned-linux-cohort",
            "coverageNote": COVERAGE_NOTE,
        },
        "memory": {
            "state": mem_state,
            "utilizationPct": mem_util,
            "displayPct": _display_pct(mem_util, mem_state),
            "usedBytes": None if mem_state == "UNKNOWN" else mem_used,
            "availableBytes": None if mem_state == "UNKNOWN" else mem_avail,
            "observedTotalBytes": None if mem_state == "UNKNOWN" else mem_total,
            "headroomBytes": None if mem_state == "UNKNOWN" else mem_avail,
            "eligibleHosts": len(mem_eligible),
            "expectedHosts": len(expected_mem_hosts),
            "knownInventoryBytes": known_mem_capacity,
            "unknownCapacityHosts": unknown_mem_hosts,
            "missingBytes": mem_missing,
            "capacityCoveragePct": None
            if unknown_mem_hosts or not known_mem_capacity
            else 100.0 * mem_total / known_mem_capacity,
            "hostCoverage": f"{len(mem_eligible)}/{len(expected_mem_hosts)}",
            "inventoryHostCoverage": f"{len(inventory_mem_hosts)}/{len(participating)}",
            "coverageScope": "observed-commissioned-linux-cohort",
            "coverageNote": COVERAGE_NOTE,
            "swapUsedBytes": _sum_optional(row["memory"].get("swapUsedBytes") for row in mem_eligible),
            "swapTotalBytes": _sum_optional(row["memory"].get("swapTotalBytes") for row in mem_eligible),
        },
        "hosts": hosts,
        "distribution": distribution,
        "excluded": excluded,
        "participatingHosts": participating,
        "expectedHosts": expected_names,
        "coverageScope": "observed-commissioned-linux-cohort",
        "coverageNote": COVERAGE_NOTE,
        "capacityLayers": {
            "installedInventoryHosts": sorted(set(inventory_cpu_hosts) | set(inventory_mem_hosts)),
            "installedInventoryLogicalCpus": known_cpu_capacity,
            "installedInventoryBytes": known_mem_capacity,
            "commissionedHosts": list(expected_names),
            "monitoredLinuxHosts": [
                host for host in expected_names if host in node_targets
            ],
            "observedLinuxHosts": [row["host"] for row in cpu_eligible],
            "observedLogicalCpus": None if cpu_state == "UNKNOWN" else cpu_observed,
            "observedUsableBytes": None if mem_state == "UNKNOWN" else mem_total,
            "unmonitoredHosts": [
                row["host"] for row in hosts if row.get("exclusionReason") == "unmonitored"
            ],
            "unsupportedHosts": [
                row["host"] for row in hosts if row.get("exclusionReason") == "unsupported-nas-metrics"
            ],
            "note": (
                "Installed, commissioned, monitored, and currently observed capacity "
                "remain separate. Unenrolled hosts are outside this console inventory."
            ),
        },
        "topConsumers": {
            "cpu": [
                {
                    "host": row["host"],
                    "busyEquivalents": row["cpu"]["busyEquivalents"],
                    "utilizationPct": row["cpu"]["utilizationPct"],
                }
                for row in sorted(cpu_eligible, key=lambda item: item["cpu"]["busyEquivalents"], reverse=True)[:3]
            ],
            "memory": [
                {
                    "host": row["host"],
                    "usedBytes": row["memory"]["usedBytes"],
                    "utilizationPct": row["memory"]["utilizationPct"],
                }
                for row in sorted(mem_eligible, key=lambda item: item["memory"]["usedBytes"], reverse=True)[:3]
            ],
        },
        "inventoryConflicts": inventory_conflicts,
        "unsupported": [
            {"host": nas_host, "reason": "unsupported-nas-metrics", "note": NAS_UNSUPPORTED}
        ]
        if nas_host
        else [],
        "findings": findings,
        "constraints": constraints,
        "recommendations": recommendations,
        "history": snapshot.get("computeHistory")
        or {"available": False, "note": "Capacity history is shown only when Prometheus range series exist."},
        "accelerators": {
            "note": "Hailo, GPU, and future AI accelerators are separate capability categories and are not logical CPUs.",
            "piAiHailo": "unmonitored",
        },
        "partial": cpu_state == "PARTIAL" or mem_state == "PARTIAL",
        "unknown": cpu_state == "UNKNOWN" and mem_state == "UNKNOWN",
    }


def _sum_optional(values):
    found = [value for value in values if value is not None]
    return sum(found) if found else None


def _findings(cpu_eligible, mem_eligible, cpu_util, mem_util, thermal_hosts, cpu_iowait):
    findings = []
    if cpu_util is None:
        findings.append(
            {
                "id": "compute.cpu.unknown",
                "severity": "unknown",
                "title": "Fleet CPU utilization is unknown",
                "detail": "No eligible fresh CPU observations are available. Missing demand is not treated as zero.",
            }
        )
    elif cpu_util >= 80:
        findings.append(
            {
                "id": "compute.cpu.constrained",
                "severity": "warn",
                "title": "Observed fleet CPU capacity is constrained",
                "detail": f"Capacity-weighted non-idle utilization is {cpu_util:.1f}%.",
            }
        )
    else:
        findings.append(
            {
                "id": "compute.cpu.headroom",
                "severity": "ok",
                "title": "Observed fleet CPU capacity is not constrained",
                "detail": f"Capacity-weighted non-idle utilization is {cpu_util:.1f}%. Individual hosts may still be unhealthy.",
            }
        )
    if mem_util is None:
        findings.append(
            {
                "id": "compute.memory.unknown",
                "severity": "unknown",
                "title": "Fleet memory utilization is unknown",
                "detail": "No eligible fresh MemTotal/MemAvailable pairs are available.",
            }
        )
    elif mem_util >= 85:
        findings.append(
            {
                "id": "compute.memory.constrained",
                "severity": "warn",
                "title": "Observed fleet memory capacity is constrained",
                "detail": f"Capacity-weighted estimated used memory is {mem_util:.1f}%.",
            }
        )
    overloaded = [
        row["host"]
        for row in cpu_eligible
        if row["cpu"]["utilizationPct"] >= 90
    ] + [
        row["host"]
        for row in mem_eligible
        if row["memory"]["utilizationPct"] >= 90
    ]
    if overloaded:
        findings.append(
            {
                "id": "compute.host.saturated",
                "severity": "warn",
                "title": "Individual host saturation is present",
                "detail": "Fleet headroom does not clear host-level saturation: "
                + ", ".join(dict.fromkeys(overloaded)),
            }
        )
    headroom = [
        row["host"]
        for row in cpu_eligible
        if row["cpu"]["utilizationPct"] <= 25 and row["cpu"]["idleEquivalents"] >= 1
    ]
    if headroom:
        findings.append(
            {
                "id": "compute.host.headroom",
                "severity": "ok",
                "title": "Some hosts have local CPU headroom",
                "detail": ", ".join(headroom)
                + ". Spare capacity is not a shared pool across machines.",
            }
        )
    if cpu_eligible and cpu_util is not None:
        top = max(cpu_eligible, key=lambda row: row["cpu"]["busyEquivalents"])
        busy = sum(row["cpu"]["busyEquivalents"] for row in cpu_eligible)
        if busy > 0 and top["cpu"]["busyEquivalents"] / busy >= 0.5:
            findings.append(
                {
                    "id": "compute.cpu.concentrated",
                    "severity": "info",
                    "title": "CPU demand is concentrated on one host",
                    "detail": f"{top['host']} contributes {100.0 * top['cpu']['busyEquivalents'] / busy:.0f}% of observed busy CPU equivalents.",
                }
            )
    for host, thermal in thermal_hosts.items():
        throttle = _num(thermal.get("throttleEvents1h"))
        if throttle and throttle > 0:
            findings.append(
                {
                    "id": f"compute.thermal.{host}",
                    "severity": "warn",
                    "title": f"{host} has thermal throttling evidence",
                    "detail": "Fleet CPU headroom does not imply this host is thermally healthy.",
                }
            )
    if cpu_iowait is not None and cpu_eligible:
        observed = sum(row["cpu"]["logicalCpus"] for row in cpu_eligible)
        if observed and (cpu_iowait / observed) >= 0.10:
            findings.append(
                {
                    "id": "compute.cpu.iowait",
                    "severity": "warn",
                    "title": "I/O wait is a material share of observed CPU time",
                    "detail": "Storage or filesystem delay may be reducing practical CPU progress.",
                }
            )
    paging = [
        row["host"]
        for row in mem_eligible
        if (row["memory"].get("pswpoutRate") or 0) > 1 or (row["memory"].get("pgmajfaultRate") or 0) > 10
    ]
    if paging:
        findings.append(
            {
                "id": "compute.memory.pressure",
                "severity": "warn",
                "title": "Paging activity accompanies memory occupancy",
                "detail": ", ".join(paging),
            }
        )
    elif mem_eligible:
        findings.append(
            {
                "id": "compute.memory.occupancy",
                "severity": "ok",
                "title": "Memory occupancy is not currently accompanied by high paging",
                "detail": "Estimated used memory is occupancy, not proof of pressure.",
            }
        )
    findings.sort(key=lambda row: {"warn": 0, "unknown": 1, "info": 2, "ok": 3}.get(row.get("severity"), 4))
    return findings


def _host_constraints(hosts, thermal_hosts, snapshot, nas_host):
    stores = snapshot.get("stores") or []
    constraints = []
    for row in hosts:
        host = row.get("host")
        items = []
        thermal = thermal_hosts.get(host) or {}
        throttle = _num(thermal.get("throttleEvents1h"))
        current = _num(thermal.get("currentC"))
        if throttle and throttle > 0:
            items.append(
                {
                    "kind": "thermal",
                    "detail": f"{host} throttle events last hour {throttle:.0f}. Fleet CPU headroom does not clear this.",
                }
            )
        if current is not None and current >= 80:
            items.append(
                {
                    "kind": "thermal",
                    "detail": f"{host} current package temperature {current:.0f} C.",
                }
            )
        cpu = row.get("cpu") or {}
        cpu_util = _num(cpu.get("utilizationPct"))
        if cpu_util is not None and cpu_util >= 80:
            items.append({"kind": "cpu", "detail": f"{host} CPU utilization {cpu_util:.0f}%."})
        memory = row.get("memory") or {}
        mem_util = _num(memory.get("utilizationPct"))
        if mem_util is not None and mem_util >= 75:
            items.append(
                {
                    "kind": "memory",
                    "detail": f"{host} estimated memory occupancy {mem_util:.0f}%. Fleet RAM headroom does not clear this.",
                }
            )
        if (memory.get("pswpoutRate") or 0) > 1 or (memory.get("pgmajfaultRate") or 0) > 10:
            items.append({"kind": "memory", "detail": f"{host} paging activity is present."})
        swap_used = _num(memory.get("swapUsedBytes"))
        swap_total = _num(memory.get("swapTotalBytes"))
        if swap_used and swap_total and swap_total > 0 and swap_used / swap_total >= 0.5:
            items.append(
                {
                    "kind": "memory",
                    "detail": f"{host} swap occupancy is high. Swap is not physical RAM headroom.",
                }
            )
        for store in stores:
            if store.get("host") != host:
                continue
            fields = store.get("fields") or {}
            kind = store.get("kind")
            name = store.get("name")
            state = str(fields.get("state") or "").upper()
            size = _num(fields.get("size"))
            free = _num(fields.get("free") if fields.get("free") is not None else fields.get("available"))
            if kind == "Pool" and size and free is not None and size > 0 and (1.0 - free / size) >= 0.75:
                items.append(
                    {
                        "kind": "storage",
                        "detail": f"{host} pool {name} raw allocated capacity is elevated. Dataset usable capacity is separate.",
                    }
                )
            if kind == "Member" and (_num(fields.get("checksum")) or 0) > 0:
                items.append(
                    {
                        "kind": "storage",
                        "detail": f"{host} member {name} has historical checksum errors. ONLINE is not complete health.",
                    }
                )
            if kind == "Disk" and (_num(fields.get("crc")) or 0) > 0:
                items.append(
                    {
                        "kind": "storage",
                        "detail": f"{host} disk {name} has historical CRC errors. This is transport evidence, not proven media failure.",
                    }
                )
            if kind == "Volume" and "WARN" in state:
                items.append(
                    {
                        "kind": "storage",
                        "detail": f"{host} volume {name} reports WARNING. The vendor cause is independent of capacity.",
                    }
                )
            if kind == "Volume" and size and free is not None and size > 0 and free / size <= 0.13:
                items.append(
                    {
                        "kind": "storage",
                        "detail": f"{host} volume {name} usable capacity is constrained.",
                    }
                )
        if host == nas_host and not any(item["kind"] == "storage" for item in items):
            items.append(
                {
                    "kind": "coverage",
                    "detail": f"{host} NAS CPU and memory semantics are unsupported for fleet gauges.",
                }
            )
        if items:
            constraints.append({"host": host, "items": items})
    return constraints


def _constraint_findings(constraints):
    findings = []
    storage_hosts = [
        row["host"]
        for row in constraints
        if any(item.get("kind") == "storage" for item in row.get("items") or [])
    ]
    if storage_hosts:
        findings.append(
            {
                "id": "compute.storage.hosts",
                "severity": "warn",
                "title": "Individual host storage constraints remain",
                "detail": "Fleet CPU or memory headroom does not clear storage warnings on "
                + ", ".join(storage_hosts)
                + ".",
            }
        )
    return findings


def _placement(cpu_eligible, mem_eligible, thermal_hosts):
    recs = []
    stressed = []
    for row in cpu_eligible:
        thermal = thermal_hosts.get(row["host"]) or {}
        if (thermal.get("throttleEvents1h") or 0) > 0 or (thermal.get("currentC") or 0) >= 80:
            stressed.append(row["host"])
    if stressed:
        recs.append(
            {
                "id": "placement.avoid-thermal",
                "action": "Do not place additional sustained CPU work on thermally stressed hosts.",
                "hosts": stressed,
                "execute": False,
                "note": "Spare CPU on another machine is not a transparent pool. No migration is authorized.",
            }
        )
    recs.append(
        {
            "id": "placement.no-auto-move",
            "action": "Do not relocate services solely because another host shows lower CPU utilization.",
            "hosts": [],
            "execute": False,
            "note": "Placement still depends on architecture, storage, thermal limits, availability, and existing dependencies.",
        }
    )
    return recs


def fixture_cpu_example():
    """Deterministic WP-03 fixture. Not live telemetry."""
    hosts = [
        {"host": "A", "cpus": 4, "cpu": 20.0, "cpuIdle": 0.80},
        {"host": "B", "cpus": 4, "cpu": 10.0, "cpuIdle": 0.90},
        {"host": "C", "cpus": 4, "cpu": 40.0, "cpuIdle": 0.60},
        {"host": "D", "cpus": 1, "cpu": 80.0, "cpuIdle": 0.20},
    ]
    snapshot = {
        "at": 1,
        "roles": {},
        "targets": [
            {"host": row["host"], "job": "node-exporter", "state": "up", "interval": 15, "stamp": 1}
            for row in hosts
        ],
        "stats": {
            row["host"]: {"cpus": row["cpus"], "cpu": row["cpu"], "cpuIdle": row["cpuIdle"]}
            for row in hosts
        },
        "errors": [],
    }
    return aggregate(snapshot, now=1)


def fixture_memory_example():
    """Deterministic WP-04 fixture. Not live telemetry."""
    gib = 1024 ** 3
    snapshot = {
        "at": 1,
        "roles": {},
        "targets": [
            {"host": "A", "job": "node-exporter", "state": "up", "interval": 15, "stamp": 1},
            {"host": "B", "job": "node-exporter", "state": "up", "interval": 15, "stamp": 1},
        ],
        "stats": {
            "A": {"memTotal": 32 * gib, "memAvailable": 24 * gib, "cpus": 4, "cpuIdle": 0.8, "cpu": 20},
            "B": {"memTotal": 4 * gib, "memAvailable": 1 * gib, "cpus": 4, "cpuIdle": 0.8, "cpu": 20},
        },
        "errors": [],
    }
    return aggregate(snapshot, now=1)
