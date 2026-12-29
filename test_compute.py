"""Deterministic fleet aggregation regressions for GH-DASH-1228D."""

import math

import ops_compute


GIB = 1024 ** 3


def _target(host, state="up"):
    return {"host": host, "job": "node-exporter", "state": state, "interval": 15, "stamp": 1}


def _snap(hosts, extra_targets=None, **kwargs):
    targets = [_target(host, spec.get("state", "up")) for host, spec in hosts.items()]
    if extra_targets:
        targets.extend(extra_targets)
    stats = {host: dict(spec.get("stats") or spec) for host, spec in hosts.items()}
    for host, spec in hosts.items():
        stats[host].pop("state", None)
    data = {
        "at": 1,
        "roles": kwargs.get("roles") or {},
        "targets": targets,
        "stats": stats,
        "errors": kwargs.get("errors") or [],
        "sourceFailure": kwargs.get("sourceFailure"),
        "degraded": kwargs.get("degraded", False),
        "stores": kwargs.get("stores") or [],
    }
    return data


def _cpu_host(cpus, util, **extra):
    row = {"cpus": cpus, "cpu": util, "cpuIdle": 1.0 - util / 100.0}
    row.update(extra)
    return row


def _mem_host(total_gib, used_gib, **extra):
    row = {
        "memTotal": total_gib * GIB,
        "memAvailable": (total_gib - used_gib) * GIB,
        "cpus": extra.pop("cpus", 4),
        "cpuIdle": extra.pop("cpuIdle", 0.8),
        "cpu": extra.pop("cpu", 20.0),
    }
    row.update(extra)
    return row


def test_wp03_capacity_weighted_cpu_fixture():
    result = ops_compute.fixture_cpu_example()
    cpu = result["cpu"]
    assert math.isclose(cpu["busyEquivalents"], 3.6)
    assert cpu["observedLogicalCpus"] == 13
    assert math.isclose(cpu["utilizationPct"], 100.0 * 3.6 / 13.0)
    assert not math.isclose(cpu["utilizationPct"], 37.5)
    assert cpu["state"] == "COMPLETE"


def test_wp04_capacity_weighted_memory_fixture():
    result = ops_compute.fixture_memory_example()
    memory = result["memory"]
    assert math.isclose(memory["usedBytes"] / GIB, 11.0)
    assert math.isclose(memory["observedTotalBytes"] / GIB, 36.0)
    assert math.isclose(memory["utilizationPct"], 100.0 * 11.0 / 36.0)
    assert not math.isclose(memory["utilizationPct"], 50.0)


def test_01_equal_capacity_hosts():
    result = ops_compute.aggregate(
        _snap({"a": _cpu_host(4, 20), "b": _cpu_host(4, 40)}),
        now=1,
    )
    assert math.isclose(result["cpu"]["utilizationPct"], 30.0)


def test_02_unequal_cpu_counts():
    result = ops_compute.aggregate(
        _snap({"big": _cpu_host(8, 10), "small": _cpu_host(1, 90)}),
        now=1,
    )
    # 0.8 + 0.9 = 1.7 busy / 9 = 18.888...
    assert math.isclose(result["cpu"]["busyEquivalents"], 1.7)
    assert math.isclose(result["cpu"]["utilizationPct"], 100.0 * 1.7 / 9.0)
    assert not math.isclose(result["cpu"]["utilizationPct"], 50.0)


def test_03_unequal_ram_capacities():
    result = ops_compute.aggregate(
        _snap({"big": _mem_host(32, 8), "small": _mem_host(4, 3)}),
        now=1,
    )
    assert math.isclose(result["memory"]["utilizationPct"], 100.0 * 11 / 36)
    assert not math.isclose(result["memory"]["utilizationPct"], 50.0)


def test_04_large_and_small_host_combined():
    result = ops_compute.aggregate(
        _snap(
            {
                "large": {**_mem_host(64, 16), **_cpu_host(16, 10)},
                "small": {**_mem_host(1, 0.8), **_cpu_host(1, 80)},
            }
        ),
        now=1,
    )
    assert math.isclose(result["cpu"]["busyEquivalents"], 2.4)
    assert math.isclose(result["cpu"]["observedLogicalCpus"], 17)
    assert math.isclose(result["memory"]["usedBytes"] / GIB, 16.8)
    assert math.isclose(result["memory"]["observedTotalBytes"] / GIB, 65.0)


