from datetime import datetime
from uuid import UUID

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes import encoded
from app.authentication.security import access_patient, audit, clinician, current_user
from app.brain_health.learning import (
    canonical_hash,
    drift,
    from_state,
    patient_meals,
    snapshot_frame,
    snapshot_members,
    state_dict,
)
from app.brain_health.models import (
    AdaptiveMealState,
    AdaptiveMealUpdate,
    BrainFormulation,
    DriftEvent,
    LearningCandidate,
    LearningMember,
    LearningSnapshot,
    ModelDeployment,
    NeuroRecording,
)
from app.brain_health.neuro import (
    VERSION,
    compare_recordings,
    eeg_features,
    erp_features,
    fnirs_features,
    hrv_features,
)
from app.brain_health.schemas import (
    CandidateInput,
    DeploymentInput,
    DriftInput,
    FormulationInput,
    MechanismInput,
    NeuroInput,
    ReviewInput,
    SnapshotInput,
    ValidationInput,
)
from app.database.session import get_db
from app.models.entities import Consent, Observation, Treatment, Upload
from app.research.models import ClinicalHypothesis
from app.research.routes import research_patient
from ml.adaptive.personalization import fit_population, population_prediction

router = APIRouter(tags=["brain health and controlled learning"])
DB = Depends(get_db)
AUTH = Depends(current_user)


def clinical_patient(db, user, pid):
    clinician(user)
    return access_patient(db, user, pid)


def tenant(db, user, model, identifier):
    clinician(user)
    row = db.get(model, identifier)
    if not row or row.org_id != user.org_id:
        raise HTTPException(404, "Resource not found")
    return row


@router.post("/brain-health/patients/{patient_id}/mechanisms", status_code=201)
def mechanism(patient_id: UUID, body: MechanismInput, user=AUTH, db: Session = DB):
    clinical_patient(db, user, patient_id)
    for oid in body.supporting_observation_ids + body.counterevidence_observation_ids:
        obs = db.get(Observation, oid)
        if not obs or obs.patient_id != patient_id:
            raise HTTPException(404, "Evidence not found")
    version = 1
    if body.supersedes_id:
        old = db.get(ClinicalHypothesis, body.supersedes_id)
        if not old or old.patient_id != patient_id:
            raise HTTPException(404, "Mechanism not found")
        version = old.version + 1
    record = ClinicalHypothesis(
        patient_id=patient_id,
        author_id=user.id,
        family=body.family,
        statement=body.statement,
        status=body.status,
        version=version,
        supersedes_id=body.supersedes_id,
        evidence=body.model_dump(
            mode="json", exclude={"statement", "family", "status", "supersedes_id"}
        ),
    )
    db.add(record)
    db.flush()
    audit(db, user, "brain.mechanism.record", record.id, patient_id)
    db.commit()
    return encoded(record)


@router.post("/brain-health/patients/{patient_id}/formulations", status_code=201)
def formulation(patient_id: UUID, body: FormulationInput, user=AUTH, db: Session = DB):
    clinical_patient(db, user, patient_id)
    for hid in body.hypothesis_ids:
        hypothesis = db.get(ClinicalHypothesis, hid)
        if not hypothesis or hypothesis.patient_id != patient_id:
            raise HTTPException(404, "Hypothesis not found")
    version = 1
    if body.supersedes_id:
        old = db.get(BrainFormulation, body.supersedes_id)
        if not old or old.patient_id != patient_id:
            raise HTTPException(404, "Formulation not found")
        version = old.version + 1
    record = BrainFormulation(
        patient_id=patient_id,
        author_id=user.id,
        version=version,
        **body.model_dump(mode="python", exclude={"hypothesis_ids"}),
        hypothesis_ids=[str(i) for i in body.hypothesis_ids],
    )
    db.add(record)
    db.flush()
    audit(db, user, "brain.formulation.record", record.id, patient_id)
    db.commit()
    return encoded(record)


@router.get("/brain-health/patients/{patient_id}/formulations")
def formulations(patient_id: UUID, user=AUTH, db: Session = DB):
    clinical_patient(db, user, patient_id)
    rows = list(
        db.scalars(select(BrainFormulation).where(BrainFormulation.patient_id == patient_id))
    )
    return {
        "items": [
            {
                **encoded(r),
                "hypotheses": [
                    encoded(db.get(ClinicalHypothesis, UUID(h))) for h in r.hypothesis_ids
                ],
            }
            for r in rows
        ],
        "notice": "Revisable competing explanations, not discovered causal networks or validated diagnoses",
    }


