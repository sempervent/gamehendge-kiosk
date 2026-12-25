"""Read-only ZFS inventory for the node exporter textfile collector."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def read(*args):
    return subprocess.check_output(
        args, universal_newlines=True, timeout=45
    ).splitlines()


def label(value):
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def collect():
    lines = []
    for row in read("zpool", "list", "-Hp", "-o", "name,health,size,free,alloc"):
        pool, state, size, free, allocated = row.split("\t")
        labels = 'pool="' + label(pool) + '"'
        lines.append(
            "gamehendge_kiosk_pool_state{" + labels + ',state="' + label(state) + '"} 1'
        )
        for key, value in (
            ("size_bytes", size),
            ("free_bytes", free),
            ("allocated_bytes", allocated),
        ):
            if value.isdigit():
                lines.append(
                    "gamehendge_kiosk_pool_" + key + "{" + labels + "} " + value
                )
    if not lines:
        raise RuntimeError("No pools returned")
    for row in read(
        "zfs", "list", "-Hp", "-t", "filesystem,volume", "-o", "name,available"
    ):
        dataset, available = row.split("\t")
        if available.isdigit():
            lines.append(
                'gamehendge_kiosk_dataset_available_bytes{pool="'
                + label(dataset.split("/")[0])
                + '",dataset="'
                + label(dataset)
                + '"} '
                + available
            )
    lines.append("gamehendge_kiosk_zfs_success_seconds " + str(int(time.time())))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    data = collect()
    if len(sys.argv) == 1:
        print(data, end="")
    else:
        directory = Path(sys.argv[1])
        with tempfile.NamedTemporaryFile(
            mode="w", dir=str(directory), delete=False
        ) as out:
            out.write(data)
            os.fchmod(out.fileno(), 0o644)
        os.replace(out.name, str(directory / "gamehendge_kiosk_zfs.prom"))
