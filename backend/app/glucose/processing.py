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


# ---------------------------------------------------------------------------------------------
# Extended, versioned meal-response engine (responses-v2). The v1 functions above are unchanged;
# `meal_response` remains the reference for the v1 target used by existing models and reports.
# ---------------------------------------------------------------------------------------------

RESPONSE_VERSION = "responses-v2"
ZEEVI_CONVENTION = "iauc-zeevi2015op-premeal30min-positive-linear-maxgap20"
HARMONIZED_CONVENTION = "iauc-h15-premeal30min-positive-linear-maxgap20"

# Each convention is an explicit, immutable parameter set. Never mix targets across conventions.
CONVENTIONS: dict[str, dict] = {
    CONVENTION: {
        "baseline_minutes": 15,
        "min_pre": 2,
        "min_post": 9,
        "max_gap_minutes": 15,
        "edge_minutes": 5,
        "exclude_prior_meal_minutes": 120,
        "source": "BetterHealth protocol v1 (documentation/scientific-methods.md)",
    },
    ZEEVI_CONVENTION: {
        "baseline_minutes": 30,
        "min_pre": 2,
        "min_post": 7,
        "max_gap_minutes": 20,
        "edge_minutes": 15,
        "exclude_prior_meal_minutes": 90,
        "source": (
            "Operationalisation of Zeevi et al. 2015 (Cell) Supplemental Experimental Procedures: "
            "baseline = median of all glucose values in the 30 min before the meal; iAUC above "
            "baseline (Wolever & Jenkins 1986) over 2 h; meals with incomplete glucose in "
            "[-30, +120] min excluded; meals within 90 min of another meal removed. 'Incomplete' "
            "is not quantified in the paper: max gap 20 min / 15 min edge tolerance are ours."
        ),
    },
    HARMONIZED_CONVENTION: {
        "baseline_minutes": 30,
        "min_pre": 2,
        "min_post": 7,
        "max_gap_minutes": 20,
        "edge_minutes": 15,
        "exclude_prior_meal_minutes": 120,
        "grid_minutes": 15,
        "source": (
            "BetterHealth cross-sensor harmonized convention (metabolic-intelligence v1): score a "
            "series reduced to a 15-min grid (app.glucose.quality.decimate) so 5-min and 15-min "
            "sensors yield comparable targets; 30-min median baseline; 120-min prior-meal "
            "exclusion as in v1. Not comparable in absolute value with v1."
        ),
    },
}


def _window(rows, start, end):
    return sorted((t, v) for t, v in rows if start <= t <= end)


def _positive_area(x, y):
    crosses = [
        x[i] + (x[i + 1] - x[i]) * (-y[i]) / (y[i + 1] - y[i])
        for i in range(len(x) - 1)
        if y[i] * y[i + 1] < 0
    ]
    if crosses:
        xx = np.sort(np.concatenate((x, crosses)))
        y = np.interp(xx, x, y)
        x = xx
    return float(np.trapezoid(np.maximum(y, 0), x))


def premeal_trend(rows, meal_at, minutes=30):
    """OLS slope (mmol/L per hour) of readings in [-minutes, 0]; None when unsupported."""
    pre = _window(rows, meal_at - timedelta(minutes=minutes), meal_at)
    if len(pre) < 3:
        return None
    t = np.array([(a - meal_at).total_seconds() / 3600 for a, _ in pre])
    if t.max() - t.min() < 10 / 60:
        return None
    return float(np.polyfit(t, [v for _, v in pre], 1)[0])


