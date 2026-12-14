"""[PROTOTYPE] Bridge between the database and the pooled Zeevi-style glucose-response model.

The model bundle (``ml.zeevi2015.prototype``) is read from
``<model_artifact_root>/precision/zeevi-prototype/``. It is never installed automatically; it is
written by ``scripts/zeevi_prototype_train.py``. A bundle with non-commercial sources (CGMacros)
or synthetic data is refused in staging and production.

Outputs are experimental predictions: callers must check ``experimental_allowed`` first, and
nothing here records meals.
"""

from __future__ import annotations

import functools
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from app.api.routes import active_meals, glucose_rows
from app.core.config import get_settings
from app.models.entities import Observation, Patient
from app.nutrition.composition import composition
from app.precision import service
from app.repositories.observations import current_observations
from fastapi import HTTPException

from ml.zeevi2015.betterhealth import LAB_UNITS, canonical_lab, cohort_from_records
from ml.zeevi2015.datasets import MGDL_PER_MMOL, Cohort
from ml.zeevi2015.features import build_table
from ml.zeevi2015.prototype import PrototypePredictor, licence_refusal

BUNDLE_DIR = Path("precision") / "zeevi-prototype"
NUTRIENT_CODES = {
    "energy": "energy",
    "carbohydrate": "carbohydrate",
    "protein": "protein",
    "fat": "fat",
    "fiber": "fiber",
    "sugar": "sugars",
    "sugars": "sugars",
    "caffeine": "caffeine",
}
# Recorded with the meal and returned as context, but not used by the model: none of the
# training datasets records caffeine, so its effect cannot be learned yet.
CONTEXT_NOT_MODELLED = ["caffeine"]
LICENCE_NOTICE = (
    "Internal prototype. Trained on public research datasets whose licences may forbid "
    "commercial use (CGMacros: CC BY-NC-SA 4.0). Not validated for clinical use; external "
    "validation across cohorts failed. Experimental prediction, not an observed response."
)


def bundle_path() -> Path:
    root = Path(get_settings().model_artifact_root).resolve()
    path = (root / BUNDLE_DIR).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(500, "Invalid model artifact root")
    return path


@functools.lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> PrototypePredictor:
    return PrototypePredictor(Path(path))


def load_predictor() -> PrototypePredictor:
    path = bundle_path()
    marker = path / "bundle.json"
    if not marker.is_file():
        raise HTTPException(
            409,
            "Glucose-response prototype is not installed "
            "(run scripts/zeevi_prototype_train.py; models are never installed automatically)",
        )
    try:
        predictor = _load(str(path), marker.stat().st_mtime)
    except ImportError as exc:  # the default Docker image installs no `ml` extra
        raise HTTPException(
            409,
            "Glucose-response prototype needs the optional `ml` extra (catboost), "
            "which this deployment does not install",
        ) from exc
    except ValueError as exc:  # checksum mismatch
        raise HTTPException(409, f"Glucose-response prototype rejected: {exc}") from exc
    reason = licence_refusal(predictor.manifest, get_settings().environment)
    if reason:
        raise HTTPException(409, reason)
    return predictor


def nutrients_from_codes(values: dict) -> dict:
    """Map backend nutrient codes (``{"carbohydrate": 40}`` or composition entries) to features."""
    out: dict[str, float] = {}
    for code, feature in NUTRIENT_CODES.items():
        v = values.get(code)
        if isinstance(v, dict):
            v = v.get("value")
        if v is not None and feature not in out:
            out[feature] = float(v)
    return out


def subject_record(db, patient_id) -> tuple[dict, list[dict]]:
    """Age, sex, BMI (verified-or-latest onboarding) and labs in canonical units."""
    patient = db.get(Patient, patient_id)
    rec: dict[str, float | None] = {
        "age": float(patient.age) if patient and patient.age is not None else None,
        "sex_female": {"female": 1.0, "male": 0.0}.get((patient.sex or "") if patient else ""),
    }
    onboarding = service.latest_onboarding(db, patient_id)
    rec["bmi"] = (onboarding.details.get("bmi") if onboarding else None) or None
    skipped = []
    labs = db.scalars(
        current_observations(patient_id)
        .where(Observation.code.in_(list(LAB_UNITS)))
        .order_by(Observation.measured_at)
    )
    for o in labs:
        try:
            key, value = canonical_lab(o.code, o.value, o.unit)
            rec[key] = value
        except ValueError as exc:
            skipped.append({"code": o.code, "unit": o.unit, "reason": str(exc)})
    return rec, skipped


def patient_history(db, patient_id) -> tuple[Cohort, str, pd.DataFrame]:
    """The patient's CGM + logged meals as a Cohort, and their scored meals (features + iAUC)."""
    sid = f"patient:{patient_id}"
    readings = glucose_rows(db, patient_id)
    meals = []
    for m in active_meals(db, patient_id):
        nutrients = nutrients_from_codes(composition(db, service.items_of_meal(db, m.id)))
        if not all(k in nutrients for k in ("energy", "carbohydrate", "protein", "fat")):
            continue  # incompletely logged meals are excluded, as Zeevi filter (iv)
        local = m.consumed_at.astimezone(ZoneInfo(m.timezone))
        meals.append(
            {
                "subject_id": sid,
                "at": pd.Timestamp(m.consumed_at),
                "hour": local.hour + local.minute / 60,
                **nutrients,
            }
        )
    glucose = (
        {sid: ([t for t, _ in readings], np.array([v * MGDL_PER_MMOL for _, v in readings]))}
        if readings
        else {}
    )
    frame = pd.DataFrame(meals) if meals else pd.DataFrame(columns=["subject_id", "at", "hour"])
    cohort = cohort_from_records(glucose, frame, pd.DataFrame(columns=["subject_id"]))
    history = pd.DataFrame()
    if sid in cohort.glucose and len(cohort.meals):
        history, _ = build_table(cohort)
    return cohort, sid, history


def predict_for_patient(db, patient_id, proposed: list[dict]) -> dict:
    """``proposed``: [{key, nutrients (backend codes), hour (local) | consumed_at, timezone}]."""
    predictor = load_predictor()
    cohort, sid, history = patient_history(db, patient_id)
    subject, skipped = subject_record(db, patient_id)
    if len(history):
        for c, v in subject.items():
            history[c] = np.nan if v is None else v
    meals = []
    for p in proposed:
        m = {"key": p["key"], **nutrients_from_codes(p["nutrients"])}
        at = p.get("consumed_at")
        if at is not None:
            at = at if at.tzinfo else at.replace(tzinfo=UTC)
            local = at.astimezone(ZoneInfo(p.get("timezone") or "UTC"))
            m["hour"] = local.hour + local.minute / 60
            if sid in cohort.origin:
                m["t_min"] = (pd.Timestamp(at) - cohort.origin[sid]).total_seconds() / 60
        else:
            m["hour"] = float(p["hour"])
        meals.append(m)
    result = predictor.predict_proposed(
        meals, cohort, sid, history if len(history) else None, subject
    )
    result.update(
        {
            "evidence_class": "experimental_prediction",
            "status": "experimental_prediction_available",
            "scored_meals_available": int(len(history)),
            "labs_not_used": skipped,
            "context_recorded_not_modelled": CONTEXT_NOT_MODELLED,
            "manifest": {
                k: predictor.manifest.get(k)
                for k in (
                    "model_id",
                    "dataset_license",
                    "non_commercial_sources",
                    "commercial_use_permitted",
                    "allowed_uses",
                    "synthetic_data_included",
                    "contains_customer_data",
                    "created_at",
                )
            },
            "notice": LICENCE_NOTICE,
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
    )
    return result