def test_05_cpu_present_memory_absent():
    result = ops_compute.aggregate(_snap({"a": _cpu_host(4, 25)}), now=1)
    assert result["cpu"]["state"] != "UNKNOWN"
    assert result["memory"]["state"] == "UNKNOWN"
    assert result["memory"]["displayPct"] is None
    assert result["memory"]["utilizationPct"] is None


def test_06_memory_present_cpu_absent():
    result = ops_compute.aggregate(
        _snap({"a": {"memTotal": 8 * GIB, "memAvailable": 2 * GIB}}),
        now=1,
    )
    assert result["memory"]["state"] != "UNKNOWN"
    assert result["cpu"]["state"] == "UNKNOWN"
    assert result["cpu"]["displayPct"] is None


def test_07_stale_host_observations():
    result = ops_compute.aggregate(
        _snap({"fresh": _cpu_host(4, 10), "stale": {**_cpu_host(4, 90), "state": "stale"}}),
        now=1,
    )
    assert result["cpu"]["eligibleHosts"] == 1
    assert math.isclose(result["cpu"]["utilizationPct"], 10.0)
    assert result["cpu"]["state"] == "PARTIAL"
    assert any(row["reason"] == "stale" for row in result["excluded"])
    aged = _snap({"fresh": _cpu_host(4, 10), "aged": _cpu_host(4, 90)})
    for target in aged["targets"]:
        if target["host"] == "aged":
            target["stamp"] = 1
            target["interval"] = 15
            target["state"] = "up"
        else:
            target["stamp"] = 400
            target["interval"] = 15
    aged_result = ops_compute.aggregate(aged, now=400)
    assert aged_result["cpu"]["eligibleHosts"] == 1
    assert math.isclose(aged_result["cpu"]["utilizationPct"], 10.0)
    assert any(row["host"] == "aged" and row["reason"] == "stale" for row in aged_result["excluded"])


def test_08_offline_host():
    result = ops_compute.aggregate(
        _snap({"up": _cpu_host(4, 20), "down": {**_cpu_host(4, 99), "state": "down"}}),
        now=1,
    )
    assert result["cpu"]["observedLogicalCpus"] == 4
    assert math.isclose(result["cpu"]["utilizationPct"], 20.0)
    assert any(row["reason"] == "offline" for row in result["excluded"])


def test_09_intentionally_excluded_host():
    result = ops_compute.aggregate(
        _snap({"live": _cpu_host(4, 15), "off": _cpu_host(4, 90)}),
        policy={"expectedOffline": ["off"]},
        now=1,
    )
    assert math.isclose(result["cpu"]["utilizationPct"], 15.0)
    assert any(row["reason"] == "intentionally-offline" for row in result["excluded"])


def test_10_duplicate_exporter_observations():
    data = _snap({"a": _cpu_host(4, 20)})
    data["targets"].append(_target("a"))
    result = ops_compute.aggregate(data, now=1)
    assert result["cpu"]["state"] == "UNKNOWN"
    assert any(row["reason"] == "duplicate-exporter" for row in result["excluded"])


def test_11_host_with_aliases():
    data = _snap({"bertha": _cpu_host(4, 20)})
    data["roles"] = {"monitor": "bertha"}
    result = ops_compute.aggregate(data, now=1)
    assert result["cpu"]["eligibleHosts"] == 1
    assert result["expectedHosts"].count("bertha") == 1


def test_12_cpu_counter_reset_invalid_rate():
    result = ops_compute.aggregate(
        _snap({"a": {"cpus": 4, "cpuIdle": 1.4, "cpu": -40}}),
        now=1,
    )
    assert result["cpu"]["state"] == "UNKNOWN"


def test_13_host_reboot_excludes_stale_until_fresh():
    result = ops_compute.aggregate(
        _snap({"rebooted": {**_cpu_host(4, 5), "state": "stale", "boot": 12}}),
        now=1,
    )
    assert result["cpu"]["state"] == "UNKNOWN"
    assert any(row["host"] == "rebooted" for row in result["excluded"])


