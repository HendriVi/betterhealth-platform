"""Empirical patient-specific food-response memory.

Evidence tiers are kept separate and labelled:
  measured      - repeated identical meals (same foods, grams, preparation): the existing
                  meal_profile fingerprint is reused unchanged.
  comparable    - observed responses to meals related by an explicit relation (same foods at
                  other quantities, one-ingredient difference, similar composition). They are
                  context for clinicians, not experimental equivalents.
Predictions live elsewhere (experimental, gated). Nothing here ranks foods universally.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import timedelta
from statistics import mean, median, stdev
from uuid import UUID

from app.glucose.processing import CONVENTION, RESPONSE_VERSION, response_profile
from app.models.entities import Food, MealItem, Observation
from app.nutrition.composition import composition
from app.precision.models import MealResponseRecord
from app.repositories.observations import current_observations
from sqlalchemy import select

MACRO_SCALES = {"carbohydrate": 30.0, "fat": 15.0, "protein": 15.0, "fiber": 5.0, "energy": 250.0}


def fingerprint(items, preparation):
    """Identical to product.routes.meal_profile grouping (kept byte-compatible)."""
    text = json.dumps(sorted((str(i["food_id"]), round(i["grams"], 3)) for i in items))
    return hashlib.sha256((text + preparation).encode()).hexdigest()[:16]


def food_category(food):
    record = food.source_record or {}
    columns, values = record.get("columns"), record.get("values")
    if columns and values and "Category" in columns:
        raw = values[columns.index("Category")]
        if raw:
            return str(raw).split(";")[0].split("/")[0].strip()
    if isinstance(record.get("Category"), str):
        return record["Category"]
    return (food.tags or [None])[0]


def meal_items(db, meal_id):
    out = []
    for item in db.scalars(select(MealItem).where(MealItem.meal_id == meal_id)):
        food = db.get(Food, item.food_id)
        out.append(
            {
                "food_id": str(item.food_id),
                "grams": item.grams,
                "name": food.name if food else "Unavailable ingredient",
                "category": food_category(food) if food else None,
            }
        )
    return out


def _macros(nutrients):
    return {k: (nutrients.get(k) or {}).get("value") for k in MACRO_SCALES}


def relation(query, other):
    """Explicit relation between two meals: {items, macros, preparation, local_hour}."""
    qa = {i["food_id"]: i["grams"] for i in query["items"]}
    ob = {i["food_id"]: i["grams"] for i in other["items"]}
    keys = set(qa) | set(ob)
    overlap = sum(min(qa.get(k, 0), ob.get(k, 0)) for k in keys)
    union = sum(max(qa.get(k, 0), ob.get(k, 0)) for k in keys)
    weighted_jaccard = overlap / union if union else 0.0
    distance_terms = []
    for code, scale in MACRO_SCALES.items():
        a, b = query["macros"].get(code), other["macros"].get(code)
        if a is not None and b is not None:
            distance_terms.append(((a - b) / scale) ** 2)
    macro_distance = (
        math.sqrt(sum(distance_terms) / len(distance_terms)) if distance_terms else None
    )
    same_set = set(qa) == set(ob)
    if same_set and fingerprint(query["items"], query["preparation"]) == fingerprint(
        other["items"], other["preparation"]
    ):
        kind = "identical"
    elif same_set and query["preparation"] == other["preparation"]:
        kind = "same_foods_different_quantities"
    elif same_set:
        kind = "same_foods_different_preparation"
    elif (
        len(set(qa) ^ set(ob)) <= 2 and len(set(qa) & set(ob)) >= 1 and abs(len(qa) - len(ob)) <= 1
    ):
        kind = "one_ingredient_difference"
    elif macro_distance is not None and macro_distance < 0.5:
        kind = "similar_composition"
    else:
        kind = "unrelated"
    if kind == "unrelated":
        applicability = "none"
    elif weighted_jaccard >= 0.8 and (macro_distance or 0) < 0.5:
        applicability = "high"
    elif weighted_jaccard >= 0.5 or (macro_distance is not None and macro_distance < 0.5):
        applicability = "moderate"
    else:
        applicability = "low"
    hour_difference = None
    if query.get("local_hour") is not None and other.get("local_hour") is not None:
        d = abs(query["local_hour"] - other["local_hour"])
        hour_difference = min(d, 24 - d)
    return {
        "relation": kind,
        "applicability": applicability,
        "weighted_ingredient_overlap": round(weighted_jaccard, 3),
        "macronutrient_distance": None if macro_distance is None else round(macro_distance, 3),
        "time_of_day_difference_hours": hour_difference,
    }


def distribution(values):
    if not values:
        return None
    return {
        "n": len(values),
        "mean": mean(values),
        "median": median(values),
        "sd": stdev(values) if len(values) > 1 else None,
        "min": min(values),
        "max": max(values),
        "values": values,
        "unit": "mmol/L*min",
    }


def _context(observations, meal_at):
    def within(code, start, end):
        return [o.value for o in observations if o.code == code and start <= o.measured_at < end]

    sleep = within("sleep_hours", meal_at - timedelta(hours=36), meal_at)
    return {
        "sleep_hours_prior": sleep[-1] if sleep else None,
        "activity_minutes_prior_24h": sum(
            within("activity_minutes", meal_at - timedelta(hours=24), meal_at)
        )
        or None,
        "activity_minutes_during_window": sum(
            within("activity_minutes", meal_at, meal_at + timedelta(hours=2))
        )
        or None,
        "note": "Documented context only; absent means not recorded, not zero",
    }


def refresh(db, patient_id, readings, meals, convention=CONVENTION):
    """Recompute derived records whose inputs changed. Returns the current record list."""
    observations = list(
        db.scalars(
            current_observations(patient_id).where(
                Observation.code.in_(["sleep_hours", "activity_minutes"])
            )
        )
    )
    times = [m.consumed_at for m in meals]
    out = []
    for meal in meals:
        if not meal.confirmed:
            continue
        items = meal_items(db, meal.id)
        window = [
            (t.isoformat(), round(v, 4))
            for t, v in readings
            if meal.consumed_at - timedelta(minutes=60)
            <= t
            <= meal.consumed_at + timedelta(hours=3)
        ]
        others = [t for t in times if t != meal.consumed_at]
        nearby = [t.isoformat() for t in others if abs(t - meal.consumed_at) < timedelta(hours=4)]
        digest = hashlib.sha256(
            json.dumps([window, items, meal.preparation, nearby, RESPONSE_VERSION]).encode()
        ).hexdigest()
        row = db.scalar(
            select(MealResponseRecord).where(
                MealResponseRecord.meal_id == meal.id, MealResponseRecord.convention == convention
            )
        )
        if row is None or row.input_sha256 != digest:
            nutrients = composition(db, [(UUID(i["food_id"]), i["grams"]) for i in items])
            profile = response_profile(
                readings,
                meal.consumed_at,
                others,
                convention,
                _context(observations, meal.consumed_at),
            )
            values = dict(
                patient_id=patient_id,
                meal_id=meal.id,
                convention=convention,
                engine_version=RESPONSE_VERSION,
                status=profile["status"],
                iauc_positive=profile.get("iauc_positive"),
                quality_grade=(profile.get("quality") or {}).get("grade"),
                fingerprint=fingerprint(items, meal.preparation),
                composition={"items": items, "nutrients": nutrients},
                response=profile,
                context=profile.get("context") or {},
                input_sha256=digest,
            )
            if row is None:
                row = MealResponseRecord(**values)
                db.add(row)
            else:
                for key, value in values.items():
                    setattr(row, key, value)
            db.flush()
        out.append((meal, row))
    return out


def as_entry(meal, record):
    from zoneinfo import ZoneInfo

    local = meal.consumed_at.astimezone(ZoneInfo(meal.timezone))
    return {
        "meal_id": str(meal.id),
        "at": meal.consumed_at.isoformat(),
        "local_hour": local.hour + local.minute / 60,
        "items": record.composition["items"],
        "preparation": meal.preparation,
        "macros": _macros(record.composition["nutrients"]),
        "fingerprint": record.fingerprint,
        "status": record.status,
        "iauc_positive": record.iauc_positive,
        "quality_grade": record.quality_grade,
        "context": record.context,
        "response": record.response,
    }


def summarize(entries):
    """Exact-match groups with repeat counts, variability and recency (measured tier only)."""
    groups: dict[str, list[dict]] = {}
    for entry in entries:
        if entry["status"] == "ok":
            groups.setdefault(entry["fingerprint"], []).append(entry)
    return {
        key: {
            "items": rows[0]["items"],
            "preparation": rows[0]["preparation"],
            "repeat_count": len(rows),
            "distribution": distribution([r["iauc_positive"] for r in rows]),
            "most_recent": max(r["at"] for r in rows),
            "quality_grades": sorted({r["quality_grade"] for r in rows}),
            "contexts": [r["context"] for r in rows],
        }
        for key, rows in groups.items()
    }


def retrieve(query, entries, limit=10):
    """Evidence for a (possibly hypothetical) meal from the patient's own scored meals."""
    scored = [e for e in entries if e["status"] == "ok"]
    exact = [
        e for e in scored if e["fingerprint"] == fingerprint(query["items"], query["preparation"])
    ]
    comparable = []
    for entry in scored:
        if entry in exact:
            continue
        rel = relation(query, entry)
        if rel["applicability"] in {"high", "moderate"}:
            comparable.append(
                {
                    **rel,
                    "meal_id": entry["meal_id"],
                    "at": entry["at"],
                    "iauc_positive": entry["iauc_positive"],
                    "quality_grade": entry["quality_grade"],
                    "context": entry["context"],
                }
            )
    comparable.sort(key=lambda r: (r["applicability"] != "high", r["macronutrient_distance"] or 9))
    comparable = comparable[:limit]
    return {
        "measured": {
            "distribution": distribution([e["iauc_positive"] for e in exact]),
            "meal_ids": [e["meal_id"] for e in exact],
            "most_recent": max((e["at"] for e in exact), default=None),
        },
        "comparable": {
            "items": comparable,
            "distribution": distribution([c["iauc_positive"] for c in comparable]),
            "caution": "Related meals under different, uncontrolled conditions; not experimentally equivalent",
        },
    }
