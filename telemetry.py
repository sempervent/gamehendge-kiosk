"""Read-only Gamehendge console. Each worker serves one cached inventory."""

import stores
import json, logging, math, os, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BASE = Path(__file__).resolve().parent
PROM = os.getenv("PROMETHEUS_URL", "http://127.0.0.1:9090").rstrip("/")
inventory = json.loads(
    os.getenv("TARGET_INVENTORY") or (BASE / "inventory.yaml").read_text()
)
roles = {
    key: key + "-example"
    for key in ("monitor", "automation", "storage", "nas", "secondary", "ai")
}
roles.update(json.loads(os.getenv("HOST_ROLES", "{}")))


def selector(job, host):
    return "{job=" + json.dumps(job) + ",host=" + json.dumps(host) + "}"


lock = threading.Lock()
cache = {}
node = '{job="node-exporter"}'
net = '{job="node-exporter",device!~"lo|veth.*|docker.*|br-.*|virbr.*|cni.*|flannel.*"}'
cad = '{job="cadvisor",image!=""}'
nas = selector("qnap", roles["nas"])
ha = selector("homeassistant", roles["automation"])
disk = selector("node-exporter", roles["storage"])
groups = {
    "targets": dict(
        up="up",
        stamp="timestamp(up)",
        seconds="scrape_duration_seconds",
        samples="scrape_samples_scraped",
    ),
    "compute": dict(
        cpu='100 * (1 - avg by(host)(rate(node_cpu_seconds_total{job="node-exporter",mode="idle"}[2m])))',
        ram=f"100 * (1 - node_memory_MemAvailable_bytes{node} / node_memory_MemTotal_bytes{node})",
        load="node_load1" + node,
        cpus='count by(host)(node_cpu_seconds_total{job="node-exporter",mode="idle"})',
        boot="time() - node_boot_time_seconds" + node,
        temp="max by(host)(node_hwmon_temp_celsius" + node + ")",
        iowait='100 * avg by(host)(rate(node_cpu_seconds_total{job="node-exporter",mode="iowait"}[2m]))',
        cpuIdle='avg by(host)(rate(node_cpu_seconds_total{job="node-exporter",mode="idle"}[2m]))',
        cpuIowait='avg by(host)(rate(node_cpu_seconds_total{job="node-exporter",mode="iowait"}[2m]))',
        cpuSteal='avg by(host)(rate(node_cpu_seconds_total{job="node-exporter",mode="steal"}[2m]))',
        steal='100 * avg by(host)(rate(node_cpu_seconds_total{job="node-exporter",mode="steal"}[2m]))',
        memTotal="node_memory_MemTotal_bytes" + node,
        memAvailable="node_memory_MemAvailable_bytes" + node,
        swapTotal="node_memory_SwapTotal_bytes" + node,
        swapFree="node_memory_SwapFree_bytes" + node,
        pgmajfault="rate(node_vmstat_pgmajfault" + node + "[2m])",
        pswpin="rate(node_vmstat_pswpin" + node + "[2m])",
        pswpout="rate(node_vmstat_pswpout" + node + "[2m])",
        memoryPressure="rate(node_pressure_memory_waiting_seconds_total" + node + "[2m])",
        throttle1h="sum by(host)(increase(node_cpu_package_throttles_total" + node + "[1h]))",
        throttleSeconds1h="sum by(host)(increase(gamehendge_cpu_package_throttle_seconds_total" + node + "[1h]))",
        throttleMaxSeconds="max by(host)(gamehendge_cpu_package_throttle_max_seconds" + node + ")",
        throttleDurationAt="max by(host)(gamehendge_cpu_throttle_collected_seconds" + node + ")",
        freq="avg by(host)(node_cpu_scaling_frequency_hertz" + node + ")",
        fan="max by(host)(node_hwmon_fan_rpm" + node + ")",
    ),
    "network": {
        key: "sum by(host)(rate(node_network_"
        + name
        + "_bytes_total"
        + net
        + "[2m])) * 8 / 1e6"
        for key, name in [("rx", "receive"), ("tx", "transmit")]
    },
    "security": dict(
        updates="sum by(host)(apt_upgrades_pending" + node + ")",
        reboot="max by(host)(node_reboot_required" + node + ")",
        clock="min by(host)(node_timex_sync_status" + node + ")",
        clockOffset="max by(host)(abs(node_timex_offset_seconds" + node + "))",
        clockMaxError="max by(host)(node_timex_maxerror_seconds" + node + ")",
        clockEstError="max by(host)(node_timex_estimated_error_seconds" + node + ")",
        nodeTime="max by(host)(node_time_seconds" + node + ")",
        timezoneMatch="max by(host)(gamehendge_timezone_policy_match" + node + ")",
        timezoneAt="max by(host)(gamehendge_timezone_collected_seconds" + node + ")",
        timezoneOffset="max by(host)(gamehendge_timezone_offset_seconds" + node + ")",
        fileError="max by(host)(node_textfile_scrape_error" + node + ")",
        authAt="min by(host)(gamehendge_auth_last_success_seconds" + node + ")",
        authFails="sum by(host)(gamehendge_ssh_failures_15m" + node + ")",
        authAccepted="sum by(host)(gamehendge_ssh_accepted_15m" + node + ")",
        backupAt="min by(host)(gamehendge_backup_last_success_seconds" + node + ")",
        restoreAt="min by(host)(gamehendge_restore_last_verified_seconds" + node + ")",
        inferenceUp="max by(host)(gamehendge_inference_up" + node + ")",
        inferenceInventory="max by(host)(gamehendge_inference_inventory_up" + node + ")",
        inferenceModels="max by(host)(gamehendge_inference_models" + node + ")",
        inferenceAccelerator="max by(host)(gamehendge_inference_accelerator_established" + node + ")",
        inferenceAt="max by(host)(gamehendge_inference_collected_seconds" + node + ")",
    ),
    "resilience": dict(
        freeRoot='min by(host)(100 * node_filesystem_avail_bytes{job="node-exporter",mountpoint="/"} / node_filesystem_size_bytes{job="node-exporter",mountpoint="/"})',
        readonly='max by(host)(node_filesystem_readonly{job="node-exporter",mountpoint="/"})',
        oom="sum by(host)(increase(node_vmstat_oom_kill" + node + "[1h]))",
        failed='sum by(host)(node_systemd_unit_state{job="node-exporter",state="failed",name=~".+[.]service"})',
        ct="max by(host)(100 * node_nf_conntrack_entries"
        + node
        + " / node_nf_conntrack_entries_limit"
        + node
        + ")",
        linkErrors="sum by(host)(increase(node_network_receive_errs_total"
        + net
        + "[1h]) + increase(node_network_transmit_errs_total"
        + net
        + "[1h]))",
    ),
    "containers": dict(
        cores="sum by(host)(rate(container_cpu_usage_seconds_total" + cad + "[2m]))",
        working="sum by(host)(container_memory_working_set_bytes"
        + cad
        + ") / 1073741824",
        count="count by(host)(container_memory_working_set_bytes" + cad + ")",
    ),
    "home": dict(
        available="sum(homeassistant_entity_available" + ha + ")",
        entities="count(homeassistant_entity_available" + ha + ")",
        binary="count(homeassistant_binary_sensor_state" + ha + ")",
        watts="topk(8,homeassistant_sensor_power_w" + ha + ")",
    ),
    "nas": dict(
        uptime="sysUpTime" + nas + " / 100",
        uptimeStamp="timestamp(sysUpTime" + nas + ")",
        retries="snmp_scrape_packets_retried" + nas,
    ),
    "storage": stores.queries(disk),
    "alerts": dict(
        firing='ALERTS{alertstate="firing"}',
        pendingAlerts='ALERTS{alertstate="pending"}',
    ),
}


