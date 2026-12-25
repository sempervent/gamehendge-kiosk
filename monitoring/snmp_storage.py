"""Discover supported QNAP storage tables and validate before applying."""

import argparse
import json
import socket
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlencode
from urllib.request import urlopen
from urllib.error import HTTPError, URLError

import yaml


def extend(config, module):
    entry = config["modules"][module]
    base = "1.3.6.1.2.1.25.2.3.1."
    walk = entry.setdefault("walk", [])
    metrics = entry.setdefault("metrics", [])
    for i in (3, 4, 5, 6):
        if not any(
            (base + str(i) + ".").startswith(str(oid).strip(".") + ".") for oid in walk
        ):
            walk.append(base + str(i))
    for i, suffix in enumerate(("AllocationUnits", "Size", "Used"), 4):
        name = "hrStorage" + suffix
        if any(m["name"] == name for m in metrics):
            continue
        metrics.append(
            dict(
                name=name,
                oid=base + str(i),
                type="gauge",
                help="Host storage " + suffix,
                indexes=[dict(labelname="hrStorageIndex", type="gauge")],
                lookups=[
                    dict(
                        labels=["hrStorageIndex"],
                        labelname="hrStorageDescr",
                        oid=base + "3",
                        type="DisplayString",
                    )
                ],
            )
        )
    return config


# QNAP NAS-MIB: Storage Manager, extended system volume table, legacy system table.
LAYOUTS = {
    "manager": ("1.3.6.1.4.1.24681.1.4.1.1.1.2.3.2.1.", 8, 3, 4, 5, False),
    "extended": ("1.3.6.1.4.1.24681.1.3.17.1.", 2, 4, 5, 6, False),
    "legacy": ("1.3.6.1.4.1.24681.1.2.17.1.", 2, 4, 5, 6, True),
}
PREFIX = "gamehendge_qnap_volume_"