def response_profile(rows, meal_at, other_meals=(), convention=CONVENTION, context=None):
    """Extended measured response for one confirmed meal under an explicit convention.

    Returns measurement descriptors only. It never imputes missing CGM data beyond the
    convention's endpoint tolerance and never scores foods. `context` holds caller-derived,
    pre-meal-documented covariates (e.g. prior-night sleep) and is echoed, not inferred.
    """
    if convention not in CONVENTIONS:
        raise ValueError("Unknown response convention")
    p = CONVENTIONS[convention]
    base = {"convention": convention, "version": RESPONSE_VERSION}
    if p.get("grid_minutes"):
        from app.glucose.quality import decimate

        local = _window(rows, meal_at - timedelta(minutes=60), meal_at + timedelta(minutes=150))
        rows = decimate(local, p["grid_minutes"])
    others = sorted(t for t in other_meals if t != meal_at)
    prior = [t for t in others if t < meal_at]
    minutes_since_previous = (meal_at - prior[-1]).total_seconds() / 60 if prior else None
    exposure = {
        "minutes_since_previous_meal": minutes_since_previous,
        "previous_meal_within_3h": bool(
            minutes_since_previous is not None and minutes_since_previous < 180
        ),
    }
    if any(meal_at < t < meal_at + timedelta(hours=2) for t in others):
        return {**base, "status": "contaminated_window", "previous_meal_exposure": exposure}
    if (
        minutes_since_previous is not None
        and minutes_since_previous < p["exclude_prior_meal_minutes"]
    ):
        return {**base, "status": "contaminated_previous_meal", "previous_meal_exposure": exposure}
    pre = _window(rows, meal_at - timedelta(minutes=p["baseline_minutes"]), meal_at)
    post = _window(rows, meal_at, meal_at + timedelta(hours=2))
    if len(pre) < p["min_pre"] or len(post) < p["min_post"]:
        return {**base, "status": "insufficient_data", "n_pre": len(pre), "n_post": len(post)}
    times = np.array([(t - meal_at).total_seconds() / 60 for t, _ in post])
    values = np.array([v for _, v in post])
    gaps = np.diff(times) if len(times) > 1 else np.array([120.0])
    if (
        times[0] > p["edge_minutes"]
        or times[-1] < 120 - p["edge_minutes"]
        or gaps.max() > p["max_gap_minutes"]
    ):
        return {**base, "status": "insufficient_coverage", "max_gap_minutes": float(gaps.max())}
    baseline = float(np.median([v for _, v in pre]))
    x = np.concatenate(([0.0], times[(times > 0) & (times < 120)], [120.0]))
    y = np.interp(x, times, values) - baseline
    grid = np.arange(0, 121, 1.0)
    curve = np.interp(grid, x, y)
    peak_index = int(curve.argmax())
    excursion = float(curve[peak_index])
    after = curve[peak_index:]
    half = np.nonzero(after <= excursion / 2)[0] if excursion > 0 else np.array([], int)
    back = np.nonzero(after <= 0)[0]
    trend = premeal_trend(rows, meal_at)
    flags = []
    if trend is not None and abs(trend) > 2:
        flags.append("unstable_premeal_trend")
    if baseline > 11:
        flags.append("elevated_premeal_baseline")
    if minutes_since_previous is not None and minutes_since_previous < 180:
        flags.append("previous_meal_within_3h")
    dense = gaps.max() <= 10 and len(post) >= 20 and len(pre) >= 3
    return {
        **base,
        "status": "ok",
        "unit": "mmol/L*min",
        "iauc_positive": _positive_area(x, y),
        "iauc_signed": float(np.trapezoid(y, x)),
        "baseline": baseline,
        "premeal_trend_mmol_l_per_h": trend,
        "peak_mmol_l": float(baseline + excursion),
        "max_excursion_mmol_l": excursion,
        "time_to_peak_minutes": float(grid[peak_index]),
        "nadir_relative_mmol_l": float(curve.min()),
        "half_recovery_minutes_after_peak": float(half[0]) if len(half) else None,
        "return_to_baseline_minutes_after_peak": float(back[0]) if len(back) else None,
        "recovery_note": "None means not observed within the 2 h window; not imputed",
        "previous_meal_exposure": exposure,
        "context": context or {},
        "quality": {
            "grade": "A" if dense and not flags else "B",
            "flags": flags,
            "n_pre": len(pre),
            "n_post": len(post),
            "max_gap_minutes": float(gaps.max()),
            "coverage": float((times[-1] - times[0]) / 120),
        },
    }


