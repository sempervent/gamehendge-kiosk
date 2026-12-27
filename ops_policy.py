"""Load and validate private operational policy without requiring source edits."""

import json
import os
from copy import deepcopy
from pathlib import Path

BASE = Path(__file__).resolve().parent
DEFAULTS = {
    "retentionDays": 90,
    "capacity": {
        "volume": {"advisory": 75, "warning": 85, "urgent": 90, "critical": 95},
        "pool": {"advisory": 75, "warning": 85, "urgent": 90, "critical": 95},
        "filesystem": {"advisory": 75, "warning": 85, "urgent": 90, "critical": 95},
        "recoverHysteresis": 3,
        "recover": {"advisory": 72, "warning": 82, "urgent": 87, "critical": 92},
        "resources": {},
        "urgentFreeBytes": 50 * 1024**3,
        "criticalFreeBytes": 10 * 1024**3,
    },
    "freshness": {
        "collectorSeconds": 900,
        "forecastMinHours": 6,
        "forecastMinSamples": 8,
    },
    "smart": {
        "temperatureWarning": 55,
        "temperatureCritical": 60,
        "powerOnHoursAdvisory": 50000,
    },
    "compute": {
        "memoryAvailableWarning": 10,
        "memoryAvailableCritical": 5,
        "loadPerCpuWarning": 2.0,
        "cpuWarning": 90,
        "temperatureWarning": 80,
        "temperatureRecover": 75,
    },
    "lifecycle": {
        "persistSeconds": 30,
        "recoverSeconds": 90,
        "thermalPersistSeconds": 120,
        "thermalRecoverSeconds": 180,
        "clockPersistSeconds": 120,
        "clockRecoverSeconds": 180,
    },
    "time": {
        "displayTimezone": "America/New_York",
        "offsetAcceptableSeconds": 0.1,
        "offsetInvestigateSeconds": 0.1,
        "offsetSignificantSeconds": 1.0,
        "offsetUrgentSeconds": 5.0,
        "futureSkewSeconds": 30,
        "skewSeconds": 5,
    },
    "maintenanceWindow": {},
    "maintenanceRegister": [],
    "expectedOffline": [],
    "criticality": {},
    "disabledRules": [],
    "relationships": [],
    "completions": {},
}


def _merge(base, overlay):
    out = deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _thresholds(name, values):
    order = ("advisory", "warning", "urgent", "critical")
    previous = 0
    for key in order:
        number = values.get(key)
        if not isinstance(number, (int, float)) or not 0 < float(number) <= 100:
            raise ValueError(f"Invalid {name} {key} threshold")
        if float(number) <= previous:
            raise ValueError(f"Contradictory {name} thresholds")
        previous = float(number)


def validate(policy):
    if not isinstance(policy.get("retentionDays"), int) or policy["retentionDays"] < 1:
        raise ValueError("retentionDays must be a positive integer")
    for kind in ("volume", "pool", "filesystem"):
        _thresholds(kind, policy["capacity"][kind])
    hysteresis = policy["capacity"]["recoverHysteresis"]
    if not isinstance(hysteresis, (int, float)) or not 0 <= float(hysteresis) < 20:
        raise ValueError("Invalid recoverHysteresis")
    if not isinstance(policy.get("expectedOffline"), list):
        raise ValueError("expectedOffline must be a list")
    if not isinstance(policy.get("disabledRules"), list):
        raise ValueError("disabledRules must be a list")
    recover = policy["capacity"].get("recover") or {}
    for key in ("advisory", "warning", "urgent", "critical"):
        number = recover.get(key)
        if number is None:
            continue
        if not isinstance(number, (int, float)) or not 0 < float(number) <= 100:
            raise ValueError(f"Invalid capacity recover {key}")
    if not isinstance(policy["capacity"].get("resources") or {}, dict):
        raise ValueError("capacity.resources must be an object")
    if not isinstance(policy.get("relationships") or [], list):
        raise ValueError("relationships must be a list")
    if not isinstance(policy.get("completions") or {}, dict):
        raise ValueError("completions must be an object")
    time_policy = policy.get("time") or {}
    if not isinstance(time_policy, dict):
        raise ValueError("time policy must be an object")
    if time_policy.get("displayTimezone") not in (None, "America/New_York"):
        raise ValueError("displayTimezone must be America/New_York")
    window = policy.get("maintenanceWindow") or {}
    if not isinstance(window, dict):
        raise ValueError("maintenanceWindow must be an object")
    if not isinstance(policy.get("maintenanceRegister") or [], list):
        raise ValueError("maintenanceRegister must be a list")
    return policy


def load(path=None):
    policy = deepcopy(DEFAULTS)
    candidate = path or os.getenv("OPS_POLICY")
    if not candidate:
        credentials = os.getenv("CREDENTIALS_DIRECTORY")
        cred_file = Path(credentials) / "ops-policy.json" if credentials else None
        if cred_file and cred_file.is_file():
            candidate = str(cred_file)
        else:
            candidate = str(BASE / "ops-policy.json")
    file = Path(candidate)
    if file.is_file():
        try:
            payload = file.read_text()
        except OSError as error:
            raise PermissionError(
                f"Cannot read operational policy {file}: {error}"
            ) from error
        policy = _merge(policy, json.loads(payload))
    completions_env = os.getenv("OPS_COMPLETIONS")
    if path is None or completions_env:
        completions = Path(
            completions_env
            or Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state"))
            / "gamehendge-console"
            / "completions.json"
        )
        if completions.is_file():
            overlay = json.loads(completions.read_text())
            if isinstance(overlay, dict):
                policy["completions"] = _merge(policy.get("completions") or {}, overlay)
    return validate(policy)
