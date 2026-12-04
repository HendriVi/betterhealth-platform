from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes import encoded
from app.authentication.security import access_patient, audit, clinician, current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.models.entities import Consent
from app.operations.models import PilotEnrollment, PilotProtocol, PilotVisit
from app.schemas.inputs import Strict

router = APIRouter(prefix="/pilot", tags=["controlled pilot operations"])
DB = Depends(get_db)
AUTH = Depends(current_user)


class ProtocolInput(Strict):
    name: str = Field(min_length=10, max_length=120)
    target_size: int = Field(default=40, ge=30, le=50)
    duration_weeks: Literal[12] = 12
    cgm_days: int | None = Field(default=None, ge=7, le=14)
    primary_outcome: Literal["function", "fatigue"] = "function"
    function_scale_definition: str = Field(min_length=20, max_length=1000)
    comparison: Literal["conventional_vs_measured_personalized"] = (
        "conventional_vs_measured_personalized"
    )
    design: Literal["observational_feasibility"] = "observational_feasibility"
    ablations: list[
        Literal["microbiome", "CGM", "HRV", "neurophysiology", "individual_calibration"]
    ] = Field(
        default=[
            "microbiome",
            "CGM",
            "HRV",
            "neurophysiology",
            "individual_calibration",
        ]
    )
    clinical_owner_reference: str = Field(min_length=10, max_length=1000)
    stop_rules: str = Field(min_length=20, max_length=2000)


class ReviewInput(Strict):
    reference: str = Field(min_length=15, max_length=1000)
    governance_review: str = Field(min_length=15, max_length=1000)
    operational_safety_review: str = Field(min_length=15, max_length=1000)


class EnrollmentInput(Strict):
    patient_id: UUID
    starts_at: datetime
    arm: Literal["conventional", "measured_personalized"]
    research: bool = False

    @field_validator("starts_at")
    @classmethod
    def aware(cls, v):
        if not v.tzinfo:
            raise ValueError("UTC offset required")
        return v


class VisitInput(Strict):
    week: int = Field(ge=0, le=12)
    measured_at: datetime
    timezone: str
    adherence_percent: float | None = Field(default=None, ge=0, le=100)
    fatigue: float | None = Field(default=None, ge=0, le=10)
    function: float | None = Field(default=None, ge=0, le=10)
    satisfaction: float | None = Field(default=None, ge=1, le=5)
    clinician_minutes: float | None = Field(default=None, ge=0, le=10080)
    diagnostic_cost_centimes: int | None = Field(default=None, ge=0)
    acquisition_cost_centimes: int | None = Field(default=None, ge=0)
    adverse_event_ids: list[UUID] = Field(default_factory=list, max_length=30)
    cointerventions: str = Field(default="", max_length=2000)
    missing_reason: str = Field(default="", max_length=500)
    supersedes_id: UUID | None = None

    @field_validator("measured_at")
    @classmethod
    def aware(cls, v):
        if not v.tzinfo:
            raise ValueError("UTC offset required")
        return v

    @field_validator("timezone")
    @classmethod
    def zone(cls, v):
        ZoneInfo(v)
        return v


def protocol(db, user, identifier):
    row = db.get(PilotProtocol, identifier)
    if not row or row.org_id != user.org_id:
        raise HTTPException(404, "Pilot not found")
    return row


def research_consent(db, pid):
    row = db.scalar(
        select(Consent)
        .where(Consent.patient_id == pid, Consent.kind == "research")
        .order_by(Consent.created_at.desc())
    )
    return bool(row and row.granted)


@router.post("/protocols", status_code=201)
def create_protocol(body: ProtocolInput, user=AUTH, db: Session = DB):
    clinician(user)
    row = PilotProtocol(
        org_id=user.org_id,
        owner_id=user.id,
        name=body.name,
        target_size=body.target_size,
        config=body.model_dump(),
    )
    db.add(row)
    db.flush()
    audit(db, user, "pilot.protocol_draft", row.id)
    db.commit()
    return encoded(row)