# Independent table sources. Volume layouts stay first-class; pools, RAID and disks
# are selected separately. QTS 5 uses enterprises.55062; earlier NAS-MIB uses 24681.
QTS5 = {
    "volume": {
        "base": "1.3.6.1.4.1.55062.1.10.9.1.",
        "index": "qnapVolumeIndex",
        "name_oid": 8,
        "name_label": "qnapVolumeName",
        "fields": (
            ("gamehendge_qnap_volume_size_bytes", 3, "gauge"),
            ("gamehendge_qnap_volume_free_bytes", 4, "gauge"),
            ("gamehendge_qnap_volume_state", 5, "DisplayString"),
        ),
    },
    "pool": {
        "base": "1.3.6.1.4.1.55062.1.10.7.1.",
        "index": "qnapPoolIndex",
        "name_oid": 2,
        "name_label": "qnapPoolID",
        "name_type": "gauge",
        "fields": (
            ("gamehendge_qnap_pool_size_bytes", 3, "gauge"),
            ("gamehendge_qnap_pool_free_bytes", 4, "gauge"),
            ("gamehendge_qnap_pool_status", 5, "gauge"),
        ),
    },
    "raid": {
        "base": "1.3.6.1.4.1.55062.1.10.5.1.",
        "index": "qnapRaidIndex",
        "name_oid": 3,
        "name_label": "qnapRaidName",
        "fields": (
            ("gamehendge_qnap_raid_id", 2, "gauge"),
            ("gamehendge_qnap_raid_state", 4, "DisplayString"),
            ("gamehendge_qnap_raid_size_bytes", 5, "gauge"),
            ("gamehendge_qnap_raid_level", 7, "DisplayString"),
        ),
    },
    "disk": {
        "base": "1.3.6.1.4.1.55062.1.10.2.1.",
        "index": "qnapDiskIndex",
        "name_oid": 4,
        "name_label": "qnapDiskName",
        "fields": (
            ("gamehendge_qnap_disk_id", 2, "gauge"),
            ("gamehendge_qnap_disk_model", 4, "DisplayString"),
            ("gamehendge_qnap_disk_status", 7, "DisplayString"),
            ("gamehendge_qnap_disk_temperature_text", 8, "DisplayString"),
            ("gamehendge_qnap_disk_capacity_bytes", 9, "gauge"),
        ),
    },
}
MANAGER = {
    "pool": {
        "base": "1.3.6.1.4.1.24681.1.4.1.1.1.2.2.2.1.",
        "index": "qnapPoolIndex",
        "name_oid": 2,
        "name_label": "qnapPoolID",
        "name_type": "gauge",
        "fields": (
            ("gamehendge_qnap_pool_size_bytes", 3, "gauge"),
            ("gamehendge_qnap_pool_free_bytes", 4, "gauge"),
            ("gamehendge_qnap_pool_status", 5, "gauge"),
        ),
    },
    "raid": {
        "base": "1.3.6.1.4.1.24681.1.4.1.1.1.2.1.2.1.",
        "index": "qnapRaidIndex",
        "name_oid": 2,
        "name_label": "qnapRaidID",
        "name_type": "gauge",
        "fields": (
            ("gamehendge_qnap_raid_size_bytes", 3, "gauge"),
            ("gamehendge_qnap_raid_free_bytes", 4, "gauge"),
            ("gamehendge_qnap_raid_state", 5, "DisplayString"),
            ("gamehendge_qnap_raid_level", 7, "DisplayString"),
        ),
    },
    "disk": {
        "base": "1.3.6.1.4.1.24681.1.4.1.1.1.1.5.2.1.",
        "index": "qnapDiskIndex",
        "name_oid": 8,
        "name_label": "qnapDiskName",
        "fields": (
            ("gamehendge_qnap_disk_id", 2, "gauge"),
            ("gamehendge_qnap_disk_smart", 5, "gauge"),
            ("gamehendge_qnap_disk_temperature", 6, "gauge"),
            ("gamehendge_qnap_disk_model", 8, "DisplayString"),
            ("gamehendge_qnap_disk_capacity_bytes", 9, "gauge"),
        ),
    },
}
IDENTITY = (
    ("sysDescr", "1.3.6.1.2.1.1.1.0", "DisplayString"),
    ("sysName", "1.3.6.1.2.1.1.5.0", "DisplayString"),
    ("gamehendge_qnap_model", "1.3.6.1.4.1.55062.1.12.3.0", "DisplayString"),
    ("gamehendge_qnap_firmware", "1.3.6.1.4.1.55062.1.12.6.0", "DisplayString"),
    ("gamehendge_qnap_hostname", "1.3.6.1.4.1.55062.1.12.4.0", "DisplayString"),
    ("gamehendge_qnap_model", "1.3.6.1.4.1.24681.1.3.12.0", "DisplayString"),
    ("gamehendge_qnap_hostname", "1.3.6.1.4.1.24681.1.3.13.0", "DisplayString"),
)


def _walk_has(walk, oid):
    return any((oid + ".").startswith(str(item).strip(".") + ".") or str(item).strip(".") == oid for item in walk)


def add_metric(entry, metric):
    metrics = entry.setdefault("metrics", [])
    if any(m["name"] == metric["name"] for m in metrics):
        return
    metrics.append(metric)
    walk = entry.setdefault("walk", [])
    oid = metric["oid"]
    if not _walk_has(walk, oid):
        walk.append(oid)


def extend_qnap(config, module, layout):
    base, descr, total, free, status, legacy = LAYOUTS[layout]
    entry = config["modules"][module]
    walk = entry.setdefault("walk", [])
    metrics = entry.setdefault("metrics", [])
    metrics[:] = [m for m in metrics if not m["name"].startswith(PREFIX)]
    for column in (descr, total, free, status):
        oid = base + str(column)
        if not any((oid + ".").startswith(str(w).strip(".") + ".") for w in walk):
            walk.append(oid)
    for field, column, kind in (
        (
            "size_text" if legacy else "size_bytes",
            total,
            "DisplayString" if legacy else "gauge",
        ),
        (
            "free_text" if legacy else "free_bytes",
            free,
            "DisplayString" if legacy else "gauge",
        ),
        ("state", status, "DisplayString"),
    ):
        metrics.append(
            {
                "name": PREFIX + field,
                "oid": base + str(column),
                "type": kind,
                "help": "QNAP reported volume " + field,
                "indexes": [{"labelname": "qnapVolumeIndex", "type": "gauge"}],
                "lookups": [
                    {
                        "labels": ["qnapVolumeIndex"],
                        "labelname": "qnapVolumeName",
                        "oid": base + str(descr),
                        "type": "DisplayString",
                    }
                ],
            }
        )
    return config


