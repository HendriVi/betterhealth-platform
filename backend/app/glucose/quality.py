"""Meal-response data quality (quality-v1): timestamp confidence, contamination, sensors.

Everything here describes measurements; nothing changes a stored value or a meal time. A
suggested timestamp offset is a descriptor for clinician or research review, never an automatic
correction. Thresholds are fixed constants documented below and in
documentation/metabolic-intelligence-results.md section 5; they were set from physiology and CGM
documentation before any evaluation and were not tuned on the evaluation datasets.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

import numpy as np

QUALITY_VERSION = "quality-v1"

# Rise detection (mmol/L). A post-meal excursion must reach PEAK_MIN above the pre-meal
# baseline to be interpretable; the rise is located where the trace first exceeds RISE_MIN
# above baseline and is then followed by a reading that stays above it.
RISE_MIN = 0.5
PEAK_MIN = 1.0
# Physiological expectation for a meal logged at first bite: interstitial glucose begins to rise
# within roughly 0-35 min (digestion plus a 5-15 min blood-to-interstitium lag).
EXPECTED_ONSET = (0.0, 35.0)
EARLY_TOLERANCE = 5.0
LATE_LIMIT = 50.0
TYPICAL_ONSET = 15.0
CARB_EXPECT_RISE = 20.0

# Sensor registry. Only facts needed for processing; no accuracy claims are encoded.
SENSORS: dict[str, dict] = {
    "dexcom_g4": {
        "family": "dexcom",
        "native_interval_minutes": 5,
        "warmup_hours": 2,
        "recommended_conventions": ["iauc-v1-premeal15min-positive-linear-maxgap15"],
    },
    "dexcom_g6": {
        "family": "dexcom",
        "native_interval_minutes": 5,
        "warmup_hours": 2,
        "recommended_conventions": ["iauc-v1-premeal15min-positive-linear-maxgap15"],
    },
    "dexcom_g7": {
        "family": "dexcom",
        "native_interval_minutes": 5,
        "warmup_hours": 0.5,
        "recommended_conventions": ["iauc-v1-premeal15min-positive-linear-maxgap15"],
    },
    "libre_pro": {
        "family": "libre",
        "native_interval_minutes": 15,
        "warmup_hours": 1,
        "recommended_conventions": [
            "iauc-zeevi2015op-premeal30min-positive-linear-maxgap20",
            "iauc-h15-premeal30min-positive-linear-maxgap20",
        ],
    },
    "libre_historic_15min": {
        "family": "libre",
        "native_interval_minutes": 15,
        "warmup_hours": 1,
        "recommended_conventions": [
            "iauc-zeevi2015op-premeal30min-positive-linear-maxgap20",
            "iauc-h15-premeal30min-positive-linear-maxgap20",
        ],
    },
    "unknown": {
        "family": "unknown",
        "native_interval_minutes": None,
        "warmup_hours": None,
        "recommended_conventions": [],
    },
}
PROVIDER_SENSOR = {"dexcom": "dexcom_g6", "libre": "libre_historic_15min"}


def sensor_metadata(provider: str | None, rows=None) -> dict:
    """Registry entry for a provider plus the sampling interval actually observed."""
    key = provider if provider in SENSORS else PROVIDER_SENSOR.get(provider or "", "unknown")
    entry = {"sensor": key, **SENSORS[key]}
    if rows and len(rows) >= 3:
        times = np.array([t.timestamp() for t, _ in sorted(rows)])
        steps = np.diff(times) / 60
        entry["observed_median_interval_minutes"] = float(np.median(steps))
        entry["mismatch"] = bool(
            entry["native_interval_minutes"] is not None
            and abs(entry["observed_median_interval_minutes"] - entry["native_interval_minutes"])
            > 2
        )
    return entry


def decimate(rows, step_minutes=15, tolerance_minutes=1.0):
    """Reduce a denser series to roughly `step_minutes` spacing (greedy; keeps measured values)."""
    out: list = []
    for t, v in sorted(rows):
        if not out or (t - out[-1][0]).total_seconds() / 60 >= step_minutes - tolerance_minutes:
            out.append((t, v))
    return out


def _segment(rows, start, end):
    return [(t, v) for t, v in rows if start <= t <= end]


def rise_onset(rows, meal_at: datetime) -> dict:
    """Locate the post-meal rise relative to the logged meal time (minutes; negative = before)."""
    pre = _segment(rows, meal_at - timedelta(minutes=30), meal_at)
    window = _segment(rows, meal_at - timedelta(minutes=45), meal_at + timedelta(minutes=120))
    if len(pre) < 2 or len(window) < 6:
        return {"status": "insufficient_data"}
    baseline = float(np.median([v for _, v in pre]))
    times = np.array([(t - meal_at).total_seconds() / 60 for t, _ in window])
    values = np.array([v for _, v in window]) - baseline
    after = times >= -45
    peak_idx = int(np.argmax(np.where(after, values, -np.inf)))
    if values[peak_idx] < PEAK_MIN:
        return {
            "status": "no_clear_rise",
            "baseline": baseline,
            "max_excursion": float(values.max()),
        }
    crossing = None
    for i in range(peak_idx + 1):
        if values[i] >= RISE_MIN and all(values[i : peak_idx + 1] >= RISE_MIN * 0.6):
            crossing = i
            break
    if crossing is None:
        crossing = peak_idx
    # Walk back to the local minimum that starts the rise (within 30 min of the crossing).
    start = crossing
    while (
        start > 0
        and values[start - 1] < values[start] - 0.05
        and times[crossing] - times[start - 1] <= 30
    ):
        start -= 1
    return {
        "status": "ok",
        "baseline": baseline,
        "onset_minutes": float(times[start]),
        "crossing_minutes": float(times[crossing]),
        "peak_minutes": float(times[peak_idx]),
        "max_excursion": float(values[peak_idx]),
    }


def timestamp_confidence(rows, meal_at: datetime, carbohydrate_g: float | None = None) -> dict:
    """Consistency of the logged time with the glucose trace. Descriptive; never corrects."""
    onset = rise_onset(rows, meal_at)
    carbs = carbohydrate_g if carbohydrate_g is not None and math.isfinite(carbohydrate_g) else None
    if onset["status"] == "insufficient_data":
        return {"confidence": "unverifiable", "reason": "insufficient CGM around meal", **onset}
    if onset["status"] == "no_clear_rise":
        if carbs is not None and carbs >= CARB_EXPECT_RISE:
            return {
                "confidence": "low",
                "reason": "no glucose rise after a carbohydrate-containing meal "
                "(timing, portion or logging may be wrong)",
                "response_shape": "flat",
                **onset,
            }
        return {
            "confidence": "unverifiable",
            "reason": "no rise expected or observed",
            "response_shape": "flat",
            **onset,
        }
    o = onset["onset_minutes"]
    if EXPECTED_ONSET[0] - EARLY_TOLERANCE <= o <= EXPECTED_ONSET[1]:
        confidence, reason = "high", "rise begins within the expected 0-35 min"
    elif o < EXPECTED_ONSET[0] - EARLY_TOLERANCE:
        confidence, reason = (
            "low",
            "glucose rose before the logged time (logged late or earlier intake)",
        )
    elif o <= LATE_LIMIT:
        confidence, reason = "medium", "rise begins later than expected"
    else:
        confidence, reason = "low", "rise begins >50 min after the logged time (logged early?)"
    return {
        "confidence": confidence,
        "reason": reason,
        "response_shape": "rise",
        "suggested_offset_minutes_for_review": round(o - TYPICAL_ONSET),
        **onset,
    }


QUALITY_V2 = "quality-v2"
QUALITY_VERSIONS = (QUALITY_VERSION, QUALITY_V2)


def timestamp_confidence_v2(rows, meal_at: datetime, carbohydrate_g: float | None = None) -> dict:
    """quality-v2: separate timing evidence from response size. Descriptive; never corrects.

    Changes from v1, fixed before the free-living evaluation (motivated by the Hall 2018
    standardized-meal diagnostic, which is therefore a development set, not a test):
      * a flat response (no clear rise) carries no evidence about timing -> "unverifiable", with
        `response_shape: flat`, instead of "low";
      * "rose before the logged time" requires the threshold crossing (>= RISE_MIN above the
        pre-meal median) to precede the logged time by more than EARLY_TOLERANCE; the walked-back
        onset alone is too noisy at 5-15 min sampling to call a meal mistimed.
    Other thresholds are those of v1.
    """
    onset = rise_onset(rows, meal_at)
    carbs = carbohydrate_g if carbohydrate_g is not None and math.isfinite(carbohydrate_g) else None
    if onset["status"] == "insufficient_data":
        return {
            "confidence": "unverifiable",
            "reason": "insufficient CGM around meal",
            "version": QUALITY_V2,
            **onset,
        }
    if onset["status"] == "no_clear_rise":
        expected = carbs is not None and carbs >= CARB_EXPECT_RISE
        return {
            "confidence": "unverifiable",
            "reason": "no clear glucose rise; timing cannot be checked from glucose"
            + (" (a rise was expected from the logged carbohydrate)" if expected else ""),
            "response_shape": "flat",
            "version": QUALITY_V2,
            **onset,
        }
    o, crossing = onset["onset_minutes"], onset["crossing_minutes"]
    if crossing < EXPECTED_ONSET[0] - EARLY_TOLERANCE:
        confidence, reason = (
            "low",
            "glucose had already risen before the logged time (logged late or earlier intake)",
        )
    elif o <= EXPECTED_ONSET[1]:
        confidence, reason = "high", "rise begins within the expected 0-35 min"
    elif o <= LATE_LIMIT:
        confidence, reason = "medium", "rise begins later than expected"
    else:
        confidence, reason = "low", "rise begins >50 min after the logged time (logged early?)"
    return {
        "confidence": confidence,
        "reason": reason,
        "response_shape": "rise",
        "suggested_offset_minutes_for_review": round(o - TYPICAL_ONSET),
        "version": QUALITY_V2,
        **onset,
    }


def timestamp_confidence_versioned(
    rows, meal_at: datetime, carbohydrate_g: float | None = None, version: str = QUALITY_VERSION
) -> dict:
    if version == QUALITY_V2:
        return timestamp_confidence_v2(rows, meal_at, carbohydrate_g)
    if version != QUALITY_VERSION:
        raise ValueError(f"unknown quality version {version}")
    return timestamp_confidence(rows, meal_at, carbohydrate_g)


def contamination(
    rows,
    meal_at: datetime,
    other_meals=(),
    activity=None,
    sensor_started_at: datetime | None = None,
    warmup_hours: float | None = None,
) -> dict:
    """Flags for influences other than the meal inside [-30, +120] min."""
    flags: list[str] = []
    others = sorted(t for t in other_meals if t != meal_at)
    if any(meal_at < t < meal_at + timedelta(hours=2) for t in others):
        flags.append("other_meal_within_2h_after")
    prior = [t for t in others if t < meal_at]
    if prior and (meal_at - prior[-1]) < timedelta(hours=2):
        flags.append("previous_meal_within_2h")
    window = _segment(rows, meal_at - timedelta(minutes=30), meal_at + timedelta(minutes=120))
    if len(window) >= 2:
        t = np.array([(a - meal_at).total_seconds() / 60 for a, _ in window])
        v = np.array([b for _, b in window])
        gaps = np.diff(t)
        if gaps.max() > 20:
            flags.append("signal_gap_over_20min")
        if (v < 3.9).any():
            flags.append("hypoglycaemia_in_window")
        # Compression artefact: fast drop >=2 mmol/L within 20 min, recovering >=1.5 within 30 min.
        for i in range(len(v)):
            drop = [j for j in range(i + 1, len(v)) if t[j] - t[i] <= 20 and v[i] - v[j] >= 2.0]
            if drop:
                j = drop[0]
                if any(t[k] - t[j] <= 30 and v[k] - v[j] >= 1.5 for k in range(j + 1, len(v))):
                    flags.append("compression_artefact_suspected")
                    break
    pre = _segment(rows, meal_at - timedelta(minutes=30), meal_at)
    if len(pre) >= 3:
        tt = np.array([(a - meal_at).total_seconds() / 3600 for a, _ in pre])
        if tt.max() - tt.min() >= 10 / 60:
            slope = float(np.polyfit(tt, [b for _, b in pre], 1)[0])
            if abs(slope) > 2:
                flags.append("unstable_premeal_trend")
    if activity:
        active = sum(
            minutes
            for at, minutes in activity
            if meal_at - timedelta(minutes=30) <= at <= meal_at + timedelta(minutes=120)
        )
        if active >= 15:
            flags.append("physical_activity_in_window")
    if sensor_started_at is not None and warmup_hours:
        if timedelta(0) <= meal_at - sensor_started_at < timedelta(hours=max(24, warmup_hours)):
            flags.append("first_sensor_day")
    return {"flags": sorted(set(flags)), "clean": not flags}


BLOCKING = {
    "other_meal_within_2h_after",
    "previous_meal_within_2h",
    "signal_gap_over_20min",
    "compression_artefact_suspected",
}


def usable_for_learning(response_status: str, confidence: str, flags, policy=None) -> dict:
    """Configurable measurement-quality filter for individual learning (descriptive default)."""
    policy = {
        # Off by default: in retrospective data, dropping low-confidence meals improved repeat
        # reproducibility but not individual prediction (fewer meals outweighed less noise).
        "exclude_low_timestamp_confidence": False,
        "exclude_flags": sorted(BLOCKING),
        **(policy or {}),
    }
    reasons = []
    if response_status != "ok":
        reasons.append("response_not_scorable:" + response_status)
    if policy["exclude_low_timestamp_confidence"] and confidence == "low":
        reasons.append("low_timestamp_confidence")
    reasons += ["flag:" + f for f in flags if f in set(policy["exclude_flags"])]
    return {"usable": not reasons, "reasons": reasons, "policy": policy}


def reproducibility_assessment(groups: dict[str, list[float]], max_cv_percent=35.0) -> dict:
    """Per repeated meal: spread, CV and whether the response is reproducible enough to use."""
    out = {}
    within = []
    for key, values in groups.items():
        vals = [float(v) for v in values if v is not None and math.isfinite(v)]
        if len(vals) < 2:
            out[key] = {"n": len(vals), "status": "single_measurement"}
            continue
        mean, sd = float(np.mean(vals)), float(np.std(vals, ddof=1))
        cv = 100 * sd / mean if mean > 0 else None
        within.append(sd**2)
        out[key] = {
            "n": len(vals),
            "mean": mean,
            "sd": sd,
            "cv_percent": cv,
            "status": "reproducible"
            if cv is not None and cv <= max_cv_percent
            else "not_reproducible",
        }
    return {
        "version": QUALITY_VERSION,
        "groups": out,
        "pooled_within_sd": float(math.sqrt(np.mean(within))) if within else None,
        "criterion": f"CV <= {max_cv_percent}% across >= 2 measured repeats",
    }
