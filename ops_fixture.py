"""Labeled synthetic snapshots for preview and regression. Not live infrastructure."""

from copy import deepcopy

SCENARIOS = (
    "normal",
    "bertha-planned-maintenance",
    "prometheus-unavailable",
    "bertha-recovery-verification",
    "tela-capacity-snmp-unavailable",
    "backup-evidence-missing",
    "fleet-unknown-offline",
    "independent-monitor-failure",
    "storage-health-unknown",
    "unplanned-outage",
    "host-recovery",
    "failed-receipt",
    "clock-timezone",
    "stale-observations",
    "missing-collectors",
    "conflicting-butter-prometheus",
    "gatus-bertha-prometheus-online",
    "gatus-prometheus-unavailable",
    "gatus-bertha-unreachable",
    "gatus-bertha-intentional-offline",
    "gatus-stale",
    "gatus-unavailable",
    "gatus-application-unverified",
    "compute-partial",
    "compute-unknown",
    "compute-high-cpu",
    "compute-high-memory",
    "compute-host-saturation",
)


def _target(host, job, state, now, interval=15):
    stamp = now if state == "up" else now - 600
    return {
        "host": host,
        "job": job,
        "state": state,
        "stamp": stamp,
        "interval": interval,
        "seconds": 0.2 if state == "up" else 5.0,
        "samples": 40 if state == "up" else 0,
    }


def base_snapshot(now=1_798_385_200):
    hosts = ["bertha", "multibeast", "olesteamy", "mcgrupp", "pi-hole", "pi-ai"]
    targets = []
    stats = {}
    sensors = []
    for host in hosts:
        targets.append(_target(host, "node-exporter", "up", now))
        stats[host] = {
            "cpu": 22.0,
            "ram": 41.0,
            "cpuIdle": 0.78,
            "cpuIowait": 0.01,
            "cpuSteal": 0.0,
            "steal": 0.0,
            "memTotal": 16 * 1024**3,
            "memAvailable": int(0.59 * 16 * 1024**3),
            "swapTotal": 2 * 1024**3,
            "swapFree": 2 * 1024**3,
            "load": 0.6,
            "cpus": 4,
            "boot": 86400,
            "oom": 0,
            "readonly": 0,
            "clock": 1,
            "clockOffset": 0.002,
            "nodeTime": now,
            "fileError": 0,
            "linkErrors": 0,
            "temp": 48.0,
            "iowait": 1.0,
            "throttle1h": 0,
            "freeRoot": 42.0,
            "updates": 0,
            "reboot": 0,
        }
        sensors.append(
            {
                "host": host,
                "chip": "platform_coretemp_0",
                "sensor": "temp1",
                "label": "Package id 0",
                "value": 48.0,
                "class": "cpu-package",
                "at": now,
            }
        )
    targets.extend(
        [
            _target("bertha", "cadvisor", "up", now),
            _target("multibeast", "cadvisor", "up", now),
            _target("multibeast", "homeassistant", "up", now, 60),
            _target("bertha", "prometheus", "up", now),
            _target("tela", "qnap", "up", now, 120),
            _target("bertha", "snmp-exporter", "up", now, 30),
        ]
    )
    stats["bertha"].update({"cpu": 33.4, "cpuIdle": 0.666, "temp": 62.0, "throttle1h": 4, "boot": 54 * 86400, "freeRoot": 17.0})
    stats["pi-hole"].update({"cpus": 1, "memTotal": 512 * 1024**2, "memAvailable": int(0.59 * 512 * 1024**2)})
    sensors[0]["value"] = 62.0
    stats["nas"] = {"uptime": 100000, "uptimeStamp": now, "retries": 0}
    stats["home"] = {"available": 40, "entities": 44, "binary": 8}
    stats["storage"] = {"kioskAt": now - 40, "kioskSmartAt": now - 40}
    return {
        "at": now,
        "release": "0.8.0",
        "displayTimezone": "America/New_York",
        "synthetic": True,
        "scenario": "normal",
        "fixtureLabel": "SYNTHETIC FIXTURE · not live infrastructure",
        "roles": {
            "monitor": "bertha",
            "automation": "multibeast",
            "storage": "mcgrupp",
            "nas": "tela",
            "secondary": "forbin",
            "ai": "pi-ai",
        },
        "targets": targets,
        "stats": stats,
        "stores": [
            {
                "host": "tela",
                "job": "qnap",
                "kind": "Volume",
                "name": "tela",
                "extra": "QNAP 1",
                "fields": {"size": 10 * 1024**4, "free": int(0.20 * 10 * 1024**4), "state": "Ready"},
            },
            {
                "host": "mcgrupp",
                "job": "node-exporter",
                "kind": "Pool",
                "name": "icculus",
                "extra": "",
                "at": now - 40,
                "fields": {"size": 10 * 1024**4, "free": int(0.30 * 10 * 1024**4), "state": "ONLINE"},
            },
            {
                "host": "bertha",
                "job": "node-exporter",
                "kind": "Mount",
                "name": "/",
                "extra": "ext4",
                "fields": {"size": 200 * 1024**3, "available": int(0.40 * 200 * 1024**3), "readonly": 0},
            },
        ],
        "sensors": sensors,
        "haEntities": [
            {
                "host": "multibeast",
                "entity": "sensor.backup_last_successful_automatic_backup",
                "available": 1,
                "updatedAt": now - 60,
            }
        ],
        "history": {
            "thermal": {"bertha": {"peak": 71.0, "minutesAbove": 0, "excursions": 0, "samples": 120, "latest": 62.0}},
            "crc": {},
            "checksum": {},
        },
        "alerts": [],
        "power": [],
        "errors": [],
        "maintenanceRegister": [],
        "expectedOffline": [],
        "gatus": {
            "schema": "gamehendge.gatus.v1",
            "commissioned": False,
            "fixture": True,
            "observations": [],
            "note": "Synthetic fixture. Gatus is not commissioned.",
        },
        "inventoryReceipts": {
            "schema": "gamehendge.inventory.receipt.v1",
            "fixture": True,
            "receipts": [],
        },
    }