@router.post("/neurotechnology/patients/{patient_id}/recordings", status_code=201)
def neuro_record(patient_id: UUID, body: NeuroInput, user=AUTH, db: Session = DB):
    clinical_patient(db, user, patient_id)
    required_device = {"manufacturer", "model", "firmware", "methodology"}
    if (
        not required_device <= body.device.keys()
        or not {"id", "version", "conditions"} <= body.protocol.keys()
    ):
        raise HTTPException(422, "Standardized device and protocol provenance required")
    if body.raw_upload_id:
        upload = db.get(Upload, body.raw_upload_id)
        if not upload or upload.patient_id != patient_id:
            raise HTTPException(404, "Raw upload not found")
    size = (
        sum(len(c) for c in body.samples or [])
        + sum(len(c) for e in body.epochs or [] for c in e)
        + len(body.rr_ms or [])
    )
    if size > 500000:
        raise HTTPException(413, "Signal payload too large; use encrypted raw upload")
    features = dict(body.features)
    if body.samples is not None and body.modality in {"EEG", "qEEG"}:
        if not {"reference", "montage"} <= body.protocol.keys():
            raise HTTPException(422, "EEG reference and montage required")
        features = eeg_features(body.samples, body.sampling_hz or 0, body.unit, body.channel_names)
    elif body.epochs is not None and body.modality == "ERP":
        features = erp_features(
            body.epochs, body.sampling_hz or 0, body.tmin, body.unit, window=body.window
        )
    elif body.samples is not None and body.modality == "fNIRS":
        if not {"optode_geometry", "short_separation", "motion_processing"} <= body.protocol.keys():
            raise HTTPException(422, "fNIRS geometry and artifact processing provenance required")
        features = fnirs_features(body.samples, body.sampling_hz or 0, body.unit, body.chromophore)
    elif body.rr_ms is not None and body.modality == "HRV_biofeedback":
        if body.unit != "ms":
            raise HTTPException(422, "NN interval milliseconds required")
        features = hrv_features(body.rr_ms)
    elif any(v is not None for v in [body.samples, body.epochs, body.rr_ms]):
        raise HTTPException(422, "Signal format and modality mismatch")
    elif not features and not body.raw_upload_id:
        raise HTTPException(422, "Processed features or encrypted raw source required")
    if body.modality in {"rTMS", "TBS", "neurofeedback"}:
        try:
            tid = UUID(body.protocol["treatment_id"])
        except (ValueError, KeyError):
            raise HTTPException(
                422, "Link an existing clinician-directed treatment record"
            ) from None
        treatment = db.get(Treatment, tid)
        if not treatment or treatment.patient_id != patient_id:
            raise HTTPException(404, "Treatment not found")
    if (
        body.modality == "cognition"
        and not {"assessment_version", "practice_count", "completion_conditions"}
        <= body.protocol.keys()
    ):
        raise HTTPException(422, "Cognitive assessment/practice context required")
    record = NeuroRecording(
        patient_id=patient_id,
        **body.model_dump(
            include={
                "modality",
                "measured_at",
                "timezone",
                "device",
                "protocol",
                "quality",
                "provenance",
                "raw_upload_id",
            }
        ),
        features=features,
        processing_version=VERSION,
        validation_status="experimental",
    )
    record.provenance = {
        **record.provenance,
        "processing_input": {
            "unit": body.unit,
            "sampling_hz": body.sampling_hz,
            "channel_names": body.channel_names,
        },
    }
    db.add(record)
    db.flush()
    audit(db, user, "neuro.record", record.id, patient_id)
    db.commit()
    return encoded(record)


@router.get("/neurotechnology/patients/{patient_id}/recordings")
def neuro_records(
    patient_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=AUTH,
    db: Session = DB,
):
    clinical_patient(db, user, patient_id)
    return {
        "items": [
            encoded(r)
            for r in db.scalars(
                select(NeuroRecording)
                .where(NeuroRecording.patient_id == patient_id)
                .order_by(NeuroRecording.measured_at)
                .offset(offset)
                .limit(limit)
            )
        ]
    }


@router.get("/neurotechnology/compare")
def neuro_compare(first_id: UUID, second_id: UUID, user=AUTH, db: Session = DB):
    first = db.get(NeuroRecording, first_id)
    second = db.get(NeuroRecording, second_id)
    if not first or not second:
        raise HTTPException(404, "Recording not found")
    clinical_patient(db, user, first.patient_id)
    if first.patient_id != second.patient_id:
        raise HTTPException(404, "Recording not found")
    return compare_recordings(first, second)


