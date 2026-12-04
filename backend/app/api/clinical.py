import csv
import io
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes import encoded, result_list
from app.authentication.security import access_patient, audit, clinician, current_user
from app.database.session import get_db
from app.glucose.processing import parse_time
from app.integrations.providers import NightscoutAdapter
from app.models.entities import (
    GlucoseReading,
    MedicalHistory,
    Medication,
    Observation,
    Outcome,
    Sensor,
    Treatment,
)
from app.repositories.observations import add_observation
from app.schemas.inputs import LabInput, ObservationInput, Strict

router = APIRouter()
DB = Depends(get_db)
AUTH = Depends(current_user)


class HistoryInput(Strict):
    code: str
    description: str
    onset_at: datetime
    source: str

    @field_validator("onset_at")
    @classmethod
    def aware(cls, v):
        if v.tzinfo is None:
            raise ValueError("Timezone offset required")
        return v


class MedicationInput(Strict):
    name: str
    category: Literal["medication", "supplement"]
    dose: float | None = Field(default=None, ge=0)
    unit: str | None = None
    started_at: datetime
    ended_at: datetime | None = None
    source: str

    @field_validator("started_at", "ended_at")
    @classmethod
    def aware(cls, v):
        if v is not None and v.tzinfo is None:
            raise ValueError("Timezone offset required")
        return v


