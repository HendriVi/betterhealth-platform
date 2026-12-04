"""Augment ONLY the pre-existing fictional organization. Idempotent; no clinical weights."""

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from app.brain_health.models import BrainFormulation, NeuroRecording
from app.brain_health.neuro import VERSION, hrv_features
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.entities import Audit, Organization, Patient, Treatment, User
from app.research.models import ClinicalHypothesis
from sqlalchemy import select

from scripts.dev_credentials import dev_password


def augment(db):
    org = db.scalar(select(Organization).where(Organization.name == "SYNTHETIC BetterHealth"))
    if not org:
        raise ValueError("Run scripts/seed_synthetic.py against a development database first")
    clinician = db.scalar(
        select(User).where(User.email == "synthetic-clinician@example.com", User.org_id == org.id)
    )
    if not clinician:
        raise ValueError("Fictional clinician missing")
    scenarios = [
        (
            "tbi_neurorehabilitation",
            "injury",
            "Persistent attention symptoms after a fictional prior injury",
            "sleep",
            "Irregular sleep may contribute to attention symptoms",
            "reaction_time_ms",
        ),
        (
            "cognition_longevity",
            "vascular",
            "Vascular risk may contribute to fictional cognitive concerns",
            "medication",
            "Medication exposure may contribute to fatigue and cognition",
            "attention_lapses",
        ),
        (
            "stress_allostasis",
            "psychological",
            "Sustained fictional psychosocial stress may contribute to fatigue",
            "metabolic",
            "Metabolic variation is a competing unconfirmed contributor",
            "fatigue",
        ),
    ]
    patients = list(
        db.scalars(
            select(Patient)
            .where(Patient.org_id == org.id, Patient.synthetic.is_(True))
            .order_by(Patient.label)
        )
    )
    if len(patients) < 3:
        raise ValueError("At least three fictional patients required")
    cases = []
    for patient, (domain, first, text1, second, text2, outcome) in zip(patients[:3], scenarios):
        form = db.scalar(select(BrainFormulation).where(BrainFormulation.patient_id == patient.id))
        if not form:
            hypotheses = []
            for family, statement in [(first, text1), (second, text2)]:
                hypothesis = ClinicalHypothesis(
                    patient_id=patient.id,
                    author_id=clinician.id,
                    family=family,
                    statement=statement,
                    status="uncertain",
                    version=1,
                    evidence={
                        "synthetic": True,
                        "domain": domain,
                        "supporting_observation_ids": [],
                        "counterevidence_observation_ids": [],
                        "uncertainty": "Fictional competing explanation; no verified etiology",
                        "discriminating_measure": "Repeated standardized outcome and clinical history",
                    },
                )
                db.add(hypothesis)
                db.flush()
                hypotheses.append(str(hypothesis.id))
            form = BrainFormulation(
                patient_id=patient.id,
                author_id=clinician.id,
                domains=[domain, "sleep"],
                goal="Track individualized functional outcomes without assumed mechanism",
                hypothesis_ids=hypotheses,
                outcome_codes=[outcome],
                review_at=datetime(2027, 1, 15, tzinfo=timezone.utc),
                uncertainty="SYNTHETIC demonstration only; all mechanisms require clinical assessment",
            )
            db.add(form)
            for day in [0, 7]:
                at = datetime(2026, 1, 2, 9, tzinfo=timezone.utc) + timedelta(days=day)
                rr = 900 + 30 * np.sin(np.arange(350) / 5)
                db.add(
                    NeuroRecording(
                        patient_id=patient.id,
                        modality="HRV_biofeedback",
                        measured_at=at,
                        timezone="Europe/Zurich",
                        device={
                            "manufacturer": "SYNTHETIC",
                            "model": "demo-ECG",
                            "firmware": "1",
                            "methodology": "simulated NN intervals",
                        },
                        protocol={
                            "id": "seated-rest-5min",
                            "version": "1",
                            "conditions": {"posture": "seated", "respiration": "uncontrolled"},
                        },
                        quality={"status": "accepted", "synthetic": True},
                        provenance={
                            "synthetic": True,
                            "generator": "phase3-demo-v1",
                            "processing_input": {"unit": "ms"},
                        },
                        features=hrv_features(rr),
                        processing_version=VERSION,
                        validation_status="experimental",
                    )
                )
            db.add(
                Treatment(
                    patient_id=patient.id,
                    kind="SYNTHETIC clinician-directed functional follow-up",
                    started_at=datetime(2026, 1, 8, tzinfo=timezone.utc),
                    ended_at=None,
                    clinician_id=clinician.id,
                    parameters={
                        "synthetic": True,
                        "goal": outcome,
                        "no_operating_parameters": True,
                    },
                    adherence=None,
                    adverse_effects="",
                )
            )
            db.add(
                Audit(
                    org_id=org.id,
                    actor_id=clinician.id,
                    patient_id=patient.id,
                    action="phase3.synthetic.seed",
                    resource_id=str(patient.id),
                )
            )
        user = db.get(User, patient.user_id) if patient.user_id else None
        cases.append(
            {
                "patient_id": str(patient.id),
                "email": user.email if user else None,
                "scenario": domain,
                "synthetic": True,
                "workspace": f"/api/v1/frontend/patients/{patient.id}/workspace",
            }
        )
    db.commit()
    return {
        "synthetic": True,
        "clinical_validation": False,
        "clinician_email": clinician.email,
        "development_password": dev_password(),
        "cases": cases,
        "existing_longitudinal_days": 14,
        "n_existing_patients": len(patients),
        "research_consent": "Unchanged; optional and separate",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    # Local-only manifest (contains the development password); git-ignored, never committed.
    parser.add_argument("--manifest", default=".local/phase3-demo-accounts.json")
    args = parser.parse_args()
    if get_settings().environment not in {"development", "test"}:
        raise SystemExit("Synthetic seeding only allowed in development/test")
    with SessionLocal() as db:
        manifest = augment(db)
    Path(args.manifest).parent.mkdir(parents=True, exist_ok=True)
    Path(args.manifest).write_text(json.dumps(manifest, indent=2))
    print("Prepared three fictional brain-health frontend scenarios")
