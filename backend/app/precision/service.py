"""Workflow services for the Weizmann-inspired precision-nutrition backend."""

from __future__ import annotations

import math
from datetime import timedelta

from app.glucose.processing import metrics
from app.models.entities import (
    Consent,
    Food,
    MealItem,
    Medication,
    MicrobiomeSample,
    Nutrient,
    Observation,
    Onboarding,
    Recipe,
    RecipeIngredient,
)
from app.nutrition.composition import composition
from app.precision import memory
from app.precision.models import (
    ChallengeProtocol,
    IndividualCalibration,
    MealChallenge,
    RecipeProfile,
)
from app.repositories.observations import current_observations
from sqlalchemy import select

LAB_REQUIREMENTS = ["hba1c", "fasting_glucose", "fasting_insulin", "triglycerides", "hdl"]
# Medication categories that change what a clinician must review before a plan is used.
# They never generate dosing advice; they require explicit clinician acknowledgement.
MEDICATION_REVIEW = {
    "insulin": "Hypoglycaemia risk: carbohydrate reductions require prescriber review of therapy.",
    "sulfonylurea": "Hypoglycaemia risk: carbohydrate reductions require prescriber review.",
    "sglt2_inhibitor": "Ketoacidosis risk with very-low-carbohydrate strategies; prescriber review.",
    "lithium": "Sodium/fluid changes alter lithium levels; prescriber review of dietary changes.",
    "maoi": "Tyramine-restricted foods must be excluded by the clinician.",
    "warfarin": "Keep vitamin K intake consistent; clinician review of leafy-green changes.",
    "antipsychotic": "Weight/metabolic monitoring; does not change automatic planning.",
    "valproate": "Weight/metabolic monitoring; does not change automatic planning.",
    "corticosteroid": "Steroid-associated hyperglycaemia confounds glucose responses.",
    "glp1_agonist": "Reduced appetite/gastric emptying changes responses and intake.",
}


def latest_onboarding(db, patient_id):
    return db.scalar(
        select(Onboarding)
        .where(Onboarding.patient_id == patient_id)
        .order_by(Onboarding.version.desc())
    )


def has_research_consent(db, patient_id):
    row = db.scalar(
        select(Consent)
        .where(Consent.patient_id == patient_id, Consent.kind == "research")
        .order_by(Consent.created_at.desc())
    )
    return bool(row and row.granted)


# Generic-name keywords mapped to review classes (stored categories are only medication/supplement).
REVIEW_CLASS_NAMES = {
    "insulin": ["insulin", "glargine", "detemir", "degludec", "lispro", "aspart"],
    "sulfonylurea": ["glibenclamide", "glyburide", "gliclazide", "glimepiride", "glipizide"],
    "sglt2_inhibitor": ["empagliflozin", "dapagliflozin", "canagliflozin", "ertugliflozin"],
    "lithium": ["lithium"],
    "maoi": ["phenelzine", "tranylcypromine", "isocarboxazid", "moclobemide", "selegiline"],
    "warfarin": ["warfarin", "phenprocoumon", "acenocoumarol"],
    "antipsychotic": ["olanzapine", "clozapine", "quetiapine", "risperidone", "aripiprazole"],
    "valproate": ["valproate", "valproic"],
    "corticosteroid": ["prednisone", "prednisolone", "dexamethasone", "hydrocortisone"],
    "glp1_agonist": ["semaglutide", "liraglutide", "dulaglutide", "tirzepatide", "exenatide"],
}


def review_class(medication):
    name = medication.name.casefold()
    for category, keywords in REVIEW_CLASS_NAMES.items():
        if any(k in name for k in keywords):
            return category
    return None


def active_medications(db, patient_id, at=None):
    """Medications active at `at` (default: now). Ended medications are not active."""
    from datetime import UTC, datetime

    at = at or datetime.now(UTC)
    rows = list(db.scalars(select(Medication).where(Medication.patient_id == patient_id)))
    return [m for m in rows if m.started_at <= at and (m.ended_at is None or m.ended_at > at)]


def medication_considerations(db, patient_id, at=None):
    out = []
    for m in active_medications(db, patient_id, at):
        category = review_class(m)
        if category:
            out.append(
                {
                    "medication": m.name,
                    "category": category,
                    "review": MEDICATION_REVIEW[category],
                    "verified": m.verified_by is not None,
                }
            )
    return out