@router.post("/medical-history", status_code=201, tags=["clinical records"])
def history(patient_id: UUID, body: HistoryInput, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id)
    row = MedicalHistory(
        patient_id=patient_id,
        **body.model_dump(),
        verified_by=user.id if user.role in {"clinician", "dietitian"} else None,
    )
    db.add(row)
    db.flush()
    audit(db, user, "history.record", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/medical-history", tags=["clinical records"])
def history_list(
    patient_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=AUTH,
    db: Session = DB,
):
    access_patient(db, user, patient_id)
    return result_list(
        db, select(MedicalHistory).where(MedicalHistory.patient_id == patient_id), offset, limit
    )


@router.post("/medications", status_code=201, tags=["clinical records"])
def medication(patient_id: UUID, body: MedicationInput, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id)
    if body.dose is not None and not body.unit:
        raise HTTPException(422, "Explicit dose unit required")
    row = Medication(
        patient_id=patient_id,
        **body.model_dump(),
        verified_by=user.id if user.role in {"clinician", "dietitian"} else None,
    )
    db.add(row)
    db.flush()
    audit(db, user, "medication.record", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/medications", tags=["clinical records"])
def medications(
    patient_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=AUTH,
    db: Session = DB,
):
    access_patient(db, user, patient_id)
    return result_list(
        db, select(Medication).where(Medication.patient_id == patient_id), offset, limit
    )


class WearableBatch(Strict):
    provider: Literal["healthkit", "health-connect", "garmin", "oura", "whoop", "generic"]
    observations: list[ObservationInput] = Field(min_length=1, max_length=1000)


CANONICAL = {
    "sleep_hours": "h",
    "sleep_fragmentation": "count",
    "steps": "count",
    "activity_minutes": "min",
    "resting_heart_rate": "bpm",
    "hrv_rmssd": "ms",
    "hrv_sdnn": "ms",
    "sleep_midpoint": "hour",
    "exercise_intensity": "MET",
}


@router.post("/wearables/ingest", status_code=201, tags=["wearables"])
def wearable_ingest(patient_id: UUID, body: WearableBatch, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id)
    count = 0
    for obs in body.observations:
        if obs.code not in CANONICAL or CANONICAL[obs.code] != obs.unit:
            raise HTTPException(422, "Explicit supported wearable code/unit pair required")
        if not obs.details.get("methodology"):
            raise HTTPException(422, "Measurement methodology required")
        if obs.value < 0:
            raise HTTPException(422, "Negative wearable measurement")
        # Cross-provider deduplication by upstream original ID is required for aggregator uploads.
        original = obs.provenance.get("original_measurement_id")
        if not original:
            raise HTTPException(
                422, "Original measurement ID required to prevent aggregator duplication"
            )
        import hashlib

        obs = obs.model_copy(
            update={
                "source": "wearable-original",
                "external_id": hashlib.sha256(str(original).encode()).hexdigest(),
                "provenance": {**obs.provenance, "provider": body.provider},
            }
        )
        _, created = add_observation(
            db,
            patient_id,
            "sleep"
            if obs.code.startswith("sleep")
            else "activity"
            if obs.code in {"steps", "activity_minutes", "exercise_intensity"}
            else "wearables",
            obs,
        )
        count += created
    audit(db, user, "wearable.ingest", body.provider, patient_id)
    db.commit()
    return {"imported": count, "duplicates": len(body.observations) - count}


class SensorInput(Strict):
    provider: str
    external_id: str
    started_at: datetime


@router.post("/glucose/sensors", status_code=201, tags=["glucose"])
def sensor(patient_id: UUID, body: SensorInput, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id)
    if body.started_at.tzinfo is None:
        raise HTTPException(422, "Offset required")
    row = Sensor(patient_id=patient_id, **body.model_dump())
    db.add(row)
    db.flush()
    audit(db, user, "sensor.record", row.id, patient_id)
    db.commit()
    return encoded(row)


class NightscoutInput(Strict):
    entries: list[dict] = Field(min_length=1, max_length=10000)
    authorization_reference: str = Field(min_length=1)


@router.post("/glucose/import/nightscout", tags=["glucose"])
def nightscout(patient_id: UUID, body: NightscoutInput, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id)
    count = 0
    for at, val in NightscoutAdapter().parse(body.entries):
        if not 1.5 <= val <= 35:
            raise HTTPException(422, "Implausible glucose")
        obs = ObservationInput(
            code="glucose",
            value=val,
            unit="mmol/L",
            measured_at=at,
            source="nightscout",
            quality="measured",
            provenance={"authorization_reference": body.authorization_reference},
        )
        row, created = add_observation(db, patient_id, "glucose", obs)
        if created:
            db.add(GlucoseReading(observation_id=row.id))
            count += 1
    audit(db, user, "nightscout.import", patient_id, patient_id)
    db.commit()
    return {"imported": count}


class LabCSV(Strict):
    content: str = Field(max_length=8_000_000)
    timezone: str = "UTC"
    source: str
    methodology: str


@router.post("/biomarkers/import/csv", tags=["biomarkers"])
def lab_csv(patient_id: UUID, body: LabCSV, user=AUTH, db: Session = DB):
    clinician(user)
    access_patient(db, user, patient_id)
    from app.api.routes import labs_import

    items = []
    reader = csv.DictReader(io.StringIO(body.content))
    if not {"code", "value", "unit", "timestamp", "fasting", "specimen_id"} <= set(
        reader.fieldnames or []
    ):
        raise HTTPException(
            422, "Laboratory CSV requires code,value,unit,timestamp,fasting,specimen_id columns"
        )
    for r in reader:
        if r["fasting"].strip().lower() not in {"true", "false"}:
            raise HTTPException(422, "Fasting status must be explicitly true or false")
        items.append(
            LabInput(
                code=r["code"],
                value=float(r["value"]),
                unit=r["unit"],
                measured_at=parse_time(r["timestamp"], body.timezone),
                timezone=body.timezone,
                source=body.source,
                quality="measured",
                provenance={"format": "lab-csv-v1"},
                fasting=r["fasting"].strip().lower() == "true",
                specimen_id=r["specimen_id"],
                methodology=body.methodology,
            )
        )
    return labs_import(patient_id, items, user, db)


class OutcomeInput(Strict):
    treatment_id: UUID
    observation_id: UUID
    period: Literal["baseline", "active", "followup"]


@router.post("/treatments/outcomes", status_code=201, tags=["treatments"])
def outcome(patient_id: UUID, body: OutcomeInput, user=AUTH, db: Session = DB):
    clinician(user)
    access_patient(db, user, patient_id)
    t = db.get(Treatment, body.treatment_id)
    obs = db.get(Observation, body.observation_id)
    if not t or not obs or t.patient_id != patient_id or obs.patient_id != patient_id:
        raise HTTPException(404, "Linked record not found")
    row = Outcome(patient_id=patient_id, **body.model_dump())
    db.add(row)
    db.flush()
    audit(db, user, "outcome.record", row.id, patient_id)
    db.commit()
    return encoded(row)


class ErasureApproval(Strict):
    retention_review_reference: str = Field(min_length=10)
    legal_basis_for_minimal_audit: str = Field(min_length=10)
    backup_tombstone_recorded: bool


@router.post("/jobs/{job_id}/approve-erasure", tags=["privacy"])
def approve_erasure(job_id: UUID, body: ErasureApproval, user=AUTH, db: Session = DB):
    from app.models.entities import Job
    from app.services.privacy import erase_patient

    if user.role != "admin":
        raise HTTPException(403, "Privacy administrator required")
    job = db.get(Job, job_id)
    if not job or job.kind != "deletion_review":
        raise HTTPException(404, "Deletion request not found")
    patient = access_patient(db, user, job.patient_id, False)
    if not body.backup_tombstone_recorded:
        raise HTTPException(422, "Record restore-exclusion tombstone before erasure")
    try:
        erase_patient(db, patient)
    except Exception:
        db.rollback()
        raise HTTPException(503, "Erasure failed; retry after resolving storage access") from None
    job.status = "completed"
    job.result = {
        "retention_review_reference": body.retention_review_reference,
        "legal_basis": body.legal_basis_for_minimal_audit,
        "health_records_erased": True,
    }
    audit(db, user, "patient.erased", patient.id, patient.id)
    db.commit()
    return encoded(job)


@router.get("/uploads/{upload_id}/download", tags=["privacy"])
def download_document(upload_id: UUID, user=AUTH, db: Session = DB):
    from fastapi.responses import Response

    from app.integrations.providers import object_store
    from app.models.entities import Upload

    row = db.get(Upload, upload_id)
    if not row:
        raise HTTPException(404, "Document not found")
    access_patient(db, user, row.patient_id)
    if row.status != "clean":
        raise HTTPException(
            409,
            "Document is quarantined until an available malware scanner confirms a clean result",
        )
    try:
        data = object_store().get(row.object_key)
    except Exception:
        raise HTTPException(503, "Encrypted document unavailable") from None
    audit(db, user, "document.export", row.id, row.patient_id)
    db.commit()
    return Response(
        data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{row.id}.bin"',
            "X-Content-Type-Options": "nosniff",
        },
    )
