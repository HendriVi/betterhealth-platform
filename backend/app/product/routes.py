import hashlib
import json
from datetime import timedelta
from statistics import mean, stdev
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes import active_meals, encoded, glucose_rows
from app.authentication.security import access_patient, audit, clinician, current_user
from app.database.session import get_db
from app.glucose.processing import meal_response
from app.models.entities import Food, MealItem, NutritionPlan, Observation, Onboarding
from app.nutrition.composition import composition
from app.operations.models import Appointment, PilotVisit
from app.product.models import DiaryEntry, Episode, EpisodeEvent, LabReview
from app.product.schemas import DiaryInput, EpisodeInput, Review, Transition
from app.repositories.observations import add_observation
from app.schemas.inputs import ObservationInput
from app.services.plan_visibility import visible_plan

router = APIRouter(prefix="/product", tags=["clinical product"])
DB = Depends(get_db)
AUTH = Depends(current_user)
STATES = [
    "invited",
    "consented",
    "intake_complete",
    "baseline_collecting",
    "data_review",
    "plan_draft",
    "clinician_approved",
    "intervention_active",
    "reassessment_due",
    "maintenance",
    "closed",
]


def owned(db, user, model, identifier, consent=True):
    row = db.get(model, identifier)
    if not row:
        raise HTTPException(404, "Record not found")
    access_patient(db, user, row.patient_id, consent)
    return row


@router.get("/session")
def session(user=AUTH, db: Session = DB):
    from app.api.routes import patients

    return {
        "user": {"id": str(user.id), "email": user.email, "role": user.role},
        "patients": patients(0, 200, user, db)["items"],
        "research_predictions_visible": False,
    }