def query(fields):
    expr = " or ".join(
        f'label_replace(({value}), "gh_key", "{key}", "job", ".*")'
        for key, value in fields.items()
    )
    req = Request(
        PROM + "/api/v1/query",
        data=urlencode({"query": expr, "timeout": "5s"}).encode(),
    )
    with urlopen(req, timeout=7) as r:
        result = json.load(r)
    if result["status"] != "success" or result.get("warnings"):
        raise ValueError("incomplete response")
    rows = []
    for item in result["data"]["result"]:
        m = item["metric"]
        value = float(item["value"][1])
        if math.isfinite(value):
            rows.append((m["gh_key"], m, value))
    return rows


def query_raw(expr):
    req = Request(
        PROM + "/api/v1/query",
        data=urlencode({"query": expr, "timeout": "5s"}).encode(),
    )
    with urlopen(req, timeout=7) as r:
        result = json.load(r)
    if result["status"] != "success":
        raise ValueError("incomplete response")
    rows = []
    for item in result["data"]["result"]:
        value = float(item["value"][1])
        if math.isfinite(value):
            rows.append((item["metric"], value, float(item["value"][0])))
    return rows


def classify_sensor(chip, sensor, label=""):
    try:
        from ops_eval import classify_sensor as classify

        return classify(chip, sensor, label)
    except Exception:
        return "unclassified"


