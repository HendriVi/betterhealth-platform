"""Deterministic fictional dataset. Not clinical validation; never use real patient information."""

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
from app.authentication.security import hasher
from app.database.session import SessionLocal
from app.models.entities import (
    Assessment,
    Assignment,
    Audit,
    Consent,
    Food,
    GlucoseReading,
    LabResult,
    Meal,
    MealItem,
    MicrobiomeFeature,
    MicrobiomeSample,
    Nutrient,
    Observation,
    Onboarding,
    Organization,
    Patient,
    Treatment,
    User,
)
from app.psychometrics.scoring import EMA_FIELDS
from sqlalchemy import insert, select

from scripts.dev_credentials import CREDENTIALS, ENV, dev_password


def seed(db, count=20, days=14, cgm_patient_limit=None):
    if db.scalar(select(Organization).where(Organization.name == "SYNTHETIC BetterHealth")):
        raise ValueError("Synthetic organization already seeded; use a fresh development database")
    org = Organization(name="SYNTHETIC BetterHealth")
    db.add(org)
    db.flush()
    password = hasher.hash(dev_password())
    clinician = User(
        org_id=org.id,
        email="synthetic-clinician@example.com",
        password_hash=password,
        role="clinician",
        verified=True,
    )
    admin = User(
        org_id=org.id,
        email="synthetic-admin@example.com",
        password_hash=password,
        role="admin",
        verified=True,
    )
    db.add_all([clinician, admin])
    db.flush()
    food = Food(
        name="SYNTHETIC balanced ingredient",
        source="synthetic",
        source_version="v1",
        source_record={"synthetic": True},
        license="CC0 synthetic",
        allergens=[],
        allergen_reviewed=True,
        tags=["mediterranean"],
        price_per_100g=1,
    )
    db.add(food)
    db.flush()
    for code, nutrient_value, unit in [
        ("energy", 500, "kcal"),
        ("carbohydrate", 55, "g"),
        ("protein", 22, "g"),
        ("fat", 20, "g"),
        ("fiber", 10, "g"),
        ("sugar", 5, "g"),
    ]:
        db.add(Nutrient(food_id=food.id, code=code, per_100g=nutrient_value, unit=unit))
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rng = np.random.default_rng(42)
    cases = []
    for pidx in range(count):
        profile = "lower_excursion" if pidx % 2 == 0 else "higher_excursion"
        user = User(
            org_id=org.id,
            email=f"synthetic-patient-{pidx + 1:02d}@example.com",
            role="patient",
            verified=True,
            password_hash=password,
        )
        db.add(user)
        db.flush()
        patient = Patient(
            org_id=org.id,
            user_id=user.id,
            label=f"SYNTHETIC Patient {pidx + 1:02d}",
            age=28 + pidx,
            sex="female" if pidx % 2 == 0 else "male",
            synthetic=True,
        )
        db.add(patient)
        db.flush()
        db.add(Assignment(patient_id=patient.id, clinician_id=clinician.id))
        for kind, granted in [("data_processing", True), ("research", False)]:
            db.add(
                Consent(
                    patient_id=patient.id,
                    kind=kind,
                    granted=granted,
                    version="synthetic-v1",
                    actor_id=user.id,
                )
            )
        db.add(
            Onboarding(
                patient_id=patient.id,
                version=1,
                verified_by=clinician.id,
                details={
                    "height_cm": 170,
                    "weight_kg": 65 + pidx,
                    "bmi": (65 + pidx) / 1.7**2,
                    "sleep_hours": 7,
                    "activity": "synthetic walking",
                    "symptoms": ["fatigue"],
                    "goals": ["stable energy"],
                    "allergies": [],
                    "intolerances": [],
                    "restrictions": [],
                    "contraindications": [],
                    "synthetic": True,
                },
            )
        )
        sample = MicrobiomeSample(
            patient_id=patient.id,
            collected_at=start,
            timezone="UTC",
            methodology="synthetic shotgun composition",
            database_version="fictional-taxa-v1",
            batch="synthetic-batch1",
            provenance={"synthetic": True},
        )
        db.add(sample)
        db.flush()
        for name, val in [
            ("s__Fictional_A", 0.7 if pidx % 2 == 0 else 0.3),
            ("s__Fictional_B", 0.3 if pidx % 2 == 0 else 0.7),
        ]:
            db.add(
                MicrobiomeFeature(
                    sample_id=sample.id, kind="species", name=name, abundance=val, unit="relative"
                )
            )
        for code, value, unit in [
            ("hba1c", 5.2 if pidx % 2 == 0 else 6.1, "%"),
            ("fasting_glucose", 4.8 if pidx % 2 == 0 else 6.2, "mmol/L"),
            ("fasting_insulin", 6 if pidx % 2 == 0 else 14, "uIU/mL"),
        ]:
            obs = Observation(
                patient_id=patient.id,
                kind="biomarkers",
                code=code,
                value=value,
                unit=unit,
                measured_at=start,
                timezone="UTC",
                source="synthetic",
                quality="synthetic",
                external_id=code,
                provenance={"synthetic": True},
            )
            db.add(obs)
            db.flush()
            db.add(
                LabResult(
                    observation_id=obs.id,
                    fasting=True,
                    specimen_id=f"syn-{pidx}",
                    methodology="synthetic",
                )
            )
        glucose_records = []
        reading_records = []
        for minute in range(
            0, days * 1440 + 1 if cgm_patient_limit is None or pidx < cgm_patient_limit else 0, 5
        ):
            at = start + timedelta(minutes=minute)
            clock = minute % 1440
            excursion = sum(
                max(0, 1 - abs(clock - mealtime - 45) / 60) for mealtime in [480, 780, 1140]
            )
            val = (
                (4.8 if pidx % 2 == 0 else 6.2)
                + (1.2 if pidx % 2 == 0 else 3.2) * excursion
                + rng.normal(0, 0.1)
            )
            oid = uuid4()
            glucose_records.append(
                {
                    "id": oid,
                    "patient_id": patient.id,
                    "kind": "glucose",
                    "code": "glucose",
                    "value": float(val),
                    "unit": "mmol/L",
                    "measured_at": at,
                    "timezone": "UTC",
                    "source": "synthetic",
                    "quality": "synthetic",
                    "external_id": str(minute),
                    "provenance": {"synthetic": True, "generator": "v1"},
                    "details": {},
                }
            )
            reading_records.append({"observation_id": oid})
        if glucose_records:
            db.execute(insert(Observation), glucose_records)
            db.execute(insert(GlucoseReading), reading_records)
        for day in range(days):
            at = start + timedelta(days=day, hours=21)
            fatigue = float(
                np.clip(3 + (pidx % 2) * 2 + np.sin(day) * 1.5 + rng.normal(0, 0.4), 0, 10)
            )
            lifestyle_observations: list[tuple[str, str, float, str]] = [
                ("sleep", "sleep_hours", 7 + rng.normal(0, 0.5), "h"),
                ("activity", "activity_minutes", float(30 + rng.integers(0, 30)), "min"),
                ("psychometrics", "fatigue", fatigue, "score/10"),
            ]
            for kind, code, lifestyle_value, unit in lifestyle_observations:
                db.add(
                    Observation(
                        patient_id=patient.id,
                        kind=kind,
                        code=code,
                        value=float(lifestyle_value),
                        unit=unit,
                        measured_at=at,
                        timezone="UTC",
                        source="synthetic",
                        quality="synthetic",
                        external_id=f"{code}-{day}",
                        provenance={"synthetic": True},
                        details={"methodology": "synthetic"},
                    )
                )
            db.add(
                Assessment(
                    patient_id=patient.id,
                    instrument="EMA",
                    version="ema-0-10-v1",
                    completed_at=at,
                    timezone="UTC",
                    responses={k: fatigue if k == "fatigue" else 5 for k in EMA_FIELDS},
                    conditions={"synthetic": True, "scale_version": "ema-0-10-v1"},
                    source="synthetic",
                )
            )
            for hour in [8, 13, 19]:
                meal = Meal(
                    patient_id=patient.id,
                    consumed_at=start + timedelta(days=day, hours=hour),
                    timezone="UTC",
                    source="synthetic",
                    quality="synthetic",
                    provenance={"synthetic": True},
                    preparation="fictional cooked meal",
                    confirmed=True,
                )
                db.add(meal)
                db.flush()
                db.add(MealItem(meal_id=meal.id, food_id=food.id, grams=120))
        db.add(
            Treatment(
                patient_id=patient.id,
                kind="synthetic nutrition observation",
                started_at=start + timedelta(days=7),
                ended_at=start + timedelta(days=11),
                clinician_id=clinician.id,
                parameters={"synthetic": True},
                adherence=0.9,
                adverse_effects="Synthetic: none reported",
            )
        )
        db.add(
            Audit(
                org_id=org.id,
                actor_id=clinician.id,
                patient_id=patient.id,
                action="synthetic.seed",
                resource_id=str(patient.id),
            )
        )
        cases.append(
            {
                "patient_id": str(patient.id),
                "label": patient.label,
                "synthetic": True,
                "profile": profile,
                "days": days,
                "glucose_readings": len(glucose_records),
                "email": user.email,
            }
        )
    db.commit()
    return {
        "synthetic": True,
        "not_clinical_validation": True,
        "generator": "v1-seed42",
        "cases": cases,
        "clinician_email": clinician.email,
        "development_password": f"not stored here: ${ENV} or {CREDENTIALS.name} in the git-ignored .local/ folder",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default="documentation/synthetic-manifest.json")
    args = parser.parse_args()
    from app.core.config import get_settings

    if get_settings().environment not in {"development", "test"}:
        raise SystemExit("Synthetic seeding only allowed in development/test")
    with SessionLocal() as db:
        manifest = seed(db)
    Path(args.manifest).write_text(json.dumps(manifest, indent=2))
    print("Seeded 20 explicitly synthetic 14-day cases")