@router.get("/protocols")
def protocols(user=AUTH, db: Session = DB):
    clinician(user)
    return {
        "items": [
            encoded(r)
            for r in db.scalars(select(PilotProtocol).where(PilotProtocol.org_id == user.org_id))
        ]
    }


@router.post("/protocols/{protocol_id}/review")
def review_protocol(protocol_id: UUID, body: ReviewInput, user=AUTH, db: Session = DB):
    clinician(user)
    row = protocol(db, user, protocol_id)
    row.status = "reviewed"
    row.review = {**body.model_dump(), "reviewer_id": str(user.id)}
    audit(db, user, "pilot.protocol_review", row.id)
    db.commit()
    return encoded(row)


@router.post("/protocols/{protocol_id}/enroll", status_code=201)
def enroll(protocol_id: UUID, body: EnrollmentInput, user=AUTH, db: Session = DB):
    clinician(user)
    row = protocol(db, user, protocol_id)
    patient = access_patient(db, user, body.patient_id)
    if row.status != "reviewed":
        raise HTTPException(409, "Protocol review required")
    if not patient.synthetic and not get_settings().pilot_activation:
        raise HTTPException(503, "Independent pilot activation and governance review required")
    if body.research and not research_consent(db, patient.id):
        raise HTTPException(403, "Separate active research consent required")
    if db.scalar(
        select(PilotEnrollment).where(
            PilotEnrollment.protocol_id == row.id, PilotEnrollment.patient_id == patient.id
        )
    ):
        raise HTTPException(409, "Patient already enrolled")
    current = list(
        db.scalars(select(PilotEnrollment.id).where(PilotEnrollment.protocol_id == row.id))
    )
    if len(current) >= row.target_size:
        raise HTTPException(409, "Reviewed cohort capacity reached")
    entry = PilotEnrollment(
        patient_id=patient.id,
        protocol_id=row.id,
        starts_at=body.starts_at,
        arm=body.arm,
        research=body.research,
    )
    db.add(entry)
    db.flush()
    audit(db, user, "pilot.enroll", entry.id, patient.id)
    db.commit()
    return encoded(entry)


@router.get("/patients/{patient_id}/enrollments")
def enrollments(patient_id: UUID, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id, False)
    rows = list(db.scalars(select(PilotEnrollment).where(PilotEnrollment.patient_id == patient_id)))
    result = []
    for row in rows:
        p = db.get(PilotProtocol, row.protocol_id)
        visits = list(
            db.scalars(
                select(PilotVisit)
                .where(PilotVisit.enrollment_id == row.id)
                .order_by(PilotVisit.week, PilotVisit.revision)
            )
        )
        latest = {v.week: v for v in visits}
        result.append(
            {
                **encoded(row),
                "protocol": encoded(p),
                "visits": [encoded(v) for v in latest.values()],
                "schedule": [
                    {
                        "week": w,
                        "due_at": row.starts_at + timedelta(weeks=w),
                        "status": "recorded" if w in latest else "not_recorded",
                        "purpose": "baseline"
                        if w == 0
                        else "final_reassessment"
                        if w == 12
                        else "weekly_outcomes",
                    }
                    for w in range(13)
                ],
            }
        )
    return {"items": result}


