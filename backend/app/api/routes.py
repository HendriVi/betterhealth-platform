import hashlib
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.authentication.security import access_patient, audit, clinician, current_user
from app.core.config import get_settings
from app.core.units import homa_ir
from app.database.session import get_db
from app.glucose.processing import meal_response, metrics, parse_csv
from app.microbiome.processing import parse_profile
from app.models.entities import (
    Analysis,
    Assessment,
    Assignment,
    ClinicalApproval,
    Consent,
    Escalation,
    Food,
    GlucoseReading,
    Job,
    LabResult,
    Meal,
    MealItem,
    Medication,
    MicrobiomeFeature,
    MicrobiomeSample,
    ModelVersion,
    Nutrient,
    NutritionPlan,
    Observation,
    Onboarding,
    Organization,
    Patient,
    Prediction,
    Recipe,
    RecipeIngredient,
    Treatment,
    Upload,
    User,
)
from app.nutrition.composition import composition
from app.psychometrics.scoring import score
from app.repositories.observations import add_observation, current_observations
from app.schemas.inputs import (
    AnalysisInput,
    ApprovalInput,
    AssessmentInput,
    ConsentInput,
    FoodInput,
    ImportCSV,
    LabInput,
    MealInput,
    MicrobiomeInput,
    ObservationInput,
    OnboardingInput,
    PatientInput,
    PlanInput,
    RecipeInput,
    TreatmentInput,
)
from app.schemas.outputs import ObservationOutput, PatientOutput, PlanOutput
from ml.longitudinal_analysis.analysis import analyze
from ml.nutritional_optimization.optimizer import optimize

router = APIRouter()
DB = Depends(get_db)
AUTH = Depends(current_user)


def encoded(row):
    return jsonable_encoder({c.name: getattr(row, c.name) for c in row.__table__.columns})


def result_list(db, q, offset, limit):
    return {
        "items": [encoded(x) for x in db.scalars(q.offset(offset).limit(limit))],
        "offset": offset,
        "limit": limit,
    }


def checked(db, user, pid, consent=True):
    return access_patient(db, user, pid, consent)


def active_meals(db, pid):
    superseded = select(Meal.supersedes_id).where(Meal.supersedes_id.is_not(None))
    return list(
        db.scalars(
            select(Meal)
            .where(Meal.patient_id == pid, Meal.id.not_in(superseded))
            .order_by(Meal.consumed_at)
        )
    )


@router.get("/users/me", tags=["identity"])
def me(user=AUTH):
    return {
        "id": user.id,
        "org_id": user.org_id,
        "role": user.role,
        "email": user.email,
        "mfa_enabled": user.mfa_enabled,
    }


@router.get("/organizations", tags=["identity"])
def organization(user=AUTH, db: Session = DB):
    return {"items": [encoded(db.get(Organization, user.org_id))]}


@router.get("/users", tags=["identity"])
def users(
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), user=AUTH, db: Session = DB
):
    if user.role != "admin":
        raise HTTPException(403, "Administrator required")
    rows = db.scalars(select(User).where(User.org_id == user.org_id).offset(offset).limit(limit))
    return {
        "items": [{"id": u.id, "email": u.email, "role": u.role, "active": u.active} for u in rows]
    }


@router.post("/patients", status_code=201, tags=["patients"], response_model=PatientOutput)
def create_patient(body: PatientInput, user=AUTH, db: Session = DB):
    clinician(user)
    if get_settings().synthetic_preview and not body.synthetic:
        raise HTTPException(422, "This isolated preview accepts explicitly fictional patients only")
    row = Patient(org_id=user.org_id, **body.model_dump())
    db.add(row)
    db.flush()
    db.add(Assignment(patient_id=row.id, clinician_id=user.id))
    audit(db, user, "patient.create", row.id, row.id)
    db.commit()
    return encoded(row)


@router.get("/patients", tags=["patients"])
def patients(
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), user=AUTH, db: Session = DB
):
    q = select(Patient).where(Patient.org_id == user.org_id, Patient.deleted_at.is_(None))
    if user.role == "patient":
        q = q.where(Patient.user_id == user.id)
    elif user.role != "admin":
        q = q.where(
            Patient.id.in_(select(Assignment.patient_id).where(Assignment.clinician_id == user.id))
        )
    return result_list(db, q.order_by(Patient.created_at), offset, limit)


@router.get("/patients/{patient_id}", tags=["patients"], response_model=PatientOutput)
def patient(patient_id: UUID, user=AUTH, db: Session = DB):
    row = checked(db, user, patient_id, False)
    audit(db, user, "patient.read", row.id, row.id)
    db.commit()
    return encoded(row)