@router.post("/neurotechnology/recordings/{recording_id}/review")
def review_neuro(recording_id: UUID, body: ReviewInput, user=AUTH, db: Session = DB):
    record = db.get(NeuroRecording, recording_id)
    if not record:
        raise HTTPException(404, "Recording not found")
    clinical_patient(db, user, record.patient_id)
    if record.quality.get("status") != "accepted":
        raise HTTPException(409, "Review measurement quality before releasing descriptive features")
    record.reviewed_by = user.id
    record.validation_status = "reviewed_measurement"
    record.provenance = {
        **record.provenance,
        "review_reference": body.review_reference,
        "validated_disease_biomarker": False,
    }
    audit(db, user, "neuro.measurement.review", record.id, record.patient_id)
    db.commit()
    return encoded(record)


@router.post("/learning/snapshots", status_code=201)
def learning_snapshot(body: SnapshotInput, user=AUTH, db: Session = DB):
    clinician(user)
    if len(set(body.patient_ids)) != len(body.patient_ids):
        raise HTTPException(422, "Duplicate patient membership")
    member_data = []
    for pid in body.patient_ids:
        research_patient(db, user, pid)
        consent = db.scalar(
            select(Consent)
            .where(Consent.patient_id == pid, Consent.kind == "research")
            .order_by(Consent.created_at.desc())
        )
        if not consent:
            raise HTTPException(403, "Research consent required")
        records, refs = patient_meals(db, pid)
        if len(records) < 5:
            raise HTTPException(
                409,
                "At least five eligible measured meal responses per consenting patient required",
            )
        member_data.append((pid, consent.id, refs))
    manifest = {
        "n_patients": len(member_data),
        "purpose": body.purpose,
        "permitted_use": body.permitted_use,
        "method": "consented-meal-response-v1",
    }
    snapshot = LearningSnapshot(
        org_id=user.org_id,
        actor_id=user.id,
        version=body.version,
        manifest=manifest,
        digest=canonical_hash([(p, c, r) for p, c, r in member_data]),
    )
    db.add(snapshot)
    db.flush()
    for pid, consent_id, refs in member_data:
        db.add(
            LearningMember(
                snapshot_id=snapshot.id,
                patient_id=pid,
                research_consent_id=consent_id,
                measurement_ids=refs,
            )
        )
    audit(db, user, "learning.snapshot.quarantine", snapshot.id)
    db.commit()
    return encoded(snapshot)


@router.post("/learning/candidates", status_code=201)
def candidate(body: CandidateInput, user=AUTH, db: Session = DB):
    snapshot = tenant(db, user, LearningSnapshot, body.snapshot_id)
    snapshot_members(db, user, snapshot)
    record = LearningCandidate(org_id=user.org_id, snapshot_id=snapshot.id, version=body.version)
    db.add(record)
    db.flush()
    audit(db, user, "learning.candidate.propose", record.id)
    db.commit()
    return encoded(record)


@router.post("/learning/candidates/{candidate_id}/train")
def train_candidate(candidate_id: UUID, user=AUTH, db: Session = DB):
    record = tenant(db, user, LearningCandidate, candidate_id)
    if record.status != "proposed":
        raise HTTPException(409, "Immutable candidate training already performed")
    snapshot = tenant(db, user, LearningSnapshot, record.snapshot_id)
    frame = snapshot_frame(db, user, snapshot)
    prior = fit_population(frame)
    record.model_state = state_dict(prior)
    record.artifact_hash = canonical_hash(record.model_state)
    record.status = "trained_research"
    audit(db, user, "learning.candidate.train", record.id)
    db.commit()
    return encoded(record)


