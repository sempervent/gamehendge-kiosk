"""Read-only ZFS inventory for the node exporter textfile collector."""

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
SCAN_DONE = re.compile(
    r"^scan:\s+(scrub|resilver)\s+repaired\s+(\S+)\s+in\s+(.+?)\s+with\s+(\d+)\s+errors\s+on\s+(.+)$",
    re.I,
)
SCAN_NONE = re.compile(r"^scan:\s+none requested\s*$", re.I)
SCAN_ACTIVE = re.compile(r"^scan:\s+(scrub|resilver)\s+in progress\b", re.I)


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


def pool_labels(pool):
    return 'pool="' + label(pool) + '"'


def parse_status(lines):
    pools = {}
    pool = None
    in_config = False
    for raw in lines:
        line = raw.rstrip("\n")
        stripped = line.strip()
        if stripped.startswith("pool:"):
            pool = stripped.split(":", 1)[1].strip()
            pools[pool] = {
                "state": "",
                "status": "",
                "errors": "",
                "scan": {},
                "topology": [],
                "members": [],
            }
            in_config = False
            continue
        if pool is None:
            continue
        if stripped.startswith("state:"):
            pools[pool]["state"] = stripped.split(":", 1)[1].strip()
            continue
        if stripped.startswith("status:"):
            pools[pool]["status"] = stripped.split(":", 1)[1].strip()
            continue
        if stripped.startswith("scan:"):
            pools[pool]["scan"] = parse_scan(stripped)
            continue
        if stripped.startswith("errors:"):
            pools[pool]["errors"] = stripped.split(":", 1)[1].strip()
            in_config = False
            continue
        if stripped == "config:":
            in_config = True
            continue
        if not in_config:
            continue
        match = STATUS_ROW.match(line)
        if not match:
            continue
        name, state, read_err, write_err, cksum_err = match.groups()
        name = name.strip()
        if name == pool:
            continue
        if VDEV.match(name.split("/")[-1]):
            pools[pool]["topology"].append(name.split("/")[-1])
            continue
        if name.lower() in ("logs", "spares", "cache", "special"):
            pools[pool]["topology"].append(name.lower())
            continue
        pools[pool]["members"].append(
            {
                "disk": disk_id(name),
                "path": name,
                "state": state,
                "read": None if read_err == "-" else read_err,
                "write": None if write_err == "-" else write_err,
                "checksum": None if cksum_err == "-" else cksum_err,
            }
        )
    return pools


def parse_scan(line):
    text = (line or "").strip()
    if SCAN_NONE.match(text):
        return {"state": "none-requested", "kind": None}
    active = SCAN_ACTIVE.match(text)
    if active:
        return {"state": "in-progress", "kind": active.group(1).lower(), "raw": text}
    done = SCAN_DONE.match(text)
    if not done:
        return {"state": "unparsed", "raw": text}
    kind, repaired, duration, errors, finished = done.groups()
    return {
        "state": "completed",
        "kind": kind.lower(),
        "repaired": repaired,
        "duration": duration.strip(),
        "errors": int(errors),
        "finishedLocal": finished.strip(),
        "timezone": "unspecified",
    }


def status_lines():
    try:
        return read("zpool", "status", "-P")
    except (subprocess.CalledProcessError, OSError):
        return read("zpool", "status")


def collect():
    lines = []
    pools = []
    for row in read("zpool", "list", "-Hp", "-o", "name,health,size,free,alloc"):
        pool, state, size, free, allocated = row.split("\t")
        pools.append(pool)
        labels = pool_labels(pool)
        lines.append(
            metric(
                "gamehendge_kiosk_pool_state",
                labels + ',state="' + label(state) + '"',
                1,
            )
        )
        for key, value in (
            ("size_bytes", size),
            ("free_bytes", free),
            ("allocated_bytes", allocated),
        ):
            if value.isdigit():
                lines.append(metric("gamehendge_kiosk_pool_" + key, labels, value))
    if not lines:
        raise RuntimeError("No pools returned")
    for row in read(
        "zfs",
        "list",
        "-Hp",
        "-t",
        "filesystem,volume",
        "-o",
        "name,used,available,referenced,mountpoint",
    ):
        parts = row.split("\t")
        if len(parts) < 3:
            continue
        dataset, used, available = parts[0], parts[1], parts[2]
        labels = (
            'pool="'
            + label(dataset.split("/")[0])
            + '",dataset="'
            + label(dataset)
            + '"'
        )
        if available.isdigit():
            lines.append(
                metric("gamehendge_kiosk_dataset_available_bytes", labels, available)
            )
        if used.isdigit():
            lines.append(metric("gamehendge_kiosk_dataset_used_bytes", labels, used))
    try:
        status = parse_status(status_lines())
    except (subprocess.CalledProcessError, OSError, RuntimeError):
        status = {}
    for pool in pools:
        info = status.get(pool) or {}
        labels = pool_labels(pool)
        topology = ",".join(info.get("topology") or [])
        if topology:
            lines.append(
                metric(
                    "gamehendge_kiosk_pool_topology",
                    labels + ',topology="' + label(topology) + '"',
                    1,
                )
            )
        members = info.get("members") or []
        lines.append(
            metric("gamehendge_kiosk_pool_member_count", labels, len(members))
        )
        scan = info.get("scan") or {}
        if scan.get("state"):
            lines.append(
                metric(
                    "gamehendge_kiosk_pool_scan_state",
                    labels + ',state="' + label(str(scan.get("state"))) + '"',
                    1,
                )
            )
        if scan.get("errors") is not None:
            lines.append(
                metric("gamehendge_kiosk_pool_scan_errors", labels, scan.get("errors"))
            )
        if info.get("errors"):
            known_none = 1 if "no known data errors" in str(info.get("errors")).lower() else 0
            lines.append(
                metric("gamehendge_kiosk_pool_known_data_errors_none", labels, known_none)
            )
        for member in members:
            disk = member["disk"]
            member_labels = labels + ',disk="' + label(disk) + '"'
            lines.append(
                metric("gamehendge_kiosk_device_present", member_labels, 1)
            )
            lines.append(
                metric(
                    "gamehendge_kiosk_device_state",
                    member_labels + ',state="' + label(member["state"]) + '"',
                    1,
                )
            )
            for key in ("read", "write", "checksum"):
                value = member[key]
                if value is not None and str(value).isdigit():
                    lines.append(
                        metric(
                            "gamehendge_kiosk_device_" + key + "_errors",
                            member_labels,
                            value,
                        )
                    )
    lines.append(metric("gamehendge_kiosk_zfs_collect_success", "", 1))
    lines.append(
        metric("gamehendge_kiosk_zfs_success_seconds", "", int(time.time()))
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
        "gamehendge_kiosk_zfs_status.prom",
        metric("gamehendge_kiosk_zfs_collect_success", "", 0) + "\n",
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
        publish(sys.argv[1], "gamehendge_kiosk_zfs.prom", data)
        publish(
            sys.argv[1],
            "gamehendge_kiosk_zfs_status.prom",
            metric("gamehendge_kiosk_zfs_collect_success", "", 1) + "\n",
        )
