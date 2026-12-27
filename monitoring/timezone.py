#!/usr/bin/python3
"""Optional read-only timezone collector. Does not change host time configuration."""

import argparse
import os
import tempfile
import time
from datetime import datetime
from pathlib import Path

POLICY_ZONE = "America/New_York"


def current_zone():
    env = os.environ.get("TZ")
    if env:
        return env
    localtime = Path("/etc/localtime")
    try:
        target = os.path.realpath(localtime)
    except OSError:
        target = ""
    marker = "/usr/share/zoneinfo/"
    if marker in target:
        return target.split(marker, 1)[1]
    try:
        return Path("/etc/timezone").read_text().strip()
    except OSError:
        return ""


def collect(zone=None, now=None):
    zone = current_zone() if zone is None else zone
    now = time.time() if now is None else now
    local = datetime.fromtimestamp(now).astimezone()
    delta = local.utcoffset()
    seconds = 0 if delta is None else int(delta.total_seconds())
    return {
        "zone": zone,
        "policy_match": 1 if zone == POLICY_ZONE else 0,
        "offset_seconds": seconds,
        "collected_seconds": now,
    }


def publish(directory, metrics):
    directory = Path(directory)
    status = directory.stat()
    if (
        not directory.is_absolute()
        or directory.is_symlink()
        or not directory.is_dir()
        or status.st_mode & 2
    ):
        raise SystemExit("Use an absolute, non-world-writable textfile directory.")
    fd, tmp = tempfile.mkstemp(prefix="timezone.", dir=directory)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write("# Optional timezone inventory. UTC clocks may still match policy.\n")
            handle.write("# TYPE gamehendge_timezone_policy_match gauge\n")
            handle.write(f"gamehendge_timezone_policy_match {metrics['policy_match']}\n")
            handle.write("# TYPE gamehendge_timezone_offset_seconds gauge\n")
            handle.write(f"gamehendge_timezone_offset_seconds {metrics['offset_seconds']}\n")
            handle.write("# TYPE gamehendge_timezone_collected_seconds gauge\n")
            handle.write(f"gamehendge_timezone_collected_seconds {metrics['collected_seconds']}\n")
            zone = metrics.get("zone") or "unknown"
            safe = "".join(ch for ch in zone if ch.isalnum() or ch in "/_+-")
            handle.write("# TYPE gamehendge_timezone_info gauge\n")
            handle.write(f'gamehendge_timezone_info{{zone="{safe}"}} 1\n')
        os.chmod(tmp, 0o644)
        os.replace(tmp, directory / "gamehendge_timezone.prom")
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    parser = argparse.ArgumentParser(description="Write optional timezone metrics.")
    parser.add_argument("--textfile", default="/var/lib/prometheus/node-exporter")
    args = parser.parse_args()
    publish(args.textfile, collect())


if __name__ == "__main__":
    main()
