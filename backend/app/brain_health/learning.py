"""Consent-bound collective learning; all deployment is research shadow only."""

import hashlib
import json
from dataclasses import asdict
from datetime import timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from fastapi import HTTPException
from scipy.stats import ks_2samp, wasserstein_distance
from sqlalchemy import select

from app.api.routes import active_meals
from app.brain_health.models import LearningMember
from app.glucose.processing import meal_response
from app.models.entities import Consent, MealItem, Patient
from app.nutrition.composition import composition
from app.repositories.observations import current_observations
from app.research.routes import research_patient
from ml.adaptive.personalization import (
    PopulationPrior,
)


def canonical_hash(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def snapshot_members(db, user, snapshot):
    members = list(
        db.scalars(select(LearningMember).where(LearningMember.snapshot_id == snapshot.id))
    )
    if len(members) != snapshot.manifest["n_patients"]:
        raise HTTPException(
            409, "Snapshot membership changed or patient erased; invalidate and retrain"
        )
    for member in members:
        patient = db.get(Patient, member.patient_id)
        if not patient or patient.deleted_at or patient.org_id != user.org_id:
            raise HTTPException(409, "Snapshot patient unavailable")
        research_patient(db, user, member.patient_id)
        consent = db.scalar(
            select(Consent)
            .where(Consent.patient_id == member.patient_id, Consent.kind == "research")
            .order_by(Consent.created_at.desc())
        )
        if not consent or not consent.granted or consent.id != member.research_consent_id:
            raise HTTPException(409, "Consent changed; snapshot/candidate cannot be used")
    return members


def patient_meals(db, pid, refs=None):
    selected = set(refs or [])
    meals = active_meals(db, pid)
    observed = list(db.scalars(current_observations(pid, "glucose")))
    if refs:
        meals = [m for m in meals if str(m.id) in selected]
        observed = [o for o in observed if str(o.id) in selected]
    rows = sorted((r.measured_at, r.value) for r in observed)
    records = []
    for meal in meals:
        if not meal.confirmed:
            continue
        if any(
            meal.consumed_at - timedelta(hours=2) < m.consumed_at < meal.consumed_at for m in meals
        ):
            continue
        response = meal_response(
            rows, meal.consumed_at, [m.consumed_at for m in meals if m.id != meal.id]
        )
        if response["status"] != "ok":
            continue
        pre = [
            o.value
            for o in observed
            if meal.consumed_at - timedelta(minutes=15) <= o.measured_at < meal.consumed_at
        ]
        if len(pre) < 2:
            continue
        items = [
            (i.food_id, i.grams)
            for i in db.scalars(select(MealItem).where(MealItem.meal_id == meal.id))
        ]
        nutrients = composition(db, items)
        record = {
            "subject_id": str(pid),
            "measured_at": meal.consumed_at.isoformat(),
            "iauc": response["iauc"],
            "baseline_glucose": float(np.median(pre)),
            "hour": meal.consumed_at.astimezone(ZoneInfo(meal.timezone)).hour
            + meal.consumed_at.astimezone(ZoneInfo(meal.timezone)).minute / 60,
            "meal_id": str(meal.id),
        }
        for code in ["carbohydrate", "protein", "fat", "energy"]:
            record[code] = nutrients.get(code, {}).get("value", np.nan)
        records.append(record)
    return records, [str(m.id) for m in meals] + [str(o.id) for o in observed]


def snapshot_frame(db, user, snapshot):
    rows = []
    for member in snapshot_members(db, user, snapshot):
        records, current = patient_meals(db, member.patient_id, member.measurement_ids)
        # Superseded measurements disappear from current queries: never silently substitute a correction.
        if set(current) != set(member.measurement_ids):
            raise HTTPException(409, "Measurements corrected since snapshot; create a new version")
        rows.extend(records)
    return pd.DataFrame(rows)


def state_dict(prior):
    return {
        k: v.tolist() if isinstance(v, np.ndarray) else list(v) if isinstance(v, tuple) else v
        for k, v in asdict(prior).items()
    }


def from_state(value):
    value = dict(value)
    for name in ["mean_x", "scale_x", "beta", "covariance"]:
        value[name] = np.asarray(value[name], dtype=float)
    value["patient_ids"] = tuple(value["patient_ids"])
    return PopulationPrior(**value)


def drift(reference, recent, reference_method, recent_method, reference_unit, recent_unit):
    a = np.asarray(reference, dtype=float)
    b = np.asarray(recent, dtype=float)
    if min(len(a), len(b)) < 20 or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("At least 20 finite values per period required")
    if reference_method != recent_method or reference_unit != recent_unit:
        return {
            "status": "measurement_drift",
            "abstain": True,
            "reason": "Measurement method/unit changed; statistical drift is not interpretable",
        }
    result = ks_2samp(a, b)
    scale = max(float(a.std()), 1e-8)
    return {
        "status": "possible_population_drift"
        if result.statistic > 0.2
        else "no_large_marginal_shift",
        "ks_statistic": float(result.statistic),
        "p_value_unadjusted": float(result.pvalue),
        "standardized_wasserstein": float(wasserstein_distance(a, b) / scale),
        "abstain": bool(result.statistic > 0.2),
        "threshold": 0.2,
        "clinical_use": False,
        "limitation": "Exploratory marginal shift flag, not proof of concept drift or clinical degradation; inspect sampling, methodology, outcomes and subgroup metrics",
    }


def invalidate_patient_learning(db, patient_id):
    from sqlalchemy import or_

    from app.brain_health.models import LearningCandidate, LearningSnapshot, ModelDeployment

    snapshots = list(
        db.scalars(
            select(LearningMember.snapshot_id).where(LearningMember.patient_id == patient_id)
        )
    )
    for snapshot in db.scalars(select(LearningSnapshot).where(LearningSnapshot.id.in_(snapshots))):
        snapshot.status = "invalidated_consent"
    candidates = list(
        db.scalars(
            select(LearningCandidate).where(
                or_(
                    LearningCandidate.snapshot_id.in_(snapshots),
                    LearningCandidate.evaluation["validation_snapshot_id"]
                    .as_string()
                    .in_([str(s) for s in snapshots]),
                )
            )
        )
    )
    for candidate in candidates:
        candidate.model_state = {}
        candidate.artifact_hash = None
        candidate.status = "invalidated_consent"
    for deployment in db.scalars(
        select(ModelDeployment).where(
            ModelDeployment.candidate_id.in_([r.id for r in candidates]),
            ModelDeployment.active.is_(True),
        )
    ):
        deployment.active = False
