from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.routes import encoded
from app.authentication.security import access_patient, audit, clinician, current_user
from app.database.session import get_db, utcnow
from app.models.entities import (
    ActionToken,
    Assignment,
    Organization,
    Patient,
    SessionToken,
    User,
)
from app.operations.audit import checkpoint, verify
from app.operations.models import Appointment, CareReferral, CareSite, Invoice
from app.product.routes import owned
from app.schemas.inputs import Strict

router = APIRouter(prefix="/operations", tags=["care operations"])
DB = Depends(get_db)
AUTH = Depends(current_user)


class AppointmentInput(Strict):
    kind: Literal["bloodwork", "CGM", "microbiome", "consultation", "rTMS", "neurophysiology"]
    preferred_at: datetime
    timezone: str
    order_id: UUID | None = None
    note: str = Field(default="", max_length=1000)

    @field_validator("preferred_at")
    @classmethod
    def aware(cls, value):
        if not value.tzinfo:
            raise ValueError("Timestamp offset required")
        return value

    @field_validator("timezone")
    @classmethod
    def zone(cls, value):
        ZoneInfo(value)
        return value


class AppointmentUpdate(Strict):
    status: Literal["confirmed", "declined", "cancelled", "completed"]
    expected_version: int = Field(ge=1)
    confirmed_at: datetime | None = None

    @field_validator("confirmed_at")
    @classmethod
    def aware(cls, value):
        if value and not value.tzinfo:
            raise ValueError("Timestamp offset required")
        return value


@router.get("/patients/{patient_id}/appointments")
def appointments(patient_id: UUID, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id, False)
    return {
        "items": [
            encoded(r)
            for r in db.scalars(
                select(Appointment)
                .where(Appointment.patient_id == patient_id)
                .order_by(Appointment.preferred_at)
            )
        ]
    }