@router.post("/enrollments/{enrollment_id}/visits", status_code=201)
def visit(enrollment_id: UUID, body: VisitInput, user=AUTH, db: Session = DB):
    row = db.scalar(
        select(PilotEnrollment).where(PilotEnrollment.id == enrollment_id).with_for_update()
    )
    if not row:
        raise HTTPException(404, "Enrollment not found")
    access_patient(db, user, row.patient_id)
    if row.status != "active":
        raise HTTPException(409, "Enrollment is not active")
    if user.role == "patient" and any(
        v is not None
        for v in [
            body.clinician_minutes,
            body.diagnostic_cost_centimes,
            body.acquisition_cost_centimes,
        ]
    ):
        raise HTTPException(403, "Operational costs and workload require staff entry")
    prior = db.scalar(
        select(PilotVisit)
        .where(PilotVisit.enrollment_id == row.id, PilotVisit.week == body.week)
        .order_by(PilotVisit.revision.desc())
    )
    if (prior and body.supersedes_id != prior.id) or (not prior and body.supersedes_id):
        raise HTTPException(409, "Explicit correction of latest weekly record required")
    # Do not silently relabel an observation from another period as a baseline/final response.
    target = row.starts_at + timedelta(weeks=body.week)
    if abs((body.measured_at - target).total_seconds()) > 7 * 86400:
        raise HTTPException(422, "Observation lies outside the declared weekly window")
    from app.product.models import DiaryEntry

    for identifier in body.adverse_event_ids:
        event = db.get(DiaryEntry, identifier)
        if not event or event.patient_id != row.patient_id or event.kind != "adverse_event":
            raise HTTPException(404, "Patient adverse-event record not found")
    details = body.model_dump(
        mode="json", exclude={"week", "measured_at", "timezone", "supersedes_id"}
    )
    if user.role == "patient" and prior:
        for key in ["clinician_minutes", "diagnostic_cost_centimes", "acquisition_cost_centimes"]:
            details[key] = prior.details.get(key)
    entry = PilotVisit(
        patient_id=row.patient_id,
        enrollment_id=row.id,
        week=body.week,
        revision=prior.revision + 1 if prior else 1,
        measured_at=body.measured_at,
        timezone=body.timezone,
        details=details,
        actor_id=user.id,
    )
    db.add(entry)
    db.flush()
    audit(db, user, "pilot.weekly_outcome", entry.id, row.patient_id)
    db.commit()
    return encoded(entry)


@router.post("/enrollments/{enrollment_id}/withdraw")
def withdraw(enrollment_id: UUID, user=AUTH, db: Session = DB):
    row = db.get(PilotEnrollment, enrollment_id)
    if not row:
        raise HTTPException(404, "Enrollment not found")
    access_patient(db, user, row.patient_id, False)
    row.status = "withdrawn"
    audit(db, user, "pilot.withdraw", row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.get("/protocols/{protocol_id}/summary")
def summary(protocol_id: UUID, research: bool = False, user=AUTH, db: Session = DB):
    clinician(user)
    p = protocol(db, user, protocol_id)
    eligible = []
    excluded = 0
    for e in db.scalars(select(PilotEnrollment).where(PilotEnrollment.protocol_id == p.id)):
        try:
            access_patient(db, user, e.patient_id)
        except HTTPException:
            continue
        if research and (
            not e.research or not research_consent(db, e.patient_id) or e.status != "active"
        ):
            excluded += 1
            continue
        visits = list(
            db.scalars(
                select(PilotVisit)
                .where(PilotVisit.enrollment_id == e.id)
                .order_by(PilotVisit.week, PilotVisit.revision)
            )
        )
        latest = {v.week: v for v in visits}
        eligible.append((e, latest))
    totals = {}
    for key in ["clinician_minutes", "diagnostic_cost_centimes", "acquisition_cost_centimes"]:
        values = [
            float(v.details[key])
            for _, rows in eligible
            for v in rows.values()
            if v.details.get(key) is not None
        ]
        totals[key] = sum(values) if values else None
    return {
        "enrolled_in_authorized_scope": len(eligible),
        "target_size": p.target_size,
        "research_only": research,
        "excluded_for_research_consent_or_withdrawal": excluded,
        "baseline_records": sum(0 in rows for _, rows in eligible),
        "final_records": sum(12 in rows for _, rows in eligible),
        "weekly_records": sum(len(rows) for _, rows in eligible),
        "adverse_event_references": sum(
            len(v.details.get("adverse_event_ids", []))
            for _, rows in eligible
            for v in rows.values()
        ),
        "recorded_totals": totals,
        "cost_missingness": {
            k: sum(v.details.get(k) is None for _, rows in eligible for v in rows.values())
            for k in totals
        },
        "efficacy_claim": False,
        "analysis_status": "Feasibility/descriptive only; prospective comparison needs locked protocol, valid outcome definitions and independent analysis",
        "ablations": [
            {
                "component": a,
                "status": "not_estimated",
                "reason": "Rights-cleared matched observations and independent prospective validation required",
            }
            for a in p.config["ablations"]
        ],
    }
