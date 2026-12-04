"""Idempotent fictional journeys for frontend development; never a clinical deployment."""

import json
import os
from datetime import timedelta
from pathlib import Path

from app.api.routes import approve, plan
from app.core.config import get_settings
from app.database.session import SessionLocal, utcnow
from app.models.entities import Food, NutritionPlan, Organization, Patient, Treatment, User
from app.product.models import Entitlement, Episode, Offer
from app.schemas.inputs import ApprovalInput, PlanInput
from sqlalchemy import select

from scripts.dev_credentials import dev_password

if __name__ == "__main__":
    if (
        get_settings().environment not in {"development", "test"}
        and not get_settings().synthetic_preview
    ):
        raise SystemExit("Synthetic seed is development-only")
    with SessionLocal() as db:
        org = db.scalar(select(Organization).where(Organization.name == "SYNTHETIC BetterHealth"))
        if not org:
            raise SystemExit("Run seed_synthetic.py first")
        actor = db.scalar(select(User).where(User.email == "synthetic-clinician@example.com"))
        if actor is None:
            raise SystemExit("Synthetic clinician missing")
        patients = list(
            db.scalars(
                select(Patient)
                .where(Patient.org_id == org.id, Patient.synthetic.is_(True))
                .order_by(Patient.label)
            )
        )
        for key, name, kind, price, authorization in [
            ("premium", "Premium software · sandbox", "subscription", 2990, False),
            ("cgm-profile", "CGM profiling · sandbox", "diagnostic", 59000, True),
        ]:
            if not db.scalar(select(Offer).where(Offer.key == key)):
                db.add(
                    Offer(
                        key=key,
                        name=name,
                        kind=kind,
                        price_centimes=price,
                        requires_authorization=authorization,
                        approved=True,
                        sandbox_only=True,
                        terms={
                            "illustrative_business_assumption": True,
                            "real_supplier": None,
                            "no_real_charge": True,
                        },
                    )
                )
        food = db.scalar(select(Food).where(Food.source == "synthetic"))
        if not food:
            raise SystemExit("Synthetic seed food missing")
        for index, p in enumerate(patients[:2]):
            if not db.scalar(select(Episode).where(Episode.patient_id == p.id)):
                db.add(
                    Episode(
                        patient_id=p.id,
                        owner_id=actor.id,
                        state="baseline_collecting" if index == 0 else "intervention_active",
                        goal="SYNTHETIC: understand meal responses and day-to-day energy"
                        if index == 0
                        else "SYNTHETIC: review conventional nutrition and treatment follow-up",
                        requirements={
                            "CGM": "available",
                            "laboratory": "available",
                            "microbiome": "available",
                            "qEEG": "not_ordered",
                        },
                        review_at=utcnow() + timedelta(days=14),
                    )
                )
            if index == 0 and not db.scalar(
                select(Entitlement).where(Entitlement.patient_id == p.id)
            ):
                db.add(
                    Entitlement(
                        patient_id=p.id,
                        source="clinical_package",
                        starts_at=utcnow(),
                        ends_at=utcnow() + timedelta(days=90),
                        features=["premium"],
                        coverage=["cgm-profile"],
                        reference="SYNTHETIC development package; no real contract",
                    )
                )
            if index == 1 and not db.scalar(
                select(Treatment).where(
                    Treatment.patient_id == p.id,
                    Treatment.kind == "SYNTHETIC documented rTMS session",
                )
            ):
                for n in range(3):
                    db.add(
                        Treatment(
                            patient_id=p.id,
                            kind="SYNTHETIC documented rTMS session",
                            started_at=utcnow() - timedelta(days=10 - n * 2),
                            clinician_id=actor.id,
                            parameters={
                                "synthetic": True,
                                "clinical_indication": "Fictional previously documented depression treatment",
                                "protocol_reference": "SYNTHETIC external prescription; no generated stimulation settings",
                                "duration_minutes": 30,
                                "planned_or_delivered": "delivered",
                            },
                            adherence=1.0,
                            adverse_effects="Fictional brief discomfort recorded for demonstration"
                            if n == 0
                            else "",
                        )
                    )
            db.commit()
            if index == 1 and not db.scalar(
                select(NutritionPlan).where(NutritionPlan.patient_id == p.id)
            ):
                result = plan(
                    p.id,
                    PlanInput(
                        food_ids=[food.id],
                        energy_min=1800,
                        energy_max=2200,
                        protein_min=60,
                        fiber_min=25,
                    ),
                    actor,
                    db,
                )
                from uuid import UUID

                approve(
                    UUID(result["id"]),
                    ApprovalInput(
                        rationale="SYNTHETIC clinician review of conventional constraints, not clinical validation"
                    ),
                    actor,
                    db,
                )
        db.commit()
        manifest = {
            "synthetic": True,
            "clinician": "synthetic-clinician@example.com",
            "clients": ["synthetic-patient-01@example.com", "synthetic-patient-02@example.com"],
            "development_password": dev_password(),
            "patient_ids": [str(p.id) for p in patients[:2]],
            "supplier_integration": False,
            "real_payment": False,
        }
        target = Path(os.environ.get("DEMO_MANIFEST_PATH", ".local/phase4-demo-accounts.json"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(manifest, indent=2))
        target.chmod(0o600)
    print("Two fictional client journeys, clinical package and sandbox offers prepared")
