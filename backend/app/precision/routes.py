"""/api/v1/precision — Weizmann-inspired precision-nutrition workflow (backend only).

Every route reuses patient authorization, assignments, consent and audit. Experimental outputs
are restricted to assigned clinicians/researchers with patient research consent and are never
shown to patient accounts. Patient-facing plans keep exact-version clinician approval through
the existing /nutrition/plans/{id}/approve endpoint.
"""

from __future__ import annotations

import functools
import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import UUID

import numpy as np
from app.api.routes import active_meals, encoded, glucose_rows
from app.authentication.security import access_patient, audit, clinician, current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.glucose.processing import CONVENTION, CONVENTIONS, metrics, reproducibility, sensitivity
from app.models.entities import (
    Assessment,
    Meal,
    NutritionPlan,
    Observation,
    Recipe,
    Sensor,
    Treatment,
)
from app.nutrition.composition import composition
from app.precision import evidence, individual, memory, service
from app.precision import progress as calibration_info
from app.precision.models import (
    ChallengeProtocol,
    IndividualCalibration,
    MealChallenge,
    ProspectiveAnalysis,
    RecipeProfile,
)
from app.precision.schemas import (
    CalibrationInput,
    ChallengeInput,
    ChallengeInvalidate,
    ChallengeRecord,
    GlucoseResponsePredictionInput,
    MetabolicPsychiatryInput,
    ProspectiveInput,
    ProtocolDesignInput,
    ProtocolInput,
    RecipeProfileInput,
    WeeklyPlanInput,
)
from app.repositories.observations import current_observations
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

router = APIRouter(prefix="/precision", tags=["precision nutrition"])
DB = Depends(get_db)
AUTH = Depends(current_user)
EXPERIMENTAL_ROLES = {"clinician", "dietitian", "researcher"}
REPORTS = Path(__file__).resolve().parents[3] / "research" / "weizmann" / "reports"