def reproducibility(groups):
    """Within-person repeatability of measured responses for repeated identical meals.

    `groups`: mapping key -> list of responses. ICC(1) uses one-way ANOVA with unequal group
    sizes; it is reported only with >=2 groups having >=2 repeats. Repeats are not experiments:
    unrecorded context differs between occasions.
    """
    repeated = {k: np.asarray(v, float) for k, v in groups.items() if len(v) >= 2}
    per_group = {
        k: {
            "n": len(v),
            "mean": float(v.mean()),
            "sd": float(v.std(ddof=1)),
            "cv_percent": float(100 * v.std(ddof=1) / v.mean()) if v.mean() > 0 else None,
        }
        for k, v in repeated.items()
    }
    result: dict = {"groups": per_group, "icc1": None, "within_sd": None}
    if not repeated:
        result["status"] = "no_repeated_meals"
        return result
    within = sum(((v - v.mean()) ** 2).sum() for v in repeated.values())
    df_w = sum(len(v) - 1 for v in repeated.values())
    result["within_sd"] = float(np.sqrt(within / df_w))
    if len(repeated) >= 2:
        allv = np.concatenate(list(repeated.values()))
        n = np.array([len(v) for v in repeated.values()])
        msb = sum(len(v) * (v.mean() - allv.mean()) ** 2 for v in repeated.values()) / (
            len(repeated) - 1
        )
        msw = within / df_w
        k0 = (n.sum() - (n**2).sum() / n.sum()) / (len(repeated) - 1)
        result["icc1"] = float((msb - msw) / (msb + (k0 - 1) * msw)) if msb + msw > 0 else None
    result["status"] = "ok"
    return result


def sensitivity(rows, meal_at, other_meals=(), convention=CONVENTION, seed=7, noise_reps=50):
    """Deterministic perturbation study of one meal response (research diagnostics only)."""
    reference = response_profile(rows, meal_at, other_meals, convention)
    if reference["status"] != "ok":
        return {"status": "reference_unavailable", "reference": reference}
    ref = reference["iauc_positive"]

    def summary(resp):
        if resp["status"] != "ok":
            return {"status": resp["status"]}
        value = resp["iauc_positive"]
        return {
            "status": "ok",
            "iauc_positive": value,
            "relative_change": (value - ref) / ref if ref > 0 else None,
        }

    out: dict = {"status": "ok", "reference_iauc_positive": ref, "convention": convention}
    out["meal_time_shift_minutes"] = {
        str(s): summary(
            response_profile(rows, meal_at + timedelta(minutes=s), other_meals, convention)
        )
        for s in (-15, -10, -5, 5, 10, 15)
    }
    rng = np.random.default_rng(seed)
    noise = {}
    for sd in (0.2, 0.4):
        values = []
        for _ in range(noise_reps):
            noisy = [(t, max(1.5, v + rng.normal(0, sd))) for t, v in rows]
            resp = response_profile(noisy, meal_at, other_meals, convention)
            if resp["status"] == "ok":
                values.append(resp["iauc_positive"])
        arr = np.asarray(values)
        noise[str(sd)] = {
            "n_ok": len(arr),
            "relative_sd": float(arr.std(ddof=1) / ref) if len(arr) > 1 and ref > 0 else None,
            "relative_mean_bias": float((arr.mean() - ref) / ref) if len(arr) and ref > 0 else None,
        }
    out["sensor_noise_sd_mmol_l"] = noise
    window = sorted(rows)
    out["halved_sampling"] = summary(
        response_profile(window[::2], meal_at, other_meals, convention)
    )
    keep = rng.random(len(window)) >= 0.2
    out["random_20pct_missing"] = summary(
        response_profile([r for r, k in zip(window, keep) if k], meal_at, other_meals, convention)
    )
    out["alternative_conventions"] = {
        name: summary(response_profile(rows, meal_at, other_meals, name))
        for name in CONVENTIONS
        if name != convention
    }
    out["note"] = "Alternative conventions are different targets; differences are not errors"
    return out