def extend_table(config, module, spec):
    entry = config["modules"][module]
    name_type = spec.get("name_type", "DisplayString")
    lookup = {
        "labels": [spec["index"]],
        "labelname": spec["name_label"],
        "oid": spec["base"] + str(spec["name_oid"]),
        "type": name_type,
    }
    walk = entry.setdefault("walk", [])
    name_oid = spec["base"] + str(spec["name_oid"])
    if not _walk_has(walk, name_oid):
        walk.append(name_oid)
    for name, column, kind in spec["fields"]:
        add_metric(
            entry,
            {
                "name": name,
                "oid": spec["base"] + str(column),
                "type": kind,
                "help": name.replace("_", " "),
                "indexes": [{"labelname": spec["index"], "type": "gauge"}],
                "lookups": [lookup],
            },
        )
    return config


def extend_identity(config, module, name, oid, kind):
    entry = config["modules"][module]
    get = entry.setdefault("get", [])
    if oid not in get:
        get.append(oid)
    add_metric(
        entry,
        {
            "name": name,
            "oid": oid,
            "type": kind,
            "help": name.replace("_", " "),
        },
    )
    return config


def label_value(labels, name):
    match = re.search(r"(?:^|,)" + re.escape(name) + r'=("(?:[^"\\]|\\.)*")', labels)
    if match:
        return json.loads(match.group(1))
    return ""


def qnap_rows(text):
    rows = {}
    for line in text.splitlines():
        match = re.match(r"^(" + PREFIX + r"\w+)\{(.*)\} (\S+)", line)
        if not match:
            continue
        metric, labels, value = match.groups()
        idx = label_value(labels, "qnapVolumeIndex")
        if not idx:
            continue
        field = metric[len(PREFIX) :]
        row = rows.setdefault(
            idx, {"name": label_value(labels, "qnapVolumeName") or "Volume " + idx}
        )
        if field.endswith("_text") or field == "state":
            row[field] = label_value(labels, metric)
        else:
            row[field] = float(value)

    # String sizes remain strings and are shown exactly as the appliance reports them.
    def complete(row):
        if (
            row.get("size_bytes", 0) > 0
            and 0 <= row.get("free_bytes", -1) <= row["size_bytes"]
        ):
            return True
        return bool(
            re.fullmatch(
                r"\d+(?:[.,]\d+)?\s*(?:[KMGTPE]i?B|B)", row.get("size_text", ""), re.I
            )
            and re.fullmatch(
                r"\d+(?:[.,]\d+)?\s*(?:[KMGTPE]i?B|B)", row.get("free_text", ""), re.I
            )
        )

    return {idx: row for idx, row in rows.items() if complete(row)}


def table_rows(text, prefix, index_label):
    rows = {}
    pattern = re.compile(r"^(" + re.escape(prefix) + r"\w+)\{(.*)\} (\S+)")
    for line in text.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        metric, labels, value = match.groups()
        idx = label_value(labels, index_label)
        if not idx:
            continue
        row = rows.setdefault(idx, {})
        field = metric[len(prefix) :]
        labeled = label_value(labels, metric)
        row[field] = labeled if labeled else float(value)
    return rows


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def read_table(text):
    values = {}
    for line in text.splitlines():
        match = re.match(r"^hrStorage(AllocationUnits|Size|Used)\{(.*)\} (\S+)", line)
        if not match:
            continue
        key, labels, value = match.groups()
        idx = re.search(r'hrStorageIndex="(\d+)"', labels)
        descr = label_value(labels, "hrStorageDescr")
        if (
            idx
            and descr
            and not any(
                word in descr.lower()
                for word in (
                    "physical memory",
                    "virtual memory",
                    "swap space",
                    "memory buffers",
                    "cached memory",
                    "shared memory",
                    "ram",
                    "swap",
                )
            )
        ):
            values.setdefault(idx[1], {})[key] = float(value)
    return [
        i
        for i, v in values.items()
        if v.get("AllocationUnits", 0) > 0
        and v.get("Size", -1) >= 0
        and 0 <= v.get("Used", -1) <= v["Size"]
    ]