def test_14_cpu_hotplug_uses_current_observed_count():
    result = ops_compute.aggregate(_snap({"a": _cpu_host(2, 50)}), now=1)
    assert result["cpu"]["observedLogicalCpus"] == 2
    assert math.isclose(result["cpu"]["busyEquivalents"], 1.0)


def test_15_guest_accounting_not_double_counted():
    result = ops_compute.aggregate(
        _snap({"a": {**_cpu_host(4, 25), "cpuGuest": 0.20}}),
        now=1,
    )
    assert math.isclose(result["cpu"]["utilizationPct"], 25.0)
    assert math.isclose(result["cpu"]["busyEquivalents"], 1.0)


def test_16_no_valid_observations():
    result = ops_compute.aggregate(
        {"at": 1, "roles": {}, "targets": [], "stats": {}, "errors": ["targets"], "sourceFailure": "prometheus"},
        now=1,
    )
    assert result["cpu"]["state"] == "UNKNOWN"
    assert result["memory"]["state"] == "UNKNOWN"
    assert result["cpu"]["displayPct"] is None
    assert result["cpu"]["utilizationPct"] is None
    assert result["memory"]["utilizationPct"] is None


def test_17_zero_observed_demand():
    result = ops_compute.aggregate(_snap({"a": _cpu_host(4, 0)}), now=1)
    assert result["cpu"]["utilizationPct"] == 0
    assert result["cpu"]["state"] == "COMPLETE"
    assert result["cpu"]["displayPct"] == 0.0


def test_18_fully_saturated_eligible_capacity():
    result = ops_compute.aggregate(_snap({"a": _cpu_host(4, 100)}), now=1)
    assert math.isclose(result["cpu"]["utilizationPct"], 100.0)
    assert result["cpu"]["headroomEquivalents"] == 0


def test_19_partial_known_inventory_coverage():
    data = _snap({"a": _cpu_host(4, 20), "b": {**_cpu_host(4, 20), "state": "down"}})
    inventory = {
        "receipts": [
            {"resourceId": "host:a", "cpuCount": 4, "freshness": "current"},
            {"resourceId": "host:b", "cpuCount": 4, "freshness": "current"},
        ]
    }
    result = ops_compute.aggregate(data, inventory=inventory, now=1)
    assert result["cpu"]["state"] == "PARTIAL"
    assert result["cpu"]["knownInventoryLogicalCpus"] == 8
    assert result["cpu"]["observedLogicalCpus"] == 4
    assert result["cpu"]["missingLogicalCpus"] == 4
    unknown = ops_compute.aggregate(
        _snap({"a": _cpu_host(4, 20), "b": {**_cpu_host(4, 20), "state": "down"}}),
        now=1,
    )
    assert unknown["cpu"]["state"] == "PARTIAL"
    assert "b" in unknown["cpu"]["unknownCapacityHosts"]
    assert unknown["cpu"]["capacityCoveragePct"] is None


def test_20_unknown_installed_capacity():
    result = ops_compute.aggregate(_snap({"a": _cpu_host(4, 20)}), now=1)
    assert result["cpu"]["observedLogicalCpus"] == 4
    assert result["cpu"]["knownInventoryLogicalCpus"] is None
    assert "a" in result["cpu"]["unknownCapacityHosts"]
    assert result["cpu"]["capacityCoveragePct"] is None
    assert result["cpu"]["state"] == "COMPLETE"
    assert result["cpu"]["coverageScope"] == "observed-commissioned-linux-cohort"
    empty = ops_compute.aggregate(
        {"at": 1, "roles": {"secondary": "forbin"}, "targets": [], "stats": {}, "errors": []},
        now=1,
    )
    assert empty["cpu"]["knownInventoryLogicalCpus"] is None
    assert empty["cpu"]["state"] == "UNKNOWN"
    forbin = next(row for row in empty["hosts"] if row["host"] == "forbin")
    assert forbin["participating"] is False
    assert forbin["exclusionReason"] == "unmonitored"


def test_21_invalid_memory_values():
    result = ops_compute.aggregate(
        _snap({"a": {"memTotal": 8 * GIB, "memAvailable": 9 * GIB, "cpus": 4, "cpuIdle": 0.5, "cpu": 50}}),
        now=1,
    )
    assert result["memory"]["state"] == "UNKNOWN"
    assert any(row["reason"] == "memory-invalid" for row in result["excluded"])