def assemble(results, now):
    raw = {}
    stats = {}
    alerts = []
    power = []
    for group, rows in results.items():
        if group in ("storage", "sensors", "haEntities", "targetErrors"):
            continue
        for key, m, v in rows:
            h = m.get("host", "")
            if group == "targets":
                raw.setdefault((m["job"], h), {}).setdefault(key, []).append(v)
            elif group == "alerts":
                alerts.append(
                    [m.get("alertname", "Unnamed"), h or m.get("instance", ""), key]
                )
            elif key == "watts":
                power.append(
                    [
                        m.get("entity")
                        or m.get("friendly_name")
                        or m.get("entity_id")
                        or "Sensor",
                        v,
                    ]
                )
            else:
                scope = group
                if group in (
                    "compute",
                    "network",
                    "containers",
                    "security",
                    "resilience",
                ):
                    job = "cadvisor" if group == "containers" else "node-exporter"
                    if not any(t["host"] == h and t["job"] == job for t in inventory):
                        continue
                    scope = h
                stats.setdefault(scope, {})[key] = v
    targets = []
    for t in inventory:
        values = raw.get((t["job"], t["host"]), {})
        row = {k: a[0] for k, a in values.items() if len(a) == 1}
        state = "missing"
        if len(values.get("up", [])) > 1:
            state = "ambiguous"
        elif "up" in row and "stamp" in row:
            age = now - row["stamp"]
            state = (
                "stale"
                if not -30 <= age <= 2 * t["interval"] + 30
                else ("up" if row["up"] == 1 else "down")
            )
        targets.append({**t, **row, "state": state})
    mode = os.getenv("ZFS_TIMESTAMP_SOURCE", "auto")
    items, clocks = stores.inventory_rows(results.get("storage", []), targets, mode, now)
    if clocks or items:
        stats["storage"] = clocks
    sensors = results.get("sensors") or []
    ha_entities = results.get("haEntities") or []
    return dict(
        stores=items,
        at=now,
        release="0.8.0",
        displayTimezone="America/New_York",
        zfsSource=os.getenv("ZFS_TIMESTAMP_SOURCE", "auto"),
        roles=roles,
        targets=targets,
        stats=stats,
        power=power,
        alerts=alerts,
        sensors=sensors,
        haEntities=ha_entities,
        errors=sorted(set(groups) - results.keys()),
    )


def _sensors():
    labels = {}
    try:
        for metric, _, _ in query_raw('node_hwmon_sensor_label{job="node-exporter"}'):
            labels[(metric.get("host"), metric.get("chip"), metric.get("sensor"))] = metric.get(
                "label", ""
            )
    except Exception as error:
        logging.warning("sensor labels unavailable: %s", error)
    rows = []
    for metric, value, stamp in query_raw('node_hwmon_temp_celsius{job="node-exporter"}'):
        label = labels.get((metric.get("host"), metric.get("chip"), metric.get("sensor")), "")
        rows.append(
            {
                "host": metric.get("host"),
                "chip": metric.get("chip"),
                "sensor": metric.get("sensor"),
                "label": label,
                "value": value,
                "at": stamp,
                "class": classify_sensor(metric.get("chip"), metric.get("sensor"), label),
            }
        )
    try:
        for metric, value, stamp in query_raw('node_thermal_zone_temp{job="node-exporter"}'):
            label = metric.get("type") or ""
            rows.append(
                {
                    "host": metric.get("host"),
                    "chip": "thermal_zone_" + str(metric.get("zone") or ""),
                    "sensor": metric.get("zone"),
                    "label": label,
                    "value": value,
                    "at": stamp,
                    "class": classify_sensor(label, metric.get("zone"), label),
                }
            )
    except Exception as error:
        logging.warning("thermal zones unavailable: %s", error)
    return rows


def _ha_entities():
    updated = {}
    try:
        for metric, value, _ in query_raw("homeassistant_last_updated_time_seconds"):
            updated[metric.get("entity")] = value
    except Exception as error:
        logging.warning("home assistant freshness unavailable: %s", error)
    rows = []
    for metric, value, stamp in query_raw("homeassistant_entity_available"):
        entity = metric.get("entity")
        rows.append(
            {
                "host": metric.get("host"),
                "entity": entity,
                "friendlyName": metric.get("friendly_name"),
                "domain": metric.get("domain"),
                "available": value,
                "updatedAt": updated.get(entity),
                "at": stamp,
            }
        )
    return rows