@router.post("/patients/{patient_id}/appointments", status_code=201)
def request_appointment(patient_id: UUID, body: AppointmentInput, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id)
    if body.order_id:
        from app.product.models import DiagnosticOrder

        order = owned(db, user, DiagnosticOrder, body.order_id)
        if order.patient_id != patient_id:
            raise HTTPException(404, "Order not found")
    row = Appointment(patient_id=patient_id, **body.model_dump())
    db.add(row)
    db.flush()
    audit(db, user, "appointment.request", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.patch("/appointments/{appointment_id}")
def update_appointment(appointment_id: UUID, body: AppointmentUpdate, user=AUTH, db: Session = DB):
    row = db.scalar(select(Appointment).where(Appointment.id == appointment_id).with_for_update())
    if not row:
        raise HTTPException(404, "Appointment not found")
    access_patient(db, user, row.patient_id, False)
    if body.status != "cancelled":
        clinician(user)
    if row.version != body.expected_version or row.status in {"cancelled", "declined", "completed"}:
        raise HTTPException(409, "Appointment changed or closed")
    if body.status == "completed" and row.status != "confirmed":
        raise HTTPException(409, "Confirm the appointment before completion")
    if body.status == "confirmed" and not body.confirmed_at:
        raise HTTPException(422, "Confirmed date/time required")
    row.status = body.status
    row.version += 1
    if body.status == "confirmed":
        row.confirmed_at = body.confirmed_at
        row.clinician_id = user.id
    audit(db, user, "appointment." + body.status, row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.get("/patients/{patient_id}/invoices")
def invoices(patient_id: UUID, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id, False)
    return {
        "items": [
            encoded(r)
            for r in db.scalars(
                select(Invoice)
                .where(Invoice.patient_id == patient_id)
                .order_by(Invoice.created_at.desc())
            )
        ],
        "notice": "Sandbox statements; not legally issued tax invoices",
    }


@router.post("/audit/checkpoint", status_code=201)
def create_checkpoint(user=AUTH, db: Session = DB):
    if user.role not in {"admin", "clinician", "dietitian"}:
        raise HTTPException(403, "Clinical operations role required")
    audit(db, user, "audit.checkpoint", user.org_id)
    db.flush()
    row = checkpoint(db, user)
    db.commit()
    return encoded(row)


@router.get("/audit/verify")
def verify_checkpoint(user=AUTH, db: Session = DB):
    if user.role not in {"admin", "clinician", "dietitian"}:
        raise HTTPException(403, "Clinical operations role required")
    return verify(db, user.org_id)


class RetentionInput(Strict):
    execute: bool = False
    review_reference: str = Field(min_length=10, max_length=2000)


@router.post("/retention")
def retention(body: RetentionInput, user=AUTH, db: Session = DB):
    if user.role != "admin":
        raise HTTPException(403, "Privacy administrator required")
    # Clinical retention needs explicit erasure review, never a blanket automatic purge.
    user_ids = select(User.id).where(User.org_id == user.org_id)
    expired = list(
        db.scalars(
            select(ActionToken.id).where(
                ActionToken.user_id.in_(user_ids), ActionToken.expires_at < utcnow()
            )
        )
    )
    revoked = list(
        db.scalars(
            select(SessionToken.id).where(
                SessionToken.user_id.in_(user_ids), SessionToken.expires_at < utcnow()
            )
        )
    )
    if body.execute:
        db.execute(delete(ActionToken).where(ActionToken.id.in_(expired)))
        # Access JWTs referencing expired sessions cannot authenticate; safe to remove.
        db.execute(delete(SessionToken).where(SessionToken.id.in_(revoked)))
        audit(db, user, "retention.expired_auth_tokens", user.org_id)
        db.commit()
    return {
        "executed": body.execute,
        "expired_action_tokens": len(expired),
        "expired_sessions": len(revoked),
        "health_records_deleted": 0,
        "clinical_retention": "Separate documented legal basis and reviewed erasure workflow required",
    }


@router.get("/care-directory")
def directory(user=AUTH, db: Session = DB):
    return {
        "items": [
            {"id": s.id, "name": s.name}
            for s in db.scalars(
                select(CareSite).where(CareSite.active.is_(True), CareSite.org_id != user.org_id)
            )
        ]
    }


class ReferralInput(Strict):
    site_id: UUID
    consent_reference: str = Field(min_length=20, max_length=1000)
    consent_to_transfer: Literal[True]


@router.post("/patients/{patient_id}/referrals", status_code=201)
def referral(patient_id: UUID, body: ReferralInput, user=AUTH, db: Session = DB):
    patient = access_patient(db, user, patient_id)
    if patient.user_id != user.id:
        raise HTTPException(403, "Patient confirmation required")
    org = db.get(Organization, patient.org_id)
    site = db.get(CareSite, body.site_id)
    if not site or not site.active or site.org_id == patient.org_id:
        raise HTTPException(404, "Available receiving service not found")
    # Moving an established clinical practice relationship needs a separate review.
    if not org or not org.name.startswith(("SYNTHETIC external", "External personal")):
        raise HTTPException(
            409, "Existing clinical-service transfer needs an independent records review"
        )
    if db.scalar(
        select(CareReferral).where(
            CareReferral.patient_id == patient_id, CareReferral.status == "requested"
        )
    ):
        raise HTTPException(409, "A referral is already awaiting review")
    row = CareReferral(
        patient_id=patient_id,
        site_id=site.id,
        source_org_id=patient.org_id,
        consent_reference=body.consent_reference,
    )
    db.add(row)
    db.flush()
    audit(db, user, "care.referral_requested", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/referrals")
def referrals(user=AUTH, db: Session = DB):
    if user.role in {"clinician", "dietitian"}:
        q = select(CareReferral).join(CareSite).where(CareSite.org_id == user.org_id)
    else:
        q = select(CareReferral).where(
            CareReferral.patient_id.in_(select(Patient.id).where(Patient.user_id == user.id))
        )
    return {"items": [encoded(r) for r in db.scalars(q)]}


@router.post("/referrals/{referral_id}/accept")
def accept_referral(referral_id: UUID, user=AUTH, db: Session = DB):
    clinician(user)
    row = db.scalar(select(CareReferral).where(CareReferral.id == referral_id).with_for_update())
    site = db.get(CareSite, row.site_id) if row else None
    if not row or not site or not site.active or site.org_id != user.org_id:
        raise HTTPException(404, "Referral not found")
    patient = db.scalar(select(Patient).where(Patient.id == row.patient_id).with_for_update())
    if (
        not patient
        or row.status != "requested"
        or patient.org_id != row.source_org_id
        or patient.deleted_at
    ):
        raise HTTPException(409, "Referral changed or patient unavailable")
    from app.brain_health.learning import invalidate_patient_learning

    invalidate_patient_learning(db, patient.id)
    old_user = db.get(User, patient.user_id)
    if not old_user or old_user.org_id != patient.org_id:
        raise HTTPException(409, "Account transfer needs review")
    patient.org_id = user.org_id
    old_user.org_id = user.org_id
    from app.models.entities import Consent

    db.add(
        Consent(
            patient_id=patient.id,
            actor_id=user.id,
            kind="research",
            granted=False,
            version="care-transfer-reconsent-required",
        )
    )
    row.status = "accepted"
    row.accepted_by = user.id
    db.add(Assignment(patient_id=patient.id, clinician_id=user.id))
    audit(db, user, "care.referral_accepted", row.id, patient.id)
    db.commit()
    return {
        "status": "accepted",
        "patient_id": patient.id,
        "notice": "Patient-authorized record transfer; no automatic research or treatment authorization",
    }


@router.get("/patients/{patient_id}/uploads")
def uploads(patient_id: UUID, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id, False)
    from app.models.entities import Upload

    return {
        "items": [
            {
                "id": r.id,
                "created_at": r.created_at,
                "content_type": r.content_type,
                "size": r.size,
                "status": r.status,
                "sha256": r.sha256,
            }
            for r in db.scalars(
                select(Upload)
                .where(Upload.patient_id == patient_id)
                .order_by(Upload.created_at.desc())
            )
        ]
    }


@router.post("/uploads/{upload_id}/scan")
def scan_upload(upload_id: UUID, user=AUTH, db: Session = DB):
    import hashlib

    from app.integrations import malware
    from app.integrations.providers import ProviderUnavailable, object_store
    from app.models.entities import Upload

    clinician(user)
    row = owned(db, user, Upload, upload_id)
    try:
        data = object_store().get(row.object_key)
        if hashlib.sha256(data).hexdigest() != row.sha256:
            raise ProviderUnavailable("Document integrity check failed")
        status = malware.scan(data)
    except Exception:
        raise HTTPException(
            503, "Scanner or object integrity verification unavailable; file remains quarantined"
        ) from None
    row.status = status
    audit(db, user, "document.scan." + status, row.id, row.patient_id)
    db.commit()
    return {
        "status": status,
        "scanner": "ClamAV INSTREAM",
        "clinical_interpretation_verified": False,
    }