def plain(value):
    """Convert numpy scalars/arrays nested in results to JSON-native types."""
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [plain(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value


def plain_result(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return plain(func(*args, **kwargs))

    return wrapper


def patient_access(db, user, patient_id, consent=True):
    return access_patient(db, user, patient_id, consent)


def experimental_allowed(db, user, patient_id):
    """Experimental outputs: assigned clinical/research role + patient research consent."""
    return user.role in EXPERIMENTAL_ROLES and service.has_research_consent(db, patient_id)


def memory_entries(db, patient_id, convention=CONVENTION):
    readings = glucose_rows(db, patient_id)
    meals = active_meals(db, patient_id)
    records = memory.refresh(db, patient_id, readings, meals, convention)
    return readings, meals, records, [memory.as_entry(m, r) for m, r in records]


# --- standardized meal challenges -------------------------------------------------------------


@router.post("/challenge-protocols", status_code=201)
@plain_result
def create_protocol(body: ProtocolInput, user=AUTH, db: Session = DB):
    clinician(user)
    items = [i.model_dump(mode="json") for i in body.items]
    nutrients = composition(db, [(i.food_id, i.grams) for i in body.items])
    carb = nutrients.get("carbohydrate", {})
    version = 1 + max(
        [
            p.version
            for p in db.scalars(
                select(ChallengeProtocol).where(
                    ChallengeProtocol.org_id == user.org_id, ChallengeProtocol.key == body.key
                )
            )
        ],
        default=0,
    )
    for p in db.scalars(
        select(ChallengeProtocol).where(
            ChallengeProtocol.org_id == user.org_id, ChallengeProtocol.key == body.key
        )
    ):
        p.active = False
    requirements = {
        "fasting_hours_min": 8,
        "no_food_minutes_after": 120,
        "no_strenuous_activity_minutes_after": 120,
        "cgm_required": True,
        **body.recording_requirements,
    }
    criteria = {
        "max_within_person_cv_percent": 40,
        "min_scored_repeats": 2,
        **body.repeatability_criteria,
    }
    row = ChallengeProtocol(
        org_id=user.org_id,
        key=body.key,
        version=version,
        name=body.name,
        items=items,
        available_carbohydrate_g=carb.get("value") if carb.get("complete") else None,
        instructions=body.instructions,
        eligibility=body.eligibility,
        recording_requirements=requirements,
        target_repeats=body.target_repeats,
        repeatability_criteria=criteria,
        created_by=user.id,
    )
    db.add(row)
    db.flush()
    audit(db, user, "challenge_protocol.create", row.id)
    db.commit()
    return {**encoded(row), "nutrients": nutrients}


@router.get("/challenge-protocols")
@plain_result
def protocols(user=AUTH, db: Session = DB):
    clinician(user)
    rows = db.scalars(select(ChallengeProtocol).where(ChallengeProtocol.org_id == user.org_id))
    return {"items": [encoded(r) for r in rows]}


@router.post("/patients/{patient_id}/challenges", status_code=201)
@plain_result
def schedule_challenge(patient_id: UUID, body: ChallengeInput, user=AUTH, db: Session = DB):
    clinician(user)
    patient_access(db, user, patient_id)
    if body.episode_id:
        from app.product.models import Episode

        episode = db.get(Episode, body.episode_id)
        if not episode or episode.patient_id != patient_id:
            raise HTTPException(404, "Care episode not found for this patient")
    protocol = db.get(ChallengeProtocol, body.protocol_id)
    if not protocol or protocol.org_id != user.org_id or not protocol.active:
        raise HTTPException(404, "Active challenge protocol not found")
    onboarding = service.latest_onboarding(db, patient_id)
    if not onboarding or not onboarding.verified_by:
        raise HTTPException(409, "Verified intake required before standardized challenges")
    review = service.eligibility_review(
        protocol,
        onboarding,
        service.active_medications(db, patient_id, body.scheduled_for),
        body.conditions,
    )
    if not review["eligible"]:
        raise HTTPException(422, "Patient not eligible: " + "; ".join(review["failures"]))
    review["clinical_authorization"] = body.clinical_authorization
    row = MealChallenge(
        patient_id=patient_id,
        protocol_id=protocol.id,
        episode_id=body.episode_id,
        scheduled_for=body.scheduled_for,
        authorized_by=user.id,
        eligibility_review=review,
        conditions=body.conditions,
    )
    db.add(row)
    db.flush()
    audit(db, user, "challenge.schedule", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.post("/challenges/{challenge_id}/record")
@plain_result
def record_challenge(challenge_id: UUID, body: ChallengeRecord, user=AUTH, db: Session = DB):
    row = db.get(MealChallenge, challenge_id)
    if not row:
        raise HTTPException(404, "Challenge not found")
    patient_access(db, user, row.patient_id)
    if row.status != "scheduled":
        raise HTTPException(409, "Challenge is not awaiting a record")
    meal = db.get(Meal, body.meal_id)
    if not meal or meal.patient_id != row.patient_id or not meal.confirmed:
        raise HTTPException(422, "A confirmed meal of this patient is required")
    protocol = db.get(ChallengeProtocol, row.protocol_id)
    assert protocol is not None
    expected = {i["food_id"]: i["grams"] for i in protocol.items}
    recorded = {str(f): g for f, g in service.items_of_meal(db, meal.id)}
    if set(expected) != set(recorded) or any(
        abs(recorded[k] - v) > 0.05 * v for k, v in expected.items()
    ):
        raise HTTPException(422, "Recorded meal does not match the protocol foods/quantities (±5%)")
    required = [
        k
        for k in ("fasting_confirmed", "no_food_after_confirmed", "no_strenuous_activity_confirmed")
        if not body.conditions.get(k)
    ]
    row.status = "recorded"
    row.meal_id = meal.id
    row.conditions = {
        **row.conditions,
        **body.conditions,
        "unconfirmed_recording_requirements": required,
    }
    audit(db, user, "challenge.record", row.id, row.patient_id)
    db.commit()
    return {**encoded(row), "valid_for_repeatability": not required}


@router.post("/challenges/{challenge_id}/invalidate")
@plain_result
def invalidate_challenge(
    challenge_id: UUID, body: ChallengeInvalidate, user=AUTH, db: Session = DB
):
    clinician(user)
    row = db.get(MealChallenge, challenge_id)
    if not row:
        raise HTTPException(404, "Challenge not found")
    patient_access(db, user, row.patient_id)
    row.status = "invalidated"
    row.conditions = {**row.conditions, "invalidation_reason": body.reason}
    audit(db, user, "challenge.invalidate", row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.get("/patients/{patient_id}/challenges")
@plain_result
def challenge_results(patient_id: UUID, user=AUTH, db: Session = DB):
    patient_access(db, user, patient_id)
    _, _, records, _ = memory_entries(db, patient_id)
    by_meal = {str(m.id): r for m, r in records}
    rows = list(db.scalars(select(MealChallenge).where(MealChallenge.patient_id == patient_id)))
    groups: dict[str, list[float]] = {}
    items = []
    for c in rows:
        assigned_protocol = db.get(ChallengeProtocol, c.protocol_id)
        record = by_meal.get(str(c.meal_id)) if c.meal_id else None
        valid = (
            c.status == "recorded"
            and record is not None
            and record.status == "ok"
            and not c.conditions.get("unconfirmed_recording_requirements")
        )
        if valid and record is not None:
            groups.setdefault(str(c.protocol_id), []).append(record.iauc_positive)
        items.append(
            {
                **encoded(c),
                "protocol": {
                    "name": assigned_protocol.name,
                    "version": assigned_protocol.version,
                    "instructions": assigned_protocol.instructions,
                    "items": assigned_protocol.items,
                }
                if assigned_protocol
                else None,
                "response_status": record.status if record else None,
                "iauc_positive": record.iauc_positive if record else None,
                "counts_for_repeatability": valid,
            }
        )
    repro = reproducibility(groups)
    summary = {}
    for pid, values in groups.items():
        protocol = db.get(ChallengeProtocol, UUID(pid))
        assert protocol is not None
        stats = repro["groups"].get(pid)
        cv = stats["cv_percent"] if stats else None
        criteria = protocol.repeatability_criteria
        summary[pid] = {
            "protocol": protocol.name,
            "scored_repeats": len(values),
            "target_repeats": protocol.target_repeats,
            "statistics": stats,
            "repeatable": None
            if cv is None
            else (
                len(values) >= criteria.get("min_scored_repeats", 2)
                and cv <= criteria.get("max_within_person_cv_percent", 40)
            ),
        }
    audit(db, user, "precision.challenges.read", patient_id, patient_id)
    db.commit()
    return {
        "items": items,
        "protocols": summary,
        "reproducibility": repro,
        "notice": "Repeat challenges share foods and instructions; daily context still differs.",
    }


# --- calibration and measured responses -------------------------------------------------------


@router.get("/patients/{patient_id}/calibration")
@plain_result
def calibration(patient_id: UUID, days: int = Query(14, ge=7, le=14), user=AUTH, db: Session = DB):
    patient_access(db, user, patient_id)
    readings, meals, records, _ = memory_entries(db, patient_id)
    out = service.calibration_progress(db, patient_id, readings, meals, records, days)
    audit(db, user, "precision.calibration.read", patient_id, patient_id)
    db.commit()
    return out


@router.get("/patients/{patient_id}/calibration-progress")
@plain_result
def calibration_progress(
    patient_id: UUID, days: int = Query(14, ge=7, le=14), user=AUTH, db: Session = DB
):
    """Information content of the calibration so far (descriptive; quality-v1).

    Data completeness, repeated-meal observations with evidence classes, measurement quality and
    the evidence-based requirements still missing. Nothing is predicted or imputed.
    """
    from app.glucose.quality import sensor_metadata

    patient_access(db, user, patient_id)
    readings, meals, records, _ = memory_entries(db, patient_id)
    providers, sensors = _quality_inputs(db, patient_id)
    clinical = service.calibration_progress(db, patient_id, readings, meals, records, days)
    quality_meals = individual.meal_quality(readings, records, providers, sensors)
    sensor = sensor_metadata(providers[0] if len(set(providers)) == 1 else None, readings)
    from app.database.session import utcnow

    overdue = sum(
        c.status == "scheduled" and c.scheduled_for < utcnow() - timedelta(hours=24)
        for c in db.scalars(select(MealChallenge).where(MealChallenge.patient_id == patient_id))
    )
    timings = service.timing_for_meals(db, patient_id, meals)
    out = calibration_info.summarize(
        readings, records, quality_meals, sensor, clinical, timings, overdue
    )
    audit(db, user, "precision.calibration_progress.read", patient_id, patient_id)
    db.commit()
    return out


@router.get("/patients/{patient_id}/responses")
@plain_result
def responses(patient_id: UUID, convention: str = CONVENTION, user=AUTH, db: Session = DB):
    patient_access(db, user, patient_id)
    if convention not in CONVENTIONS:
        raise HTTPException(422, "Unknown convention; available: " + ", ".join(CONVENTIONS))
    _, _, _, entries = memory_entries(db, patient_id, convention)
    groups = memory.summarize(entries)
    repro = reproducibility({k: g["distribution"]["values"] for k, g in groups.items()})
    excluded: dict[str, int] = {}
    for e in entries:
        if e["status"] != "ok":
            excluded[e["status"]] = excluded.get(e["status"], 0) + 1
    audit(db, user, "precision.responses.read", patient_id, patient_id)
    db.commit()
    return {
        "convention": convention,
        "items": entries,
        "groups": groups,
        "reproducibility": repro,
        "excluded": excluded,
        "mode": "measured",
        "predictions": None,
        "interpretation": "Measured responses vary between occasions; no food score is derived.",
    }


@router.get("/patients/{patient_id}/responses/{meal_id}/sensitivity")
@plain_result
def response_sensitivity(patient_id: UUID, meal_id: UUID, user=AUTH, db: Session = DB):
    clinician(user)
    patient_access(db, user, patient_id)
    meal = db.get(Meal, meal_id)
    if not meal or meal.patient_id != patient_id or not meal.confirmed:
        raise HTTPException(404, "Confirmed meal not found")
    meals = active_meals(db, patient_id)
    return sensitivity(
        glucose_rows(db, patient_id),
        meal.consumed_at,
        [m.consumed_at for m in meals if m.id != meal.id],
    )


def _query_meal(db, items, preparation, planned_at, timezone):
    from zoneinfo import ZoneInfo

    resolved = []
    for i in items:
        food = service.food_record(db, i.food_id)
        resolved.append(
            {
                "food_id": str(i.food_id),
                "grams": i.grams,
                "name": food.name,
                "category": memory.food_category(food),
            }
        )
    nutrients = composition(db, [(i.food_id, i.grams) for i in items])
    hour = None
    if planned_at is not None:
        local = planned_at.astimezone(ZoneInfo(timezone))
        hour = local.hour + local.minute / 60
    return {
        "items": resolved,
        "preparation": preparation,
        "nutrients": nutrients,
        "macros": memory._macros(nutrients),
        "local_hour": hour,
    }


@router.post("/patients/{patient_id}/comparable-meals")
@plain_result
def comparable_meals(patient_id: UUID, body: ProspectiveInput, user=AUTH, db: Session = DB):
    patient_access(db, user, patient_id)
    _, _, _, entries = memory_entries(db, patient_id)
    out = []
    for alt in body.alternatives:
        query = _query_meal(db, alt.items, alt.preparation, body.planned_at, body.timezone)
        out.append({"label": alt.label, **memory.retrieve(query, entries)})
    db.commit()
    return {"items": out}


# --- [PROTOTYPE] glucose-response prediction ---------------------------------------------------


@router.post("/patients/{patient_id}/glucose-response-predictions")
@plain_result
def glucose_response_predictions(
    patient_id: UUID, body: GlucoseResponsePredictionInput, user=AUTH, db: Session = DB
):
    """Experimental predicted 2-h iAUC (mg/dl*h) for proposed meals; nothing is recorded.

    Requires a clinical/research role, patient research consent and a research authorization
    reference. The per-person offset switches on after 10 scored meals. With ``rank`` the meals
    are also ordered by predicted response (experimental output; never shown to patients).
    """
    from app.precision import glucose_model

    clinician(user)
    patient_access(db, user, patient_id)
    if not experimental_allowed(db, user, patient_id):
        raise HTTPException(403, "Experimental predictions require research consent and role")
    recipes = None
    proposed = []
    for m in body.meals:
        nutrients = dict(m.nutrients)
        if m.recipe_id is not None:
            if recipes is None:
                recipes = {r["id"]: r for r in service.recipes_for_planning(db, user.org_id)}
            recipe = recipes.get(str(m.recipe_id))
            if recipe is None:
                raise HTTPException(404, f"Recipe not found or not profiled: {m.recipe_id}")
            nutrients = {k: v for k, v in recipe["nutrients"].items() if v is not None}
        nutrients = {k: v * m.servings for k, v in nutrients.items()}
        missing = [c for c in ("energy", "carbohydrate", "protein", "fat") if c not in nutrients]
        if missing:
            raise HTTPException(422, f"Meal {m.key}: nutrients required: {missing}")
        if m.hour is None and m.consumed_at is None:
            raise HTTPException(422, f"Meal {m.key}: hour or consumed_at required")
        proposed.append(
            {
                "key": m.key,
                "nutrients": nutrients,
                "hour": m.hour,
                "consumed_at": m.consumed_at,
                "timezone": m.timezone,
            }
        )
    result = glucose_model.predict_for_patient(db, patient_id, proposed)
    if body.rank:
        ranked = [p for p in result["predictions"] if p["estimate"] is not None]
        result["ranking"] = [p["key"] for p in sorted(ranked, key=lambda p: p["estimate"])]
        result["not_ranked_abstained"] = [
            p["key"] for p in result["predictions"] if p["estimate"] is None
        ]
    result["research_authorization"] = body.research_authorization
    audit(db, user, "glucose_response.predict", patient_id, patient_id)
    db.commit()
    return result


# --- prospective meal comparison --------------------------------------------------------------


def _calibration_estimate(db, patient_id, query, readings, planned_at, timezone, key=None):
    from ml.adaptive import random_slopes

    calibration_row = service.latest_calibration(db, patient_id)
    if not calibration_row or calibration_row.status != "experimental":
        return {"status": "prediction_abstained", "reason": "No fitted experimental calibration"}
    state = calibration_row.state
    at = planned_at
    baseline = service.recent_baseline(readings, at) if at is not None else None
    if state.get("method") == individual.METHOD:
        result = individual.predict(
            state["posterior"], individual.query_row(query["nutrients"], baseline, key)
        )
        if result["status"] != "experimental_prediction_available":
            return result
        return {
            **result,
            "unit": "mmol/L*min",
            "target_convention": calibration_row.target_convention,
            "calibration_id": str(calibration_row.id),
            "validation": "Individual-only learner; not clinically validated; research use only",
            "baseline_glucose_used": baseline,
        }
    row = (
        service.meal_feature_row(at or planned_at, timezone, query["nutrients"], baseline)
        if at
        else None
    )
    if row is None:
        return {
            "status": "prediction_abstained",
            "reason": "Planned time required for time-of-day input",
        }
    population = state["population"]
    reason = random_slopes.out_of_distribution(population, row)
    if reason:
        return {"status": "out_of_distribution_meal", "reason": reason}
    if state["method"] == random_slopes.VERSION:
        result = random_slopes.individual_predict(population, state["posterior"], [row])[0]
    else:
        value = random_slopes.ridge_predict(population, state["posterior"], [row])[0]
        result = {
            "status": "estimated" if math.isfinite(value) else "abstained",
            "estimate": value,
            "sd": math.sqrt(population["sigma2"]),
            "interval": None,
        }
    if result["status"] != "estimated":
        return {"status": "prediction_abstained", "reason": result.get("reason")}
    return {
        "status": "experimental_prediction_available",
        "estimate": result["estimate"],
        "interval95": result.get("interval"),
        "unit": "mmol/L*min",
        "target_convention": calibration_row.target_convention,
        "calibration_id": str(calibration_row.id),
        "validation": "Not validated; research use only",
        "baseline_glucose_used": baseline,
    }


@router.post("/patients/{patient_id}/prospective-meals", status_code=201)
@plain_result
def prospective(patient_id: UUID, body: ProspectiveInput, user=AUTH, db: Session = DB):
    """Compare proposed meals before eating. Nothing is recorded as consumed."""
    patient_access(db, user, patient_id)
    if body.mode == "experimental" and not experimental_allowed(db, user, patient_id):
        raise HTTPException(
            403,
            "Experimental estimates require an assigned clinical/research role "
            "and patient research consent",
        )
    readings, _, _, entries = memory_entries(db, patient_id)
    onboarding = service.latest_onboarding(db, patient_id)
    details = (onboarding.details if onboarding else {}) or {}
    excluded = details.get("allergies", []) + details.get("intolerances", [])
    results = []
    for alt in body.alternatives:
        query = _query_meal(db, alt.items, alt.preparation, body.planned_at, body.timezone)
        found = memory.retrieve(query, entries)
        safety = service.allergy_check(db, alt.items, onboarding)
        statuses = []
        if found["measured"]["distribution"]:
            statuses.append("measured_evidence_available")
        if found["comparable"]["distribution"]:
            statuses.append("comparable_observed_responses_available")
        estimate = None
        if body.mode == "experimental":
            estimate = _calibration_estimate(
                db,
                patient_id,
                query,
                readings,
                body.planned_at,
                body.timezone,
                memory.fingerprint(query["items"], alt.preparation),
            )
            statuses.append(estimate["status"])
        if not any(
            s in statuses
            for s in [
                "measured_evidence_available",
                "comparable_observed_responses_available",
                "experimental_prediction_available",
            ]
        ):
            statuses.append("insufficient_evidence")
        observed = evidence.classify_observed(
            (found["measured"]["distribution"] or {}).get("values") or []
        )
        present = [observed["evidence_class"]] if observed["n"] else []
        if found["comparable"]["distribution"]:
            present.append(evidence.ESTIMATED)
        if estimate and estimate.get("status") == "experimental_prediction_available":
            present.append(evidence.EXPERIMENTAL)
        nutrients = query["nutrients"]
        results.append(
            {
                "label": alt.label,
                "nutrients": nutrients,
                "incomplete_nutrients": sorted(
                    c for c, v in nutrients.items() if not v["complete"]
                ),
                "evidence_status": statuses,
                "evidence_class": present[0] if present else evidence.NONE,
                "evidence_classes_present": present or [evidence.NONE],
                "measured": found["measured"],
                "comparable": found["comparable"],
                "experimental": estimate,
                "safety": safety,
                "substitutions": service.substitutions(
                    db, [i.model_dump() for i in alt.items], excluded
                )
                if body.include_substitutions
                else None,
                "conventional_guidance": _conventional_guidance(nutrients),
            }
        )
    comparison = _compare(results)
    result = {
        "alternatives": results,
        "evidence_classes": evidence.glossary(),
        "comparison": comparison,
        "consumed": False,
        "mode": body.mode,
        "notice": "Proposed meals are not recorded as eaten. No universal meal score is produced.",
    }
    row = ProspectiveAnalysis(
        patient_id=patient_id,
        actor_id=user.id,
        mode=body.mode,
        request=body.model_dump(mode="json"),
        result=result,
    )
    db.add(row)
    db.flush()
    audit(db, user, "prospective.analyze", row.id, patient_id)
    db.commit()
    return {"id": str(row.id), **result}


def _conventional_guidance(nutrients):
    def value(code):
        entry = nutrients.get(code) or {}
        return entry.get("value") if entry.get("complete") else None

    out = []
    carb, fiber, protein, energy, sugar = (
        value(c) for c in ["carbohydrate", "fiber", "protein", "energy", "sugar"]
    )
    if energy:
        if protein is not None:
            out.append(f"Protein provides {100 * 4 * protein / energy:.0f}% of energy.")
        if carb is not None:
            out.append(f"Available carbohydrate provides {100 * 4 * carb / energy:.0f}% of energy.")
    if fiber is not None and carb:
        out.append(f"Fiber {fiber:.1f} g ({fiber / carb * 10:.1f} g per 10 g carbohydrate).")
    if sugar is not None and carb:
        out.append(f"Sugars are {100 * sugar / carb:.0f}% of carbohydrate.")
    if not out:
        out.append(
            "Composition incomplete; descriptive guidance unavailable for missing nutrients."
        )
    return out


def _compare(results):
    measured = [
        (r["label"], r["measured"]["distribution"])
        for r in results
        if r["measured"]["distribution"]
    ]
    pairs = []
    for i in range(len(measured)):
        for j in range(i + 1, len(measured)):
            (la, a), (lb, b) = measured[i], measured[j]
            if a["n"] < 2 or b["n"] < 2:
                pairs.append({"a": la, "b": lb, "status": "insufficient_repeats"})
                continue
            se = math.sqrt(a["sd"] ** 2 / a["n"] + b["sd"] ** 2 / b["n"])
            diff = a["mean"] - b["mean"]
            pairs.append(
                {
                    "a": la,
                    "b": lb,
                    "status": "measured_difference",
                    "difference_mean": diff,
                    "approx_ci95": [diff - 1.96 * se, diff + 1.96 * se],
                    "interpretation": "Observed difference under uncontrolled conditions",
                }
            )
    return {
        "measured_pairs": pairs,
        "ranking": None,
        "note": "Alternatives are not ranked; lower glucose excursion is not equated with better health.",
    }


# --- targets, recipes and weekly planning ------------------------------------------------------


@router.get("/patients/{patient_id}/nutrient-targets")
@plain_result
def nutrient_targets(patient_id: UUID, user=AUTH, db: Session = DB):
    patient = patient_access(db, user, patient_id)
    onboarding = service.latest_onboarding(db, patient_id)
    if not onboarding:
        return {"status": "insufficient_data", "missing": ["intake"]}
    d = onboarding.details
    weight, height, age, sex = d.get("weight_kg"), d.get("height_cm"), patient.age, patient.sex
    if None in (weight, height, age) or sex not in {"female", "male"}:
        return {
            "status": "insufficient_data",
            "missing": [
                k
                for k, v in {"weight": weight, "height": height, "age": age, "sex": sex}.items()
                if v is None
            ],
        }
    bmr = 10 * weight + 6.25 * height - 5 * age + (5 if sex == "male" else -161)
    factor = {"sedentary": 1.4, "low": 1.55, "moderate": 1.7, "high": 1.9}.get(
        d.get("activity_level"), 1.55
    )
    energy = bmr * factor
    return {
        "status": "conventional_estimate_requires_clinician_confirmation",
        "energy_kcal": {
            "estimate": round(energy),
            "band": [round(energy * 0.9), round(energy * 1.1)],
            "method": "Mifflin-St Jeor x activity factor %.2f" % factor,
        },
        "protein_g_min": round(0.8 * weight, 1),
        "fiber_g_min": 30,
        "carbohydrate": "No individual carbohydrate limit without clinician decision",
        "medication_considerations": service.medication_considerations(db, patient_id),
        "sources": [
            "Mifflin et al. 1990 resting energy equation",
            "Protein reference 0.8 g/kg/day (adult population reference intake)",
            "Fiber reference 30 g/day (DACH reference values)",
        ],
        "personalization": "Conventional; no metabolic prediction used",
    }


@router.post("/recipes/{recipe_id}/profile")
@plain_result
def recipe_profile(recipe_id: UUID, body: RecipeProfileInput, user=AUTH, db: Session = DB):
    if user.role not in {"admin", "clinician", "dietitian"}:
        raise HTTPException(403, "Recipe curator role required")
    recipe = db.get(Recipe, recipe_id)
    if not recipe or recipe.org_id != user.org_id:
        raise HTTPException(404, "Recipe not found")
    row = db.get(RecipeProfile, recipe_id) or RecipeProfile(recipe_id=recipe_id)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    row.reviewed_by = user.id
    db.add(row)
    audit(db, user, "recipe.profile", recipe_id)
    db.commit()
    return {"recipe_id": str(recipe_id), **body.model_dump()}


SLOT_HOURS = {"breakfast": 8.0, "lunch": 12.5, "snack": 16.0, "dinner": 19.0}


def _experimental_recipe_estimates(db, patient_id, recipes):
    """Recipe-level experimental estimates from the patient's fitted calibration (mode C only)."""
    from datetime import UTC, datetime

    from ml.adaptive import random_slopes

    row = service.latest_calibration(db, patient_id)
    if not row or row.status != "experimental":
        raise HTTPException(409, "Mode C requires a fitted experimental calibration")
    state = row.state
    readings = glucose_rows(db, patient_id)
    baseline = service.recent_baseline(readings, datetime.now(UTC))
    out = []
    if state["method"] == individual.METHOD:
        for r in recipes:
            nutrients = {k: {"value": v} for k, v in r["nutrients"].items()}
            pred = individual.predict(state["posterior"], individual.query_row(nutrients, baseline))
            info = (
                {"estimate": pred["estimate"], "calibration_id": str(row.id)}
                if pred["status"] == "experimental_prediction_available"
                else None
            )
            out.append({**r, "response": {**(r.get("response") or {}), "experimental": info}})
        return out
    population = state["population"]
    if baseline is None:
        baseline = population["center"]["baseline_glucose"]
    for r in recipes:
        slot = next((m for m in SLOT_HOURS if m in r.get("meal_types", [])), "lunch")
        hour = SLOT_HOURS[slot]
        feature = {
            "carbohydrate": r["nutrients"].get("carbohydrate") or math.nan,
            "fiber": r["nutrients"].get("fiber") or math.nan,
            "fat": r["nutrients"].get("fat") or math.nan,
            "protein": r["nutrients"].get("protein") or math.nan,
            "hour_sin": math.sin(2 * math.pi * hour / 24),
            "hour_cos": math.cos(2 * math.pi * hour / 24),
            "baseline_glucose": baseline,
        }
        if state["method"] == random_slopes.VERSION:
            pred = random_slopes.individual_predict(population, state["posterior"], [feature])[0]
            estimate = pred.get("estimate") if pred["status"] == "estimated" else None
        elif random_slopes.out_of_distribution(population, feature):
            estimate = None
        else:
            value = random_slopes.ridge_predict(population, state["posterior"], [feature])[0]
            estimate = value if math.isfinite(value) else None
        info = (
            {"estimate": estimate, "calibration_id": str(row.id)} if estimate is not None else None
        )
        out.append({**r, "response": {**(r.get("response") or {}), "experimental": info}})
    return out


def _prototype_recipe_estimates(db, patient_id, recipes, constraints):
    """[PROTOTYPE] Recipe estimates from the pooled CatBoost model (mode C, research only).

    One serving of each recipe is scored at every slot it is offered for (slot hours as for the
    calibration path), with the patient's typical pre-meal context. The planner cost uses the
    recipe's first slot; the per-slot ranking is returned alongside the plan for review.
    """
    from app.precision import glucose_model

    from ml.nutritional_optimization.planner import screen

    # Only recipes that pass the planner's eligibility rules (allergens, review status,
    # clinician exclusions, tags, complete nutrients) are scored or ranked.
    eligible_ids = {str(r["id"]) for r in screen(recipes, constraints)[0]}
    proposed = []
    for r in recipes:
        if str(r["id"]) not in eligible_ids:
            continue
        for slot in [m for m in SLOT_HOURS if m in r.get("meal_types", [])] or ["lunch"]:
            nutrients = {k: v for k, v in r["nutrients"].items() if v is not None}
            proposed.append(
                {"key": f"{r['id']}|{slot}", "nutrients": nutrients, "hour": SLOT_HOURS[slot]}
            )
    result = glucose_model.predict_for_patient(db, patient_id, proposed) if proposed else None
    by_key = {p["key"]: p for p in (result or {}).get("predictions", [])}
    out: list[dict] = []
    ranking: dict[str, list[dict]] = {}
    abstained: list[dict] = []
    for r in recipes:
        if str(r["id"]) not in eligible_ids:
            out.append(r)
            continue
        slots = [m for m in SLOT_HOURS if m in r.get("meal_types", [])] or ["lunch"]
        first = by_key.get(f"{r['id']}|{slots[0]}")
        info = (
            {
                "estimate": first["estimate"],
                "model_id": result["model_id"],
                "calibration_active": result["calibration"]["active"],
                "context_source": first["context_source"],
            }
            if first and result and first["estimate"] is not None
            else None
        )
        out.append({**r, "response": {**(r.get("response") or {}), "experimental": info}})
        for slot in slots:
            p = by_key.get(f"{r['id']}|{slot}")
            if p and p["estimate"] is not None:
                ranking.setdefault(slot, []).append(
                    {
                        "recipe_id": r["id"],
                        "name": r["name"],
                        "estimate": p["estimate"],
                        "pooled_residual_range_80": p["pooled_residual_range_80"],
                    }
                )
            elif p:
                abstained.append({"recipe_id": r["id"], "slot": slot, **_reasons(p)})
    for slot in ranking:
        ranking[slot].sort(key=lambda e: e["estimate"])
    meta = {
        "evidence_class": "experimental_prediction",
        "model_id": result["model_id"] if result else None,
        "unit": result["unit"] if result else None,
        "calibration": result["calibration"] if result else None,
        "per": "one serving, lowest predicted response first",
        "notice": glucose_model.LICENCE_NOTICE,
        "range_qualification": result["range_qualification"] if result else None,
        "slots": ranking,
        "abstained": abstained,
    }
    return out, meta


def _reasons(prediction: dict) -> dict:
    return {"abstention_reasons": prediction.get("abstention_reasons", [])}


@router.post("/patients/{patient_id}/plans/weekly", status_code=201)
@plain_result
def weekly_plan(patient_id: UUID, body: WeeklyPlanInput, user=AUTH, db: Session = DB):
    from ml.nutritional_optimization.planner import plan_week

    clinician(user)
    patient_access(db, user, patient_id)
    onboarding = service.latest_onboarding(db, patient_id)
    if not onboarding or not onboarding.verified_by:
        raise HTTPException(409, "Verified onboarding required before planning")
    if body.strategy == "ketogenic" and (
        not body.ketogenic_authorization
        or not body.clinical_safety_constraints
        or body.carb_max is None
    ):
        raise HTTPException(
            422,
            "Explicit clinical authorization, carbohydrate limit and safety constraints required",
        )
    restrictions = onboarding.details.get("contraindications", [])
    if restrictions and not set(restrictions) <= set(
        body.clinical_safety_constraints.get("contraindications_reviewed", [])
    ):
        raise HTTPException(
            422, "Recorded contraindications require explicit clinician safety constraints"
        )
    considerations = service.medication_considerations(db, patient_id)
    missing_ack = sorted(
        {c["category"] for c in considerations} - set(body.medication_acknowledgements)
    )
    if missing_ack:
        raise HTTPException(
            422,
            "Medication considerations require clinician acknowledgement: "
            + ", ".join(missing_ack),
        )
    if body.mode == "C" and (
        not body.research_authorization or not experimental_allowed(db, user, patient_id)
    ):
        raise HTTPException(
            403, "Mode C requires research authorization and patient research consent"
        )
    measured = None
    admitted: set[str] = set()
    if body.mode in {"B", "C"}:
        # Observed whole-recipe responses with their evidence class. Mode B admits reliable
        # ones (opt-in: variable); mode C falls back to reliable ones where the model abstains.
        admitted = {evidence.OBSERVED_RELIABLE}
        if body.mode == "B" and body.include_variable_observed_responses:
            admitted.add(evidence.OBSERVED_VARIABLE)
        _, _, _, entries = memory_entries(db, patient_id)
        measured = {}
        for k, g in memory.summarize(entries).items():
            observed = evidence.classify_observed(g["distribution"]["values"])
            if observed["evidence_class"] in admitted:
                measured[k] = {
                    "n": observed["n"],
                    "mean": observed["mean"],
                    "evidence_class": observed["evidence_class"],
                    "cv_percent": observed.get("cv_percent"),
                }
    recipes = service.recipes_for_planning(db, user.org_id, measured)
    constraints = body.model_dump(mode="json")
    constraints["excluded_allergens"] = list(
        set(body.excluded_allergens)
        | set(onboarding.details.get("allergies", []))
        | set(onboarding.details.get("intolerances", []))
    )
    constraints["excluded_recipe_ids"] = [str(r) for r in body.excluded_recipe_ids] + list(
        body.clinical_safety_constraints.get("excluded_recipe_ids", [])
    )
    prototype_ranking = None
    if body.mode == "C" and body.response_model == "zeevi-prototype":
        recipes, prototype_ranking = _prototype_recipe_estimates(
            db, patient_id, recipes, constraints
        )
    elif body.mode == "C":
        recipes = _experimental_recipe_estimates(db, patient_id, recipes)
    content = plan_week(
        recipes, constraints, body.mode, body.days, body.include_snack, body.research_authorization
    )
    if content["status"] == "infeasible":
        raise HTTPException(422, content["reason"])
    content["evidence_classes"] = evidence.glossary()
    content["observed_evidence_admitted"] = sorted(admitted)
    if prototype_ranking is not None:
        content["predicted_response_ranking_by_slot"] = prototype_ranking
    content["medication_considerations"] = considerations
    content["clinician_acknowledged_medications"] = body.medication_acknowledgements
    content["approval"] = "Draft. Patient visibility requires exact-version clinician approval."
    version = 1
    if body.supersedes_id:
        previous = db.get(NutritionPlan, body.supersedes_id)
        if not previous or previous.patient_id != patient_id:
            raise HTTPException(404, "Plan not found")
        version = previous.version + 1
    row = NutritionPlan(
        patient_id=patient_id,
        strategy=body.strategy,
        version=version,
        supersedes_id=body.supersedes_id,
        content=content,
        constraints={**constraints, "planner": "planner-v1", "mode": body.mode},
        created_by=user.id,
    )
    if body.mode == "C":
        # Never approvable: the approval endpoint accepts only status "draft".
        row.status = "research_draft"
        content["approval"] = "Research-only draft; cannot be approved for patient visibility."
    db.add(row)
    db.flush()
    audit(db, user, "plan.weekly.generate", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/plans/{plan_id}/explanation")
@plain_result
def plan_explanation(plan_id: UUID, user=AUTH, db: Session = DB):
    row = db.get(NutritionPlan, plan_id)
    if not row:
        raise HTTPException(404, "Plan not found")
    patient_access(db, user, row.patient_id)
    from app.services.plan_visibility import visible_plan

    if not visible_plan(db, user, row):
        raise HTTPException(404, "Plan not found")
    content = row.content
    return {
        "plan_id": str(row.id),
        "version": row.version,
        "status": row.status,
        "mode": content.get("mode", "conventional"),
        "rationale": content.get("rationale"),
        "constraints": {
            k: row.constraints.get(k)
            for k in [
                "energy_min",
                "energy_max",
                "protein_min",
                "fiber_min",
                "carb_max",
                "nutrient_bounds",
                "excluded_allergens",
                "required_tags",
            ]
        },
        "excluded_recipes": content.get("excluded_recipes"),
        "response_information_used": content.get("response_information_used"),
        "response_evidence_by_recipe": content.get("response_evidence_by_recipe"),
        "medication_considerations": content.get("medication_considerations"),
        "uncertainty": content.get("uncertainty"),
    }


# --- experimental individual calibration ------------------------------------------------------


def _population_state():
    root = Path(get_settings().model_artifact_root).resolve()
    path = (root / "precision" / "population-state.json").resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    state = json.loads(path.read_text())
    manifest = state.get("manifest", {})
    if not manifest.get("dataset_license") or "research" not in manifest.get("allowed_uses", []):
        return None
    # Non-commercial sources (e.g. CGMacros, CC BY-NC-SA) are never loaded outside development/test.
    noncommercial = "-NC" in manifest["dataset_license"].upper() or any(
        d.get("commercial_use") is False for d in manifest.get("source_datasets", [])
    )
    if noncommercial and get_settings().environment in {"staging", "production"}:
        return None
    return state


def _quality_inputs(db, patient_id):
    providers = sorted({o.source for o in db.scalars(current_observations(patient_id, "glucose"))})
    sensors = list(db.scalars(select(Sensor).where(Sensor.patient_id == patient_id)))
    return providers, sensors


def _rows_from_records(db, patient_id, readings, records):
    rows, y, times = [], [], []
    for meal, record in records:
        if record.status != "ok":
            continue
        baseline = record.response.get("baseline")
        rows.append(
            service.meal_feature_row(
                meal.consumed_at, meal.timezone, record.composition["nutrients"], baseline
            )
        )
        y.append(record.iauc_positive)
        times.append(meal.consumed_at)
    return rows, y, times


@router.post("/patients/{patient_id}/calibrations", status_code=201)
@plain_result
def fit_calibration(patient_id: UUID, body: CalibrationInput, user=AUTH, db: Session = DB):
    from ml.adaptive import random_slopes

    patient_access(db, user, patient_id)
    if not experimental_allowed(db, user, patient_id):
        raise HTTPException(
            403,
            "Experimental calibration requires a clinical/research role and "
            "patient research consent",
        )
    individual_only = body.method == individual.METHOD
    population = None if individual_only else _population_state()
    readings, _, records, _ = memory_entries(db, patient_id)
    rows, y, times = _rows_from_records(db, patient_id, readings, records)
    status, posterior = "abstained", {"status": "abstained"}
    evaluation: dict = {}
    if individual_only:
        # Learns exclusively from this patient's own measured responses; no population prior.
        providers, sensors = _quality_inputs(db, patient_id)
        own, excluded = individual.history(
            readings,
            records,
            providers,
            sensors,
            {"exclude_low_timestamp_confidence": body.exclude_low_timestamp_confidence},
        )
        status, posterior, evaluation = individual.fit(own, excluded)
        y = [r["y"] for r in own]
        times = [datetime.fromisoformat(r["measured_at"]) for r in own]
    elif population is None:
        posterior = {"status": "abstained", "reason": "No trusted population prior is installed"}
    elif population["manifest"].get("target_convention") != CONVENTION:
        posterior = {"status": "abstained", "reason": "Population prior target convention mismatch"}
    else:
        fit = (
            random_slopes.individual_posterior
            if body.method == random_slopes.VERSION
            else random_slopes.ridge_to_population
        )
        posterior = fit(population, rows, y)
        status = "experimental" if posterior["status"] == "fitted" else "abstained"
        if len(y) >= 15:
            cut = int(len(y) * 0.8)
            early = fit(population, rows[:cut], y[:cut])
            test_rows, test_y = rows[cut:], np.asarray(y[cut:])
            if body.method == random_slopes.VERSION:
                preds = [
                    p.get("estimate")
                    for p in random_slopes.individual_predict(population, early, test_rows)
                ]
            else:
                preds = random_slopes.ridge_predict(population, early, test_rows)
            valid = [(p, t) for p, t in zip(preds, test_y) if p is not None and math.isfinite(p)]
            pop = random_slopes.population_predict(population, test_rows)
            evaluation = {
                "design": "single-patient chronological 80/20 holdout; informative only",
                "n_train": cut,
                "n_test": len(test_y),
                "mae_individual": float(np.mean([abs(p - t) for p, t in valid])) if valid else None,
                "mae_population": float(np.mean(np.abs(np.maximum(pop, 0) - test_y))),
                "mae_individual_mean": float(np.mean(np.abs(np.mean(y[:cut]) - test_y))),
                "n_abstained": len(preds) - len(valid),
            }
    previous = service.latest_calibration(db, patient_id)
    row = IndividualCalibration(
        patient_id=patient_id,
        method=body.method,
        target_convention=CONVENTION,
        feature_version="precision-row-v1",
        status=status,
        n_meals=len(y),
        state={
            "method": body.method,
            "population": population,
            "posterior": posterior,
            "research_reference": body.research_reference,
            "history_end": max(times).isoformat() if times else None,
        },
        evaluation=evaluation,
        created_by=user.id,
        supersedes_id=previous.id if previous else None,
    )
    if previous and previous.status == "experimental":
        previous.status = "retired"
    db.add(row)
    db.flush()
    audit(db, user, "calibration." + status, row.id, patient_id)
    db.commit()
    return _calibration_view(row, True)


def _calibration_view(row, experimental):
    posterior = (row.state or {}).get("posterior") or {}
    base = {
        "id": str(row.id),
        "method": row.method,
        "status": row.status,
        "n_meals": row.n_meals,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "research_only": True,
    }
    if not experimental:
        return {**base, "detail": "Experimental calibration outputs are withheld from this account"}
    return {
        **base,
        "reason": posterior.get("reason"),
        "effects": posterior.get("effects"),
        "shrinkage": posterior.get("shrinkage"),
        "evaluation": row.evaluation,
        "target_convention": row.target_convention,
    }


@router.get("/patients/{patient_id}/calibrations")
@plain_result
def calibrations(patient_id: UUID, user=AUTH, db: Session = DB):
    patient_access(db, user, patient_id)
    allowed = experimental_allowed(db, user, patient_id)
    rows = db.scalars(
        select(IndividualCalibration)
        .where(IndividualCalibration.patient_id == patient_id)
        .order_by(IndividualCalibration.created_at)
    )
    items = [_calibration_view(r, allowed) for r in rows]
    audit(db, user, "precision.calibrations.read", patient_id, patient_id)
    db.commit()
    return {"items": items}


@router.get("/patients/{patient_id}/model-uncertainty")
@plain_result
def model_uncertainty(patient_id: UUID, user=AUTH, db: Session = DB):
    patient_access(db, user, patient_id)
    if not experimental_allowed(db, user, patient_id):
        raise HTTPException(403, "Experimental model information requires research authorization")
    row = service.latest_calibration(db, patient_id)
    if not row:
        return {"status": "no_calibration"}
    posterior = row.state.get("posterior") or {}
    population = row.state.get("population") or {}
    cov = posterior.get("covariance")
    if row.method == individual.METHOD:
        return {
            "status": row.status,
            "method": row.method,
            "n_meals": row.n_meals,
            "population_prior_used": False,
            "priors": posterior.get("priors"),
            "excluded_meals": posterior.get("excluded"),
            "abstention_rules": [
                "fewer than 3 usable own measured responses (method-specific minimums: "
                "mean 3, Bayes/Kalman 5, ridge 10)",
                "proposed meal outside the patient's measured carbohydrate range",
                "missing carbohydrate (regression learners)",
                "a learner is used only after beating the patient's own mean on their own "
                "earlier meals; otherwise the own mean is reported",
            ],
            "evaluation": row.evaluation,
        }
    return {
        "status": row.status,
        "method": row.method,
        "n_meals": row.n_meals,
        "residual_sd": math.sqrt(population["sigma2"]) if population.get("sigma2") else None,
        "individual_effect_sd": dict(
            zip(posterior.get("effects", []), [math.sqrt(cov[i][i]) for i in range(len(cov))])
        )
        if cov
        else None,
        "shrinkage_towards_population": posterior.get("shrinkage"),
        "abstention_rules": [
            "fewer than 5 scored meals",
            "missing carbohydrate",
            "feature beyond 4 SD or multivariate outlier (chi-square 0.999)",
        ],
        "evaluation": row.evaluation,
    }


# --- longitudinal progress, report and metabolic psychiatry ------------------------------------


def _weekly_glucose(readings):
    if not readings:
        return []
    start = readings[0][0]
    weeks: dict[int, list] = {}
    for t, v in readings:
        weeks.setdefault((t - start).days // 7, []).append((t, v))
    out = []
    for week, rows in sorted(weeks.items()):
        m = metrics(rows)
        out.append(
            {
                "week": week + 1,
                **{
                    k: m.get(k)
                    for k in [
                        "status",
                        "n",
                        "mean",
                        "cv_percent",
                        "time_in_range_percent",
                        "time_above_percent",
                        "coverage",
                    ]
                },
            }
        )
    return out


@router.get("/patients/{patient_id}/progress")
@plain_result
def progress(patient_id: UUID, user=AUTH, db: Session = DB):
    patient_access(db, user, patient_id)
    readings = glucose_rows(db, patient_id)
    series: dict[str, list] = {}
    for o in db.scalars(current_observations(patient_id).where(Observation.kind != "glucose")):
        series.setdefault(o.code, []).append(
            {"at": o.measured_at.isoformat(), "value": o.value, "unit": o.unit}
        )
    changes = {}
    for code, values in series.items():
        if len(values) >= 2:
            changes[code] = {
                "first": values[0],
                "latest": values[-1],
                "difference": values[-1]["value"] - values[0]["value"],
            }
    return {
        "weekly_glucose": _weekly_glucose(readings),
        "series": series,
        "first_to_latest": changes,
        "causal_interpretation": None,
        "notice": "Descriptive change; concurrent treatments, medication, season and measurement "
        "variation can explain differences.",
    }


@router.get("/patients/{patient_id}/report")
@plain_result
def longitudinal_report(patient_id: UUID, user=AUTH, db: Session = DB):
    patient = patient_access(db, user, patient_id)
    readings, meals, records, entries = memory_entries(db, patient_id)
    experimental = experimental_allowed(db, user, patient_id)
    plan_rows = db.scalars(
        select(NutritionPlan)
        .where(NutritionPlan.patient_id == patient_id)
        .order_by(NutritionPlan.created_at)
    )
    from app.services.plan_visibility import visible_plan

    plans = [encoded(p) for p in plan_rows if visible_plan(db, user, p)]
    challenges = challenge_results(patient_id, user, db)
    report = {
        "patient": {"id": str(patient.id), "label": patient.label, "synthetic": patient.synthetic},
        "generated_by": user.role,
        "calibration": service.calibration_progress(db, patient_id, readings, meals, records),
        "measured_responses": {"items": entries, "groups": memory.summarize(entries)},
        "challenges": challenges,
        "medications": [encoded(m) for m in service.active_medications(db, patient_id)],
        "bloodwork": [encoded(o) for o in service.lab_observations(db, patient_id)],
        "plans": plans,
        "progress": progress(patient_id, user, db),
        "calibrations": [
            _calibration_view(r, experimental)
            for r in db.scalars(
                select(IndividualCalibration).where(IndividualCalibration.patient_id == patient_id)
            )
        ],
        "experimental_outputs_included": experimental,
        "notice": "Not a diagnosis or treatment recommendation. Experimental outputs are research-only.",
    }
    audit(db, user, "precision.report.export", patient_id, patient_id)
    db.commit()
    return report


@router.post("/patients/{patient_id}/metabolic-psychiatry")
@plain_result
def metabolic_psychiatry(
    patient_id: UUID, body: MetabolicPsychiatryInput, user=AUTH, db: Session = DB
):
    """Daily-aligned metabolic, sleep, activity, autonomic and psychological series with
    exploratory lagged associations (BH-corrected). No causal, diagnostic or treatment claim."""
    from app.brain_health.models import BrainFormulation

    from ml.longitudinal_analysis.analysis import adjust_multiple, analyze

    clinician(user)
    patient_access(db, user, patient_id)
    readings = glucose_rows(db, patient_id)
    records = [
        {"measured_at": o.measured_at, "code": o.code, "value": o.value}
        for o in db.scalars(current_observations(patient_id).where(Observation.kind != "glucose"))
    ]
    days: dict = {}
    for t, v in readings:
        days.setdefault(t.date(), []).append((t, v))
    for day, rows in days.items():
        if len(rows) >= 200:  # >= ~70% of a 5-min day; otherwise the day is not summarized
            values = np.array([v for _, v in rows])
            at = rows[0][0].replace(hour=12, minute=0, second=0, microsecond=0)
            records += [
                {"measured_at": at, "code": "glucose_daily_mean", "value": float(values.mean())},
                {
                    "measured_at": at,
                    "code": "glucose_daily_cv",
                    "value": float(100 * values.std(ddof=1) / values.mean()),
                },
                {
                    "measured_at": at,
                    "code": "glucose_time_above_7_8",
                    "value": float(100 * (values > 7.8).mean()),
                },
            ]
    results = []
    for x, y in body.pairs:
        try:
            out = analyze(records, x, y, body.lag_days, [])
        except ValueError as exc:
            out = {"status": "unavailable", "reason": str(exc)}
        results.append({"x": x, "y": y, **out})
    p_values = [r.get("p_value") for r in results if r.get("p_value") is not None]
    if p_values:
        adjusted = list(adjust_multiple(p_values))
        for r in results:
            if r.get("p_value") is not None:
                r["q_value_bh"] = float(adjusted.pop(0))
    hypotheses = [
        encoded(f)
        for f in db.scalars(
            select(BrainFormulation).where(BrainFormulation.patient_id == patient_id)
        )
    ]
    treatments = [
        encoded(t) for t in db.scalars(select(Treatment).where(Treatment.patient_id == patient_id))
    ]
    assessments = [
        {"instrument": a.instrument, "completed_at": a.completed_at.isoformat(), "score": a.score}
        for a in db.scalars(select(Assessment).where(Assessment.patient_id == patient_id))
    ]
    medications = [
        {
            "name": m.name,
            "category": m.category,
            "started_at": m.started_at.isoformat(),
            "ended_at": m.ended_at.isoformat() if m.ended_at else None,
        }
        for m in service.active_medications(db, patient_id)
    ]
    audit(db, user, "precision.metabolic_psychiatry", patient_id, patient_id)
    db.commit()
    return {
        "associations": results,
        "competing_formulations": hypotheses,
        "treatments": treatments,
        "assessments": assessments,
        "medications": medications,
        "competing_explanations_to_consider": [
            "metabolic dysfunction",
            "circadian disruption",
            "medication effects",
            "sleep disturbance",
            "autonomic regulation",
            "psychological stress",
            "neurological factors",
        ],
        "limits": [
            "Exploratory within-person associations; not causal and not treatment efficacy.",
            "Improved glucose regulation does not imply psychiatric benefit.",
            "Peripheral glucose is not a measure of neuronal mitochondrial function.",
            "No evolutionary-mismatch or allostatic-load score is computed.",
        ],
        "autonomous_decisions": None,
    }


# --- research results (read-only) -------------------------------------------------------------


@router.get("/research/{report}")
@plain_result
def research_report(report: str, user=AUTH):
    if user.role not in {"admin", "clinician", "dietitian", "researcher"}:
        raise HTTPException(403, "Research reviewer role required")
    allowed = {
        "ablation": "ablation.json",
        "diagnostic-value": "diagnostic-value.json",
        "population-models": "population-models.json",
        "personalization": "personalization.json",
        "response-sensitivity": "response-sensitivity.json",
        "external-validation": "external-validation.json",
        "food-memory": "food-memory.json",
        "synthetic-journeys": "synthetic-journeys-validation.json",
    }
    if report not in allowed:
        raise HTTPException(404, "Unknown report")
    path = REPORTS / allowed[report]
    if not path.is_file():
        raise HTTPException(404, "Report not generated in this installation")
    return {"report": report, "research_only": True, **json.loads(path.read_text())}


# --- data quality and calibration-protocol design ----------------------------------------------


@router.get("/patients/{patient_id}/response-quality")
@plain_result
def response_quality(
    patient_id: UUID,
    exclude_low_timestamp_confidence: bool = False,
    quality_version: Literal["quality-v1", "quality-v2"] = "quality-v1",
    user=AUTH,
    db: Session = DB,
):
    """Timestamp confidence, contamination, sensor metadata and reproducibility (descriptive).

    quality-v2 (opt-in) rates flat responses as unverifiable instead of low; it removes most
    false alarms on correctly timed meals but loses signal where meals were logged late
    (documentation/metabolic-intelligence-results.md section 13).
    """
    patient_access(db, user, patient_id)
    readings, _, records, _ = memory_entries(db, patient_id)
    providers, sensors = _quality_inputs(db, patient_id)
    report = individual.quality_report(
        readings,
        records,
        providers,
        sensors,
        {"exclude_low_timestamp_confidence": exclude_low_timestamp_confidence},
        quality_version,
    )
    timings = service.timing_for_meals(db, patient_id, [m for m, _ in records])
    for m in report["meals"]:
        m["timing"] = timings.get(m["meal_id"])
    audit(db, user, "precision.quality.read", patient_id, patient_id)
    db.commit()
    return report


@router.get("/patients/{patient_id}/prospective-evaluation")
@plain_result
def prospective_evaluation(
    patient_id: UUID,
    split_at: datetime,
    user=AUTH,
    db: Session = DB,
):
    """Pre-specified per-participant prospective evaluation (protocol draft v0.1, Primary 2).

    History = this patient's usable measured responses before `split_at`; test = those after it,
    predicted sequentially. Research-only: requires research consent and a clinical/research role.
    """
    from datetime import UTC

    from ml.individual import prospective_analysis

    patient_access(db, user, patient_id)
    if not experimental_allowed(db, user, patient_id):
        raise HTTPException(
            403, "Prospective evaluation requires a clinical/research role and research consent"
        )
    readings, _, records, _ = memory_entries(db, patient_id)
    providers, sensors = _quality_inputs(db, patient_id)
    rows, excluded = individual.history(readings, records, providers, sensors)
    db.commit()

    def aware(value: datetime) -> datetime:
        return value if value.tzinfo else value.replace(tzinfo=UTC)

    split = aware(split_at)
    history = [r for r in rows if aware(datetime.fromisoformat(r["measured_at"])) < split]
    test = [r for r in rows if aware(datetime.fromisoformat(r["measured_at"])) >= split]
    result = {
        "version": prospective_analysis.VERSION,
        "learner": prospective_analysis.PRIMARY_LEARNER,
        "reference": prospective_analysis.REFERENCE,
        "split_at": split.isoformat(),
        "excluded_from_learning": excluded,
        "classification": "research_only_not_for_clinical_use",
    }
    if not test:
        return {**result, "status": "no_test_meals", "n_history": len(history)}
    return {
        **result,
        "status": "evaluated",
        **prospective_analysis.evaluate_participant(history, test),
    }


@router.post("/calibration-protocols/design")
@plain_result
def design_calibration_protocol(body: ProtocolDesignInput, user=AUTH):
    """Configurable 14-day calibration protocol and its expected information (no patient data)."""
    from ml.individual import protocol

    clinician(user)
    explicit = body.model_dump(exclude_unset=True)
    preset = explicit.pop("preset", "default")
    # Preset first, then any field the clinician set explicitly.
    config = {**protocol.PRESETS[preset], **explicit}
    try:
        plan = protocol.schedule(config)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {
        "preset": preset,
        "schedule": plan,
        "expected_information": protocol.expected_information(config),
        "alternatives": protocol.compare(config),
        "preconditions": [
            "Challenge foods come from clinician-configured challenge protocols",
            "Allergen, intolerance and medication review before any structured meal",
            "Ethics approval and consent where used for research",
        ],
    }
