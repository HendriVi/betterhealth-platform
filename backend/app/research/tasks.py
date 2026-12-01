from uuid import UUID

import pandas as pd

from app.database.session import SessionLocal
from app.models.entities import Audit
from app.research.models import ResearchRun
from app.workers.tasks import celery


@celery.task(name="betterhealth.research.public_baseline")
def public_baseline(run_id):
    from pathlib import Path

    from ml.research.baselines import nhanes_baselines

    with SessionLocal() as db:
        row = db.get(ResearchRun, UUID(run_id))
        if not row or row.status in {"running", "completed"}:
            return
        row.status = "running"
        db.commit()
        try:
            # Fixed local provider paths only: no caller-controlled filesystem paths or download URLs.
            root = Path("research")
            a = pd.read_csv(root / "processed/nhanes-2013.csv.gz")
            b = pd.read_csv(root / "processed/nhanes-2015.csv.gz")
            result = nhanes_baselines(a, b, root / "artifacts" / str(row.id))
            import hashlib

            row.manifest = {
                **row.manifest,
                "artifact_subdir": str(row.id),
                "artifacts": {
                    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (root / "artifacts" / str(row.id)).glob("*.joblib")
                },
            }
            row.result = result
            row.status = "completed"
        except Exception:
            row.result = {
                "status": "unavailable",
                "reason": "Eligible harmonized source files or processing dependency unavailable",
            }
            row.status = "failed"
        db.add(
            Audit(
                org_id=row.org_id,
                actor_id=row.actor_id,
                action="research.run." + row.status,
                resource_id=str(row.id),
            )
        )
        db.commit()