def calibration_progress(db, patient_id, readings, meals, records, days_required=14):
    """Measured completeness of a 7–14 day calibration; never fills gaps."""
    summary = metrics(readings) if readings else {"status": "insufficient_data", "n": 0}
    observations = list(db.scalars(current_observations(patient_id)))
    codes: dict[str, list] = {}
    for o in observations:
        codes.setdefault(o.code, []).append(o)
    sleep_days = {o.measured_at.date() for o in codes.get("sleep_hours", [])}
    activity_days = {
        o.measured_at.date() for o in codes.get("activity_minutes", []) + codes.get("steps", [])
    }
    meal_days = {m.consumed_at.date() for m in meals}
    statuses: dict[str, int] = {}
    for meal, record in records:
        statuses[record.status] = statuses.get(record.status, 0) + 1
    challenges = list(
        db.scalars(select(MealChallenge).where(MealChallenge.patient_id == patient_id))
    )
    by_protocol: dict[str, dict] = {}
    for c in challenges:
        protocol = db.get(ChallengeProtocol, c.protocol_id)
        entry = by_protocol.setdefault(
            str(c.protocol_id),
            {
                "name": protocol.name,
                "target_repeats": protocol.target_repeats,
                "recorded": 0,
                "scored": 0,
                "invalidated": 0,
                "scheduled": 0,
            },
        )
        entry[
            c.status if c.status in {"recorded", "invalidated", "scheduled"} else "scheduled"
        ] += 1
        if c.meal_id and any(str(m.id) == str(c.meal_id) and r.status == "ok" for m, r in records):
            entry["scored"] += 1
    onboarding = latest_onboarding(db, patient_id)
    hours = summary.get("duration_hours")
    duration_days = float(hours) / 24 if isinstance(hours, int | float) else 0.0
    labs = {code: bool(codes.get(code)) for code in LAB_REQUIREMENTS}
    # Reviewed = verified intake (which lists medications) and every active record clinician-verified.
    meds_reviewed = bool(onboarding and onboarding.verified_by) and all(
        m.verified_by is not None for m in active_medications(db, patient_id)
    )
    requirements = {
        "verified_intake": bool(onboarding and onboarding.verified_by),
        "cgm_days": round(duration_days, 2),
        "cgm_coverage": summary.get("coverage"),
        "cgm_complete": duration_days >= days_required - 1 / 24
        and float(summary.get("coverage") or 0) >= 0.7,  # type: ignore[arg-type]
        "logged_meal_days": len(meal_days),
        "scored_meal_responses": statuses.get("ok", 0),
        "unscored_meal_responses": {k: v for k, v in statuses.items() if k != "ok"},
        "sleep_days": len(sleep_days),
        "activity_days": len(activity_days),
        "bloodwork": labs,
        "medication_list_reviewed": meds_reviewed,
        "microbiome_samples": db.query(MicrobiomeSample)
        .filter(MicrobiomeSample.patient_id == patient_id)
        .count(),
        "standardized_challenges": by_protocol,
    }
    missing = []
    if not requirements["verified_intake"]:
        missing.append("clinician-verified intake")
    if not requirements["cgm_complete"]:
        missing.append(f"{days_required} days CGM at >=70% coverage")
    if requirements["scored_meal_responses"] < 10:
        missing.append("at least 10 scored meal responses")
    if not all(labs.values()):
        missing.append("bloodwork: " + ", ".join(k for k, v in labs.items() if not v))
    if not meds_reviewed:
        missing.append("clinician-reviewed medication list")
    for entry in by_protocol.values():
        if entry["scored"] < entry["target_repeats"]:
            missing.append(
                f"challenge '{entry['name']}' repeats {entry['scored']}/{entry['target_repeats']}"
            )
    return {
        "status": "complete" if not missing else "incomplete",
        "missing": missing,
        "requirements": requirements,
        "glucose": summary,
        "notes": [
            "Calibration ordinarily uses habitual eating; challenges are optional and clinician-selected.",
            "Microbiome is optional and not required for completion.",
            "Incomplete calibration is reported as incomplete; no observation is imputed.",
        ],
    }


