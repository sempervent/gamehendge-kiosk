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
        fileError="max by(host)(node_textfile_scrape_error" + node + ")",
        authAt="min by(host)(gamehendge_auth_last_success_seconds" + node + ")",
        authFails="sum by(host)(gamehendge_ssh_failures_15m" + node + ")",
        authAccepted="sum by(host)(gamehendge_ssh_accepted_15m" + node + ")",
        backupAt="min by(host)(gamehendge_backup_last_success_seconds" + node + ")",
        restoreAt="min by(host)(gamehendge_restore_last_verified_seconds" + node + ")",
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


def assemble(results, now):
    raw = {}
    stats = {}
    alerts = []
    power = []
    for group, rows in results.items():
        if group == "storage":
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
    return dict(
        stores=items,
        at=now,
        release="0.6.0",
        zfsSource=os.getenv("ZFS_TIMESTAMP_SOURCE", "auto"),
        roles=roles,
        targets=targets,
        stats=stats,
        power=power,
        alerts=alerts,
        errors=sorted(set(groups) - results.keys()),
    )


def refresh():
    results = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = {k: pool.submit(query, v) for k, v in groups.items()}
        for group, job in jobs.items():
            try:
                results[group] = job.result()
            except Exception as error:
                logging.warning("%s unavailable: %s", group, error)
    return assemble(results, time.time())


def snapshot():
    with lock:
        if time.time() - cache.get("at", 0) >= 15:
            cache.update(refresh())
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
