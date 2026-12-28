"""Capacity trend estimates from historical samples. Extrapolation is not a guarantee."""

import math


def _clean(samples):
    rows = []
    for stamp, value in samples:
        try:
            stamp = float(stamp)
            value = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(stamp) and math.isfinite(value):
            rows.append((stamp, value))
    rows.sort()
    return rows


ABSOLUTE_FLOOR = {
    "bytes": 1 << 30,
    "kib": 1 << 20,
}


def linear_trend(samples, min_samples=8, min_hours=6, unit="bytes"):
    rows = _clean(samples)
    if len(rows) < min_samples:
        return {
            "status": "insufficient",
            "reason": "Not enough historical samples",
            "samples": len(rows),
        }
    span = rows[-1][0] - rows[0][0]
    if span < min_hours * 3600:
        return {
            "status": "insufficient",
            "reason": "Observation window is shorter than the configured minimum",
            "samples": len(rows),
            "hours": span / 3600,
        }
    n = len(rows)
    mean_t = sum(t for t, _ in rows) / n
    mean_v = sum(v for _, v in rows) / n
    var_t = sum((t - mean_t) ** 2 for t, _ in rows)
    if var_t <= 0:
        return {"status": "insufficient", "reason": "Timestamps do not span an interval"}
    slope = sum((t - mean_t) * (v - mean_v) for t, v in rows) / var_t
    intercept = mean_v - slope * mean_t
    fitted = [intercept + slope * t for t, _ in rows]
    ss_tot = sum((v - mean_v) ** 2 for _, v in rows)
    ss_res = sum((v - f) ** 2 for (_, v), f in zip(rows, fitted))
    r2 = 1 - ss_res / ss_tot if ss_tot else 1
    daily = slope * 86400
    window_change = rows[-1][1] - rows[0][1]
    relative_daily = daily / mean_v if mean_v else None
    floor = ABSOLUTE_FLOOR.get(unit, ABSOLUTE_FLOOR["bytes"])
    relative_flat = abs(daily) < max(1.0, abs(mean_v) * 0.001)
    absolute_significant = abs(window_change) >= floor
    if relative_flat and not absolute_significant:
        kind = "flat"
    elif daily > 0:
        kind = "increasing"
    elif daily < 0:
        kind = "decreasing"
    else:
        kind = "flat"
    if r2 < 0.4 and kind != "flat":
        kind = "unstable"
    exhaustion_supported = (
        kind == "increasing" and r2 >= 0.4 and span >= min_hours * 3600 and daily > 0
    )
    return {
        "status": "ok",
        "kind": kind,
        "samples": n,
        "hours": span / 3600,
        "dailyChange": daily,
        "windowChange": window_change,
        "relativeDailyFraction": relative_daily,
        "absoluteSignificant": absolute_significant,
        "unit": unit,
        "r2": r2,
        "latest": rows[-1][1],
        "exhaustionSupported": exhaustion_supported,
        "assumptions": [
            "Linear trend over the observed window",
            "No future workload change is assumed",
            "This is an estimate, not a guaranteed exhaustion time",
            "A large absolute change is not treated as flat merely because the volume is large",
        ],
    }


def time_to_threshold(current, limit, daily_change):
    if daily_change is None or daily_change <= 0:
        return None
    remaining = limit - current
    if remaining <= 0:
        return 0
    return remaining / daily_change