def eligibility_review(protocol, onboarding, medications, conditions):
    """Explicit eligibility check; any failure blocks scheduling (clinician may revise protocol)."""
    rules = protocol.eligibility or {}
    failures = []
    details = (onboarding.details if onboarding else {}) or {}
    allergies = {
        a.casefold() for a in details.get("allergies", []) + details.get("intolerances", [])
    }
    for a in rules.get("contraindicated_allergens", []):
        if a.casefold() in allergies:
            failures.append("documented allergy/intolerance: " + a)
    for category in rules.get("excluded_medication_categories", []):
        if any(review_class(m) == category for m in medications):
            failures.append("excluded medication category: " + category)
    for condition in rules.get("excluded_conditions", []):
        if condition in set(details.get("conditions", [])) | set(
            details.get("contraindications", [])
        ):
            failures.append("excluded condition: " + condition)
    for key in rules.get("required_confirmations", []):
        if not conditions.get(key):
            failures.append("missing confirmation: " + key)
    return {"eligible": not failures, "failures": failures, "rules": rules}


def food_record(db, food_id):
    food = db.get(Food, food_id)
    if food is None:
        raise ValueError("Unknown food")
    return food


def substitutions(db, items, excluded_allergens, limit=3, scan=400):
    """Nutritionally comparable swaps from allergen-reviewed foods in the same category."""
    out: list[dict] = []
    excluded = {a.casefold() for a in excluded_allergens}
    for item in items:
        food = food_record(db, item["food_id"])
        category = memory.food_category(food)
        base = composition(db, [(item["food_id"], item["grams"])])
        energy = (base.get("energy") or {}).get("value")
        if not category or not energy:
            out.append(
                {
                    "food_id": str(item["food_id"]),
                    "candidates": [],
                    "reason": "category or energy unavailable",
                }
            )
            continue
        candidates = []
        for other in db.scalars(select(Food).where(Food.allergen_reviewed.is_(True)).limit(scan)):
            if str(other.id) == str(item["food_id"]) or memory.food_category(other) != category:
                continue
            if {a.casefold() for a in other.allergens} & excluded:
                continue
            per100 = {
                n.code: n.per_100g
                for n in db.scalars(select(Nutrient).where(Nutrient.food_id == other.id))
            }
            if not per100.get("energy"):
                continue
            grams = round(energy / per100["energy"] * 100, 0)
            if not 10 <= grams <= 600:
                continue
            new = {k: v * grams / 100 for k, v in per100.items()}
            old: dict = {k: (v or {}).get("value") for k, v in base.items()}
            if any(
                old.get(c) is None or new.get(c) is None
                for c in ["protein", "fiber", "carbohydrate"]
            ):
                continue
            if new["protein"] < 0.9 * old["protein"] or new["fiber"] < old["fiber"]:
                continue
            if new["carbohydrate"] > old["carbohydrate"] and new.get("sugar", math.inf) >= (
                old.get("sugar") or 0
            ):
                continue
            candidates.append(
                {
                    "food_id": str(other.id),
                    "name": other.name,
                    "grams": grams,
                    "delta": {
                        c: round(new[c] - old[c], 2)
                        for c in ["energy", "carbohydrate", "protein", "fat", "fiber", "sugar"]
                        if new.get(c) is not None and old.get(c) is not None
                    },
                }
            )
        candidates.sort(
            key=lambda c: (c["delta"].get("carbohydrate", 0), -c["delta"].get("fiber", 0))
        )
        out.append(
            {
                "food_id": str(item["food_id"]),
                "name": food.name,
                "category": category,
                "candidates": candidates[:limit],
                "basis": "Equal energy; protein >=90%, fiber not lower; carbohydrate or sugar lower. "
                "Only allergen-reviewed foods are considered.",
            }
        )
    return out


def allergy_check(db, items, onboarding):
    details = (onboarding.details if onboarding else {}) or {}
    documented = {
        a.casefold() for a in details.get("allergies", []) + details.get("intolerances", [])
    }
    conflicts, unreviewed = [], []
    for item in items:
        food_id = item["food_id"] if isinstance(item, dict) else item.food_id
        food = food_record(db, food_id)
        if not food.allergen_reviewed:
            unreviewed.append(food.name)
        hits = {a.casefold() for a in food.allergens} & documented
        if hits:
            conflicts.append({"food": food.name, "allergens": sorted(hits)})
    status = "conflict" if conflicts else "allergen_status_unreviewed" if unreviewed else "ok"
    return {"status": status, "conflicts": conflicts, "allergen_status_unreviewed": unreviewed}


