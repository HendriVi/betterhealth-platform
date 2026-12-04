"""Backend glue for individual-only learning and meal-response data quality.

Uses only the patient's own measured responses (MealResponseRecord, v1 convention) and glucose
readings. No population artifact is read. Outputs stay experimental (research consent plus a
clinical/research role) and are never shown to patients or included in clinical exports.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from app.glucose.quality import (
    QUALITY_VERSION,
    contamination,
    reproducibility_assessment,
    sensor_metadata,
    timestamp_confidence_versioned,
    usable_for_learning,
)

from ml.individual import learners

METHOD = learners.VERSION


def _nutrient(nutrients, code):
    entry = (nutrients or {}).get(code) or {}
    value = entry.get("value") if isinstance(entry, dict) else entry
    return float(value) if value is not None else None


def meal_quality(
    readings, records, providers=(), sensors=(), policy=None, version=QUALITY_VERSION
) -> list[dict]:
    """Quality descriptors for each confirmed meal with a derived response record.

    `version` selects the timestamp-confidence rules (quality-v1 default; quality-v2 opt-in).
    Learning (`history`) always uses the default.
    """
    times = [m.consumed_at for m, _ in records]
    sensor = sensor_metadata(providers[0] if len(set(providers)) == 1 else None, readings)
    out = []
    for meal, record in records:
        carbs = _nutrient(record.composition.get("nutrients"), "carbohydrate")
        started = [s.started_at for s in sensors if s.started_at <= meal.consumed_at]
        ts = timestamp_confidence_versioned(readings, meal.consumed_at, carbs, version)
        ct = contamination(
            readings,
            meal.consumed_at,
            [t for t in times if t != meal.consumed_at],
            sensor_started_at=max(started) if started else None,
            warmup_hours=sensor.get("warmup_hours"),
        )
        usable = usable_for_learning(record.status, ts["confidence"], ct["flags"], policy)
        out.append(
            {
                "meal_id": str(meal.id),
                "consumed_at": meal.consumed_at.isoformat(),
                "response_status": record.status,
                "timestamp": {
                    k: ts.get(k)
                    for k in [
                        "confidence",
                        "reason",
                        "response_shape",
                        "onset_minutes",
                        "suggested_offset_minutes_for_review",
                    ]
                },
                "contamination_flags": ct["flags"],
                "usable_for_individual_learning": usable["usable"],
                "exclusion_reasons": usable["reasons"],
            }
        )
    return out


def quality_report(
    readings, records, providers=(), sensors=(), policy=None, version=QUALITY_VERSION
) -> dict:
    meals = meal_quality(readings, records, providers, sensors, policy, version)
    groups: dict[str, list[float]] = {}
    for meal, record in records:
        if record.status == "ok" and record.iauc_positive is not None:
            groups.setdefault(record.fingerprint, []).append(record.iauc_positive)
    counts: dict[str, int] = {}
    for m in meals:
        c = m["timestamp"]["confidence"]
        counts[c] = counts.get(c, 0) + 1
    return {
        "version": version,
        "sensor": sensor_metadata(providers[0] if len(set(providers)) == 1 else None, readings),
        "providers": sorted(set(providers)),
        "meals": meals,
        "summary": {
            "n_meals": len(meals),
            "n_usable_for_learning": sum(m["usable_for_individual_learning"] for m in meals),
            "timestamp_confidence_counts": counts,
        },
        "reproducibility": reproducibility_assessment(
            {k: v for k, v in groups.items() if len(v) >= 2}
        ),
        "notice": "Descriptive data-quality information. Meal times are never changed "
        "automatically; suggested offsets are for review only. Low timestamp confidence does "
        "not prove a wrong time: flat responses (response_shape 'flat') are often rated low "
        "under quality-v1.",
    }


def history(readings, records, providers=(), sensors=(), policy=None):
    quality = {q["meal_id"]: q for q in meal_quality(readings, records, providers, sensors, policy)}
    rows: list[dict] = []
    excluded: dict[str, int] = {}
    for meal, record in sorted(records, key=lambda p: p[0].consumed_at):
        q = quality[str(meal.id)]
        if not q["usable_for_individual_learning"]:
            for reason in q["exclusion_reasons"]:
                key = reason.split(":")[0] if reason.startswith("response") else reason
                excluded[key] = excluded.get(key, 0) + 1
            continue
        n = record.composition.get("nutrients")
        rows.append(
            {
                "y": float(record.iauc_positive),
                "carbohydrate": _nutrient(n, "carbohydrate"),
                "fat": _nutrient(n, "fat"),
                "protein": _nutrient(n, "protein"),
                "fiber": _nutrient(n, "fiber"),
                "baseline_glucose": record.response.get("baseline"),
                "key": record.fingerprint,
                "measured_at": meal.consumed_at.isoformat(),
            }
        )
    return rows, excluded


def own_track_record(rows) -> dict[str, Any]:
    """Prequential evaluation on the patient's own meals (each predicted from earlier meals)."""
    errors: dict[str, list] = {m: [] for m in learners.ALL}
    covered: dict[str, list] = {m: [] for m in learners.ALL}
    for i in range(3, len(rows)):
        for name, result in learners.predict_all(rows[:i], rows[i]).items():
            if result["status"] == "estimated":
                errors[name].append(abs(rows[i]["y"] - result["estimate"]))
                lo, hi = result["interval90"]
                covered[name].append(lo <= rows[i]["y"] <= hi)
    return {
        "design": "prequential on this patient's own measured meals; informative only",
        "methods": {
            m: {
                "n_predictions": len(e),
                "mae": float(np.mean(e)) if e else None,
                "coverage90": float(np.mean(covered[m])) if covered[m] else None,
            }
            for m, e in errors.items()
        },
    }


def fit(rows, excluded) -> tuple[str, dict, dict]:
    status = "experimental" if len(rows) >= 3 else "abstained"
    posterior: dict[str, Any] = {
        "status": "fitted" if status == "experimental" else "abstained",
        "method": METHOD,
        "history": rows,
        "excluded": excluded,
        "priors": learners.PRIORS,
        "feature_scales": learners.SCALES,
    }
    if status == "abstained":
        posterior["reason"] = f"{len(rows)} usable measured responses; at least 3 required"
    return status, posterior, own_track_record(rows) if len(rows) >= 5 else {}


def predict(posterior, query: dict) -> dict:
    rows = posterior.get("history") or []
    result = learners.individual_auto(rows, query)
    if result["status"] != "estimated":
        return {"status": "prediction_abstained", "reason": result["reason"]}
    return {
        "status": "experimental_prediction_available",
        "estimate": result["estimate"],
        "interval90": result["interval90"],
        "selected_learner": result.get("selected"),
        "n_history": result["n_history"],
        "track_record": result.get("track_record"),
    }


def query_row(nutrients, baseline, key=None) -> dict:
    row = {c: _nutrient(nutrients, c) for c in ["carbohydrate", "fat", "protein", "fiber"]}
    row["baseline_glucose"] = baseline if baseline is not None and math.isfinite(baseline) else None
    row["key"] = key
    return row
