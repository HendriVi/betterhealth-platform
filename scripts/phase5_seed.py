"""Isolated synthetic staging only. Does not alter preserved source datasets or manifests."""

import json
import os
import runpy
from datetime import timedelta

from app.core.config import get_settings
from app.database.session import SessionLocal, utcnow
from app.models.entities import Organization, Patient, User
from app.operations.models import CareSite, PilotEnrollment, PilotProtocol, PilotVisit
from app.product.models import Offer
from sqlalchemy import select

from scripts.phase3_seed_frontend import augment
from scripts.seed_synthetic import seed

cfg = get_settings()
if not cfg.synthetic_preview or "synthetic" not in cfg.database_url:
    raise SystemExit("Refusing seed outside an explicitly isolated synthetic staging database")
with SessionLocal() as db:
    org = db.scalar(select(Organization).where(Organization.name == "SYNTHETIC BetterHealth"))
    if not org:
        seed(db, count=30, days=14, cgm_patient_limit=2)
        augment(db)
os.environ["DEMO_MANIFEST_PATH"] = "/tmp/phase5-demo-accounts.json"
runpy.run_path("scripts/phase4_seed.py", run_name="__main__")
with SessionLocal() as db:
    org = db.scalar(select(Organization).where(Organization.name == "SYNTHETIC BetterHealth"))
    actor = db.scalar(select(User).where(User.email == "synthetic-clinician@example.com"))
    if not org or not actor:
        raise SystemExit("Synthetic organization and clinician are required")
    patients = list(
        db.scalars(select(Patient).where(Patient.org_id == org.id).order_by(Patient.label))
    )
    if not db.scalar(select(CareSite).where(CareSite.org_id == org.id)):
        db.add(CareSite(org_id=org.id, name="SYNTHETIC BetterHealth review service", active=True))
    for key, label, kind, price in [
        ("bloodwork", "Bloodwork review", "diagnostic", 18000),
        ("microbiome", "Microbiome testing", "diagnostic", 32000),
        ("consultation", "Professional consultation", "consultation", 18000),
    ]:
        if not db.scalar(select(Offer).where(Offer.key == key)):
            db.add(
                Offer(
                    key=key,
                    name=label + " · sandbox",
                    kind=kind,
                    price_centimes=price,
                    approved=True,
                    sandbox_only=True,
                    requires_authorization=True,
                    terms={
                        "illustrative_only": True,
                        "supplier_contract": None,
                        "actual_external_order": False,
                    },
                )
            )
    pilot = db.scalar(select(PilotProtocol).where(PilotProtocol.org_id == org.id))
    if not pilot:
        pilot = PilotProtocol(
            org_id=org.id,
            owner_id=actor.id,
            name="SYNTHETIC 12-week feasibility demonstration",
            target_size=40,
            status="reviewed",
            config={
                "duration_weeks": 12,
                "cgm_days": 14,
                "function_scale_definition": "Function 0 unable to perform usual activities, 10 usual optimal functioning",
                "design": "observational_feasibility",
                "clinical_owner_reference": "SYNTHETIC demonstration only",
                "stop_rules": "SYNTHETIC clinician adverse-event and burden review",
                "ablations": [
                    "microbiome",
                    "CGM",
                    "HRV",
                    "neurophysiology",
                    "individual_calibration",
                ],
            },
            review={
                "reference": "SYNTHETIC software workflow review, not approval to recruit",
                "reviewer_id": str(actor.id),
            },
        )
        db.add(pilot)
        db.flush()
        for i, p in enumerate(patients):
            enrollment = PilotEnrollment(
                patient_id=p.id,
                protocol_id=pilot.id,
                starts_at=utcnow() - timedelta(weeks=4 if i % 2 else 0),
                arm="conventional" if i % 2 == 0 else "measured_personalized",
                research=False,
            )
            db.add(enrollment)
            db.flush()
            for week in range(5 if i % 2 else 1):
                db.add(
                    PilotVisit(
                        patient_id=p.id,
                        enrollment_id=enrollment.id,
                        week=week,
                        measured_at=enrollment.starts_at + timedelta(weeks=week),
                        timezone="Europe/Zurich",
                        actor_id=actor.id,
                        details={
                            "fatigue": float(4 + (i + week) % 4),
                            "function": float(4 + (i + week) % 3),
                            "adherence_percent": float(60 + (i * 3 + week) % 35),
                            "satisfaction": 3,
                            "clinician_minutes": 15.0,
                            "diagnostic_cost_centimes": 18000 if week == 0 else None,
                            "acquisition_cost_centimes": None,
                            "adverse_event_ids": [],
                            "cointerventions": "SYNTHETIC records; no efficacy inference",
                            "synthetic": True,
                        },
                    )
                )
    from scripts.seed_precision_preview import seed_recipes

    seed_recipes(db, org, actor)
    db.commit()
print(
    json.dumps(
        {
            "synthetic": True,
            "patients": len(patients),
            "longitudinal_days": 14,
            "pilot_target": 40,
            "clinical_approval": False,
            "real_transactions": False,
        }
    )
)
