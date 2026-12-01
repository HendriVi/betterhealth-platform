import hashlib
import json
from pathlib import Path

from app.database.session import SessionLocal
from app.models.entities import User
from app.research.models import (
    EvidenceEstimate,
    EvidenceStudy,
    ResearchCohort,
    ResearchDataset,
    ResearchRun,
)
from sqlalchemy import select


def import_registry(db, root=Path("research")):
    for record in json.loads((root / "registry/datasets.json").read_text()):
        if db.scalar(select(ResearchDataset).where(ResearchDataset.key == record["key"])):
            continue
        db.add(
            ResearchDataset(
                key=record["key"],
                version=record["version"],
                source=record["source"],
                access=record["access"],
                license=record["license"],
                commercial_use=record["commercial_use"],
                metadata_record=record,
            )
        )
    for record in json.loads((root / "evidence/studies.json").read_text()):
        if db.scalar(select(EvidenceStudy).where(EvidenceStudy.doi == record["doi"])):
            continue
        study = EvidenceStudy(
            doi=record["doi"],
            title=record["title"],
            design=record["design"],
            population=record["population"],
            sample_size=record["sample_size"],
            cohort_family=record["cohort_family"],
            evidence={k: v for k, v in record.items() if k != "estimates"},
        )
        db.add(study)
        db.flush()
        for estimate in record["estimates"]:
            db.add(
                EvidenceEstimate(
                    study_id=study.id,
                    outcome=estimate["outcome"],
                    estimate=estimate,
                    prior_eligible=False,
                )
            )
    db.commit()


if __name__ == "__main__":
    with SessionLocal() as db:
        import_registry(db)
        # Import offline reports into the explicitly synthetic demonstration practice only.
        actor = db.scalar(select(User).where(User.email == "synthetic-clinician@example.com"))
        if actor:
            for dataset_key, reportname in [
                ("nhanes", "nhanes-baselines"),
                ("nhanes", "nhanes-bayesian"),
                ("duke-big-ideas", "duke-bayesian"),
                ("duke-big-ideas", "duke-meal-models"),
            ]:
                dataset = db.scalar(
                    select(ResearchDataset).where(ResearchDataset.key == dataset_key)
                )
                path = Path("research/reports") / (reportname + ".json")
                if not path.exists():
                    continue
                if dataset is None:
                    raise ValueError(f"Dataset registry entry missing: {dataset_key}")
                artifacts = {
                    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in Path("research/artifacts").glob("*")
                    if p.is_file()
                }
                existing = db.scalar(
                    select(ResearchRun).where(
                        ResearchRun.org_id == actor.org_id, ResearchRun.kind == reportname
                    )
                )
                if existing:
                    existing.result = json.loads(path.read_text())
                    existing.manifest = {**existing.manifest, "artifacts": artifacts}
                    continue
                cohort = ResearchCohort(
                    org_id=actor.org_id,
                    dataset_id=dataset.id,
                    name=reportname,
                    definition={"public_research_data": True, "no_patient_linkage": True},
                    summary={"report": reportname},
                )
                db.add(cohort)
                db.flush()
                db.add(
                    ResearchRun(
                        org_id=actor.org_id,
                        cohort_id=cohort.id,
                        actor_id=actor.id,
                        kind=reportname,
                        version="phase2-v1",
                        status="completed",
                        manifest={
                            "research_only": True,
                            "artifact_scope": "research/artifacts",
                            "dataset_key": dataset_key,
                            "artifacts": artifacts,
                        },
                        result=json.loads(path.read_text()),
                    )
                )
            db.commit()
    print("Dataset/evidence registry and available experimental reports imported")