@router.post("/patients/{patient_id}/assignments/{clinician_id}", tags=["patients"])
def assign(patient_id: UUID, clinician_id: UUID, user=AUTH, db: Session = DB):
    if user.role != "admin":
        raise HTTPException(403, "Administrator required")
    checked(db, user, patient_id, False)
    target = db.get(User, clinician_id)
    if not target or target.org_id != user.org_id or target.role not in {"clinician", "dietitian"}:
        raise HTTPException(404, "Clinician not found")
    if not db.get(Assignment, (patient_id, clinician_id)):
        db.add(Assignment(patient_id=patient_id, clinician_id=clinician_id))
    audit(db, user, "assignment.create", clinician_id, patient_id)
    db.commit()
    return {"status": "assigned"}


@router.post("/consents", status_code=201, tags=["onboarding"])
def consent(patient_id: UUID, body: ConsentInput, user=AUTH, db: Session = DB):
    checked(db, user, patient_id, False)
    if user.role not in {"patient", "clinician", "dietitian"}:
        raise HTTPException(403, "Patient or clinical role required")
    if not body.granted:
        from app.brain_health.learning import invalidate_patient_learning

        invalidate_patient_learning(db, patient_id)
    row = Consent(patient_id=patient_id, actor_id=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    audit(db, user, "consent.record", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/consents", tags=["onboarding"])
def consents(patient_id: UUID, user=AUTH, db: Session = DB):
    checked(db, user, patient_id, False)
    return {
        "items": [
            encoded(x)
            for x in db.scalars(
                select(Consent).where(Consent.patient_id == patient_id).order_by(Consent.created_at)
            )
        ]
    }


@router.post("/onboarding", status_code=201, tags=["onboarding"])
def onboarding(patient_id: UUID, body: OnboardingInput, user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    version = (
        db.scalar(select(func.max(Onboarding.version)).where(Onboarding.patient_id == patient_id))
        or 0
    ) + 1
    details = body.model_dump()
    details["bmi"] = body.weight_kg / (body.height_cm / 100) ** 2
    row = Onboarding(patient_id=patient_id, details=details, version=version)
    db.add(row)
    db.flush()
    audit(db, user, "onboarding.create", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.post("/onboarding/{onboarding_id}/verify", tags=["onboarding"])
def verify_onboarding(onboarding_id: UUID, user=AUTH, db: Session = DB):
    clinician(user)
    row = db.get(Onboarding, onboarding_id)
    if not row:
        raise HTTPException(404, "Not found")
    checked(db, user, row.patient_id)
    row.verified_by = user.id
    audit(db, user, "onboarding.verify", row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.get("/onboarding/baseline", tags=["onboarding"])
def baseline(patient_id: UUID, days: int = Query(14, ge=7, le=14), user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    rows = list(db.scalars(current_observations(patient_id)))
    kinds = {r.kind for r in rows}
    required = {"glucose", "biomarkers", "activity", "sleep", "psychometrics"}
    glucose_rows = [(r.measured_at, r.value) for r in rows if r.kind == "glucose"]
    summary = metrics(glucose_rows)
    available = sorted(kinds & required)
    missing = sorted(required - kinds)
    onboarding_row = db.scalar(
        select(Onboarding)
        .where(Onboarding.patient_id == patient_id)
        .order_by(Onboarding.version.desc())
    )
    complete = (
        not missing
        and onboarding_row is not None
        and onboarding_row.verified_by is not None
        and summary.get("duration_hours", 0) >= days * 24 - 1
        and summary.get("coverage", 0) >= 0.7
    )
    return {
        "status": "complete" if complete else "incomplete",
        "required_days": days,
        "available": available,
        "missing": missing,
        "awaiting_clinical_review": onboarding_row is not None
        and onboarding_row.verified_by is None,
        "glucose": summary,
    }


OBS_KINDS = {
    "anthropometrics",
    "activity",
    "sleep",
    "wearables",
    "cognition",
    "blood-pressure",
    "clinical-observations",
}


def register_observations(kind):
    def create(patient_id: UUID, body: ObservationInput, user=AUTH, db: Session = DB):
        checked(db, user, patient_id)
        row, created = add_observation(db, patient_id, kind, body)
        audit(
            db,
            user,
            "observation.create" if created else "observation.duplicate",
            row.id,
            patient_id,
        )
        db.commit()
        return encoded(row)

    def listing(
        patient_id: UUID,
        code: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=1000),
        user=AUTH,
        db: Session = DB,
    ):
        checked(db, user, patient_id)
        q = current_observations(patient_id, kind)
        if code:
            q = q.where(Observation.code == code)
        if start:
            q = q.where(Observation.measured_at >= start)
        if end:
            q = q.where(Observation.measured_at <= end)
        audit(db, user, "observation.list", kind, patient_id)
        db.commit()
        return result_list(db, q, offset, limit)

    router.add_api_route(
        "/" + kind,
        create,
        methods=["POST"],
        tags=[kind],
        name="create_" + kind,
        response_model=ObservationOutput,
        status_code=201,
    )
    router.add_api_route("/" + kind, listing, methods=["GET"], tags=[kind], name="list_" + kind)


for kind in sorted(OBS_KINDS):
    register_observations(kind)


@router.post("/glucose/import", tags=["glucose"])
def import_glucose(patient_id: UUID, body: ImportCSV, user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    if body.provider == "nightscout":
        raise HTTPException(
            422, "Use authorized Nightscout JSON provider adapter; generic CSV has its own format"
        )
    rows, report = parse_csv(
        body.content, body.provider, body.unit, body.timezone, body.timestamp_format
    )
    count = 0
    filehash = hashlib.sha256(body.content.encode()).hexdigest()
    for at, val in rows:
        obs = ObservationInput(
            code="glucose",
            value=val,
            unit="mmol/L",
            measured_at=at,
            timezone=body.timezone,
            source=body.provider,
            quality="measured",
            provenance={"file_sha256": filehash, "original_unit": body.unit},
            external_id=hashlib.sha256(at.isoformat().encode()).hexdigest(),
        )
        row, created = add_observation(db, patient_id, "glucose", obs)
        if created:
            db.add(GlucoseReading(observation_id=row.id))
            count += 1
    audit(db, user, "glucose.import", filehash, patient_id)
    db.commit()
    return {"imported": count, "existing": len(rows) - count, **report}


def glucose_rows(db, pid):
    # Across providers retain one value per timestamp; conflicts are explicitly rejected.
    values: dict[datetime, float] = {}
    for r in db.scalars(current_observations(pid, "glucose")):
        if r.measured_at in values and abs(values[r.measured_at] - r.value) > 1e-6:
            raise ValueError("Conflicting cross-provider glucose values require review")
        values[r.measured_at] = r.value
    return sorted(values.items())


@router.get("/glucose", tags=["glucose"])
def list_glucose(
    patient_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    user=AUTH,
    db: Session = DB,
):
    checked(db, user, patient_id)
    return result_list(db, current_observations(patient_id, "glucose"), offset, limit)


@router.get("/glucose/metrics", tags=["glucose"])
def glucose_metrics(
    patient_id: UUID, low: float = 3.9, high: float = 10, user=AUTH, db: Session = DB
):
    checked(db, user, patient_id)
    return metrics(glucose_rows(db, patient_id), low, high)


@router.get("/glucose/meal-response/{meal_id}", tags=["glucose"])
def response(meal_id: UUID, signed: bool = False, user=AUTH, db: Session = DB):
    row = db.get(Meal, meal_id)
    if not row:
        raise HTTPException(404, "Meal not found")
    checked(db, user, row.patient_id)
    if not row.confirmed:
        raise HTTPException(409, "Meal must be confirmed")
    meals = active_meals(db, row.patient_id)
    return meal_response(
        glucose_rows(db, row.patient_id),
        row.consumed_at,
        [m.consumed_at for m in meals if m.id != row.id],
        signed,
    )


@router.post("/biomarkers", status_code=201, tags=["biomarkers"])
def lab(patient_id: UUID, body: LabInput, user=AUTH, db: Session = DB):
    clinician(user)
    checked(db, user, patient_id)
    row, created = add_observation(db, patient_id, "biomarkers", body)
    if created:
        db.add(
            LabResult(
                observation_id=row.id,
                **body.model_dump(
                    include={
                        "fasting",
                        "specimen_id",
                        "methodology",
                        "reference_low",
                        "reference_high",
                    }
                ),
            )
        )
    audit(db, user, "lab.ingest", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.post("/biomarkers/import", tags=["biomarkers"])
def labs_import(patient_id: UUID, body: list[LabInput], user=AUTH, db: Session = DB):
    clinician(user)
    checked(db, user, patient_id)
    if len(body) > 1000:
        raise HTTPException(422, "Batch too large")
    ids = []
    for item in body:
        row, created = add_observation(db, patient_id, "biomarkers", item)
        if created:
            db.add(
                LabResult(
                    observation_id=row.id,
                    **item.model_dump(
                        include={
                            "fasting",
                            "specimen_id",
                            "methodology",
                            "reference_low",
                            "reference_high",
                        }
                    ),
                )
            )
        ids.append(row.id)
    audit(db, user, "lab.import", patient_id, patient_id)
    db.commit()
    return {"ids": ids}


@router.get("/biomarkers", tags=["biomarkers"])
def list_labs(
    patient_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    user=AUTH,
    db: Session = DB,
):
    checked(db, user, patient_id)
    return result_list(db, current_observations(patient_id, "biomarkers"), offset, limit)


@router.get("/biomarkers/homa-ir", tags=["biomarkers"])
def homa(glucose_id: UUID, insulin_id: UUID, user=AUTH, db: Session = DB):
    g = db.get(Observation, glucose_id)
    i = db.get(Observation, insulin_id)
    if not g or not i:
        raise HTTPException(404, "Measurement not found")
    checked(db, user, g.patient_id)
    if i.patient_id != g.patient_id or g.code != "fasting_glucose" or i.code != "fasting_insulin":
        raise HTTPException(422, "Compatible measurements required")
    gl = db.get(LabResult, g.id)
    il = db.get(LabResult, i.id)
    if (
        not gl
        or not il
        or gl.specimen_id != il.specimen_id
        or abs((g.measured_at - i.measured_at).total_seconds()) > 300
    ):
        raise HTTPException(422, "Same fasting collection required")
    return {
        "homa_ir": homa_ir(g.value, g.unit, i.value, i.unit, gl.fasting and il.fasting),
        "unit": "dimensionless",
        "formula_version": "homa1-22.5",
    }


@router.post("/microbiome/import", status_code=201, tags=["microbiome"])
def microbiome(patient_id: UUID, body: MicrobiomeInput, user=AUTH, db: Session = DB):
    clinician(user)
    checked(db, user, patient_id)
    features = parse_profile(body.content, body.kind, body.unit)
    sample = MicrobiomeSample(
        patient_id=patient_id,
        **body.model_dump(
            include={
                "collected_at",
                "timezone",
                "methodology",
                "database_version",
                "batch",
                "provenance",
            }
        ),
    )
    db.add(sample)
    db.flush()
    for name, val in features:
        db.add(
            MicrobiomeFeature(
                sample_id=sample.id, kind=body.kind, name=name, abundance=val, unit=body.unit
            )
        )
    audit(db, user, "microbiome.import", sample.id, patient_id)
    db.commit()
    return {
        "sample": encoded(sample),
        "feature_count": len(features),
        "interpretation": "Descriptive composition; gene presence does not establish activity",
    }


@router.get("/microbiome", tags=["microbiome"])
def microbiome_list(patient_id: UUID, user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    return {
        "items": [
            {
                "sample": encoded(s),
                "features": [
                    encoded(f)
                    for f in db.scalars(
                        select(MicrobiomeFeature).where(MicrobiomeFeature.sample_id == s.id)
                    )
                ],
            }
            for s in db.scalars(
                select(MicrobiomeSample).where(MicrobiomeSample.patient_id == patient_id)
            )
        ]
    }


@router.post("/foods", status_code=201, tags=["nutrition"])
def food(body: FoodInput, user=AUTH, db: Session = DB):
    if user.role not in {"admin", "clinician", "dietitian"}:
        raise HTTPException(403, "Food curator role required")
    row = Food(**body.model_dump(exclude={"nutrients"}))
    db.add(row)
    db.flush()
    for n in body.nutrients:
        db.add(Nutrient(food_id=row.id, **n.model_dump()))
    audit(db, user, "food.create", row.id)
    db.commit()
    return encoded(row)


@router.get("/foods", tags=["nutrition"])
def foods(
    q: str = "",
    reviewed_for_planning: bool = False,
    barcode: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=AUTH,
    db: Session = DB,
):
    query = select(Food).where(Food.name.ilike("%" + q + "%"))
    if reviewed_for_planning:
        query = query.where(Food.allergen_reviewed.is_(True))
    if barcode:
        query = query.where(Food.barcode == barcode)
    return result_list(db, query.order_by(Food.name), offset, limit)


@router.post("/recipes", status_code=201, tags=["nutrition"])
def recipe(body: RecipeInput, user=AUTH, db: Session = DB):
    comp = composition(db, [(i.food_id, i.grams) for i in body.items])
    row = Recipe(org_id=user.org_id, **body.model_dump(exclude={"items"}))
    db.add(row)
    db.flush()
    for item in body.items:
        db.add(RecipeIngredient(recipe_id=row.id, **item.model_dump()))
    audit(db, user, "recipe.create", row.id)
    db.commit()
    return {"recipe": encoded(row), "nutrients": comp}


@router.get("/recipes", tags=["nutrition"])
def recipes(
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), user=AUTH, db: Session = DB
):
    return result_list(db, select(Recipe).where(Recipe.org_id == user.org_id), offset, limit)


@router.post("/meals", status_code=201, tags=["nutrition"])
@router.post("/nutrition/logs", status_code=201, tags=["nutrition"])
def meal(patient_id: UUID, body: MealInput, user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    comp = composition(db, [(i.food_id, i.grams) for i in body.items])
    if body.supersedes_id:
        previous = db.get(Meal, body.supersedes_id)
        if not previous or previous.patient_id != patient_id:
            raise HTTPException(404, "Correction target not found")
    row = Meal(
        patient_id=patient_id,
        consumed_at=body.measured_at,
        **body.model_dump(
            include={
                "timezone",
                "source",
                "quality",
                "provenance",
                "preparation",
                "confirmed",
                "supersedes_id",
            }
        ),
    )
    db.add(row)
    db.flush()
    for i in body.items:
        db.add(MealItem(meal_id=row.id, food_id=i.food_id, grams=i.grams))
    audit(db, user, "meal.record", row.id, patient_id)
    db.commit()
    return {"meal": encoded(row), "nutrients": comp}


@router.get("/meals", tags=["nutrition"])
@router.get("/nutrition/logs", tags=["nutrition"])
def meals(
    patient_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=AUTH,
    db: Session = DB,
):
    checked(db, user, patient_id)
    return {"items": [encoded(m) for m in active_meals(db, patient_id)[offset : offset + limit]]}


@router.get("/nutrition/analysis", tags=["nutrition"])
def nutrition_analysis(patient_id: UUID, user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    out = []
    for m in active_meals(db, patient_id):
        items = [
            (i.food_id, i.grams)
            for i in db.scalars(select(MealItem).where(MealItem.meal_id == m.id))
        ]
        out.append({"meal_id": m.id, "confirmed": m.confirmed, "nutrients": composition(db, items)})
    return {"items": out}


@router.post("/psychometrics", status_code=201, tags=["assessments"])
@router.post("/assessments", status_code=201, tags=["assessments"])
def assessment(patient_id: UUID, body: AssessmentInput, user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    total, flag = score(body.instrument, body.responses, body.conditions)
    row = Assessment(patient_id=patient_id, **body.model_dump(), score=total, review_required=flag)
    db.add(row)
    db.flush()
    if flag:
        db.add(
            Escalation(
                patient_id=patient_id, assessment_id=row.id, policy_version="phq9-item9-positive-v1"
            )
        )
    if body.instrument == "EMA":
        for code, value in body.responses.items():
            add_observation(
                db,
                patient_id,
                "psychometrics",
                ObservationInput(
                    code=code,
                    value=value,
                    unit="score/10",
                    measured_at=body.completed_at,
                    timezone=body.timezone,
                    source=body.source,
                    quality="self_reported",
                    provenance={"assessment_id": str(row.id), "scale": "ema-0-10-v1"},
                ),
            )
    audit(db, user, "assessment.record", row.id, patient_id)
    db.commit()
    return {
        "assessment": encoded(row),
        "monitoring_notice": "This application is not continuously monitored. Review flags do not confirm a clinician has seen a response.",
    }


@router.get("/psychometrics", tags=["assessments"])
@router.get("/assessments", tags=["assessments"])
def assessments(
    patient_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=AUTH,
    db: Session = DB,
):
    checked(db, user, patient_id)
    return result_list(
        db, select(Assessment).where(Assessment.patient_id == patient_id), offset, limit
    )


@router.post("/assessments/escalations/{escalation_id}/acknowledge", tags=["assessments"])
def acknowledge(escalation_id: UUID, user=AUTH, db: Session = DB):
    clinician(user)
    row = db.get(Escalation, escalation_id)
    if not row:
        raise HTTPException(404, "Not found")
    checked(db, user, row.patient_id)
    row.status = "acknowledged"
    row.acknowledged_by = user.id
    audit(db, user, "escalation.acknowledge", row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.get("/patients/{patient_id}/timeline", tags=["reporting"])
def timeline(
    patient_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    user=AUTH,
    db: Session = DB,
):
    from app.services.plan_visibility import visible_plan

    checked(db, user, patient_id)
    events = []
    for r in db.scalars(current_observations(patient_id)):
        events.append({"at": r.measured_at, "type": r.kind, "record": encoded(r)})
    for model, timefield, label in [
        (Medication, "started_at", "medication"),
        (Meal, "consumed_at", "meal"),
        (Assessment, "completed_at", "assessment"),
        (Treatment, "started_at", "treatment"),
        (NutritionPlan, "created_at", "plan"),
        (MicrobiomeSample, "collected_at", "microbiome"),
    ]:
        for r in db.scalars(select(model).where(getattr(model, "patient_id") == patient_id)):
            if model is NutritionPlan and not visible_plan(db, user, r):
                continue
            events.append({"at": getattr(r, timefield), "type": label, "record": encoded(r)})
    events.sort(key=lambda e: e["at"])
    audit(db, user, "timeline.read", patient_id, patient_id)
    db.commit()
    return {
        "items": events[offset : offset + limit],
        "total": len(events),
        "offset": offset,
        "limit": limit,
    }


@router.post("/predictions/glucose", tags=["models"])
def prediction(
    meal_id: UUID,
    mode: str = Query("descriptive", pattern="^(descriptive|experimental|clinical)$"),
    user=AUTH,
    db: Session = DB,
):
    m = db.get(Meal, meal_id)
    if not m:
        raise HTTPException(404, "Meal not found")
    checked(db, user, m.patient_id)
    if mode == "descriptive":
        return response(meal_id, False, user, db)
    if mode == "experimental":
        clinician(user)
    versions = list(
        db.scalars(
            select(ModelVersion)
            .where(ModelVersion.status.in_(["experimental", "approved"]))
            .order_by(ModelVersion.created_at.desc())
        )
    )
    result: dict = {
        "status": "abstained",
        "reason": "No suitable registered model is available",
        "estimate": None,
    }
    selected = None
    if not m.confirmed:
        result = {"status": "abstained", "reason": "Meal is unconfirmed", "estimate": None}
    else:
        from ml.feature_engineering.features import build_features
        from ml.model_registry.inference import LocalArtifactProvider

        items = [
            (i.food_id, i.grams)
            for i in db.scalars(select(MealItem).where(MealItem.meal_id == m.id))
        ]
        history = [
            {"measured_at": r.measured_at, "code": r.code, "value": r.value}
            for r in db.scalars(
                current_observations(m.patient_id).where(Observation.measured_at < m.consumed_at)
            )
        ]
        patient = checked(db, user, m.patient_id)
        profile = {"age": patient.age}
        features = build_features(
            m.consumed_at, composition(db, items), sum(g for _, g in items), history, profile
        )
        provider = LocalArtifactProvider(
            get_settings().model_artifact_root, get_settings().clinical_activation
        )
        for version in versions:
            try:
                result = provider.predict(version, features, mode, patient.age, patient.synthetic)
            except Exception:
                result = {
                    "status": "abstained",
                    "reason": "Model adapter failed verification or inference",
                    "estimate": None,
                }
            if result["status"] == "predicted":
                selected = version.id
                break
    row = Prediction(
        patient_id=m.patient_id, meal_id=m.id, model_id=selected, mode=mode, result=result
    )
    db.add(row)
    db.flush()
    audit(db, user, "prediction." + result["status"], row.id, m.patient_id)
    db.commit()
    return result


@router.get("/models", tags=["models"])
def models(user=AUTH, db: Session = DB):
    if user.role not in {"admin", "clinician", "researcher"}:
        raise HTTPException(403, "Model reviewer role required")
    return {
        "items": [encoded(x) for x in db.scalars(select(ModelVersion))],
        "clinical_inference_active": False,
    }


@router.post("/analysis/longitudinal", tags=["analysis"])
@router.post("/analysis/metabolic-psychiatry", tags=["analysis"])
def longitudinal(patient_id: UUID, body: AnalysisInput, user=AUTH, db: Session = DB):
    clinician(user)
    checked(db, user, patient_id)
    records = [
        {"measured_at": r.measured_at, "code": r.code, "value": r.value}
        for r in db.scalars(current_observations(patient_id))
    ]
    result = analyze(records, body.x_code, body.y_code, body.lag_days, body.adjustment_codes)
    row = Analysis(
        patient_id=patient_id,
        version="longitudinal-v1",
        result=result,
        adjustment_variables=body.adjustment_codes,
    )
    db.add(row)
    db.flush()
    audit(db, user, "analysis.run", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.post("/nutrition/plans", status_code=201, tags=["plans"], response_model=PlanOutput)
def plan(patient_id: UUID, body: PlanInput, user=AUTH, db: Session = DB):
    clinician(user)
    checked(db, user, patient_id)
    onboarding_row = db.scalar(
        select(Onboarding)
        .where(Onboarding.patient_id == patient_id)
        .order_by(Onboarding.version.desc())
    )
    if not onboarding_row or not onboarding_row.verified_by:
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
    restrictions = onboarding_row.details.get("contraindications", [])
    if restrictions and not set(restrictions) <= set(
        body.clinical_safety_constraints.get("contraindications_reviewed", [])
    ):
        raise HTTPException(
            422, "Recorded contraindications require explicit clinician safety constraints"
        )
    excluded = (
        set(body.excluded_allergens)
        | set(onboarding_row.details.get("allergies", []))
        | set(onboarding_row.details.get("intolerances", []))
    )
    candidates: list[dict] = []
    for fid in body.food_ids:
        f = db.get(Food, fid)
        if not f:
            raise HTTPException(404, "Food not found")
        if not f.allergen_reviewed:
            raise HTTPException(422, "Food allergen status requires curator review before planning")
        ns = {
            n.code: n.per_100g for n in db.scalars(select(Nutrient).where(Nutrient.food_id == fid))
        }
        candidates.append(
            {
                "id": str(fid),
                "name": f.name,
                "allergens": f.allergens,
                "tags": f.tags,
                "price": f.price_per_100g,
                "nutrients": ns,
            }
        )
    constraints = body.model_dump(mode="json", exclude={"food_ids", "supersedes_id"})
    safety = body.clinical_safety_constraints
    forbidden = set(safety.get("excluded_food_ids", []))
    for candidate in candidates:
        if candidate["id"] in forbidden:
            candidate["allergens"] = list(candidate["allergens"]) + ["clinical-exclusion"]
    excluded.add("clinical-exclusion")
    for code, bounds in safety.get("nutrient_bounds", {}).items():
        existing = constraints["nutrient_bounds"].get(code, bounds)
        constraints["nutrient_bounds"][code] = [
            max(bounds[0], existing[0]),
            min(bounds[1], existing[1]),
        ]
    content = optimize(candidates, constraints, excluded)
    if content["status"] == "infeasible":
        raise HTTPException(422, "No feasible plan meets hard constraints")
    content["meal_allocation"] = [
        {"name": name, "items": [{**i, "grams": i["grams"] * fraction} for i in content["items"]]}
        for name, fraction in [("breakfast", 0.3), ("lunch", 0.35), ("dinner", 0.35)]
    ]
    content["days"] = [{"day": d + 1, "items": content["items"]} for d in range(body.days)]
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
        constraints=constraints,
        created_by=user.id,
    )
    db.add(row)
    db.flush()
    audit(db, user, "plan.generate", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.post("/nutrition/plans/{plan_id}/approve", tags=["plans"])
def approve(plan_id: UUID, body: ApprovalInput, user=AUTH, db: Session = DB):
    clinician(user)
    row = db.scalar(select(NutritionPlan).where(NutritionPlan.id == plan_id).with_for_update())
    if not row:
        raise HTTPException(404, "Plan not found")
    checked(db, user, row.patient_id)
    from app.services.plan_visibility import research_plan

    if research_plan(row):
        raise HTTPException(409, "Research drafts cannot be approved for clinical care")
    if row.status != "draft":
        raise HTTPException(409, "Plan already reviewed")
    row.status = "approved"
    db.add(ClinicalApproval(plan_id=row.id, clinician_id=user.id, rationale=body.rationale))
    audit(db, user, "plan.approve", row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.get("/nutrition/plans", tags=["plans"])
def plans(patient_id: UUID, user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    q = select(NutritionPlan).where(NutritionPlan.patient_id == patient_id)
    if user.role == "patient":
        q = q.where(NutritionPlan.status == "approved")
    from app.services.plan_visibility import visible_plan

    return {"items": [encoded(x) for x in db.scalars(q) if visible_plan(db, user, x)]}


@router.post("/treatments", status_code=201, tags=["treatments"])
def treatment(patient_id: UUID, body: TreatmentInput, user=AUTH, db: Session = DB):
    clinician(user)
    checked(db, user, patient_id)
    row = Treatment(patient_id=patient_id, clinician_id=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    audit(db, user, "treatment.record", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/treatments", tags=["treatments"])
def treatments(patient_id: UUID, user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    return {
        "items": [
            encoded(x)
            for x in db.scalars(select(Treatment).where(Treatment.patient_id == patient_id))
        ]
    }


@router.get("/treatments/{treatment_id}/comparison", tags=["treatments"])
def comparison(treatment_id: UUID, code: str, user=AUTH, db: Session = DB):
    t = db.get(Treatment, treatment_id)
    if not t:
        raise HTTPException(404, "Treatment not found")
    checked(db, user, t.patient_id)
    vals: dict[str, list[float]] = {"baseline": [], "active": [], "followup": []}
    for r in db.scalars(current_observations(t.patient_id).where(Observation.code == code)):
        key = (
            "baseline"
            if r.measured_at < t.started_at
            else "followup"
            if t.ended_at and r.measured_at > t.ended_at
            else "active"
        )
        vals[key].append(r.value)
    return {
        "periods": {
            k: {"n": len(v), "mean": sum(v) / len(v) if v else None} for k, v in vals.items()
        },
        "interpretation": "Descriptive comparison; concurrent changes and regression to the mean may confound outcomes",
    }


@router.get("/reports", tags=["reporting"])
@router.get("/recommendations", tags=["reporting"])
@router.get("/dashboards/client", tags=["reporting"])
def dashboard(patient_id: UUID, user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    return {
        "baseline": baseline(patient_id, 14, user, db),
        "glucose": metrics(glucose_rows(db, patient_id)),
        "plans": plans(patient_id, user, db),
        "mode": "descriptive",
        "recommendations": [],
        "notice": "Clinical decisions require qualified review. No emergency or insulin-dosing recommendations.",
    }


@router.get("/dashboards/clinician", tags=["reporting"])
def clinical_dashboard(user=AUTH, db: Session = DB):
    clinician(user)
    ids = list(
        db.scalars(
            select(Assignment.patient_id)
            .join(Patient)
            .where(Assignment.clinician_id == user.id, Patient.org_id == user.org_id)
        )
    )
    flags = list(
        db.scalars(
            select(Escalation).where(Escalation.patient_id.in_(ids), Escalation.status == "pending")
        )
    )
    return {
        "assigned_patients": len(ids),
        "review_queue": [encoded(x) for x in flags],
        "continuously_monitored": False,
    }


@router.get("/patients/{patient_id}/export", tags=["privacy"])
def export(patient_id: UUID, user=AUTH, db: Session = DB):
    p = checked(db, user, patient_id, False)
    from app.reporting.export import export_patient

    result = export_patient(db, p)
    # Preserve research record identities/provenance without presenting unapproved outputs as care.
    for name in [
        "predictions",
        "analyses",
        "research_runs",
        "research_hypotheses",
        "brain_formulations",
        "adaptive_meal_states",
        "adaptive_meal_updates",
        "individual_bayesian_beliefs",
        "individual_belief_updates",
        "research_recommendations",
        "prospective_meal_analyses",
        "individual_calibrations",
    ]:
        if name in result.get("records", {}):
            result["records"][name] = [
                {
                    **{
                        k: v
                        for k, v in r.items()
                        if k
                        not in {
                            "result",
                            "state",
                            "posterior",
                            "content",
                            "statement",
                            "evidence",
                            "hypothesis_ids",
                            "measured_response",
                        }
                    },
                    "output_status": "experimental_output_withheld_from_clinical_export",
                }
                for r in result["records"][name]
            ]
    from app.services.plan_visibility import research_plan

    result.get("records", {})["nutrition_plans"] = [
        r for r in result.get("records", {}).get("nutrition_plans", []) if not research_plan(r)
    ]
    if user.role == "patient":
        result.get("records", {})["nutrition_plans"] = [
            r
            for r in result.get("records", {}).get("nutrition_plans", [])
            if r.get("status") == "approved"
        ]
    audit(db, user, "patient.export", patient_id, patient_id)
    db.commit()
    return result


@router.post("/patients/{patient_id}/deletion-request", status_code=202, tags=["privacy"])
def deletion_request(patient_id: UUID, user=AUTH, db: Session = DB):
    checked(db, user, patient_id, False)
    row = Job(
        patient_id=patient_id,
        kind="deletion_review",
        status="awaiting_retention_review",
        result={"retention_days": get_settings().retention_days},
    )
    db.add(row)
    db.flush()
    audit(db, user, "deletion.request", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/jobs/{job_id}", tags=["jobs"])
def job_status(job_id: UUID, user=AUTH, db: Session = DB):
    row = db.get(Job, job_id)
    if not row:
        raise HTTPException(404, "Job not found")
    checked(db, user, row.patient_id, False)
    return encoded(row)


@router.post("/jobs/report", status_code=202, tags=["jobs"])
def report_job(patient_id: UUID, user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    row = Job(patient_id=patient_id, kind="descriptive_report")
    db.add(row)
    db.flush()
    audit(db, user, "job.create", row.id, patient_id)
    db.commit()
    from app.workers.tasks import generate_report

    try:
        generate_report.delay(str(row.id))
    except Exception:
        row.status = "dispatch_failed"
        db.commit()
        raise HTTPException(503, "Background queue unavailable") from None
    return encoded(row)


@router.post("/uploads", status_code=201, tags=["uploads"])
async def upload(patient_id: UUID, file: UploadFile = File(...), user=AUTH, db: Session = DB):
    checked(db, user, patient_id)
    settings = get_settings()
    allowed = {
        "application/pdf": b"%PDF-",
        "image/jpeg": b"\xff\xd8\xff",
        "image/png": b"\x89PNG\r\n\x1a\n",
        "application/x-edf": b"0       ",
        "application/x-snirf": b"\x89HDF\r\n\x1a\n",
    }
    if file.content_type not in allowed:
        raise HTTPException(415, "PDF, JPEG, PNG, EDF or SNIRF required")
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, "Upload too large")
    if not data.startswith(allowed[file.content_type]):
        raise HTTPException(415, "File signature does not match type")
    from app.integrations.providers import object_store

    row = Upload(
        patient_id=patient_id,
        object_key=str(user.org_id) + "/" + str(patient_id) + "/" + __import__("uuid").uuid4().hex,
        content_type=file.content_type,
        sha256=hashlib.sha256(data).hexdigest(),
        size=len(data),
    )
    try:
        object_store().put(row.object_key, data, file.content_type)
    except Exception:
        raise HTTPException(503, "Encrypted object storage unavailable") from None
    db.add(row)
    db.flush()
    audit(db, user, "upload.quarantine", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/audit", tags=["audit"])
def audit_log(
    patient_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    user=AUTH,
    db: Session = DB,
):
    checked(db, user, patient_id, False)
    from app.models.entities import Audit

    return result_list(
        db,
        select(Audit)
        .where(Audit.org_id == user.org_id, Audit.patient_id == patient_id)
        .order_by(Audit.created_at),
        offset,
        limit,
    )