def recipes_for_planning(db, org_id, records_by_fingerprint=None):
    out = []
    for recipe in db.scalars(select(Recipe).where(Recipe.org_id == org_id)):
        profile = db.get(RecipeProfile, recipe.id)
        if profile is None:
            continue
        ingredients = list(
            db.scalars(select(RecipeIngredient).where(RecipeIngredient.recipe_id == recipe.id))
        )
        foods = [db.get(Food, i.food_id) for i in ingredients]
        per_serving = [(i.food_id, i.grams / recipe.servings) for i in ingredients]
        comp = composition(db, per_serving)
        prices = [f.price_per_100g for f in foods]
        items = [
            {"food_id": str(i.food_id), "grams": g, "name": f.name}
            for (i, f), (_, g) in zip(zip(ingredients, foods), per_serving)
        ]
        entry = {
            "id": str(recipe.id),
            "name": recipe.name,
            "meal_types": profile.meal_types,
            "prep_minutes": profile.prep_minutes,
            "tags": profile.tags,
            "items": items,
            "nutrients": {c: v["value"] if v["complete"] else None for c, v in comp.items()},
            "allergens": sorted({a for f in foods for a in f.allergens}),
            "allergen_reviewed": all(f.allergen_reviewed for f in foods),
            "price_per_serving": None
            if any(p is None for p in prices)
            else sum(p * g / 100 for p, (_, g) in zip(prices, per_serving)),
        }
        if records_by_fingerprint is not None:
            key = memory.fingerprint(items, recipe.preparation)
            entry["response"] = {"measured": records_by_fingerprint.get(key)}
        out.append(entry)
    return out


def latest_calibration(db, patient_id):
    return db.scalar(
        select(IndividualCalibration)
        .where(IndividualCalibration.patient_id == patient_id)
        .order_by(IndividualCalibration.created_at.desc())
    )


def meal_feature_row(meal_at, timezone, nutrients, baseline):
    from zoneinfo import ZoneInfo

    local = meal_at.astimezone(ZoneInfo(timezone))
    hour = local.hour + local.minute / 60

    def val(code):
        entry = nutrients.get(code) or {}
        v = entry.get("value") if isinstance(entry, dict) else entry
        return float(v) if v is not None else math.nan

    return {
        "carbohydrate": val("carbohydrate"),
        "fiber": val("fiber"),
        "fat": val("fat"),
        "protein": val("protein"),
        "hour_sin": math.sin(2 * math.pi * hour / 24),
        "hour_cos": math.cos(2 * math.pi * hour / 24),
        "baseline_glucose": baseline if baseline is not None else math.nan,
    }


def window(readings, start, end):
    return [(t, v) for t, v in readings if start <= t <= end]


def recent_baseline(readings, at):
    pre = [v for t, v in readings if at - timedelta(minutes=15) <= t <= at]
    if len(pre) < 2:
        return None
    pre.sort()
    return pre[len(pre) // 2]


def items_of_meal(db, meal_id):
    return [
        (i.food_id, i.grams)
        for i in db.scalars(select(MealItem).where(MealItem.meal_id == meal_id))
    ]


def lab_observations(db, patient_id):
    return list(
        db.scalars(current_observations(patient_id).where(Observation.code.in_(LAB_REQUIREMENTS)))
    )


def timing_for_meals(db, patient_id, meals) -> dict[str, dict]:
    """Timing provenance (meal-timing-v1) for each active meal, keyed by meal id.

    A confirmation links to a meal directly, through a meal it corrects, or through a recorded
    challenge. Meal times are reported as stated; nothing is shifted.
    """
    from app.models.entities import Meal
    from app.precision import timing
    from app.precision.models import MealStartConfirmation

    rows = timing.active_confirmations(
        list(
            db.scalars(
                select(MealStartConfirmation).where(MealStartConfirmation.patient_id == patient_id)
            )
        )
    )
    challenge_meal = {
        c.id: c.meal_id
        for c in db.scalars(select(MealChallenge).where(MealChallenge.patient_id == patient_id))
        if c.meal_id
    }
    all_meals = {m.id: m for m in db.scalars(select(Meal).where(Meal.patient_id == patient_id))}
    by_meal: dict = {}
    for r in rows:
        target = r.meal_id or challenge_meal.get(r.challenge_id)
        if target is not None:
            by_meal.setdefault(target, []).append(r)
    out = {}
    for meal in meals:
        linked = [r for mid in timing.meal_chain_ids(meal, all_meals) for r in by_meal.get(mid, [])]
        latest = max(linked, key=lambda r: r.server_received_at) if linked else None
        out[str(meal.id)] = timing.meal_timing(meal, latest)
    return out
