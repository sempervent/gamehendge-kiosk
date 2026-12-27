"""UTC persistence helpers and America/New_York presentation."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

DISPLAY_TIMEZONE = "America/New_York"
EASTERN = ZoneInfo(DISPLAY_TIMEZONE)


def utc_datetime(unix):
    return datetime.fromtimestamp(float(unix), tz=timezone.utc)


def format_eastern(unix):
    local = utc_datetime(unix).astimezone(EASTERN)
    offset = local.strftime("%z")
    stamp = local.strftime("%Y-%m-%d %H:%M:%S")
    if offset:
        pretty = f"UTC{offset[:3]}:{offset[3:]}"
    else:
        pretty = local.tzname() or DISPLAY_TIMEZONE
    return f"{stamp} {pretty}"


def eastern_offset_hours(unix):
    local = utc_datetime(unix).astimezone(EASTERN)
    delta = local.utcoffset()
    return None if delta is None else delta.total_seconds() / 3600.0