@router.post("/learning/candidates/{candidate_id}/validate")
def validate_candidate(candidate_id: UUID, body: ValidationInput, user=AUTH, db: Session = DB):
    record = tenant(db, user, LearningCandidate, candidate_id)
    if record.status != "trained_research":
        raise HTTPException(409, "Candidate is not awaiting validation")
    train = tenant(db, user, LearningSnapshot, record.snapshot_id)
    source = snapshot_members(db, user, train)
    validation = tenant(db, user, LearningSnapshot, body.validation_snapshot_id)
    members = snapshot_members(db, user, validation)
    if {m.patient_id for m in source} & {m.patient_id for m in members}:
        raise HTTPException(409, "Patient leakage across training and validation snapshots")
    frame = snapshot_frame(db, user, validation)
    prior = from_state(record.model_state)
    mean, var = population_prediction(prior, frame)
    y = frame.iauc.to_numpy()
    mae = float(np.abs(y - np.maximum(mean, 0)).mean())
    coverage = float(np.mean(np.abs(y - mean) <= 1.96 * np.sqrt(var)))
    passed = bool(
        mae <= body.maximum_mae
        and coverage >= body.minimum_coverage
        and frame.subject_id.nunique() >= 5
    )
    record.evaluation = {
        "n_validation_patients": int(frame.subject_id.nunique()),
        "n_meals": len(frame),
        "mae": mae,
        "coverage95": coverage,
        "protocol_reference": body.protocol_reference,
        "passed": passed,
        "validation_snapshot_id": str(validation.id),
        "clinical_validity": False,
    }
    record.status = "validated_research" if passed else "rejected"
    audit(db, user, "learning.candidate.validate", record.id)
    db.commit()
    return encoded(record)


@router.post("/learning/candidates/{candidate_id}/approve")
def approve_candidate(candidate_id: UUID, body: ReviewInput, user=AUTH, db: Session = DB):
    record = tenant(db, user, LearningCandidate, candidate_id)
    snapshot_members(db, user, tenant(db, user, LearningSnapshot, record.snapshot_id))
    if record.status != "validated_research" or not record.evaluation.get("passed"):
        raise HTTPException(409, "Independent research validation gate not passed")
    record.approved_by = user.id
    record.review_reference = body.review_reference
    record.status = "approved_research"
    audit(db, user, "learning.candidate.approve_research", record.id)
    db.commit()
    return encoded(record)


@router.post("/learning/candidates/{candidate_id}/deploy")
def deploy_candidate(candidate_id: UUID, body: DeploymentInput, user=AUTH, db: Session = DB):
    record = tenant(db, user, LearningCandidate, candidate_id)
    snapshot_members(db, user, tenant(db, user, LearningSnapshot, record.snapshot_id))
    if (
        record.status != "approved_research"
        or canonical_hash(record.model_state) != record.artifact_hash
    ):
        raise HTTPException(409, "Approval/integrity gate closed")
    active = db.scalar(
        select(ModelDeployment)
        .where(
            ModelDeployment.org_id == user.org_id,
            ModelDeployment.slot == body.slot,
            ModelDeployment.active.is_(True),
        )
        .with_for_update()
    )
    previous = active.candidate_id if active else None
    if active:
        active.active = False
        db.flush()
    deploy = ModelDeployment(
        org_id=user.org_id,
        slot=body.slot,
        candidate_id=record.id,
        previous_id=previous,
        actor_id=user.id,
        mode=body.mode,
    )
    db.add(deploy)
    db.flush()
    audit(db, user, "learning.deploy.research_shadow", deploy.id)
    db.commit()
    return {"deployment": encoded(deploy), "clinical_activation": False}


@router.post("/learning/deployments/{deployment_id}/rollback")
def rollback(deployment_id: UUID, body: ReviewInput, user=AUTH, db: Session = DB):
    record = tenant(db, user, ModelDeployment, deployment_id)
    if not record.active or not record.previous_id:
        raise HTTPException(409, "No active previous version to restore")
    previous = tenant(db, user, LearningCandidate, record.previous_id)
    snapshot_members(db, user, tenant(db, user, LearningSnapshot, previous.snapshot_id))
    if (
        previous.status != "approved_research"
        or canonical_hash(previous.model_state) != previous.artifact_hash
    ):
        raise HTTPException(409, "Previous version no longer eligible")
    record.active = False
    db.flush()
    restored = ModelDeployment(
        org_id=user.org_id,
        slot=record.slot,
        candidate_id=previous.id,
        actor_id=user.id,
        mode="research_shadow",
    )
    db.add(restored)
    db.flush()
    audit(db, user, "learning.rollback", restored.id)
    db.commit()
    return encoded(restored)


@router.post("/learning/candidates/{candidate_id}/monitor")
def monitor(candidate_id: UUID, body: DriftInput, user=AUTH, db: Session = DB):
    record = tenant(db, user, LearningCandidate, candidate_id)
    result = drift(
        body.reference,
        body.recent,
        body.reference_method,
        body.recent_method,
        body.reference_unit,
        body.recent_unit,
    )
    event = DriftEvent(org_id=user.org_id, candidate_id=record.id, result=result)
    db.add(event)
    db.flush()
    audit(db, user, "learning.drift.check", event.id)
    db.commit()
    return result