def free_port():
    """Request an unoccupied loopback port from the kernel."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_exporter(image, test, path, query):
    """Use a fresh port on each attempt; remove only the test container."""
    for attempt in range(3):
        port = free_port()
        address = f"127.0.0.1:{port}"
        print("Temporary exporter:", address, flush=True)
        cid = docker(
            "run",
            "-d",
            "--network",
            "host",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-v",
            str(test) + ":" + path + ":ro",
            image,
            "--config.file=" + path,
            "--web.listen-address=" + address,
        )
        try:
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                # A running container alone is insufficient. Confirm its own listener.
                log = subprocess.run(
                    ["docker", "logs", cid], capture_output=True, text=True, check=False
                )
                output = log.stdout + log.stderr
                if "address already in use" in output.lower():
                    print("Port became occupied during startup. Retrying.")
                    break
                if any(
                    "Listening on" in line and address in line
                    for line in output.splitlines()
                ):
                    with urlopen(
                        "http://" + address + "/snmp?" + query, timeout=25
                    ) as resp:
                        return resp.read().decode()
                if docker("inspect", "-f", "{{.State.Running}}", cid) != "true":
                    raise SystemExit(
                        "Test exporter exited before listening. Live module unchanged."
                    )
                time.sleep(0.25)
            else:
                raise SystemExit(
                    "Test exporter did not become ready. Live module unchanged."
                )
        finally:
            subprocess.run(
                ["docker", "rm", "-f", cid],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    raise SystemExit(
        "Could not obtain a test listener after three attempts. Live module unchanged."
    )


def probe(image, original, module, query, path, mutate):
    cfg = yaml.safe_load(original)
    mutate(cfg, module)
    proposed = yaml.safe_dump(cfg, sort_keys=False).encode()
    with tempfile.TemporaryDirectory() as tmp:
        test = Path(tmp) / "snmp.yml"
        test.write_bytes(proposed)
        test.chmod(0o600)
        try:
            text = test_exporter(image, test, path, query)
        except (HTTPError, URLError, TimeoutError) as exc:
            print("Scrape failed:", type(exc).__name__)
            return None, None
    if not re.search(r"^sysUpTime(?:\{| )", text, re.M):
        print("Uptime not returned; skipping")
        return None, None
    return proposed, text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("container", "module", "auth", "target"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    info = json.loads(docker("inspect", args.container))[0]
    path = "/etc/snmp_exporter/snmp.yml"
    mounts = [
        m
        for m in info["Mounts"]
        if m["Type"] == "bind" and m["Destination"] in (path, "/etc/snmp_exporter")
    ]
    if len(mounts) != 1 or any(
        a.startswith("--config.file") and a != "--config.file=" + path
        for a in info["Args"]
    ):
        raise SystemExit("Expected one default snmp.yml bind mount. No changes.")
    m = mounts[0]
    live = Path(m["Source"]) / Path(path).relative_to(m["Destination"])
    if live.is_symlink() or not live.is_file() or live.stat().st_nlink != 1:
        raise SystemExit("Expected a regular snmp.yml. No changes.")
    original = live.read_bytes()
    try:
        cfg = yaml.safe_load(original)
        if args.auth not in cfg["auths"] or args.module not in cfg["modules"]:
            raise KeyError()
    except (yaml.YAMLError, TypeError, KeyError, AttributeError):
        raise SystemExit("Check YAML, module and auth names. No changes.") from None
    query = urlencode(dict(auth=args.auth, module=args.module, target=args.target))
    selected = []
    candidate_cfg = yaml.safe_load(original)

    def consider(label, mutate, accept):
        print("Probing", label, flush=True)
        proposed, text = probe(
            info["Image"], original, args.module, query, path, mutate
        )
        if not text:
            return False
        result = accept(text)
        if not result:
            print("No complete", label, "rows")
            return False
        print(result)
        mutate(candidate_cfg, args.module)
        selected.append(label)
        return True

    volume_selected = False
    for layout, spec in (("qts5-volume", QTS5["volume"]),):
        if consider(
            layout,
            lambda cfg, module, spec=spec: extend_table(cfg, module, spec),
            lambda text: (
                str(len(rows)) + " complete QNAP volume rows"
                if (rows := qnap_rows(text))
                else ""
            ),
        ):
            volume_selected = True
            break
    if not volume_selected:
        for layout in LAYOUTS:
            if consider(
                layout,
                lambda cfg, module, layout=layout: extend_qnap(cfg, module, layout),
                lambda text: (
                    (
                        str(len(rows))
                        + " complete QNAP volume rows\n"
                        + "\n".join(
                            idx + " " + json.dumps(row, ensure_ascii=True)
                            for idx, row in rows.items()
                        )
                    )
                    if (rows := qnap_rows(text))
                    else ""
                ),
            ):
                volume_selected = True
                break

    for family, sources in (
        ("pool", (("qts5-pool", QTS5["pool"]), ("manager-pool", MANAGER["pool"]))),
        ("raid", (("qts5-raid", QTS5["raid"]), ("manager-raid", MANAGER["raid"]))),
        ("disk", (("qts5-disk", QTS5["disk"]), ("manager-disk", MANAGER["disk"]))),
    ):
        for label, spec in sources:
            prefix = {
                "pool": "gamehendge_qnap_pool_",
                "raid": "gamehendge_qnap_raid_",
                "disk": "gamehendge_qnap_disk_",
            }[family]
            index = spec["index"]
            if consider(
                label,
                lambda cfg, module, spec=spec: extend_table(cfg, module, spec),
                lambda text, prefix=prefix, index=index: (
                    str(len(rows)) + " " + prefix + "rows"
                    if (rows := table_rows(text, prefix, index))
                    else ""
                ),
            ):
                break

    consider(
        "host-resources",
        lambda cfg, module: extend(cfg, module),
        lambda text: (
            (
                str(len(indexes))
                + " complete storage rows\n"
                + "\n".join(
                    line for line in text.splitlines() if line.startswith("hrStorageSize{")
                )
            )
            if (indexes := read_table(text))
            else ""
        ),
    )

    for name, oid, kind in IDENTITY:
        consider(
            name + " " + oid,
            lambda cfg, module, name=name, oid=oid, kind=kind: extend_identity(
                cfg, module, name, oid, kind
            ),
            lambda text, name=name: (
                "identity " + name if re.search(r"^" + re.escape(name) + r"(?:\{| )", text, re.M) else ""
            ),
        )

    if not selected:
        raise SystemExit(
            "No supported storage table returned complete data. Live module unchanged."
        )
    print("Selected sources:", ", ".join(selected))
    candidate = yaml.safe_dump(candidate_cfg, sort_keys=False).encode()
    if yaml.safe_load(original) == yaml.safe_load(candidate):
        print("Live definitions already match the tested configuration. No changes.")
        return
    if not args.apply:
        print("Test only. Add --apply after confirming the expected volumes.")
        return
    if live.read_bytes() != original:
        raise SystemExit("Configuration changed during test. No changes.")
    with tempfile.NamedTemporaryFile(
        prefix="snmp-backup-", dir=live.parent, delete=False
    ) as backup:
        backup.write(original)
    print("Private backup:", backup.name)
    try:
        # Keep the inode for single-file bind mounts.
        live.write_bytes(candidate)
        docker("restart", args.container)
        time.sleep(3)
        if docker("inspect", "-f", "{{.State.Running}}", args.container) != "true":
            raise RuntimeError("Exporter failed to start")
    except BaseException:
        shutil.copyfile(backup.name, live)
        docker("restart", args.container)
        raise
    print("Exporter restarted. Verify the next Prometheus scrape.")


if __name__ == "__main__":
    main()