def test_22_butter_prometheus_inventory_conflict():
    data = _snap({"olesteamy": _cpu_host(4, 10)})
    inventory = {"receipts": [{"resourceId": "host:olesteamy", "cpuCount": 8, "freshness": "stale"}]}
    result = ops_compute.aggregate(data, inventory=inventory, now=1)
    assert result["inventoryConflicts"]
    assert result["cpu"]["observedLogicalCpus"] == 4


def test_23_unsupported_nas_metric_semantics():
    data = _snap(
        {"linux": _cpu_host(4, 10)},
        extra_targets=[{"host": "tela", "job": "qnap", "state": "up", "interval": 120, "stamp": 1}],
        roles={"nas": "tela"},
    )
    data["stats"]["tela"] = {"cpu": 90, "ram": 90}
    result = ops_compute.aggregate(data, now=1)
    assert result["cpu"]["eligibleHosts"] == 1
    assert any(row["reason"] == "unsupported-nas-metrics" for row in result["excluded"])
    assert result["unsupported"]


def test_24_prometheus_unavailable_while_gatus_available():
    data = _snap({"bertha": _cpu_host(4, 40)})
    data["sourceFailure"] = "prometheus"
    data["degraded"] = True
    data["errors"] = ["targets", "compute"]
    data["gatus"] = {"commissioned": True, "observations": [{"host": "bertha", "status": "up"}]}
    result = ops_compute.aggregate(data, now=1)
    assert result["cpu"]["state"] == "UNKNOWN"
    assert result["source"] == "prometheus-unavailable"
    assert result["memory"]["utilizationPct"] is None


def test_inventory_memory_is_installed_capacity_not_live_demand():
    data = _snap({"olesteamy": _mem_host(16, 4)})
    inventory = {
        "receipts": [
            {
                "resourceId": "host:olesteamy",
                "cpuCount": 4,
                "memTotalKib": 16 * 1024 * 1024,
                "freshness": "current",
            }
        ]
    }
    result = ops_compute.aggregate(data, inventory=inventory, now=1)
    assert result["memory"]["knownInventoryBytes"] == 16 * GIB
    assert result["memory"]["observedTotalBytes"] == 16 * GIB
    assert result["hosts"][0]["inventoryMemoryBytes"] == 16 * GIB
    stale = ops_compute.aggregate(
        {"at": 1, "roles": {}, "targets": [], "stats": {}, "errors": []},
        inventory={
            "staleReceipts": [
                {"resourceId": "host:olesteamy", "memTotalBytes": 16 * GIB, "freshness": "stale"}
            ]
        },
        now=1,
    )
    assert stale["memory"]["state"] == "UNKNOWN"
    assert stale["memory"]["utilizationPct"] is None


def test_25_stale_butter_receipts_do_not_invent_capacity():
    data = _snap({"olesteamy": {"memTotal": 8 * GIB, "memAvailable": 4 * GIB}})
    inventory = {
        "receipts": [],
        "staleReceipts": [{"resourceId": "host:olesteamy", "cpuCount": 4, "freshness": "stale"}],
    }
    result = ops_compute.aggregate(data, inventory=inventory, now=1)
    assert result["cpu"]["state"] == "UNKNOWN"
    assert result["memory"]["state"] != "UNKNOWN"
    assert result["hosts"][0]["inventoryLogicalCpus"] == 4
    assert result["hosts"][0]["inventoryFreshness"] == "stale"


def test_26_host_saturation_hidden_by_low_fleet_average():
    result = ops_compute.aggregate(
        _snap({"busy": _cpu_host(1, 100), "idle": _cpu_host(15, 5)}),
        now=1,
    )
    assert result["cpu"]["utilizationPct"] < 15
    assert any(row["id"] == "compute.host.saturated" for row in result["findings"])
    busy = next(row for row in result["distribution"] if row["host"] == "busy")
    assert busy["cpuUtilizationPct"] == 100


def test_no_division_by_zero_or_nan_display():
    result = ops_compute.aggregate(_snap({"a": {"cpus": 0, "cpuIdle": 0.5}}), now=1)
    assert result["cpu"]["utilizationPct"] is None
    assert result["cpu"]["displayPct"] is None
    dumped = str(result)
    assert "nan" not in dumped.lower()