def _target_errors():
    req = Request(PROM + "/api/v1/targets")
    with urlopen(req, timeout=7) as response:
        result = json.load(response)
    if result.get("status") != "success":
        raise ValueError("incomplete response")
    found = {}
    for item in (result.get("data") or {}).get("activeTargets") or []:
        labels = item.get("labels") or {}
        host, job = labels.get("host"), labels.get("job")
        if host and job:
            found[(host, job)] = str(item.get("lastError") or "")
    return found


def refresh():
    results = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = {k: pool.submit(query, v) for k, v in groups.items()}
        jobs["sensors"] = pool.submit(_sensors)
        jobs["haEntities"] = pool.submit(_ha_entities)
        jobs["targetErrors"] = pool.submit(_target_errors)
        for group, job in jobs.items():
            try:
                results[group] = job.result()
            except Exception as error:
                logging.warning("%s unavailable: %s", group, error)
    assembled = assemble(results, time.time())
    extra_errors = [name for name in ("sensors", "haEntities") if name not in results]
    if extra_errors:
        assembled["errors"] = sorted(set(assembled.get("errors") or []) | set(extra_errors))
    errors = results.get("targetErrors") or {}
    for target in assembled.get("targets") or []:
        last_error = errors.get((target.get("host"), target.get("job")))
        if last_error:
            target["lastError"] = last_error
            target["error"] = last_error
    return assembled


LAST_GOOD = {}


def _last_observations(assembled):
    found = {}
    stamp = assembled.get("at")
    for host, values in (assembled.get("stats") or {}).items():
        if not isinstance(values, dict):
            continue
        found[host] = {
            "at": stamp,
            "cpu": values.get("cpu"),
            "temp": values.get("temp"),
            "ram": values.get("ram"),
        }
    return found


def _apply_degraded(assembled):
    global LAST_GOOD
    fixture = os.getenv("CONSOLE_FIXTURE")
    if fixture:
        import json
        from pathlib import Path

        path = Path(fixture)
        if path.is_file():
            payload = json.loads(path.read_text())
        else:
            import ops_fixture

            payload = ops_fixture.scenario(fixture, now=time.time())
        payload["synthetic"] = True
        payload.setdefault("fixtureLabel", "SYNTHETIC FIXTURE · not live infrastructure")
        return payload
    failed = "targets" in (assembled.get("errors") or [])
    if not failed and assembled.get("targets"):
        LAST_GOOD = {
            "snapshot": assembled,
            "observations": _last_observations(assembled),
        }
        assembled["degraded"] = False
        assembled["sourceFailure"] = None
        assembled["lastSuccessfulAt"] = assembled.get("at")
        assembled["lastSuccessfulObservations"] = LAST_GOOD["observations"]
        return assembled
    if LAST_GOOD.get("snapshot"):
        previous = LAST_GOOD["snapshot"]
        degraded = dict(previous)
        degraded["errors"] = assembled.get("errors") or ["targets"]
        degraded["degraded"] = True
        degraded["sourceFailure"] = "prometheus"
        degraded["currentAt"] = assembled.get("at")
        degraded["at"] = assembled.get("at")
        degraded["lastSuccessfulAt"] = previous.get("at")
        degraded["observationAge"] = max(0, (assembled.get("at") or 0) - (previous.get("at") or 0))
        degraded["lastSuccessfulObservations"] = LAST_GOOD.get("observations") or {}
        targets = []
        for target in previous.get("targets") or []:
            row = dict(target)
            row["lastKnownState"] = target.get("state")
            row["state"] = "stale"
            targets.append(row)
        degraded["targets"] = targets
        return degraded
    assembled["degraded"] = True
    assembled["sourceFailure"] = "prometheus"
    assembled["lastSuccessfulAt"] = None
    return assembled


def snapshot():
    with lock:
        if time.time() - cache.get("at", 0) >= 15:
            cache.update(_apply_degraded(refresh()) if not os.getenv("CONSOLE_FIXTURE") else _apply_degraded({}))
            try:
                import ops

                cache["operations"] = ops.evaluate(cache)
            except Exception as error:
                logging.warning("operations unavailable: %s", error)
                cache["operations"] = {
                    "schema": "gamehendge.operations.v1",
                    "engine": {"state": "failed", "error": str(error)},
                    "assessment": "Intelligence evaluation failed",
                    "counts": {},
                    "queue": [],
                    "incidents": [],
                    "resources": [],
                    "events": [],
                    "forecasts": {},
                    "limitations": ["Existing monitoring views remain available."],
                }
        return cache.copy()
