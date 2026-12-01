import gzip
import json
from pathlib import Path

from app.api.routes import encoded
from app.database.session import SessionLocal
from app.models.entities import Food, Nutrient, Patient
from app.reporting.export import export_patient
from sqlalchemy import select

path = Path("documentation/synthetic-data.jsonl.gz")
with SessionLocal() as db, gzip.open(path, "wt") as out:
    patients = list(db.scalars(select(Patient).where(Patient.synthetic.is_(True))))
    if len(patients) < 20:
        raise SystemExit("Seed at least 20 synthetic cases first")
    for patient in patients:
        out.write(json.dumps(export_patient(db, patient), separators=(",", ":")) + "\n")
    for model in [Food, Nutrient]:
        rows = list(db.scalars(select(model)))
        out.write(
            json.dumps(
                {
                    "synthetic": True,
                    "table": model.__tablename__,
                    "items": [encoded(r) for r in rows],
                },
                separators=(",", ":"),
            )
            + "\n"
        )
print("Exported explicitly synthetic dataset:", path)
