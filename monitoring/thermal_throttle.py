#!/usr/bin/python3
"""Optional read-only CPU throttle duration collector. Does not clear kernel counters."""

import argparse
import os
import tempfile
import time
from pathlib import Path

SYS_CPU = Path("/sys/devices/system/cpu")


def _read_int(path):
    try:
        return int(Path(path).read_text().strip())
    except (OSError, ValueError):
        return None


def _cpu_dirs(root=SYS_CPU):
    rows = []
    for path in sorted(root.glob("cpu[0-9]*")):
        if not path.is_dir():
            continue
        suffix = path.name[3:]
        if not suffix.isdigit():
            continue
        rows.append(path)
    return rows


def collect(root=SYS_CPU):
    packages = {}
    cores = {}
    for cpu in _cpu_dirs(root):
        throttle = cpu / "thermal_throttle"
        package_id = _read_int(cpu / "topology" / "physical_package_id")
        core_id = _read_int(cpu / "topology" / "core_id")
        if package_id is None:
            package_id = 0
        package = packages.setdefault(
            package_id,
            {
                "count": None,
                "total_ms": None,
                "max_ms": None,
            },
        )
        count = _read_int(throttle / "package_throttle_count")
        total_ms = _read_int(throttle / "package_throttle_total_time_ms")
        max_ms = _read_int(throttle / "package_throttle_max_time_ms")
        if count is not None:
            package["count"] = count
        if total_ms is not None:
            package["total_ms"] = total_ms
        if max_ms is not None:
            package["max_ms"] = max_ms
        if core_id is None:
            continue
        core = cores.setdefault(
            (package_id, core_id),
            {"count": None, "total_ms": None, "max_ms": None},
        )
        core_count = _read_int(throttle / "core_throttle_count")
        core_total = _read_int(throttle / "core_throttle_total_time_ms")
        core_max = _read_int(throttle / "core_throttle_max_time_ms")
        if core_count is not None:
            core["count"] = core_count
        if core_total is not None:
            core["total_ms"] = core_total
        if core_max is not None:
            core["max_ms"] = core_max
    metrics = []
    for package_id, values in sorted(packages.items()):
        labels = f'package="{package_id}"'
        if values["count"] is not None:
            metrics.append(
                ("gamehendge_cpu_package_throttles_total", labels, values["count"], "counter")
            )
        if values["total_ms"] is not None:
            metrics.append(
                (
                    "gamehendge_cpu_package_throttle_seconds_total",
                    labels,
                    values["total_ms"] / 1000.0,
                    "counter",
                )
            )
        if values["max_ms"] is not None:
            metrics.append(
                (
                    "gamehendge_cpu_package_throttle_max_seconds",
                    labels,
                    values["max_ms"] / 1000.0,
                    "gauge",
                )
            )
    for (package_id, core_id), values in sorted(cores.items()):
        labels = f'package="{package_id}",core="{core_id}"'
        if values["count"] is not None:
            metrics.append(
                ("gamehendge_cpu_core_throttles_total", labels, values["count"], "counter")
            )
        if values["total_ms"] is not None:
            metrics.append(
                (
                    "gamehendge_cpu_core_throttle_seconds_total",
                    labels,
                    values["total_ms"] / 1000.0,
                    "counter",
                )
            )
        if values["max_ms"] is not None:
            metrics.append(
                (
                    "gamehendge_cpu_core_throttle_max_seconds",
                    labels,
                    values["max_ms"] / 1000.0,
                    "gauge",
                )
            )
    metrics.append(
        (
            "gamehendge_cpu_throttle_collected_seconds",
            "",
            time.time(),
            "gauge",
        )
    )
    return metrics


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
    fd, tmp = tempfile.mkstemp(prefix="thermal.", dir=directory)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(
                "# Optional CPU throttle duration. Counters reset on reboot.\n"
            )
            handle.write(
                "# Duration is time spent throttled, not lost computational throughput.\n"
            )
            seen = set()
            for name, labels, value, kind in metrics:
                if name not in seen:
                    handle.write(f"# TYPE {name} {kind}\n")
                    seen.add(name)
                if labels:
                    handle.write(f"{name}{{{labels}}} {value}\n")
                else:
                    handle.write(f"{name} {value}\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, directory / "gamehendge_thermal_throttle.prom")
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    parser = argparse.ArgumentParser(
        description="Write optional CPU throttle duration metrics."
    )
    parser.add_argument("--textfile", default="/var/lib/prometheus/node-exporter")
    parser.add_argument("--sys-cpu", default=str(SYS_CPU))
    args = parser.parse_args()
    publish(args.textfile, collect(Path(args.sys_cpu)))


if __name__ == "__main__":
    main()
