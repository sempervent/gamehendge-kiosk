"""Verify local console coverage without printing raw host logs or credentials."""

import json
import time
from urllib.request import urlopen

with urlopen("http://127.0.0.1:8787/api/status", timeout=25) as response:
    d = json.load(response)
if d.get("release") != "0.5.0":
    raise SystemExit(
        "Console upgrade not confirmed. Check /api/status and the running service."
    )
if abs(time.time() - d["at"]) > 55:
    raise SystemExit("Console snapshot stale or clocks disagree.")
print("Release", d["release"], "  Query errors", d["errors"])
print("Host                 Node    APT  Reboot  Clock  Textfile  SSH  Backup  Restore")
for t in d["targets"]:
    if t["job"] != "node-exporter":
        continue
    m = d["stats"].get(t["host"], {}) if t["state"] == "up" else {}
    fields = [
        "updates",
        "reboot",
        "clock",
        "fileError",
        "authFails",
        "backupAt",
        "restoreAt",
    ]
    if not -30 <= time.time() - m.get("authAt", 0) <= 300 or m.get("fileError") == 1:
        m.pop("authFails", None)
    print(
        f"{t['host']:<20} {t['state']:<7}",
        *(
            f"{'yes' if k in m else '-':>{w}}"
            for k, w in zip(fields, [3, 7, 6, 9, 4, 7, 8])
        ),
    )
print("yes = reported, including zero. Dash = unavailable.")
print("Storage timestamp policy", d["zfsSource"])
z = d["stats"].get("storage", {})
for field in ("storageAt", "zfsAt", "kioskAt"):
    if field not in z:
        continue
    print(
        field, round(time.time() - z[field]) if field in z else "unknown", "seconds old"
    )
for store in d.get("stores", []):
    print(
        store["host"],
        store["kind"],
        store["name"],
        store.get("source", store["job"]),
        sorted(store["fields"]),
    )
if d["errors"] or any(t["state"] != "up" for t in d["targets"]):
    raise SystemExit("Inspect Services and Alerts.")
