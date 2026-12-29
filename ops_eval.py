"""Explicit rule-evaluation helpers. Absence of a finding is never recovery."""

OUTCOMES = (
    "Normal",
    "Violating",
    "Indeterminate",
    "Stale",
    "Not applicable",
    "Evaluation error",
)
OUTCOME_STATE = {
    "Normal": "Normal",
    "Violating": "Active",
    "Indeterminate": "Unknown",
    "Stale": "Unknown",
    "Not applicable": "Not applicable",
    "Evaluation error": "Unknown",
}
SKIP_FS = {
    "tmpfs",
    "devtmpfs",
    "overlay",
    "squashfs",
    "proc",
    "sysfs",
    "cgroup",
    "cgroup2",
    "devpts",
    "securityfs",
    "pstore",
    "bpf",
    "tracefs",
    "debugfs",
    "fusectl",
    "configfs",
    "rpc_pipefs",
    "autofs",
    "nsfs",
    "iso9660",
}
SYSTEM_MOUNTS = {"/boot", "/boot/efi", "/boot/firmware", "/efi"}
ACTIONABLE_STATES = ("Pending", "Active", "Recovering", "Unknown")
INVALID_TEMP_LOW = 1.0
INVALID_TEMP_HIGH = 125.0


def valid_temperature(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return INVALID_TEMP_LOW <= number <= INVALID_TEMP_HIGH


def classify_sensor(chip, sensor, label=""):
    chip_l = str(chip or "").lower()
    label_l = str(label or "").lower()
    sensor_l = str(sensor or "").lower()
    text = " ".join((chip_l, label_l, sensor_l))
    if "coretemp" in chip_l or "k10temp" in chip_l or "zenpower" in chip_l:
        if "package" in label_l or (sensor_l == "temp1" and "core" not in label_l):
            return "cpu-package"
        if "core" in label_l:
            return "cpu-core"
        return "cpu-package" if sensor_l == "temp1" else "cpu-core"
    if "x86_pkg_temp" in text or label_l in ("tctl", "tdie", "package id 0"):
        return "cpu-package"
    if any(token in text for token in ("nvme", "drivetemp", "hddtemp", "composite")):
        return "storage"
    if any(token in text for token in ("cputin", "peci", "pch_cpu")):
        return "board"
    if any(token in chip_l for token in ("acpitz", "pch_", "nct", "it87", "asus", "thermal_zone")):
        return "board"
    if "iwlwifi" in chip_l or "wifi" in chip_l or "adc" in chip_l:
        return "other"
    return "unclassified"


def classify_filesystem(mount, fstype):
    mount = str(mount or "")
    fstype = str(fstype or "").split("·")[0].strip().lower()
    if (
        fstype in SKIP_FS
        or mount.startswith("/snap")
        or mount.startswith("/run")
        or mount in ("/tmp", "/dev", "/proc", "/sys")
    ):
        if fstype in ("tmpfs", "devtmpfs") or mount.startswith("/run") or mount == "/tmp":
            return "temporary"
        return "virtual"
    if fstype in ("cifs", "smb3"):
        return "cifs"
    if fstype in ("nfs", "nfs4"):
        return "nfs"
    if fstype == "zfs":
        return "zfs-dataset"
    if fstype == "btrfs":
        return "btrfs"
    if mount in SYSTEM_MOUNTS:
        return "system"
    if mount == "/":
        return "local-root"
    if fstype in ("ext2", "ext3", "ext4", "xfs", "f2fs", "vfat", "exfat", "ntfs", "fuseblk"):
        return "local-persistent"
    if fstype:
        return "local-persistent"
    return "unclassified"


def evaluation(**kwargs):
    outcome = kwargs.get("outcome") or "Indeterminate"
    if outcome not in OUTCOMES:
        outcome = "Evaluation error"
    kwargs["outcome"] = outcome
    kwargs.setdefault("state", OUTCOME_STATE[outcome])
    kwargs.setdefault("confidence", "High")
    kwargs.setdefault("category", "availability")
    kwargs.setdefault("probableCauses", [])
    kwargs.setdefault("alternatives", [])
    kwargs.setdefault("actions", [])
    kwargs.setdefault("diagnostics", [])
    kwargs.setdefault("recovery", "")
    kwargs.setdefault("completion", "")
    kwargs.setdefault("runbook", "")
    kwargs.setdefault("affected", [])
    kwargs.setdefault("evidence", [])
    kwargs.setdefault("queue", "Investigate")
    kwargs.setdefault("measurements", {})
    kwargs.setdefault("thresholds", {})
    kwargs.setdefault("recoveryEligible", outcome == "Normal")
    kwargs.setdefault("recoveryMode", "persistent")
    kwargs.setdefault("immediateRecovery", False)
    kwargs.setdefault("persistRequired", True)
    kwargs.setdefault("scope", "resource")
    kwargs.setdefault("hosts", [kwargs["host"]] if kwargs.get("host") else [])
    kwargs.setdefault("explanation", kwargs.get("title") or "")
    kwargs.setdefault("limitations", [])
    if kwargs.get("evaluatedAt") is None:
        kwargs.pop("evaluatedAt", None)
    if kwargs.get("measuredAt") is None:
        kwargs.pop("measuredAt", None)
    kwargs.setdefault("freshness", kwargs.get("freshness") or "unknown")
    kwargs.setdefault(
        "actionable",
        kwargs["state"] in ACTIONABLE_STATES
        and kwargs.get("severity") not in ("Informational", None),
    )
    return kwargs


WHY_BY_RULE = {
    "GH.CAP.VOLUME": "Capacity pressure can stop writes even when the device still reports online.",
    "GH.CAP.POOL": "Capacity pressure can stop writes even when the pool still reports online.",
    "GH.CAP.FS": "Capacity pressure can stop writes even when the filesystem still reports mounted.",
    "GH.QNAP.STATE": "A vendor WARNING can hide an independent appliance condition and must be inspected with current evidence.",
    "GH.QNAP.COVERAGE": "Missing RAID and disk tables leave appliance health unknown.",
    "GH.HOST.TEMP": "Sustained CPU temperature above operator policy can cause throttling or instability.",
    "GH.HOST.TEMP.HIST": "Repeated excursions can indicate cooling or workload issues even after temperature recovers.",
    "GH.MON.TARGET": "A monitoring-path failure hides current health; it is not proof of hardware failure.",
    "GH.MON.WRITER": "A stale legacy writer is a coverage and cleanup question, not proof that storage telemetry is lost.",
    "GH.SEC.SSH.COVERAGE": "Missing SSH telemetry is a coverage gap, not an authentication burst.",
    "GH.BKP.EVIDENCE": "Missing backup evidence means recovery readiness cannot be confirmed.",
    "GH.BKP.RESTORE.MISSING": "Missing restore verification evidence means restore readiness cannot be confirmed.",
    "GH.BKP.RESTORE": "An overdue restore test leaves recovery unverified even if backups exist.",
    "GH.IOT.BACKUP": "Without backup evidence, recovery readiness for Home Assistant cannot be confirmed.",
    "GH.AI.COVERAGE": "Without inference telemetry, service health and model availability stay unknown.",
    "GH.SMART.AGE": "Aging disks increase maintenance planning need without proving current failure.",
    "GH.SMART.CRC": "SATA CRC errors indicate a transport problem, not proven media failure.",
    "GH.ZFS.ERROR.HIST": "Historical checksum errors remain maintenance evidence while the pool stays online.",
    "GH.DISK.MAINT": "Related checksum and CRC counters on one disk need inspection without assuming causation.",
    "GH.ZFS.POOL": "A pool that is not ONLINE can lose redundancy or availability.",
    "GH.SMART.HEALTH": "A failed SMART health check is a disk reliability risk.",
}


def fill_why(finding):
    why = str(finding.get("why") or "").strip()
    if why and why != "This condition needs operator review.":
        finding["why"] = why
        return finding
    finding["why"] = WHY_BY_RULE.get(
        finding.get("ruleId"),
        finding.get("impact")
        or "This condition can hide a real fault or leave recovery unverified.",
    )
    return finding


def recover_threshold(severity, policy, resource=None):
    capacity = policy.get("capacity") or {}
    hysteresis = float(capacity.get("recoverHysteresis", 3))
    recover = dict(capacity.get("recover") or {})
    override = ((capacity.get("resources") or {}).get(resource or "") or {})
    if override.get("recoverBelow") is not None:
        return float(override["recoverBelow"])
    mapping = {"P1": "critical", "P2": "urgent", "P3": "warning", "P4": "advisory"}
    key = mapping.get(severity, "advisory")
    if override.get(key) is not None:
        return max(float(override[key]) - hysteresis, 0)
    if recover.get(key) is not None:
        return float(recover[key])
    activation = {"critical": 95, "urgent": 90, "warning": 85, "advisory": 75}[key]
    return max(activation - hysteresis, 0)


def share_name(device):
    text = str(device or "")
    if text.startswith("share:"):
        return text.split(":", 1)[-1]
    if text.startswith("//") and "/" in text[2:]:
        return text.rstrip("/").split("/")[-1]
    if text.startswith("\\\\") and "\\" in text[2:]:
        return text.rstrip("\\").split("\\")[-1]
    return ""


def fill_actions(finding, books=None):
    if finding.get("state") not in ACTIONABLE_STATES:
        finding["actionable"] = False
        return finding
    if finding.get("severity") == "Informational" or finding.get("queue") == "Informational":
        finding["actionable"] = False
        return finding
    actions = [item for item in (finding.get("actions") or []) if str(item).strip()]
    if not actions and finding.get("runbook") and books:
        book = next((row for row in books if row.get("id") == finding.get("runbook")), None)
        if book:
            actions = [
                book.get("remediation")
                or (book.get("diagnostics") or ["Inspect the incident evidence."])[0]
            ]
    if not actions:
        finding["actionable"] = False
        finding["incomplete"] = True
        finding["severity"] = "Informational"
        finding["queue"] = "Informational"
        finding["limitations"] = list(finding.get("limitations") or []) + [
            "No concrete operator action was available; this result is incomplete."
        ]
        return finding
    finding["actions"] = actions
    finding["actionable"] = True
    if not finding.get("recovery") and not finding.get("completion"):
        finding["incomplete"] = True
        finding["limitations"] = list(finding.get("limitations") or []) + [
            "Recovery or completion criteria were missing."
        ]
    return finding


def valid_forecast_key(key):
    if not key or "None" in str(key) or str(key).endswith(":") or "::" in str(key):
        return False
    parts = str(key).split(":")
    return len(parts) >= 3 and all(part and part != "None" for part in parts)


def attach_forecast(finding, forecasts, key):
    forecasts = forecasts or {}
    if not valid_forecast_key(key):
        finding["forecast"] = {
            "status": "invalid",
            "reason": "Forecast resource identity is invalid",
        }
        finding.setdefault("evidence", []).append(
            "Forecast unavailable: resource identity is invalid."
        )
        return finding
    trend = forecasts.get(key)
    if not trend:
        finding["forecast"] = {
            "status": "unavailable",
            "reason": "No historical series is attached to this resource",
        }
        finding.setdefault("evidence", []).append(
            "Forecast unavailable: no historical series is attached to this resource."
        )
        return finding
    finding["forecast"] = trend
    if trend.get("status") != "ok":
        finding.setdefault("evidence", []).append(
            "Forecast unavailable: " + str(trend.get("reason") or "insufficient history")
        )
    elif trend.get("kind") in ("flat", "decreasing", "unstable"):
        finding.setdefault("evidence", []).append(
            f"Forecast withheld: trend is {trend.get('kind')} over {trend.get('hours', 0):.1f}h."
        )
    else:
        finding.setdefault("evidence", []).append(
            f"Forecast {trend.get('kind')} over {trend.get('hours', 0):.1f}h from {trend.get('samples')} samples."
        )
    if trend.get("status") == "ok" and trend.get("windowChange") is not None:
        change = float(trend.get("windowChange"))
        unit = trend.get("unit") or "units"
        if unit == "kib":
            display = f"{change * 1024 / 1024**3:.1f} GiB"
        elif unit == "bytes":
            display = f"{change / 1024**3:.1f} GiB"
        else:
            display = f"{change:.0f} {unit}"
        finding.setdefault("evidence", []).append(
            "Absolute change over the observed window: " + display + "."
        )
        if trend.get("absoluteSignificant") and trend.get("kind") != "flat":
            finding.setdefault("evidence", []).append(
                "Absolute change is operationally significant even if the percentage of total volume is small."
            )
        if not trend.get("exhaustionSupported"):
            finding.setdefault("evidence", []).append(
                "Exhaustion forecast withheld: history, fit, or direction is insufficient."
            )
    return finding


def counter_trend(samples, min_samples=3):
    rows = []
    for stamp, value in samples or []:
        try:
            rows.append((float(stamp), float(value)))
        except (TypeError, ValueError):
            continue
    rows.sort()
    if len(rows) < min_samples:
        return {
            "status": "insufficient",
            "kind": "unknown",
            "samples": len(rows),
            "reason": "Insufficient historical samples",
        }
    values = [value for _, value in rows]
    first, last = values[0], values[-1]
    if any(values[i] + 0.5 < values[i - 1] for i in range(1, len(values))):
        kind = "reset"
    elif last > first + 0.5:
        kind = "increasing"
    elif all(abs(value - first) < 0.5 for value in values):
        kind = "stable"
    else:
        kind = "unknown"
    return {
        "status": "ok",
        "kind": kind,
        "samples": len(rows),
        "first": first,
        "latest": last,
        "hours": (rows[-1][0] - rows[0][0]) / 3600,
        "semantics": "gauge-delta",
    }
