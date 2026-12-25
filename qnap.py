"""Classify QNAP SNMP storage identities without inventing hierarchy."""

import re

MEMORY = (
    "physical memory",
    "virtual memory",
    "swap space",
    "memory buffers",
    "cached memory",
    "shared memory",
    "ram",
    "swap",
)
VIRTUAL = (
    "/proc",
    "/sys",
    "/dev",
    "/tmp",
    "/run",
    "/new_root",
)
SYSTEM_PREFIXES = (
    "/mnt/HDA_ROOT",
    "/mnt/boot_config",
    "/mnt/ext",
    "/mnt/pool",
    "/mnt/snapshot",
    "/samba",
)
USER_VOLUME = re.compile(
    r"^/share/(?:CACHEDEV\d+_DATA|.+_DATA)$",
    re.I,
)
CAPACITY_TEXT = re.compile(
    r"^(\d+(?:[.,]\d+)?)\s*([KMGTPE]i?B|B)$",
    re.I,
)
POOL_STATUS = {
    0: "READY",
    -1: "WARNING",
    -2: "NOT READY",
    -3: "ERROR",
    1: "QTIER",
}
DISK_SMART = {
    0: "GOOD",
    1: "WARNING",
    2: "ABNORMAL",
    -1: "ERROR",
}
DISK_STATUS = {
    0: "READY",
    -4: "UNKNOWN",
    -5: "NO DISK",
    -6: "INVALID",
    -9: "RW ERROR",
}
FAILED = {
    "FAULTED",
    "FAILED",
    "ERROR",
    "DEGRADED",
    "OFFLINE",
    "UNAVAIL",
    "UNAVAILABLE",
    "REMOVED",
    "SUSPENDED",
    "NOT READY",
    "ABNORMAL",
    "RW ERROR",
    "NO DISK",
    "INVALID",
}


def memory_row(name):
    text = (name or "").lower()
    return any(word in text for word in MEMORY)


def user_volume(name):
    return bool(USER_VOLUME.match(name or ""))


def classify_hr(name):
    """Return skip, volume or filesystem for a HOST-RESOURCES description."""
    if not name or memory_row(name):
        return "skip"
    if user_volume(name):
        return "volume"
    if name.startswith("/"):
        return "filesystem"
    return "volume"


def parse_capacity_text(value):
    """Convert a verified capacity string. Return None when conversion is unsafe."""
    if not isinstance(value, str):
        return None
    match = CAPACITY_TEXT.fullmatch(value.strip())
    if not match:
        return None
    number = float(match.group(1).replace(",", "."))
    unit = match.group(2).upper()
    scale = {
        "B": 1,
        "KB": 1000,
        "KIB": 1024,
        "MB": 1000**2,
        "MIB": 1024**2,
        "GB": 1000**3,
        "GIB": 1024**3,
        "TB": 1000**4,
        "TIB": 1024**4,
        "PB": 1000**5,
        "PIB": 1024**5,
        "EB": 1000**6,
        "EIB": 1024**6,
    }
    factor = scale.get(unit)
    if factor is None or number < 0:
        return None
    return number * factor


def pool_status_text(value):
    if isinstance(value, str) and value.strip():
        return value.strip()
    try:
        code = int(value)
    except (TypeError, ValueError):
        return ""
    return POOL_STATUS.get(code, str(code))


def disk_smart_text(value):
    if isinstance(value, str) and value.strip():
        return value.strip()
    try:
        code = int(value)
    except (TypeError, ValueError):
        return ""
    return DISK_SMART.get(code, str(code))


def disk_status_text(value):
    if isinstance(value, str) and value.strip():
        return value.strip()
    try:
        code = int(value)
    except (TypeError, ValueError):
        return ""
    return DISK_STATUS.get(code, str(code))


def failed_state(value):
    text = str(value or "").strip().upper()
    if not text:
        return False
    if text in FAILED:
        return True
    return any(token in text for token in ("DEGRAD", "REBUILD", "FAIL", "ERROR"))


def volume_state_text(value):
    """Normalize truncated QNAP volume status without inventing other states."""
    text = str(value or "").strip()
    if not text:
        return ""
    token = text.rstrip(".").strip()
    if token.upper() in ("WARNING", "WARN"):
        return "WARNING"
    return text


def capacity_scale(vendor_sizes, reference_sizes, tolerance=0.05):
    """Return 1 for bytes or 1024 when vendor sizes match a 1024-byte unit."""
    vendors = []
    refs = []
    for value in vendor_sizes:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number > 0:
            vendors.append(number)
    for value in reference_sizes:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number > 0:
            refs.append(number)
    if not vendors or not refs:
        return 1

    def matches(factor):
        return any(
            abs(vendor * factor - ref) / ref <= tolerance
            for vendor in vendors
            for ref in refs
        )

    if matches(1):
        return 1
    if matches(1024):
        return 1024
    return 1
