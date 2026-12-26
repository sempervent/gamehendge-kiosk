#!/usr/bin/python3
"""Discover the Node Exporter textfile directory without changing exporter config."""

import pathlib
import re
import sys

DEFAULT = "/var/lib/prometheus/node-exporter"
EXPORTERS = ("node_exporter", "prometheus-node-exporter")
SAFE = re.compile(r"/[a-zA-Z0-9_./-]+")


def explicit_directories(proc="/proc"):
    dirs = set()
    root = pathlib.Path(proc)
    for path in root.glob("[0-9]*/cmdline"):
        try:
            argv = path.read_bytes().decode(errors="replace").split("\0")
        except OSError:
            continue
        if not argv or pathlib.Path(argv[0]).name not in EXPORTERS:
            continue
        for index, arg in enumerate(argv):
            if arg.startswith("--collector.textfile.directory="):
                dirs.add(arg.partition("=")[2])
            elif arg == "--collector.textfile.directory" and index + 1 < len(argv):
                dirs.add(argv[index + 1])
    return dirs


def discover(proc="/proc", default=DEFAULT):
    dirs = explicit_directories(proc)
    if len(dirs) > 1:
        raise SystemExit(
            "Expected one explicit textfile directory across running exporters. Check their arguments."
        )
    if len(dirs) == 1:
        directory = dirs.pop()
    else:
        directory = default
    if (
        not directory
        or not SAFE.fullmatch(directory)
        or ".." in directory
        or not pathlib.Path(directory).is_dir()
    ):
        raise SystemExit("Invalid or absent textfile directory.")
    return directory


def main():
    print(discover())


if __name__ == "__main__":
    try:
        main()
    except SystemExit as error:
        if error.code not in (0, None):
            print(error, file=sys.stderr)
        raise
