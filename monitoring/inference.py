#!/usr/bin/python3
"""Optional read-only inference collector. Does not restart or reconfigure the service."""

import argparse
import json
import os
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

DEFAULT_TIMEOUT = 3


def fetch(url, timeout):
    req = Request(url, method="GET")
    with urlopen(req, timeout=timeout) as response:
        body = response.read()
        return response.status, body


def collect(base, timeout=DEFAULT_TIMEOUT):
    started = time.time()
    base = base.rstrip("/")
    metrics = {
        "gamehendge_inference_up": 0,
        "gamehendge_inference_models": 0,
        "gamehendge_inference_probe_seconds": 0,
    }
    try:
        status, body = fetch(base + "/api/tags", timeout)
        metrics["gamehendge_inference_up"] = 1 if status == 200 else 0
        payload = json.loads(body.decode() or "{}")
        models = payload.get("models") or payload.get("data") or []
        metrics["gamehendge_inference_models"] = len(models)
    except (URLError, TimeoutError, ValueError, json.JSONDecodeError, OSError):
        metrics["gamehendge_inference_up"] = 0
    try:
        status, _ = fetch(base + "/api/version", timeout)
        if status == 200:
            metrics["gamehendge_inference_up"] = 1
    except (URLError, TimeoutError, OSError):
        pass
    metrics["gamehendge_inference_probe_seconds"] = round(time.time() - started, 3)
    metrics["gamehendge_inference_collected_seconds"] = time.time()
    return metrics


def publish(directory, metrics):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="inference.", dir=directory)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write("# Optional inference coverage. Absence is not a healthy service.\n")
            for key, value in metrics.items():
                handle.write(f"{key} {value}\n")
        os.replace(tmp, directory / "gamehendge_inference.prom")
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    parser = argparse.ArgumentParser(description="Write optional inference coverage metrics.")
    parser.add_argument("--url", default=os.getenv("INFERENCE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--textfile", default="/var/lib/prometheus/node-exporter")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    args = parser.parse_args()
    publish(args.textfile, collect(args.url, args.timeout))


if __name__ == "__main__":
    main()
