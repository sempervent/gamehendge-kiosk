"""Record private maintenance intent. This does not change infrastructure."""

import argparse
import json
import os
import time
from pathlib import Path

from ops_maint import STATES, normalize_record, register_path


def load(path=None):
    file = Path(path or register_path())
    if not file.is_file():
        return {"schema": "gamehendge.maintenance.v1", "records": []}
    payload = json.loads(file.read_text())
    if isinstance(payload, list):
        return {"schema": "gamehendge.maintenance.v1", "records": payload}
    if isinstance(payload, dict):
        payload.setdefault("schema", "gamehendge.maintenance.v1")
        payload.setdefault("records", [])
        return payload
    return {"schema": "gamehendge.maintenance.v1", "records": []}


def save(payload, path=None):
    file = Path(path or register_path())
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(file)
    os.chmod(file, 0o600)
    return file


def record(entry, path=None, now=None):
    normalized = normalize_record(entry, "ops_maint_record.py")
    if not normalized:
        raise ValueError("Maintenance record requires a target")
    if normalized.get("state") and normalized["state"] not in STATES:
        raise ValueError("Unsupported maintenance state")
    payload = load(path)
    records = [row for row in payload.get("records") or [] if row.get("id") != normalized["id"]]
    normalized["recordedAt"] = time.time() if now is None else now
    records.append(normalized)
    payload["records"] = records
    save(payload, path)
    return normalized


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Record operator maintenance intent without mutating infrastructure."
    )
    parser.add_argument("target")
    parser.add_argument("state", choices=STATES)
    parser.add_argument("--id")
    parser.add_argument("--reason", default="")
    parser.add_argument("--expected-start", type=float)
    parser.add_argument("--actual-start", type=float)
    parser.add_argument("--expected-completion", type=float)
    parser.add_argument("--actual-completion", type=float)
    parser.add_argument("--dependency", action="append", default=[])
    parser.add_argument("--recovery-status", default="unknown")
    parser.add_argument("--path")
    parser.add_argument("--synthetic", action="store_true")
    args = parser.parse_args(argv)
    saved = record(
        {
            "id": args.id or f"maint:{args.target}",
            "target": args.target,
            "state": args.state,
            "reason": args.reason,
            "expectedStart": args.expected_start,
            "actualStart": args.actual_start,
            "expectedCompletion": args.expected_completion,
            "actualCompletion": args.actual_completion,
            "dependencies": args.dependency,
            "recoveryStatus": args.recovery_status,
            "synthetic": args.synthetic,
        },
        args.path,
    )
    print(json.dumps(saved, indent=2))


if __name__ == "__main__":
    main()
