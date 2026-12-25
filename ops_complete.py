"""Record operator completion without exposing an unauthenticated mutation API."""

import argparse
import json
import os
import time
from pathlib import Path

STATUSES = (
    "acknowledged",
    "investigation-completed",
    "maintenance-planned",
    "maintenance-completed",
    "telemetry-verified",
)


def completions_path():
    configured = os.getenv("OPS_COMPLETIONS")
    if configured:
        return Path(configured)
    root = Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state"))
    return root / "gamehendge-console" / "completions.json"


def load(path=None):
    file = Path(path or completions_path())
    if not file.is_file():
        return {}
    data = json.loads(file.read_text())
    return data if isinstance(data, dict) else {}


def save(records, path=None):
    file = Path(path or completions_path())
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n")
    tmp.replace(file)
    return file


def record(incident_id, status, note="", path=None, now=None):
    if status not in STATUSES:
        raise ValueError("Unsupported completion status")
    if ":" not in incident_id:
        raise ValueError("Incident identity must be ruleId:resourceId")
    records = load(path)
    records[incident_id] = {
        "status": status,
        "note": note,
        "at": time.time() if now is None else now,
        "source": "ops_complete.py",
    }
    save(records, path)
    return records[incident_id]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Record a private operator completion. This does not change infrastructure."
    )
    parser.add_argument("incident_id")
    parser.add_argument("status", choices=STATUSES)
    parser.add_argument("--note", default="")
    parser.add_argument("--path")
    args = parser.parse_args(argv)
    saved = record(args.incident_id, args.status, args.note, args.path)
    print(json.dumps({"id": args.incident_id, **saved}, indent=2))


if __name__ == "__main__":
    main()
