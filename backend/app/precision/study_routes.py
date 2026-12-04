"""Meal-start confirmations, study periods and the prospective-study research export.

Additive endpoints under `/api/v1/precision`. Server time is the only verified clock: client and
photo times are stored as self-reported. Records are append-only (corrections supersede).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any
from uuid import UUID

from app.authentication.security import audit, clinician
from app.core.config import get_settings
from app.database.session import utcnow
from app.glucose.processing import CONVENTION
from app.glucose.quality import QUALITY_VERSION
from app.models.entities import Meal, Patient
from app.precision import evidence, individual, service, timing
from app.precision.models import (
    ChallengeProtocol,
    MealChallenge,
    MealStartConfirmation,
    StudyPeriod,
)
from app.precision.routes import (
    AUTH,
    DB,
    _quality_inputs,
    encoded,
    memory_entries,
    patient_access,
    plain_result,
)
from app.precision.schemas import (
    MealStartCorrection,
    MealStartInput,
    MealStartLink,
    StudyPeriodInput,
    SupervisedStartInput,
)
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

router = APIRouter(prefix="/precision", tags=["precision nutrition"])
EXPORT_VERSION = "prospective-export-v1"
EXPORT_ROLES = {"admin", "researcher"}
NUTRIENTS = ("energy", "carbohydrate", "sugar", "fat", "protein", "fiber")


# --- meal-start confirmations ------------------------------------------------------------------


def _view(row: MealStartConfirmation) -> dict[str, Any]:
    return {**encoded(row), "verification": timing.classify(row)}


def _owned(db, model, row_id, patient_id, label):
    if row_id is None:
        return None
    row = db.get(model, row_id)
    if not row or row.patient_id != patient_id:
        raise HTTPException(404, f"{label} not found for this patient")
    return row


def _reject_bad_times(now, *times):
    problems = timing.validate_client_times(now, *times)
    if problems:
        raise HTTPException(422, "; ".join(problems))


def _active_row(db, confirmation_id, user) -> MealStartConfirmation:
    row = db.get(MealStartConfirmation, confirmation_id)
    if not row:
        raise HTTPException(404, "Confirmation not found")
    patient_access(db, user, row.patient_id)
    successor = db.scalar(
        select(MealStartConfirmation).where(MealStartConfirmation.supersedes_id == row.id)
    )
    if successor is not None:
        raise HTTPException(409, f"Confirmation was superseded by {successor.id}")
    return row


def _supersede(db, row, user, **changes) -> MealStartConfirmation:
    fields = {
        k: getattr(row, k)
        for k in (
            "patient_id",
            "server_received_at",
            "reported_start_at",
            "device_recorded_at",
            "capture_mode",
            "photo",
            "challenge_id",
            "meal_id",
            "supervised_start_at",
            "supervised_by",
            "supervised_recorded_at",
            "supervision_mode",
        )
    }
    new = MealStartConfirmation(**{**fields, **changes}, recorded_by=user.id, supersedes_id=row.id)
    db.add(new)
    db.flush()
    return new


@router.post("/patients/{patient_id}/meal-starts", status_code=201)
@plain_result
def confirm_meal_start(patient_id: UUID, body: MealStartInput, user=AUTH, db: Session = DB):
    """Start-of-meal confirmation. The server receipt time is generated here."""
    patient_access(db, user, patient_id)
    now = utcnow()
    photo = body.photo.model_dump(mode="json") if body.photo else None
    _reject_bad_times(
        now, body.reported_start_at, body.device_recorded_at, body.photo and body.photo.captured_at
    )
    if body.capture_mode == "offline_queue" and body.reported_start_at is None:
        raise HTTPException(422, "Offline confirmations need reported_start_at")
    _owned(db, MealChallenge, body.challenge_id, patient_id, "Challenge")
    _owned(db, Meal, body.meal_id, patient_id, "Meal")
    row = MealStartConfirmation(
        patient_id=patient_id,
        server_received_at=now,
        reported_start_at=body.reported_start_at or now,
        device_recorded_at=body.device_recorded_at,
        capture_mode=body.capture_mode,
        photo=photo,
        challenge_id=body.challenge_id,
        meal_id=body.meal_id,
        recorded_by=user.id,
    )
    db.add(row)
    db.flush()
    audit(db, user, "meal_start.confirm", row.id, patient_id)
    db.commit()
    return _view(row)


@router.post("/patients/{patient_id}/meal-starts/supervised", status_code=201)
@plain_result
def supervised_meal_start(
    patient_id: UUID, body: SupervisedStartInput, user=AUTH, db: Session = DB
):
    """Staff-observed start (in person or video call), recorded by an assigned clinician."""
    clinician(user)
    patient_access(db, user, patient_id)
    now = utcnow()
    _reject_bad_times(now, body.observed_start_at)
    _owned(db, MealChallenge, body.challenge_id, patient_id, "Challenge")
    _owned(db, Meal, body.meal_id, patient_id, "Meal")
    supervision = {
        "supervised_start_at": body.observed_start_at,
        "supervised_by": user.id,
        "supervised_recorded_at": now,
        "supervision_mode": body.mode,
    }
    if body.confirmation_id:
        base = _active_row(db, body.confirmation_id, user)
        if base.patient_id != patient_id:
            raise HTTPException(404, "Confirmation not found for this patient")
        links = {
            k: v for k, v in (("challenge_id", body.challenge_id), ("meal_id", body.meal_id)) if v
        }
        row = _supersede(db, base, user, **supervision, **links)
    else:
        row = MealStartConfirmation(
            patient_id=patient_id,
            server_received_at=now,
            reported_start_at=body.observed_start_at,
            capture_mode="supervised_only",
            challenge_id=body.challenge_id,
            meal_id=body.meal_id,
            recorded_by=user.id,
            **supervision,
        )
        db.add(row)
        db.flush()
    audit(db, user, "meal_start.supervise", row.id, patient_id)
    db.commit()
    return _view(row)


@router.post("/meal-starts/{confirmation_id}/link")
@plain_result
def link_meal_start(confirmation_id: UUID, body: MealStartLink, user=AUTH, db: Session = DB):
    row = _active_row(db, confirmation_id, user)
    _owned(db, Meal, body.meal_id, row.patient_id, "Meal")
    new = _supersede(db, row, user, meal_id=body.meal_id)
    audit(db, user, "meal_start.link", new.id, row.patient_id)
    db.commit()
    return _view(new)


@router.post("/meal-starts/{confirmation_id}/corrections", status_code=201)
@plain_result
def correct_meal_start(
    confirmation_id: UUID, body: MealStartCorrection, user=AUTH, db: Session = DB
):
    """Correct a self-reported start. The server receipt and any supervised time are kept."""
    row = _active_row(db, confirmation_id, user)
    _reject_bad_times(utcnow(), body.reported_start_at)
    new = _supersede(
        db, row, user, reported_start_at=body.reported_start_at, correction_reason=body.reason
    )
    audit(db, user, "meal_start.correct", new.id, row.patient_id)
    db.commit()
    return {**_view(new), "corrected_from": row.reported_start_at.isoformat()}


@router.get("/patients/{patient_id}/meal-starts")
@plain_result
def list_meal_starts(patient_id: UUID, user=AUTH, db: Session = DB):
    patient_access(db, user, patient_id)
    rows = list(
        db.scalars(
            select(MealStartConfirmation)
            .where(MealStartConfirmation.patient_id == patient_id)
            .order_by(MealStartConfirmation.server_received_at)
        )
    )
    active = timing.active_confirmations(rows)
    audit(db, user, "meal_start.read", patient_id, patient_id)
    db.commit()
    return {
        "version": timing.TIMING_VERSION,
        "items": [_view(r) for r in active],
        "superseded_count": len(rows) - len(active),
        "definitions": timing.DEFINITIONS,
    }


@router.get("/patients/{patient_id}/meal-timing")
@plain_result
def meal_timing(patient_id: UUID, user=AUTH, db: Session = DB):
    """Timing provenance of every active meal: verified, self-reported or meal log only."""
    patient_access(db, user, patient_id)
    _, meals, _, _ = memory_entries(db, patient_id)
    by_meal = service.timing_for_meals(db, patient_id, meals)
    counts: dict[str, int] = {}
    for t in by_meal.values():
        counts[t["class"]] = counts.get(t["class"], 0) + 1
    audit(db, user, "meal_timing.read", patient_id, patient_id)
    db.commit()
    return {
        "version": timing.TIMING_VERSION,
        "meals": [
            {"meal_id": str(m.id), "stated_at": m.consumed_at.isoformat(), **by_meal[str(m.id)]}
            for m in meals
        ],
        "class_counts": counts,
        "definitions": timing.DEFINITIONS,
        "notice": "Meal times are never changed automatically. Discrepancies are for review.",
    }


# --- study periods ---------------------------------------------------------------------------


@router.post("/patients/{patient_id}/study-periods", status_code=201)
@plain_result
def create_study_period(patient_id: UUID, body: StudyPeriodInput, user=AUTH, db: Session = DB):
    clinician(user)
    patient = patient_access(db, user, patient_id)
    cfg = get_settings()
    if not patient.synthetic and not (cfg.pilot_activation and cfg.pilot_review_reference):
        raise HTTPException(
            403, "Non-synthetic study enrollment requires independent pilot activation"
        )
    if not service.has_research_consent(db, patient_id):
        raise HTTPException(403, "Study enrolment requires patient research consent")
    if body.ends_at <= body.starts_at:
        raise HTTPException(422, "ends_at must be after starts_at")
    if body.supersedes_id:
        _owned(db, StudyPeriod, body.supersedes_id, patient_id, "Study period")
    current = [
        p for p in _active_periods(db, patient_id, body.study_key) if p.id != body.supersedes_id
    ]
    for p in current:
        if p.starts_at < body.ends_at and body.starts_at < p.ends_at:
            raise HTTPException(409, f"Overlaps the {p.phase} period {p.id}")
    row = StudyPeriod(
        patient_id=patient_id, recorded_by=user.id, **body.model_dump(exclude_none=False)
    )
    db.add(row)
    db.flush()
    audit(db, user, "study_period.record", row.id, patient_id)
    db.commit()
    return encoded(row)


def _active_periods(db, patient_id, study_key=None) -> list[StudyPeriod]:
    q = select(StudyPeriod).where(StudyPeriod.patient_id == patient_id)
    if study_key:
        q = q.where(StudyPeriod.study_key == study_key)
    rows = list(db.scalars(q))
    superseded = {r.supersedes_id for r in rows if r.supersedes_id}
    return sorted((r for r in rows if r.id not in superseded), key=lambda r: r.starts_at)


@router.get("/patients/{patient_id}/study-periods")
@plain_result
def list_study_periods(patient_id: UUID, user=AUTH, db: Session = DB):
    patient_access(db, user, patient_id)
    out = [encoded(p) for p in _active_periods(db, patient_id)]
    audit(db, user, "study_period.read", patient_id, patient_id)
    db.commit()
    return {"items": out}


# --- research export ---------------------------------------------------------------------------


def _pseudonym(study_key: str, patient_id) -> str:
    key = get_settings().secret_key.encode()
    msg = f"{study_key}:{patient_id}".encode()
    return "P-" + hmac.new(key, msg, hashlib.sha256).hexdigest()[:16]


def _phase(periods, at) -> str | None:
    for p in periods:
        if p.starts_at <= at < p.ends_at:
            return p.phase
    return None


def _participant(db, patient_id, study_key, periods, include_glucose) -> dict[str, Any]:
    origin = periods[0].starts_at
    end = max(p.ends_at for p in periods)

    def rel(t) -> float:
        return timing.minutes(t - origin)

    readings, meals, records, _ = memory_entries(db, patient_id)
    providers, sensors = _quality_inputs(db, patient_id)
    quality = {
        q["meal_id"]: q for q in individual.meal_quality(readings, records, providers, sensors)
    }
    timings = service.timing_for_meals(db, patient_id, meals)
    challenges = {
        c.meal_id: c
        for c in db.scalars(select(MealChallenge).where(MealChallenge.patient_id == patient_id))
        if c.meal_id
    }
    groups: dict[str, list[float]] = {}
    for _, r in records:
        if r.status == "ok" and r.iauc_positive is not None:
            groups.setdefault(r.fingerprint, []).append(r.iauc_positive)
    rows = []
    for meal, record in records:
        if not origin <= meal.consumed_at < end:
            continue
        q, t = quality[str(meal.id)], timings[str(meal.id)]
        challenge = challenges.get(meal.id)
        protocol = db.get(ChallengeProtocol, challenge.protocol_id) if challenge else None
        nutrients = record.composition.get("nutrients")
        rows.append(
            {
                "meal_ref": hashlib.sha256(f"{study_key}:{meal.id}".encode()).hexdigest()[:12],
                "phase": _phase(periods, meal.consumed_at),
                "minutes_from_enrolment": rel(meal.consumed_at),
                "structured": challenge is not None,
                "challenge_protocol_key": protocol.key if protocol else None,
                "challenge_status": challenge.status if challenge else None,
                "nutrients": {n: individual._nutrient(nutrients, n) for n in NUTRIENTS},
                "fingerprint": record.fingerprint,
                "response_status": record.status,
                "iauc_positive": record.iauc_positive,
                "baseline_glucose": (record.response or {}).get("baseline"),
                "timestamp_confidence": q["timestamp"]["confidence"],
                "response_shape": q["timestamp"]["response_shape"],
                "contamination_flags": q["contamination_flags"],
                "usable_for_individual_learning": q["usable_for_individual_learning"],
                "exclusion_reasons": q["exclusion_reasons"],
                "timing_class": t["class"],
                "timing_verified": t["verified"],
                "timing_flags": t["flags"],
                "stated_minus_reference_minutes": t.get("meal_stated_minus_reference_minutes"),
                "observed_evidence_class": evidence.classify_observed(
                    groups.get(record.fingerprint, [])
                )["evidence_class"],
            }
        )
    out: dict[str, Any] = {
        "participant": _pseudonym(study_key, patient_id),
        "arm": next((p.arm for p in periods if p.arm), None),
        "calibration_preset": next((p.protocol_preset for p in periods if p.protocol_preset), None),
        "periods": [
            {"phase": p.phase, "start_minutes": rel(p.starts_at), "end_minutes": rel(p.ends_at)}
            for p in periods
        ],
        "calibration_meals": [r for r in rows if r["phase"] == "calibration"],
        "evaluation_meals": [r for r in rows if r["phase"] == "evaluation"],
        "other_meals": [r for r in rows if r["phase"] not in {"calibration", "evaluation"}],
        "glucose_reading_count": sum(origin <= t < end for t, _ in readings),
    }
    if include_glucose:
        out["glucose"] = [[rel(t), round(v, 3)] for t, v in readings if origin <= t < end]
    return out


@router.get("/research/studies/{study_key}/export")
@plain_result
def study_export(
    study_key: str,
    include_glucose: bool = Query(True),
    user=AUTH,
    db: Session = DB,
):
    """Pseudonymised measured data of consenting participants, split by study phase.

    Contains no predictions, names, contact details or absolute dates: times are minutes from
    each participant's first study period. Analysis code computes predictions from history only.
    """
    if user.role not in EXPORT_ROLES:
        raise HTTPException(403, "Research export requires an administrator or researcher role")
    patient_ids = {
        pid
        for pid in db.scalars(
            select(StudyPeriod.patient_id).where(StudyPeriod.study_key == study_key)
        )
    }
    participants, excluded = [], {"no_research_consent": 0, "other_organization": 0}
    for pid in sorted(patient_ids, key=str):
        patient = db.get(Patient, pid)
        if not patient or patient.org_id != user.org_id or patient.deleted_at is not None:
            excluded["other_organization"] += 1
            continue
        if not service.has_research_consent(db, pid):
            excluded["no_research_consent"] += 1
            continue
        periods = _active_periods(db, pid, study_key)
        if periods:
            participants.append(_participant(db, pid, study_key, periods, include_glucose))
    body = {
        "participants": participants,
        "excluded_participants": excluded,
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
    audit(db, user, "research.study_export", study_key)
    db.commit()
    return {
        "manifest": {
            "export_version": EXPORT_VERSION,
            "study_key": study_key,
            "generated_at": utcnow().isoformat(),
            "response_convention": CONVENTION,
            "quality_version": QUALITY_VERSION,
            "timing_version": timing.TIMING_VERSION,
            "evidence_version": evidence.EVIDENCE_VERSION,
            "n_participants": len(participants),
            "n_calibration_meals": sum(len(p["calibration_meals"]) for p in participants),
            "n_evaluation_meals": sum(len(p["evaluation_meals"]) for p in participants),
            "content_sha256": digest,
            "classification": "research_only_pseudonymised",
            "contains_predictions": False,
            "notice": "Pseudonymised, not anonymised: handle under the study's data-protection "
            "agreement. Pseudonyms depend on the deployment secret and the study key.",
            "time_origin": "each participant's first study period start",
        },
        **body,
    }
