#!/usr/bin/env python3
"""Publish a bounded Gatus receipt from a statuses JSON file.

This collector does not open a Docker socket, does not bind a network port, and
does not grant the kiosk SSH credentials. Run it on the Gatus host or feed it a
previously fetched statuses file.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ops_gatus
import ops_handoff


def main():
    parser = argparse.ArgumentParser(description="Publish a restricted Gatus receipt.")
    parser.add_argument("--statuses", help="Path to Gatus /api/v1/endpoints/statuses JSON")
    parser.add_argument("--output", required=True, help="Destination receipt path")
    parser.add_argument("--collector-id", default="gatus-loopback-collector")
    parser.add_argument("--source-host", default="errand-wolfe")
    parser.add_argument("--provenance", default="independent-collector")
    args = parser.parse_args()
    if args.statuses:
        rows = json.loads(Path(args.statuses).read_text())
    else:
        rows = json.load(sys.stdin)
    if not isinstance(rows, list):
        raise SystemExit("Gatus statuses must be a list")
    observations = ops_gatus.from_statuses(
        rows, commissioned=True, source="gatus-live", fixture=False, fetched_at=time.time()
    )
    receipt = ops_handoff.wrap_observations(
        observations,
        collector_id=args.collector_id,
        source_host=args.source_host,
        provenance=args.provenance,
        fetched_at=time.time(),
        source_bind="127.0.0.1:8080",
    )
    ops_handoff.publish_atomic(args.output, receipt)
    print(args.output)


if __name__ == "__main__":
    main()