@router.post("/adaptive/patients/{patient_id}/meal-model", status_code=201)
def create_meal_model(patient_id: UUID, candidate_id: UUID, user=AUTH, db: Session = DB):
    research_patient(db, user, patient_id)
    candidate = tenant(db, user, LearningCandidate, candidate_id)
    snapshot_members(db, user, tenant(db, user, LearningSnapshot, candidate.snapshot_id))
    if candidate.status != "approved_research":
        raise HTTPException(409, "Population model is not approved for research use")
    if str(patient_id) in candidate.model_state.get("patient_ids", []):
        raise HTTPException(
            409, "Patient contributed to population training; use a patient-excluded prior"
        )
    record = AdaptiveMealState(
        patient_id=patient_id,
        model_version=candidate.version,
        state={
            "offset_mean": 0.0,
            "offset_variance": candidate.model_state["between_variance"],
            "n_observed": 0,
            "last_meal_at": None,
        },
        provenance={
            "candidate_id": str(candidate.id),
            "artifact_hash": candidate.artifact_hash,
            "clinical_use": False,
        },
    )
    db.add(record)
    db.flush()
    audit(db, user, "adaptive.state.create", record.id, patient_id)
    db.commit()
    return encoded(record)


def checked_adaptive(db, user, state_id):
    record = db.scalar(
        select(AdaptiveMealState).where(AdaptiveMealState.id == state_id).with_for_update()
    )
    if not record:
        raise HTTPException(404, "Adaptive state not found")
    research_patient(db, user, record.patient_id)
    candidate = tenant(db, user, LearningCandidate, UUID(record.provenance["candidate_id"]))
    snapshot_members(db, user, tenant(db, user, LearningSnapshot, candidate.snapshot_id))
    if (
        candidate.status != "approved_research"
        or candidate.artifact_hash != record.provenance["artifact_hash"]
        or canonical_hash(candidate.model_state) != candidate.artifact_hash
    ):
        raise HTTPException(409, "Population consent, approval or integrity gate closed")
    return record, candidate


@router.post("/adaptive/meal-models/{state_id}/observe")
def observe_meal(state_id: UUID, meal_id: UUID, user=AUTH, db: Session = DB):
    record, candidate = checked_adaptive(db, user, state_id)
    old = db.scalar(
        select(AdaptiveMealUpdate).where(
            AdaptiveMealUpdate.state_id == record.id, AdaptiveMealUpdate.meal_id == meal_id
        )
    )
    if old:
        return {"duplicate": True, "state": record.state}
    meals, _ = patient_meals(db, record.patient_id)
    match = next((r for r in meals if r["meal_id"] == str(meal_id)), None)
    if match is None:
        raise HTTPException(409, "Confirmed clean measured meal response unavailable")
    if record.state["last_meal_at"] and match["measured_at"] <= record.state["last_meal_at"]:
        raise HTTPException(409, "Update must be chronological")
    import pandas as pd

    prior = from_state(candidate.model_state)
    mean, _ = population_prediction(prior, pd.DataFrame([match]))
    oldstate = record.state
    variance = 1 / (1 / oldstate["offset_variance"] + 1 / prior.noise_variance)
    offset = variance * (
        oldstate["offset_mean"] / oldstate["offset_variance"]
        + (match["iauc"] - mean[0]) / prior.noise_variance
    )
    record.state = {
        "offset_mean": float(offset),
        "offset_variance": float(variance),
        "n_observed": oldstate["n_observed"] + 1,
        "last_meal_at": match["measured_at"],
    }
    db.add(
        AdaptiveMealUpdate(
            state_id=record.id,
            meal_id=meal_id,
            measured_response={
                "iauc": match["iauc"],
                "unit": "mmol/L*min",
                "source": "measured_CGM",
                "clinical_use": False,
            },
        )
    )
    audit(db, user, "adaptive.state.observe", record.id, record.patient_id)
    db.commit()
    return {"duplicate": False, "state": record.state}