@router.post("/patients/{patient_id}/episodes", status_code=201)
def create_episode(patient_id: UUID, body: EpisodeInput, user=AUTH, db: Session = DB):
    clinician(user)
    access_patient(db, user, patient_id, False)
    for challenge in body.challenges:
        if not {"name", "dates", "conditions", "clinical_authorization"} <= challenge.keys():
            raise HTTPException(
                422,
                "Meal challenges require dates, comparable conditions and clinical authorization",
            )
    row = Episode(patient_id=patient_id, owner_id=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    audit(db, user, "episode.create", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/patients/{patient_id}/episodes")
def episodes(patient_id: UUID, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id, False)
    rows = db.scalars(
        select(Episode).where(Episode.patient_id == patient_id).order_by(Episode.created_at.desc())
    )
    return {"items": [encoded(r) for r in rows], "states": STATES}


@router.post("/episodes/{episode_id}/transition")
def transition(episode_id: UUID, body: Transition, user=AUTH, db: Session = DB):
    row = db.scalar(select(Episode).where(Episode.id == episode_id).with_for_update())
    if not row:
        raise HTTPException(404, "Episode not found")
    access_patient(db, user, row.patient_id, False)
    if row.version != body.version:
        raise HTTPException(409, "Episode changed; refresh before saving")
    if user.role == "patient" and body.state not in {
        "consented",
        "intake_complete",
        "paused",
        "withdrawn",
    }:
        raise HTTPException(403, "Clinical transition requires assigned clinician")
    if user.role != "patient":
        clinician(user)
    if row.state in {"closed", "withdrawn"}:
        raise HTTPException(409, "Closed episodes are immutable")
    valid = (
        body.state in {"paused", "withdrawn"}
        or (row.state == "paused" and body.state == "baseline_collecting")
        or (row.state in STATES[:-1] and body.state == STATES[STATES.index(row.state) + 1])
    )
    if not valid:
        raise HTTPException(409, "Invalid episode transition")
    if body.state not in {"paused", "withdrawn"}:
        access_patient(db, user, row.patient_id)
    if body.state in {
        "intake_complete",
        "baseline_collecting",
        "plan_draft",
        "clinician_approved",
    } and not db.scalar(select(Onboarding).where(Onboarding.patient_id == row.patient_id)):
        raise HTTPException(409, "Intake has not been recorded")
    if body.state == "clinician_approved":
        if not db.scalar(
            select(NutritionPlan).where(
                NutritionPlan.patient_id == row.patient_id, NutritionPlan.status == "approved"
            )
        ):
            raise HTTPException(
                409, "An exact nutrition plan version requires clinical approval first"
            )
        if any(v in {"missing", "pending", "failed_quality"} for v in row.requirements.values()):
            raise HTTPException(
                409, "Required measurements remain unresolved; document a revised episode"
            )
    old = row.state
    row.state = body.state
    row.version += 1
    db.add(
        EpisodeEvent(
            patient_id=row.patient_id,
            episode_id=row.id,
            actor_id=user.id,
            from_state=old,
            to_state=row.state,
            reason=body.reason,
            version=row.version,
        )
    )
    audit(db, user, "episode." + body.state, row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.get("/episodes/{episode_id}/history")
def episode_history(episode_id: UUID, user=AUTH, db: Session = DB):
    owned(db, user, Episode, episode_id, False)
    return {
        "items": [
            encoded(r)
            for r in db.scalars(
                select(EpisodeEvent)
                .where(EpisodeEvent.episode_id == episode_id)
                .order_by(EpisodeEvent.version)
            )
        ]
    }


@router.post("/patients/{patient_id}/diary", status_code=201)
def diary(patient_id: UUID, body: DiaryInput, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id)
    existing = db.scalar(
        select(DiaryEntry).where(
            DiaryEntry.patient_id == patient_id, DiaryEntry.external_id == body.external_id
        )
    )
    if existing:
        if (
            existing.kind != body.kind
            or {k: v for k, v in existing.details.items() if k != "provenance"} != body.details
        ):
            raise HTTPException(409, "Retry key was used for different content")
        return encoded(existing)
    if body.supersedes_id:
        old = owned(db, user, DiaryEntry, body.supersedes_id)
        if old.patient_id != patient_id:
            raise HTTPException(404, "Correction not found")
        if old.kind != body.kind:
            raise HTTPException(422, "Correction must preserve the observation domain")
    json.dumps(body.details, allow_nan=False)
    values = {}
    units = {}
    if body.kind == "checkin":
        required = {"mood", "energy", "concentration", "recovery"}
        if set(body.details) != required or any(
            not isinstance(v, (float, int)) or not 0 <= v <= 10 for v in body.details.values()
        ):
            raise HTTPException(422, "Four anchored 0–10 check-in items required")
        values = body.details
        units = {k: "score/10" for k in values}
    elif body.kind == "sleep":
        value = body.details.get("sleep_hours")
        if not isinstance(value, (int, float)) or not 0 <= value <= 24:
            raise HTTPException(422, "Sleep duration must be 0–24 hours")
        values = {"sleep_hours": value}
        units = {"sleep_hours": "h"}
    elif body.kind == "activity":
        value = body.details.get("activity_minutes")
        if not isinstance(value, (int, float)) or not 0 <= value <= 1440:
            raise HTTPException(422, "Activity must be 0–1440 minutes")
        values = {"activity_minutes": value}
        units = {"activity_minutes": "min"}
    elif not str(body.details.get("note", "")).strip():
        raise HTTPException(422, "Describe adherence, medication change or adverse effect")
    row = DiaryEntry(
        patient_id=patient_id,
        kind=body.kind,
        measured_at=body.measured_at,
        timezone=body.timezone,
        details={**body.details, "provenance": body.provenance},
        source=body.source,
        quality=body.quality,
        external_id=body.external_id,
        supersedes_id=body.supersedes_id,
        status="needs_review" if body.kind == "adverse_event" else "recorded",
    )
    db.add(row)
    db.flush()
    for code, value in values.items():
        previous_observation = (
            db.scalar(
                select(Observation).where(
                    Observation.patient_id == patient_id,
                    Observation.code == code,
                    Observation.provenance["diary_id"].as_string() == str(body.supersedes_id),
                )
            )
            if body.supersedes_id
            else None
        )
        add_observation(
            db,
            patient_id,
            "psychometrics" if body.kind == "checkin" else body.kind,
            ObservationInput(
                measured_at=body.measured_at,
                timezone=body.timezone,
                source=body.source,
                quality=body.quality,
                provenance={
                    "diary_id": str(row.id),
                    "anchors": "0 lowest, 10 highest; subjective self-report",
                },
                code=code,
                value=value,
                unit=units[code],
                external_id=str(row.id) + ":" + code[:20],
                supersedes_id=previous_observation.id if previous_observation else None,
            ),
        )
    audit(db, user, "diary." + body.kind, row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/patients/{patient_id}/diary")
def diary_entries(
    patient_id: UUID, limit: int = Query(100, ge=1, le=500), user=AUTH, db: Session = DB
):
    access_patient(db, user, patient_id, False)
    superseded = select(DiaryEntry.supersedes_id).where(DiaryEntry.supersedes_id.is_not(None))
    return {
        "items": [
            encoded(r)
            for r in db.scalars(
                select(DiaryEntry)
                .where(DiaryEntry.patient_id == patient_id, DiaryEntry.id.not_in(superseded))
                .order_by(DiaryEntry.measured_at.desc())
                .limit(limit)
            )
        ]
    }


@router.post("/diary/{entry_id}/review")
def review_issue(entry_id: UUID, body: Review, user=AUTH, db: Session = DB):
    clinician(user)
    row = owned(db, user, DiaryEntry, entry_id)
    row.status = "reviewed"
    row.reviewed_by = user.id
    row.details = {**row.details, "review_reference": body.reference}
    audit(db, user, "diary.review", row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.post("/laboratory/{observation_id}/verify")
def verify_lab(observation_id: UUID, body: Review, user=AUTH, db: Session = DB):
    clinician(user)
    observation = owned(db, user, Observation, observation_id)
    if observation.kind != "biomarkers":
        raise HTTPException(422, "Laboratory observation required")
    prior = db.scalar(select(LabReview).where(LabReview.observation_id == observation_id))
    if prior:
        return encoded(prior)
    row = LabReview(
        patient_id=observation.patient_id,
        observation_id=observation_id,
        reviewer_id=user.id,
        reference=body.reference,
    )
    db.add(row)
    db.flush()
    audit(db, user, "laboratory.verify", row.id, observation.patient_id)
    db.commit()
    return encoded(row)


@router.get("/patients/{patient_id}/meal-profile")
def meal_profile(patient_id: UUID, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id)
    readings = glucose_rows(db, patient_id)
    meals = active_meals(db, patient_id)
    groups: dict[str, list[float]] = {}
    out = []
    for m in meals[-100:]:
        items = list(db.scalars(select(MealItem).where(MealItem.meal_id == m.id)))
        fingerprint = (
            json.dumps(sorted((str(i.food_id), round(i.grams, 3)) for i in items)) + m.preparation
        )
        group = hashlib.sha256(fingerprint.encode()).hexdigest()[:16]
        response = (
            meal_response(
                readings, m.consumed_at, [other.consumed_at for other in meals if other.id != m.id]
            )
            if m.confirmed
            else {"status": "unconfirmed"}
        )
        if any(
            m.consumed_at - timedelta(hours=2) < other.consumed_at < m.consumed_at
            for other in meals
        ):
            response = {"status": "contaminated_previous_meal"}
        if response["status"] == "ok":
            groups.setdefault(group, []).append(float(response["iauc"]))
        points = [
            [t.isoformat(), v]
            for t, v in readings
            if m.consumed_at - timedelta(minutes=15) <= t <= m.consumed_at + timedelta(hours=2)
        ]
        out.append(
            {
                "id": str(m.id),
                "at": m.consumed_at,
                "timezone": m.timezone,
                "preparation": m.preparation,
                "group": group,
                "confirmed": m.confirmed,
                "source": m.source,
                "quality": m.quality,
                "items": [
                    {
                        "food_id": str(i.food_id),
                        "name": (
                            found.name
                            if (found := db.get(Food, i.food_id))
                            else "Unavailable ingredient"
                        ),
                        "grams": i.grams,
                    }
                    for i in items
                ],
                "nutrients": composition(db, [(i.food_id, i.grams) for i in items]),
                "response": response,
                "glucose": points,
            }
        )
    return {
        "items": out,
        "groups": {
            k: {
                "repeat_count": len(v),
                "mean_iauc": mean(v),
                "sd_iauc": stdev(v) if len(v) > 1 else None,
                "unit": "mmol/L·min",
                "interpretation": "Observed responses vary; this is not a forecast or food score",
            }
            for k, v in groups.items()
        },
        "mode": "measured",
        "predictions": None,
        "limitations": "Comparable ingredients/grams/preparation do not control sleep, activity, medication or sensor variability. Incomplete/overlapping windows are not scored.",
    }


@router.get("/patients/{patient_id}/progress")
def progress(patient_id: UUID, user=AUTH, db: Session = DB):
    from app.repositories.observations import current_observations

    access_patient(db, user, patient_id)
    codes = [
        "mood",
        "energy",
        "concentration",
        "recovery",
        "fatigue",
        "sleep_hours",
        "activity_minutes",
        "hba1c",
        "fasting_glucose",
    ]
    return {
        "series": {
            code: [
                encoded(r)
                for r in reversed(
                    list(
                        db.scalars(
                            current_observations(patient_id)
                            .order_by(None)
                            .where(Observation.code == code)
                            .order_by(Observation.measured_at.desc())
                            .limit(120)
                        )
                    )
                )
            ]
            for code in codes
        },
        "causal_interpretation": None,
        "notice": "Observed change may reflect concurrent treatments, medication, context or measurement variation.",
    }


@router.get("/patients/{patient_id}/weekly-nutrition")
def weekly_nutrition(patient_id: UUID, user=AUTH, db: Session = DB):
    from zoneinfo import ZoneInfo

    from app.product.commerce import active_entitlements

    access_patient(db, user, patient_id)
    if not any("premium" in e.features for e in active_entitlements(db, patient_id)):
        raise HTTPException(
            403, "Premium analytics entitlement required; your own records remain available"
        )
    profile = meal_profile(patient_id, user, db)
    days: dict[str, dict[str, float | None]] = {}
    for meal in profile["items"]:
        day = meal["at"].astimezone(ZoneInfo(meal["timezone"])).date().isoformat()
        totals = days.setdefault(day, {})
        for code, nutrient in meal["nutrients"].items():
            value = nutrient.get("value")
            if code not in totals:
                totals[code] = value
            elif value is None or totals[code] is None:
                totals[code] = None
            else:
                totals[code] += value
    return {
        "days": days,
        "scope": "Logged meals only; missing nutrients stay missing, not total dietary intake",
        "clinical_use": False,
    }


@router.patch("/episodes/{episode_id}")
def revise_episode(
    episode_id: UUID, body: EpisodeInput, expected_version: int, user=AUTH, db: Session = DB
):
    clinician(user)
    row = db.scalar(select(Episode).where(Episode.id == episode_id).with_for_update())
    if not row:
        raise HTTPException(404, "Episode not found")
    access_patient(db, user, row.patient_id)
    if row.version != expected_version or row.state in {"closed", "withdrawn"}:
        raise HTTPException(409, "Episode changed or closed")
    for key, status in body.requirements.items():
        kind = {"laboratory": "biomarkers", "CGM": "glucose"}.get(key)
        if (
            status == "available"
            and kind
            and not db.scalar(
                select(Observation.id)
                .where(Observation.patient_id == row.patient_id, Observation.kind == kind)
                .limit(1)
            )
        ):
            raise HTTPException(409, "Cannot mark an absent measurement available")
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    row.version += 1
    db.add(
        EpisodeEvent(
            patient_id=row.patient_id,
            episode_id=row.id,
            actor_id=user.id,
            from_state=row.state,
            to_state=row.state,
            reason="Clinical measurement bundle / goal revision",
            version=row.version,
        )
    )
    audit(db, user, "episode.revise", row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.get("/evidence")
def evidence_ledger(user=AUTH):
    from pathlib import Path

    clinician(user)
    source = Path(__file__).with_name("evidence-ledger.json")
    if not source.is_file():
        raise HTTPException(503, "Evidence inventory not installed")
    data = json.loads(source.read_text())
    return {
        "version": data["version"],
        "items": data["sources"],
        "clinical_rules_automatically_activated": False,
    }


@router.get("/patients/{patient_id}/timeline")
def product_timeline(
    patient_id: UUID,
    kind: str = "all",
    limit: int = Query(100, ge=1, le=500),
    user=AUTH,
    db: Session = DB,
):
    from app.models.entities import Assessment, Meal, Medication, MicrobiomeSample, Treatment
    from app.repositories.observations import current_observations

    access_patient(db, user, patient_id)
    models = [
        (Meal, "consumed_at", "meal"),
        (Medication, "started_at", "medication"),
        (Assessment, "completed_at", "assessment"),
        (Treatment, "started_at", "treatment"),
        (NutritionPlan, "created_at", "plan"),
        (MicrobiomeSample, "collected_at", "microbiome"),
        (DiaryEntry, "measured_at", "diary"),
        (Appointment, "preferred_at", "appointment"),
        (PilotVisit, "measured_at", "pilot"),
    ]
    allowed = {"all", "glucose", "biomarkers", "sleep", "activity", "psychometrics"} | {
        name for _, _, name in models
    }
    if kind not in allowed:
        raise HTTPException(422, "Unknown timeline filter")
    output = []
    if kind in {"all", "glucose", "biomarkers", "sleep", "activity", "psychometrics"}:
        stmt = current_observations(patient_id).order_by(None)
        if kind != "all":
            stmt = stmt.where(Observation.kind == kind)
        output = [
            {"at": r.measured_at, "type": r.kind, "record": encoded(r)}
            for r in db.scalars(stmt.order_by(Observation.measured_at.desc()).limit(limit))
        ]
    for model, timefield, label in models:
        if kind not in {"all", label}:
            continue
        stmt = select(model).where(getattr(model, "patient_id") == patient_id)
        if model is NutritionPlan and user.role == "patient":
            stmt = stmt.where(NutritionPlan.status == "approved")
        output.extend(
            {"at": getattr(r, timefield), "type": label, "record": encoded(r)}
            for r in db.scalars(stmt.order_by(getattr(model, timefield).desc()).limit(limit))
            if model is not NutritionPlan or visible_plan(db, user, r)
        )
    output.sort(key=lambda e: e["at"], reverse=True)
    return {
        "items": output[:limit],
        "limit": limit,
        "order": "newest_first",
        "filter": kind,
        "clinical_predictions": False,
    }
