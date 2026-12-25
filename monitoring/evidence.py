#!/usr/bin/python3
"""Linux textfile metrics. No identities, addresses, or log messages are exported."""

import argparse
import os
import pathlib
import re
import subprocess
import tempfile
import time


def count_events(lines):
    failed = accepted = 0
    for line in lines:
        failed += bool(
            re.match(r"^Failed (password|publickey|keyboard-interactive|none)\b", line)
        )
        accepted += bool(
            re.match(
                r"^Accepted (password|publickey|keyboard-interactive|none)\b", line
            )
        )
    return failed, accepted


def journal_counts():
    run = subprocess.run
    if not any(
        run(["systemctl", "is-active", "--quiet", unit]).returncode == 0
        for unit in ("ssh.service", "sshd.service", "ssh.socket", "sshd.socket")
    ):
        raise SystemExit("No active SSH service/socket. No sample written.")
    # Avoid reporting a complete window immediately after startup.
    if float(pathlib.Path("/proc/uptime").read_text().split()[0]) < 900:
        raise SystemExit("Waiting for 15 minutes of uptime.")
    args = ["journalctl", "--quiet", "--no-pager", "-o", "cat"]
    probe = run(
        args + ["--until", "15 minutes ago", "-n", "1"],
        stdout=subprocess.PIPE,
        check=True,
        timeout=10,
    )
    if not probe.stdout.strip():
        raise SystemExit("Journal history under 15 minutes. No sample written.")
    with subprocess.Popen(
        args
        + [
            "--since",
            "15 minutes ago",
            "_COMM=sshd",
            "_COMM=sshd-session",
            "_COMM=sshd-auth",
        ],
        stdout=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    ) as proc:
        counts = count_events(proc.stdout)
        if proc.wait():
            raise SystemExit("Journal query failed. No sample written.")
    return counts


def publish(directory, kind, values):
    path = pathlib.Path(directory)
    st = path.stat()
    if (
        not path.is_absolute()
        or path.is_symlink()
        or not path.is_dir()
        or st.st_mode & 2
    ):
        raise SystemExit("Use an absolute, non-world-writable textfile directory.")
    with tempfile.NamedTemporaryFile(dir=path, mode="w", delete=False) as out:
        for key, value in values.items():
            out.write(
                "# TYPE gamehendge_%s gauge\ngamehendge_%s %d\n" % (key, key, value)
            )
        os.fchmod(out.fileno(), 0o644)
    os.replace(out.name, path / ("gamehendge_" + kind + ".prom"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["auth", "backup", "restore"])
    parser.add_argument("directory")
    args = parser.parse_args()
    if args.kind == "auth":
        failed, accepted = journal_counts()
        values = dict(
            ssh_failures_15m=failed,
            ssh_accepted_15m=accepted,
            auth_last_success_seconds=int(time.time()),
        )
    else:
        key = (
            "backup_last_success_seconds"
            if args.kind == "backup"
            else "restore_last_verified_seconds"
        )
        values = {key: int(time.time())}
    publish(args.directory, args.kind, values)
