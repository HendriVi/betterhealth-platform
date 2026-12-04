"""Calibration progress: how much individual information a patient's data already holds.

Descriptive only. Counts what was measured, states which evidence-based thresholds are met and
what is still missing. Thresholds come from retrospective analyses of public datasets
(documentation/metabolic-intelligence-results.md); where no threshold could be established, the
output says so instead of inventing one.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from app.precision import evidence
from app.precision.individual import _nutrient

PROGRESS_VERSION = "calibration-progress-v1"

THRESHOLDS: dict[str, dict[str, Any]] = {
    "usable_responses": {
        "target": 10,
        "basis": "empirical",
        "source": "results section 4.4: individual-bayes beat the patient's own mean from 10-19 "
        "usable responses in all three datasets (from 5-9 in BUT only)",
    },
    "calibration_days": {
        "target": 7,
        "basis": "empirical",
        "source": "results section 11: 7 days of free-living history improved later predictions "
        "in BUT (-8.3 [-13.0, -4.3]); 5 days less (-5.6); 3 days no gain",
    },
    "carbohydrate_range_g": {
        "target": 30.0,
        "basis": "design requirement (not empirical)",
        "source": "a carbohydrate slope cannot be estimated from meals of similar carbohydrate "
        "content; the recommended protocol contrasts 25 g and 75 g",
    },
    "reliable_repeated_meals": {
        "target": 1,
        "basis": "design requirement (not empirical)",
        "source": "at least one identical meal with >= 2 scored repeats and CV <= 35% shows "
        "whether this patient's responses are reproducible (Hall 2018 median CV 44%; results "
        "section 10)",
    },
    "cgm_coverage": {
        "target": 0.7,
        "basis": "convention",
        "source": "international consensus on CGM metrics (>= 70% of readings)",
    },
}

NOT_ESTABLISHED = [
    "Benefit of more than about 40 usable responses (too few people with more in public data).",
    "Whether 14 calibration days add information over 7 (not separable in public data).",
    "Duke after day 7 (only 4 participants) and CGMacros beyond its ~10-day wear.",
    "The effect of a meal-spacing instruction on the share of scorable meals (assumed, not "
    "measured).",
    "Any clinical benefit: all thresholds concern prediction error on retrospective data and "
    "were not validated prospectively.",
]


def _daily_coverage(readings, expected_minutes: float) -> dict[str, float]:
    per_day: Counter = Counter(t.date().isoformat() for t, _ in readings)
    return {d: round(min(1.0, n * expected_minutes / 1440), 3) for d, n in sorted(per_day.items())}


def missing_observations(readings, records, overdue_challenges=0) -> dict[str, Any]:
    """What was expected but not observed; nothing is imputed."""
    times = sorted(t for t, _ in readings)
    gaps = [(b - a).total_seconds() / 60 for a, b in zip(times, times[1:])]
    days_with = {t.date() for t in times}
    span = (times[-1].date() - times[0].date()).days + 1 if times else 0
    unscored: Counter = Counter(r.status for _, r in records if r.status != "ok")
    return {
        "cgm_days_without_readings": span - len(days_with) if times else None,
        "cgm_gaps_over_60_min": sum(g > 60 for g in gaps),
        "cgm_gap_hours_total": round(sum(g for g in gaps if g > 15) / 60, 1),
        "meals_without_scorable_response": dict(unscored),
        "overdue_structured_meals": overdue_challenges,
        "note": "Missing observations are reported, never imputed. Responses are recomputed "
        "automatically when delayed CGM data arrive.",
    }


def summarize(
    readings,
    records,
    quality_meals,
    sensor,
    clinical,
    timings: dict | None = None,
    overdue_challenges: int = 0,
) -> dict[str, Any]:
    """`records`: (meal, response record); `quality_meals`: individual.meal_quality output."""
    expected = float(
        sensor.get("observed_median_interval_minutes") or sensor.get("native_interval_minutes") or 5
    )
    coverage_by_day = _daily_coverage(readings, expected)
    quality = {q["meal_id"]: q for q in quality_meals}
    by_day: dict[str, Counter] = defaultdict(Counter)
    usable_carbs: list[float] = []
    usable_days: set[str] = set()
    groups: dict[str, list[float]] = defaultdict(list)
    for meal, record in records:
        day = meal.consumed_at.date().isoformat()
        q = quality.get(str(meal.id), {})
        by_day[day]["logged"] += 1
        if record.status == "ok":
            by_day[day]["scored"] += 1
            if record.iauc_positive is not None:
                groups[record.fingerprint].append(record.iauc_positive)
        if q.get("usable_for_individual_learning"):
            by_day[day]["usable"] += 1
            usable_days.add(day)
            carb = _nutrient(record.composition.get("nutrients"), "carbohydrate")
            if carb is not None:
                usable_carbs.append(carb)
    classes = {k: evidence.classify_observed(v) for k, v in groups.items()}
    class_counts = Counter(c["evidence_class"] for c in classes.values())
    repeated = {k: c for k, c in classes.items() if c["n"] >= 2}
    ts_counts = Counter(q["timestamp"]["confidence"] for q in quality_meals)
    shape_counts = Counter(q["timestamp"]["response_shape"] or "unknown" for q in quality_meals)
    flag_counts = Counter(f for q in quality_meals for f in q["contamination_flags"])
    n_usable = sum(c["usable"] for c in by_day.values())
    carb_range = (max(usable_carbs) - min(usable_carbs)) if len(usable_carbs) >= 2 else 0.0
    coverage = clinical["requirements"].get("cgm_coverage")
    current = {
        "usable_responses": n_usable,
        "calibration_days": len(usable_days),
        "carbohydrate_range_g": round(carb_range, 1),
        "reliable_repeated_meals": class_counts.get(evidence.OBSERVED_RELIABLE, 0),
        "cgm_coverage": None if coverage is None else round(float(coverage), 3),
    }
    met = {k: current[k] is not None and current[k] >= THRESHOLDS[k]["target"] for k in THRESHOLDS}
    remaining = [
        {
            "requirement": k,
            "current": current[k],
            "target": THRESHOLDS[k]["target"],
            "basis": THRESHOLDS[k]["basis"],
            "source": THRESHOLDS[k]["source"],
        }
        for k in THRESHOLDS
        if not met[k]
    ]
    informative = all(
        met[k] for k in ("usable_responses", "calibration_days", "carbohydrate_range_g")
    ) and bool(met["cgm_coverage"])
    if informative:
        status = "informative_for_experimental_estimates"
    elif n_usable or groups:
        status = "observed_responses_only"
    else:
        status = "insufficient"
    return {
        "version": PROGRESS_VERSION,
        "status": status,
        "status_meaning": {
            "insufficient": "No usable measured response yet.",
            "observed_responses_only": "Measured responses can be shown; reliable repeated "
            "meals may inform clinician-reviewed plans. Thresholds for experimental individual "
            "estimates are not met.",
            "informative_for_experimental_estimates": "Thresholds from retrospective analyses "
            "are met, so experimental estimates are expected to be more informative than the "
            "patient's own average. They remain research-only and unvalidated prospectively.",
        }[status],
        "data_completeness": {
            "cgm_days_with_readings": len(coverage_by_day),
            "cgm_coverage_by_day": coverage_by_day,
            "cgm_coverage_overall": current["cgm_coverage"],
            "meals_by_day": {d: dict(c) for d, c in sorted(by_day.items())},
            "logged_meals": sum(c["logged"] for c in by_day.values()),
            "scored_responses": sum(c["scored"] for c in by_day.values()),
            "usable_responses": n_usable,
            "calibration_days_with_usable_responses": len(usable_days),
            "carbohydrate_g_usable": {
                "min": min(usable_carbs) if usable_carbs else None,
                "max": max(usable_carbs) if usable_carbs else None,
                "range": current["carbohydrate_range_g"],
            },
        },
        "repeated_meals": {
            "groups": repeated,
            "evidence_class_counts": dict(class_counts),
            "criterion": f"reliable = >= 2 scored repeats, CV <= "
            f"{evidence.RELIABLE_MAX_CV_PERCENT:.0f}%",
        },
        "measurement_quality": {
            "sensor": sensor.get("sensor"),
            "timestamp_confidence_counts": dict(ts_counts),
            "response_shape_counts": dict(shape_counts),
            "contamination_flag_counts": dict(flag_counts),
            "quality_version": "quality-v1",
            "note": "Low timestamp confidence does not prove a wrong time; flat responses are "
            "often rated low (results sections 10 and 13).",
        },
        "timestamp_verification": _timing_summary(timings or {}, records),
        "missing_observations": missing_observations(readings, records, overdue_challenges),
        "thresholds": THRESHOLDS,
        "current": current,
        "met": met,
        "remaining_requirements": remaining,
        "not_established": NOT_ESTABLISHED,
        "clinical_prerequisites": {
            "status": clinical["status"],
            "missing": clinical["missing"],
            "standardized_challenges": clinical["requirements"]["standardized_challenges"],
        },
        "evidence_classes": evidence.glossary(),
        "notice": "Descriptive calibration progress. No observation is imputed, and meeting a "
        "threshold does not activate any clinical prediction.",
    }


def _timing_summary(timings: dict, records) -> dict[str, Any]:
    from app.precision import timing

    classes = Counter(t["class"] for t in timings.values())
    flags = Counter(f for t in timings.values() for f in t["flags"])
    scored = [str(m.id) for m, r in records if r.status == "ok"]
    return {
        "version": timing.TIMING_VERSION,
        "class_counts": dict(classes),
        "flag_counts": dict(flags),
        "verified_meals": sum(t["verified"] for t in timings.values()),
        "verified_scored_meals": sum(timings.get(m, {}).get("verified", False) for m in scored),
        "definitions": timing.DEFINITIONS,
    }
