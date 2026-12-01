"""Import public experimental aggregate reports into the existing research registry API."""

import json
from pathlib import Path

from app.database.session import SessionLocal
from app.models.entities import User
from app.research.models import ResearchRun
from sqlalchemy import select

from scripts.research_import_registry import import_registry

if __name__ == "__main__":
    with SessionLocal() as db:
        import_registry(db)
        actor = db.scalar(select(User).where(User.email == "synthetic-clinician@example.com"))
        if not actor:
            raise SystemExit("Synthetic demonstration clinician required")
        for path in Path("research/phase3/reports").glob("*.json"):
            kind = "phase3-" + path.stem
            row = db.scalar(
                select(ResearchRun).where(
                    ResearchRun.org_id == actor.org_id, ResearchRun.kind == kind
                )
            )
            if row:
                row.result = json.loads(path.read_text())
                continue
            db.add(
                ResearchRun(
                    org_id=actor.org_id,
                    actor_id=actor.id,
                    kind=kind,
                    version="phase3-v1",
                    status="completed_research",
                    manifest={
                        "research_only": True,
                        "public_data_or_synthetic_verification": True,
                        "clinical_activation": False,
                        "artifact_scope": "research/phase3/artifacts",
                    },
                    result=json.loads(path.read_text()),
                )
            )
        db.commit()
    print("Phase 3 public research reports imported; clinical activation remains closed")