def scenario(name, now=1_798_385_200):
    data = base_snapshot(now)
    data["scenario"] = name
    if name == "normal":
        return data
    if name == "bertha-planned-maintenance":
        data["maintenanceRegister"] = [
            {
                "id": "maint:bertha:planned",
                "target": "bertha",
                "reason": "SYNTHETIC planned cooling inspection",
                "state": "planned",
                "expectedStart": now + 3600,
                "expectedCompletion": now + 7200,
                "dependencies": ["prometheus", "tela-snmp"],
                "preObservations": {"cpuTemp": 62.0, "note": "synthetic pre-maintenance"},
                "recoveryStatus": "not-started",
                "synthetic": True,
            }
        ]
        data["fixtureLabel"] = "SYNTHETIC · Bertha planned maintenance · not an actual maintenance operation"
        return data
    if name == "prometheus-unavailable":
        data["errors"] = ["targets", "compute", "security"]
        data["sourceFailure"] = "prometheus"
        data["degraded"] = True
        data["lastSuccessfulAt"] = now - 180
        data["observationAge"] = 180
        data["lastSuccessfulObservations"] = {
            host: {"at": now - 180, "cpu": values.get("cpu"), "temp": values.get("temp")}
            for host, values in data["stats"].items()
            if isinstance(values, dict) and "cpu" in values
        }
        for target in data["targets"]:
            target["lastKnownState"] = target["state"]
            target["state"] = "stale"
        data["maintenanceRegister"] = [
            {
                "id": "maint:bertha:active",
                "target": "bertha",
                "reason": "SYNTHETIC Bertha maintenance with Prometheus dependency",
                "state": "active",
                "expectedStart": now - 600,
                "actualStart": now - 540,
                "expectedCompletion": now + 1800,
                "dependencies": ["prometheus"],
                "synthetic": True,
            }
        ]
        data["gatus"] = {
            "schema": "gamehendge.gatus.v1",
            "commissioned": False,
            "source": "fixture",
            "fixture": True,
            "observations": [
                {
                    "resourceId": "host:bertha",
                    "host": "bertha",
                    "check": "connectivity",
                    "status": "up",
                    "observedAt": now - 30,
                    "provenance": "synthetic-gatus-fixture",
                    "fixture": True,
                },
                {
                    "resourceId": "service:prometheus",
                    "host": "bertha",
                    "check": "prometheus-ready",
                    "status": "down",
                    "observedAt": now - 30,
                    "provenance": "synthetic-gatus-fixture",
                    "fixture": True,
                },
            ],
            "note": "SYNTHETIC Gatus fixture. Not live independent monitoring.",
        }
        data["fixtureLabel"] = "SYNTHETIC · Prometheus unavailable · fleet is not confirmed down"
        return data
    if name == "bertha-recovery-verification":
        data["stats"]["bertha"]["temp"] = 58.0
        data["sensors"][0]["value"] = 58.0
        data["maintenanceRegister"] = [
            {
                "id": "maint:bertha:recovery",
                "target": "bertha",
                "reason": "SYNTHETIC recovery verification after cooling work",
                "state": "recovery-verification",
                "expectedStart": now - 7200,
                "actualStart": now - 7000,
                "expectedCompletion": now - 600,
                "actualCompletion": now - 300,
                "dependencies": ["prometheus"],
                "preObservations": {"cpuTemp": 83.0, "peak6h": 100.0},
                "postObservations": {"cpuTemp": 58.0, "peak6h": 64.0},
                "recoveryStatus": "in-progress",
                "synthetic": True,
            }
        ]
        data["fixtureLabel"] = "SYNTHETIC · Bertha recovery verification · not a completed live maintenance"
        return data
    if name == "tela-capacity-snmp-unavailable":
        for target in data["targets"]:
            if target["job"] == "qnap":
                target["state"] = "down"
                target["lastError"] = "snmp timeout"
                target["error"] = "snmp timeout"
        data["stores"] = [
            row for row in data["stores"] if row.get("host") != "tela"
        ] + [
            {
                "host": "bertha",
                "job": "node-exporter",
                "kind": "Mount",
                "name": "/mnt/tela",
                "extra": "cifs",
                "fields": {
                    "size": 10 * 1024**4,
                    "available": int(0.087 * 10 * 1024**4),
                    "readonly": 0,
                },
            }
        ]
        data["fixtureLabel"] = "SYNTHETIC · Tela CIFS capacity pressure with SNMP unavailable"
        return data
    if name == "backup-evidence-missing":
        data["haEntities"] = [
            {
                "host": "multibeast",
                "entity": "sensor.backup_last_successful_automatic_backup",
                "available": 0,
                "updatedAt": now - 240000,
            },
            {
                "host": "multibeast",
                "entity": "sensor.backup_backup_manager_state",
                "available": 1,
                "updatedAt": now - 240000,
            },
        ]
        data["fixtureLabel"] = "SYNTHETIC · Backup evidence missing · Home Assistant scrape remains up"
        return data
    if name == "fleet-unknown-offline":
        data["expectedOffline"] = ["pi-ai"]
        for target in data["targets"]:
            if target["host"] == "pi-ai":
                target["state"] = "down"
            if target["host"] == "pi-hole":
                target["state"] = "stale"
                target["stamp"] = now - 400
        data["inventoryReceipts"] = {
            "schema": "gamehendge.inventory.receipt.v1",
            "fixture": True,
            "receipts": [
                {
                    "resourceId": "host:forbin",
                    "hostId": "forbin",
                    "hardwareModel": "unknown",
                    "architecture": "unknown",
                    "intendedRole": "secondary",
                    "observedAvailability": "unknown",
                    "observedAt": now - 90,
                    "capability": "system.identity",
                    "capabilityVersion": "0",
                    "receiptId": "fixture-forbin-unknown",
                    "verificationStatus": "unverified",
                    "provenance": "synthetic-butter-fixture",
                    "fixture": True,
                    "unsupportedFields": ["serial"],
                }
            ],
        }
        data["fixtureLabel"] = "SYNTHETIC · Fleet inventory with unknown and intentionally offline hosts"
        return data
    if name == "independent-monitor-failure":
        data["gatus"] = {
            "schema": "gamehendge.gatus.v1",
            "commissioned": False,
            "source": "absent",
            "observations": [],
            "fixture": True,
            "note": "SYNTHETIC independent monitor failure. Not live Gatus.",
        }
        data["fixtureLabel"] = "SYNTHETIC · Independent monitor unavailable"
        return data
    if name == "storage-health-unknown":
        data["stores"] = [row for row in data["stores"] if row.get("kind") not in ("RAID", "Disk") or row.get("host") != "tela"]
        data["fixtureLabel"] = "SYNTHETIC · Tela RAID health unknown"
        return data
    if name == "unplanned-outage":
        for target in data["targets"]:
            if target["host"] == "bertha":
                target["state"] = "down"
        data["fixtureLabel"] = "SYNTHETIC · Unplanned Bertha outage"
        return data
    if name == "host-recovery":
        data["fixtureLabel"] = "SYNTHETIC · Host recovery verification"
        data["maintenanceRegister"] = [
            {
                "id": "maint:bertha:recovery",
                "target": "bertha",
                "reason": "SYNTHETIC recovery verification",
                "state": "verifying",
                "recoveryStatus": "in-progress",
                "synthetic": True,
            }
        ]
        return data
    if name == "failed-receipt":
        data["inventoryReceipts"] = {
            "schema_version": "butter.observation.v1",
            "fixture": True,
            "observations": [
                {
                    "schema_version": "butter.observation.v1",
                    "capability_id": "host.inventory",
                    "capability_version": "1.0.0",
                    "observed_host": "olesteamy",
                    "utc_observation_timestamp": "2026-12-27T16:00:00Z",
                    "verification_status": "failed",
                    "data_provenance": {"mode": "fixture"},
                    "authorization_outcome": {"allowed": True, "reason": "fixture"},
                    "observation_freshness": {"age_s": 1, "max_age_s": 60},
                    "fixture": True,
                }
            ],
        }
        data["fixtureLabel"] = "SYNTHETIC · Failed receipt verification"
        return data
    if name == "clock-timezone":
        data["fixtureLabel"] = "SYNTHETIC · Clock and timezone discrepancy"
        return data
    if name == "stale-observations":
        data["lastSuccessfulAt"] = now - 900
        data["observationAge"] = 900
        for target in data["targets"]:
            target["stamp"] = now - 900
        data["fixtureLabel"] = "SYNTHETIC · Stale observations"
        return data
    if name == "missing-collectors":
        data["targets"] = [row for row in data["targets"] if row["job"] != "qnap"]
        data["fixtureLabel"] = "SYNTHETIC · Missing collectors"
        return data
    if name == "conflicting-butter-prometheus":
        data["inventoryReceipts"] = {
            "schema": "gamehendge.inventory.receipt.v1",
            "fixture": True,
            "receipts": [
                {
                    "resourceId": "host:bertha",
                    "hostId": "fixture-bertha",
                    "observedAt": now,
                    "capability": "host.health",
                    "capabilityVersion": "1",
                    "receiptId": "fixture-conflict-bertha",
                    "verificationStatus": "passed",
                    "provenance": "synthetic-butter-fixture",
                    "observedAvailability": "offline",
                    "fixture": True,
                }
            ],
        }
        data["fixtureLabel"] = "SYNTHETIC · Conflicting BUTTER and Prometheus evidence"
        return data
    if name == "compute-partial":
        data["targets"] = [
            {**target, "state": "down" if target.get("host") == "mcgrupp" else target.get("state")}
            for target in data["targets"]
        ]
        data["fixtureLabel"] = "SYNTHETIC · partial fleet coverage · not live infrastructure"
        return data
    if name == "compute-unknown":
        data["errors"] = ["targets", "compute"]
        data["sourceFailure"] = "prometheus"
        data["degraded"] = True
        data["fixtureLabel"] = "SYNTHETIC · unknown fleet utilization · not live infrastructure"
        return data
    if name == "compute-high-cpu":
        for host, stats in data["stats"].items():
            if isinstance(stats, dict) and "cpu" in stats:
                stats.update({"cpu": 92.0, "cpuIdle": 0.08})
        data["fixtureLabel"] = "SYNTHETIC · high CPU utilization · not live infrastructure"
        return data
    if name == "compute-high-memory":
        for host, stats in data["stats"].items():
            if isinstance(stats, dict) and "memTotal" in stats:
                stats["memAvailable"] = int(0.08 * stats["memTotal"])
                stats["ram"] = 92.0
        data["fixtureLabel"] = "SYNTHETIC · high memory utilization · not live infrastructure"
        return data
    if name == "compute-host-saturation":
        data["stats"]["bertha"].update({"cpu": 97.0, "cpuIdle": 0.03, "cpus": 4})
        data["stats"]["pi-hole"].update({"cpu": 4.0, "cpuIdle": 0.96, "cpus": 1})
        data["fixtureLabel"] = "SYNTHETIC · single-host saturation · not live infrastructure"
        return data
    if name.startswith("gatus-"):
        observations = [
            {
                "resourceId": "host:bertha",
                "host": "bertha",
                "check": "connectivity",
                "status": "up",
                "observedAt": now,
                "provenance": "synthetic-gatus-fixture",
                "fixture": True,
            },
            {
                "resourceId": "service:prometheus",
                "host": "bertha",
                "check": "prometheus-ready",
                "status": "up",
                "observedAt": now,
                "provenance": "synthetic-gatus-fixture",
                "fixture": True,
            },
        ]
        if name == "gatus-prometheus-unavailable":
            observations[1]["status"] = "down"
        elif name == "gatus-bertha-unreachable":
            observations[0]["status"] = "down"
            observations[1]["status"] = "unknown"
        elif name == "gatus-stale":
            for row in observations:
                row["observedAt"] = now - 900
        data["gatus"] = {
            "schema": "gamehendge.gatus.v1",
            "commissioned": False,
            "source": "fixture",
            "fixture": True,
            "observations": observations,
            "note": "SYNTHETIC Gatus state. Not live independent monitoring.",
        }
        if name == "gatus-bertha-intentional-offline":
            data["expectedOffline"] = ["bertha"]
            data["maintenanceRegister"] = [
                {
                    "id": "maint:bertha:intentional",
                    "target": "bertha",
                    "reason": "SYNTHETIC intentional offline",
                    "state": "in-progress",
                }
            ]
        if name == "gatus-unavailable":
            data["gatus"] = {
                "schema": "gamehendge.gatus.v1",
                "commissioned": False,
                "source": "absent",
                "fixture": True,
                "observations": [],
                "note": "SYNTHETIC Gatus unavailable. Not live independent monitoring.",
            }
        if name == "gatus-application-unverified":
            data["gatus"]["note"] = (
                "SYNTHETIC Gatus host checks succeeded. Console application health is unverified."
            )
        data["fixtureLabel"] = f"SYNTHETIC · {name}"
        return data
    raise ValueError(f"Unknown scenario {name}")


def policy_overlay(snapshot):
    overlay = {}
    if snapshot.get("maintenanceRegister"):
        overlay["maintenanceRegister"] = deepcopy(snapshot["maintenanceRegister"])
    if snapshot.get("expectedOffline"):
        overlay["expectedOffline"] = list(snapshot["expectedOffline"])
    return overlay
