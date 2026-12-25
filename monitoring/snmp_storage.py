"""Test an existing SNMP module with HOST-RESOURCES storage metrics before applying."""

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
        if idx and 'hrStorageDescr="' in labels:
            values.setdefault(idx[1], {})[key] = float(value)
    return [
        i
        for i, v in values.items()
        if v.get("AllocationUnits", 0) > 0
        and v.get("Size", 0) > 0
        and 0 <= v.get("Used", -1) <= v["Size"]
    ]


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
        candidate = yaml.safe_dump(extend(cfg, args.module), sort_keys=False).encode()
    except (yaml.YAMLError, TypeError, KeyError, AttributeError):
        raise SystemExit("Check YAML, module and auth names. No changes.") from None
    if yaml.safe_load(original) == yaml.safe_load(candidate):
        print("Storage definitions already present. No changes.")
        return
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 19117))
    query = urlencode(dict(auth=args.auth, module=args.module, target=args.target))
    with tempfile.TemporaryDirectory() as tmp:
        test = Path(tmp) / "snmp.yml"
        test.write_bytes(candidate)
        test.chmod(0o600)
        cid = docker(
            "run",
            "--rm",
            "-d",
            "--network",
            "host",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-v",
            str(test) + ":" + path + ":ro",
            info["Image"],
            "--config.file=" + path,
            "--web.listen-address=127.0.0.1:19117",
        )
        try:
            time.sleep(2)
            if docker("inspect", "-f", "{{.State.Running}}", cid) != "true":
                raise SystemExit("Test exporter failed. No changes.")
            with urlopen("http://127.0.0.1:19117/snmp?" + query, timeout=25) as resp:
                text = resp.read().decode()
            indexes = read_table(text)
            if not indexes or not re.search(r"^sysUpTime(?:\{| )", text, re.M):
                raise SystemExit(
                    "No complete storage rows or uptime. Live module unchanged."
                )
            print(
                len(indexes),
                "complete storage rows. Verify descriptions include your volumes:",
            )
            for line in text.splitlines():
                if line.startswith("hrStorageSize{"):
                    print(line)
        finally:
            subprocess.run(
                ["docker", "rm", "-f", cid],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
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