def test_host_constraints_survive_fleet_headroom():
    result = ops_compute.aggregate(
        _snap(
            {
                "bertha": _cpu_host(4, 20, memTotal=32 * GIB, memAvailable=26 * GIB, swapTotal=GIB, swapFree=0.1 * GIB),
                "mcgrupp": {
                    **_cpu_host(4, 5),
                    "memTotal": 16 * GIB,
                    "memAvailable": 12 * GIB,
                },
                "idle": {
                    **_cpu_host(16, 4),
                    "memTotal": 64 * GIB,
                    "memAvailable": 50 * GIB,
                },
            },
            stores=[
                {
                    "host": "mcgrupp",
                    "kind": "Pool",
                    "name": "icculus",
                    "fields": {"state": "ONLINE", "size": 36 * 1024**4, "free": 7 * 1024**4},
                },
                {
                    "host": "mcgrupp",
                    "kind": "Member",
                    "name": "wwn-aaa",
                    "pool": "icculus",
                    "fields": {"state": "ONLINE", "checksum": 8, "checksumRise": 0},
                },
                {
                    "host": "tela",
                    "kind": "Volume",
                    "name": "tela",
                    "fields": {"state": "WARNING", "size": 1000, "free": 80},
                },
            ],
            roles={"nas": "tela"},
        ),
        thermal={
            "hosts": [
                {"host": "bertha", "currentC": 69, "throttleEvents1h": 40},
            ]
        },
        now=1,
    )
    assert result["cpu"]["utilizationPct"] < 15
    assert result["memory"]["utilizationPct"] < 30
    hosts = {row["host"]: row for row in result["constraints"]}
    assert any(item["kind"] == "thermal" for item in hosts["bertha"]["items"])
    assert any(item["kind"] == "memory" for item in hosts["bertha"]["items"])
    assert any(item["kind"] == "storage" for item in hosts["mcgrupp"]["items"])
    assert any(item["kind"] == "storage" for item in hosts["tela"]["items"])
    assert any(row["id"] == "compute.thermal.bertha" for row in result["findings"])
    assert any(row["id"] == "compute.storage.hosts" for row in result["findings"])


def test_observed_capacity_is_not_installed_inventory():
    data = _snap(
        {
            "olesteamy": {**_cpu_host(4, 10), "memTotal": 16 * GIB, "memAvailable": 12 * GIB},
            "bertha": {**_cpu_host(4, 20), "memTotal": 32 * GIB, "memAvailable": 24 * GIB},
        },
        extra_targets=[{"host": "tela", "job": "qnap", "state": "up", "interval": 120, "stamp": 1}],
        roles={"nas": "tela", "secondary": "forbin", "monitor": "bertha"},
    )
    inventory = {
        "receipts": [
            {
                "resourceId": "host:olesteamy",
                "cpuCount": 4,
                "memTotalBytes": 16 * GIB,
                "freshness": "current",
            }
        ]
    }
    result = ops_compute.aggregate(data, inventory=inventory, now=1)
    assert result["cpu"]["state"] == "COMPLETE"
    assert result["cpu"]["hostCoverage"] == "2/2"
    assert result["cpu"]["observedLogicalCpus"] == 8
    assert result["cpu"]["knownInventoryLogicalCpus"] == 4
    assert "bertha" in result["cpu"]["unknownCapacityHosts"]
    assert result["cpu"]["capacityCoveragePct"] is None
    assert result["memory"]["knownInventoryBytes"] == 16 * GIB
    assert result["capacityLayers"]["observedLogicalCpus"] == 8
    assert "forbin" in result["capacityLayers"]["unmonitoredHosts"]
    assert "tela" in result["capacityLayers"]["unsupportedHosts"]
    assert "complete physical" in result["coverageNote"]
    forbin = next(row for row in result["hosts"] if row["host"] == "forbin")
    assert forbin["participating"] is False


def test_missing_utilization_is_not_zero():
    result = ops_compute.aggregate(
        _snap({"a": {"cpus": 4}, "b": _cpu_host(4, 0)}),
        now=1,
    )
    assert result["cpu"]["eligibleHosts"] == 1
    assert result["cpu"]["utilizationPct"] == 0
    missing = next(row for row in result["hosts"] if row["host"] == "a")
    assert missing["cpu"] is None