@router.post("/adaptive/meal-models/{state_id}/predict")
def predict_meal(state_id: UUID, meal_id: UUID, user=AUTH, db: Session = DB):
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    import pandas as pd

    from app.models.entities import Meal, MealItem
    from app.nutrition.composition import composition
    from app.repositories.observations import current_observations

    record, candidate = checked_adaptive(db, user, state_id)
    meal = db.get(Meal, meal_id)
    if not meal or meal.patient_id != record.patient_id:
        raise HTTPException(404, "Meal not found")
    if not meal.confirmed:
        return {"status": "abstained", "reason": "Meal unconfirmed", "clinical_use": False}
    if (
        record.state["last_meal_at"]
        and datetime.fromisoformat(record.state["last_meal_at"]) + timedelta(hours=2)
        > meal.consumed_at
    ):
        return {
            "status": "abstained",
            "reason": "A learned response overlaps prediction time",
            "clinical_use": False,
        }
    items = [
        (i.food_id, i.grams)
        for i in db.scalars(select(MealItem).where(MealItem.meal_id == meal.id))
    ]
    nutrients = composition(db, items)
    pre = list(
        db.scalars(
            current_observations(record.patient_id, "glucose").where(
                Observation.measured_at < meal.consumed_at,
                Observation.measured_at >= meal.consumed_at - timedelta(minutes=15),
            )
        )
    )
    if len(pre) < 2:
        return {
            "status": "abstained",
            "reason": "Insufficient premeal glucose",
            "clinical_use": False,
        }
    feature = {
        code: nutrients.get(code, {}).get("value", np.nan)
        for code in ["carbohydrate", "protein", "fat", "energy"]
    }
    feature.update(
        hour=meal.consumed_at.astimezone(ZoneInfo(meal.timezone)).hour
        + meal.consumed_at.astimezone(ZoneInfo(meal.timezone)).minute / 60,
        baseline_glucose=float(np.median([o.value for o in pre])),
    )
    prior = from_state(candidate.model_state)
    mean, var = population_prediction(prior, pd.DataFrame([feature]))
    estimate = max(0, float(mean[0] + record.state["offset_mean"]))
    sd = float(np.sqrt(var[0] - prior.between_variance + record.state["offset_variance"]))
    audit(db, user, "adaptive.state.predict", record.id, record.patient_id)
    db.commit()
    return {
        "status": "experimental_prediction",
        "clinical_use": False,
        "estimate": estimate,
        "interval95": [max(0, estimate - 1.96 * sd), estimate + 1.96 * sd],
        "unit": "mmol/L*min",
        "n_individual_responses": record.state["n_observed"],
        "model_version": record.model_version,
        "uncertainty": "Conditional Gaussian interval; empirical calibration and clinical validation remain required",
        "evidence": "Population prior plus chronological measured individual responses; no psychiatric treatment inference",
    }


@router.get("/frontend/patients/{patient_id}/workspace")
def frontend_workspace(patient_id: UUID, user=AUTH, db: Session = DB):
    from app.api.routes import baseline, plans, timeline
    from app.models.entities import Escalation, Onboarding, Treatment

    patient = access_patient(db, user, patient_id)
    clinician_view = user.role in {"clinician", "dietitian"}
    current = db.scalar(
        select(Onboarding)
        .where(Onboarding.patient_id == patient_id)
        .order_by(Onboarding.version.desc())
    )
    neuro = list(db.scalars(select(NeuroRecording).where(NeuroRecording.patient_id == patient_id)))
    hypotheses = (
        list(
            db.scalars(
                select(ClinicalHypothesis).where(ClinicalHypothesis.patient_id == patient_id)
            )
        )
        if clinician_view
        else []
    )
    return {
        "patient": {"id": str(patient.id), "label": patient.label, "synthetic": patient.synthetic},
        "onboarding": encoded(current) if current else None,
        "baseline": baseline(patient_id, 14, user, db),
        "plans": plans(patient_id, user, db),
        "timeline": timeline(patient_id, 0, 100, user, db),
        "neurophysiology": [
            encoded(r)
            for r in neuro
            if clinician_view or r.validation_status == "reviewed_measurement"
        ],
        "health_model": {
            "hypotheses": [encoded(r) for r in hypotheses],
            "mechanism_agnostic": True,
            "clinical_prediction_active": False,
        },
        "treatments": [
            encoded(r)
            for r in db.scalars(select(Treatment).where(Treatment.patient_id == patient_id))
        ],
        "safety_review_required": bool(
            db.scalar(
                select(Escalation.id)
                .where(Escalation.patient_id == patient_id, Escalation.status == "pending")
                .limit(1)
            )
        ),
        "safety_review_queue": [
            encoded(r)
            for r in db.scalars(
                select(Escalation).where(
                    Escalation.patient_id == patient_id, Escalation.status == "pending"
                )
            )
        ]
        if clinician_view
        else [],
        "indicators": {
            "research_separate": True,
            "monitoring": "not continuously monitored",
            "uncertainty": "Missing and experimental measurements are not clinical findings",
        },
    }
