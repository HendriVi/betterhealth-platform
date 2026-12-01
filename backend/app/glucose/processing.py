import csv
import io
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np

from app.core.units import glucose

CONVENTION = "iauc-v1-premeal15min-positive-linear-maxgap15"


def parse_time(raw: str, zone: str, fmt: str | None = None):
    dt = datetime.strptime(raw, fmt) if fmt else datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        tz = ZoneInfo(zone)
        # Reject ambiguous/nonexistent wall times rather than choosing an offset silently.
        a, b = dt.replace(tzinfo=tz, fold=0), dt.replace(tzinfo=tz, fold=1)
        if a.utcoffset() != b.utcoffset():
            raise ValueError("Ambiguous/nonexistent local time: supply an explicit UTC offset")
        dt = a
    return dt.astimezone(timezone.utc)


def parse_csv(content: str, provider: str, unit: str, zone: str, fmt=None):
    lines = content.lstrip("\ufeff").splitlines()
    if provider == "libreview":
        index = next((i for i, line in enumerate(lines) if "Device Timestamp" in line), None)
    elif provider == "dexcom":
        index = next(
            (i for i, line in enumerate(lines) if "Timestamp" in line and "Glucose" in line), None
        )
    else:
        index = 0
    if index is None:
        raise ValueError("Recognized CSV header missing")
    reader = csv.DictReader(io.StringIO("\n".join(lines[index:])))
    rows, rejected = [], []
    seen: dict[datetime, float] = {}
    duplicates = 0
    for line, row in enumerate(reader, index + 2):
        try:
            if provider == "libreview":
                raw_t = row["Device Timestamp"]
                key = f"Historic Glucose {unit}"
                if not row.get(key):
                    key = f"Scan Glucose {unit}"
                raw_v = row[key]
            elif provider == "dexcom":
                if row.get("Event Type", "EGV") != "EGV":
                    continue
                raw_t = row.get("Timestamp (YYYY-MM-DDThh:mm:ss)") or row.get("Timestamp")
                raw_v = row.get(f"Glucose Value ({unit})")
            else:
                raw_t, raw_v = row["timestamp"], row["glucose"]
            if not raw_t or raw_v is None:
                raise ValueError("Missing field or unit/header mismatch")
            at, val = parse_time(raw_t, zone, fmt), glucose(float(raw_v), unit)
            if not 1.5 <= val <= 35:
                raise ValueError("Implausible glucose")
            if at in seen:
                if abs(seen[at] - val) > 1e-6:
                    raise ValueError("Conflicting duplicate glucose reading")
                duplicates += 1
                continue
            seen[at] = val
            rows.append((at, val))
        except (ValueError, KeyError, TypeError):
            rejected.append({"line": line, "reason": "Invalid timestamp, value or unit/header"})
    return sorted(rows), {"rejected": rejected, "duplicates": duplicates}


def metrics(rows, low=3.9, high=10.0, expected_minutes=5):
    if low >= high:
        raise ValueError("low must be below high")
    if len(rows) < 2:
        return {"status": "insufficient_data", "n": len(rows)}
    rows = sorted(rows)
    ts = np.array([x[0].timestamp() for x in rows])
    vals = np.array([x[1] for x in rows])
    if len(set(ts)) != len(ts):
        raise ValueError("Duplicate timestamps must be resolved")
    gaps = np.diff(ts) / 60
    duration = (ts[-1] - ts[0]) / 60
    valid = gaps <= 15
    coverage = float(np.minimum(gaps, expected_minutes).sum() / duration)
    weights = np.where(valid, gaps, 0)
    denom = weights.sum()
    if denom == 0:
        return {"status": "insufficient_data", "n": len(rows), "coverage": coverage}

    # Left-interval weighting, excluding gaps over 15 minutes; never extrapolate across gaps.
    def pct(mask):
        return float(100 * np.sum(weights * mask[:-1]) / denom)

    noct = [v for (at, v) in rows if 0 <= at.hour < 6]
    return {
        "status": "ok" if duration >= 24 * 60 and coverage >= 0.7 else "limited_coverage",
        "n": len(rows),
        "unit": "mmol/L",
        "mean": float(vals.mean()),
        "median": float(np.median(vals)),
        "sd": float(vals.std(ddof=1)),
        "cv_percent": float(100 * vals.std(ddof=1) / vals.mean()),
        "coverage": coverage,
        "duration_hours": duration / 60,
        "gaps_over_15min": int((~valid).sum()),
        "time_below_percent": pct(vals < low),
        "time_in_range_percent": pct((vals >= low) & (vals <= high)),
        "time_above_percent": pct(vals > high),
        "range": [low, high],
        "excursion_range": float(np.ptp(vals)),
        "nocturnal_mean_utc": float(np.mean(noct)) if noct else None,
        "fasting_estimate": None,
        "fasting_reason": "Requires confirmed fasting interval; overnight alone is insufficient",
    }


def meal_response(rows, meal_at, other_meals=(), signed=False):
    if any(meal_at < t < meal_at + timedelta(hours=2) for t in other_meals):
        return {"status": "contaminated_window"}
    pre = [(t, v) for t, v in rows if meal_at - timedelta(minutes=15) <= t <= meal_at]
    post = sorted((t, v) for t, v in rows if meal_at <= t <= meal_at + timedelta(hours=2))
    if len(pre) < 2 or len(post) < 9:
        return {"status": "insufficient_data"}
    times = np.array([(t - meal_at).total_seconds() / 60 for t, v in post])
    values = np.array([v for t, v in post])
    if times[0] > 5 or times[-1] < 115 or np.max(np.diff(times)) > 15:
        return {"status": "insufficient_coverage"}
    baseline = float(np.median([v for t, v in pre]))
    # At most 5-minute endpoint extension; no internal gaps over 15 minutes.
    x = np.concatenate(([0.0], times[(times > 0) & (times < 120)], [120.0]))
    y = np.interp(x, times, values) - baseline
    if not signed:
        # Insert all zero crossings so clipping a trapezoid doesn't overestimate positive area.
        crosses = [
            x[i] + (x[i + 1] - x[i]) * (-y[i]) / (y[i + 1] - y[i])
            for i in range(len(x) - 1)
            if y[i] * y[i + 1] < 0
        ]
        if crosses:
            xx = np.sort(np.concatenate((x, crosses)))
            y = np.interp(xx, x, y)
            x = xx
        y = np.maximum(y, 0)
    return {
        "status": "ok",
        "convention": CONVENTION if not signed else "iauc-v1-premeal15min-signed-linear-maxgap15",
        "iauc": float(np.trapezoid(y, x)),
        "unit": "mmol/L*min",
        "baseline": baseline,
        "peak_mmol_l": float(values.max()),
        "time_to_peak_minutes": float(times[values.argmax()]),
        "n_pre": len(pre),
        "n_post": len(post),
        "coverage": float((times[-1] - times[0]) / 120),
    }
