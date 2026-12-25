"""Read-only SMART inventory for ZFS pool members."""

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path


VDEV = re.compile(
    r"^(raidz[0-9]*|mirror|spare|replacing|draid[0-9]*|log|cache)(-[0-9]+)?$",
    re.I,
)
STATUS_ROW = re.compile(
    r"^\t+(.+?)\s+(ONLINE|DEGRADED|FAULTED|OFFLINE|UNAVAIL|REMOVED|AVAIL|INUSE)\s+"
    r"([0-9]+|-)\s+([0-9]+|-)\s+([0-9]+|-)\s*$"
)
ATTR = {
    "reallocated": re.compile(r"^\s*5\s+Reallocated_Sector"),
    "pending": re.compile(r"^\s*197\s+Current_Pending_Sector"),
    "uncorrectable": re.compile(r"^\s*198\s+Offline_Uncorrectable"),
    "crc": re.compile(r"^\s*199\s+UDMA_CRC_Error_Count"),
    "hours": re.compile(r"^\s*9\s+Power_On_Hours"),
    "hot": re.compile(r"^\s*194\s+Temperature_Celsius"),
}
RAW = re.compile(r"(\d+)\s*(?:\([^)]*\))?\s*$")
TEMP_FALLBACK = re.compile(r"Temperature_Celsius.*?(\d+)(?:\s|$)")


def read(*args):
    return subprocess.check_output(
        args, universal_newlines=True, timeout=45
    ).splitlines()


def label(value):
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def disk_id(name):
    base = name.rstrip("/").split("/")[-1]
    if base.endswith("-part1"):
        return base[: -len("-part1")]
    return base


def metric(name, labels, value):
    if labels:
        return name + "{" + labels + "} " + str(value)
    return name + " " + str(value)


def parse_status(lines):
    pools = {}
    pool = None
    in_config = False
    for raw in lines:
        line = raw.rstrip("\n")
        stripped = line.strip()
        if stripped.startswith("pool:"):
            pool = stripped.split(":", 1)[1].strip()
            pools[pool] = {"members": []}
            in_config = False
            continue
        if pool is None:
            continue
        if stripped == "config:":
            in_config = True
            continue
        if stripped.startswith("errors:"):
            in_config = False
            continue
        if not in_config:
            continue
        match = STATUS_ROW.match(line)
        if not match:
            continue
        name = match.group(1).strip()
        if name == pool or VDEV.match(name.split("/")[-1]):
            continue
        if name.lower() in ("logs", "spares", "cache", "special"):
            continue
        pools[pool]["members"].append({"disk": disk_id(name), "path": name})
    return pools


def status_lines():
    try:
        return read("zpool", "status", "-P")
    except (subprocess.CalledProcessError, OSError):
        return read("zpool", "status")


def members():
    found = []
    seen = set()
    for info in parse_status(status_lines()).values():
        for member in info.get("members") or []:
            disk = member["disk"]
            if disk in seen:
                continue
            seen.add(disk)
            found.append((disk, member.get("path") or disk))
    if not found:
        raise RuntimeError("No pool members returned")
    return found


def device_path(disk, path):
    candidates = []
    if path.startswith("/"):
        candidates.append(path)
    candidates.extend(["/dev/disk/by-id/" + disk, "/dev/" + disk])
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    return candidates[0]


def parse_smart(text):
    values = {}
    health = None
    for line in text.splitlines():
        upper = line.upper()
        if "SMART OVERALL-HEALTH" in upper or "SMART HEALTH STATUS" in upper:
            health = 1 if "PASSED" in upper or upper.endswith("OK") else 0
        for key, pattern in ATTR.items():
            if pattern.search(line):
                match = RAW.search(line)
                if match:
                    values[key] = match.group(1)
        if "hot" not in values:
            match = TEMP_FALLBACK.search(line)
            if match:
                values["hot"] = match.group(1)
    if health is not None:
        values["smart"] = health
    return values


def read_smart(path):
    try:
        completed = subprocess.run(
            ["smartctl", "-H", "-A", path],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
            timeout=45,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = completed.stdout or ""
    if not text.strip():
        return None
    return parse_smart(text)


def collect():
    lines = []
    successes = 0
    for disk, path in members():
        labels = 'disk="' + label(disk) + '"'
        parsed = read_smart(device_path(disk, path))
        if not parsed:
            lines.append(metric("gamehendge_kiosk_smart_collect_success", labels, 0))
            continue
        successes += 1
        lines.append(metric("gamehendge_kiosk_smart_collect_success", labels, 1))
        mapping = (
            ("smart", "gamehendge_kiosk_smart_health_passed"),
            ("pending", "gamehendge_kiosk_smart_pending_sectors"),
            ("hot", "gamehendge_kiosk_smart_temperature_celsius"),
            ("reallocated", "gamehendge_kiosk_smart_reallocated_sectors"),
            ("uncorrectable", "gamehendge_kiosk_smart_offline_uncorrectable"),
            ("hours", "gamehendge_kiosk_smart_power_on_hours"),
            ("crc", "gamehendge_kiosk_smart_udma_crc_errors"),
        )
        for key, name in mapping:
            if key in parsed:
                lines.append(metric(name, labels, parsed[key]))
    if not successes:
        raise RuntimeError("SMART collection failed for every member")
    lines.append(metric("gamehendge_kiosk_smart_collect_ok", "", 1))
    lines.append(
        metric("gamehendge_kiosk_smart_success_seconds", "", int(time.time()))
    )
    return "\n".join(lines) + "\n"


def publish(directory, name, data):
    directory = Path(directory)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=str(directory), delete=False
    ) as out:
        out.write(data)
        os.fchmod(out.fileno(), 0o644)
        tmp = out.name
    os.replace(tmp, str(directory / name))


def publish_failure(directory):
    publish(
        directory,
        "gamehendge_kiosk_smart_status.prom",
        metric("gamehendge_kiosk_smart_collect_ok", "", 0) + "\n",
    )


if __name__ == "__main__":
    try:
        data = collect()
    except Exception:
        if len(sys.argv) > 1:
            try:
                publish_failure(sys.argv[1])
            except Exception:
                pass
        raise
    if len(sys.argv) == 1:
        print(data, end="")
    else:
        publish(sys.argv[1], "gamehendge_kiosk_smart.prom", data)
        publish(
            sys.argv[1],
            "gamehendge_kiosk_smart_status.prom",
            metric("gamehendge_kiosk_smart_collect_ok", "", 1) + "\n",
        )
