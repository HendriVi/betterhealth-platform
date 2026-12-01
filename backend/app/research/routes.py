from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes import encoded, result_list
from app.authentication.security import access_patient, audit, clinician, current_user
from app.database.session import get_db
from app.models.entities import Consent, Observation
from app.repositories.observations import current_observations
from app.research.models import (
    BeliefUpdate,
    ClinicalHypothesis,
    EvidenceEstimate,
    EvidenceStudy,
    IndividualBelief,
    NOf1Experiment,
    ResearchCohort,
    ResearchDataset,
    ResearchRecommendation,
    ResearchRun,
)
from app.research.schemas import (
    BeliefInput,
    CohortInput,
    ConnectionInput,
    ExperimentInput,
    HypothesisInput,
    RecommendationInput,
    ResearchPredictionInput,
    RunInput,
    UpdateInput,
    VOIInput,
)
from ml.research.bayesian import normal_update
from ml.research.individual import n_of_1_analysis, value_of_information

router = APIRouter(prefix="/research", tags=["experimental research"])
DB = Depends(get_db)
AUTH = Depends(current_user)


def research_role(user):
    if user.role not in {"admin", "clinician", "dietitian", "researcher"}:
        raise HTTPException(
            403, "Research/clinical role required; outputs are not patient-facing clinical advice"
        )


def research_patient(db, user, patient_id):
    clinician(user)
    patient = access_patient(db, user, patient_id)
    consent = db.scalar(
        select(Consent)
        .where(Consent.patient_id == patient_id, Consent.kind == "research")
        .order_by(Consent.created_at.desc())
    )
    if not consent or not consent.granted:
        raise HTTPException(403, "Separate active research consent required")
    return patient


def tenant_run(db, user, run_id):
    research_role(user)
    row = db.get(ResearchRun, run_id)
    if not row or row.org_id != user.org_id:
        raise HTTPException(404, "Research run not found")
    if row.patient_id is not None:
        research_patient(db, user, row.patient_id)
    return row


@router.get("/datasets")
def datasets(
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), user=AUTH, db: Session = DB
):
    research_role(user)
    return result_list(db, select(ResearchDataset).order_by(ResearchDataset.key), offset, limit)


@router.get("/evidence")
def evidence(
    design: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=AUTH,
    db: Session = DB,
):
    research_role(user)
    q = select(EvidenceStudy)
    if design:
        q = q.where(EvidenceStudy.design == design)
    items = []
    for r in db.scalars(q.offset(offset).limit(limit)):
        items.append(
            {
                **encoded(r),
                "estimates": [
                    encoded(e)
                    for e in db.scalars(
                        select(EvidenceEstimate).where(EvidenceEstimate.study_id == r.id)
                    )
                ],
            }
        )
    return {
        "items": items,
        "offset": offset,
        "limit": limit,
        "notice": "Published associations, mechanisms and intervention effects are distinct; no automatic prior approval",
    }


@router.post("/cohorts", status_code=201)
def cohort(body: CohortInput, user=AUTH, db: Session = DB):
    research_role(user)
    dataset = db.scalar(select(ResearchDataset).where(ResearchDataset.key == body.dataset_key))
    if not dataset:
        raise HTTPException(404, "Dataset not registered")
    if dataset.access != "public_download":
        raise HTTPException(
            409,
            "Dataset access/rights gate is closed; approved local provider integration required",
        )
    row = ResearchCohort(
        org_id=user.org_id,
        dataset_id=dataset.id,
        name=body.name,
        definition=body.definition,
        summary={"status": "definition_only", "no_patient_linkage": True},
    )
    db.add(row)
    db.flush()
    audit(db, user, "research.cohort.create", row.id)
    db.commit()
    return encoded(row)


@router.get("/cohorts")
def cohorts(user=AUTH, db: Session = DB):
    research_role(user)
    return {
        "items": [
            encoded(c)
            for c in db.scalars(select(ResearchCohort).where(ResearchCohort.org_id == user.org_id))
        ]
    }


@router.post("/runs", status_code=202)
def run(body: RunInput, user=AUTH, db: Session = DB):
    research_role(user)
    cohort = db.get(ResearchCohort, body.cohort_id)
    if not cohort or cohort.org_id != user.org_id:
        raise HTTPException(404, "Cohort not found")
    if cohort.definition != {"benchmark": "nhanes-2013-2015-v1"}:
        raise HTTPException(
            409,
            "This job executes only the fixed NHANES benchmark; arbitrary cohort definitions require a separately implemented extractor",
        )
    dataset = db.get(ResearchDataset, cohort.dataset_id)
    if not dataset or dataset.key != "nhanes" or dataset.access != "public_download":
        raise HTTPException(409, "Unsupported/unauthorized dataset provider")
    row = ResearchRun(
        org_id=user.org_id,
        actor_id=user.id,
        cohort_id=cohort.id,
        kind=body.kind,
        version="phase2-v1",
        status="queued",
        manifest={"research_only": True, "dataset_key": "nhanes"},
        result={},
    )
    db.add(row)
    db.flush()
    audit(db, user, "research.run.queued", row.id)
    db.commit()
    from app.research.tasks import public_baseline

    try:
        public_baseline.delay(str(row.id))
    except Exception:
        row.status = "dispatch_failed"
        db.commit()
        raise HTTPException(503, "Research worker unavailable") from None
    return encoded(row)


@router.get("/runs/{run_id}")
def get_run(run_id: UUID, user=AUTH, db: Session = DB):
    row = tenant_run(db, user, run_id)
    audit(db, user, "research.run.read", row.id)
    db.commit()
    return encoded(row)


@router.post("/connections")
def connections(body: ConnectionInput, user=AUTH, db: Session = DB):
    a = tenant_run(db, user, body.source_run_id)
    b = tenant_run(db, user, body.target_run_id)
    required = ["metabolic_variable", "unit", "time_scale"]
    compatible = all(k in a.manifest and a.manifest.get(k) == b.manifest.get(k) for k in required)
    return {
        "status": "hypothesis_only",
        "clinical_use": False,
        "compatible_shared_variable": compatible,
        "source_run_id": a.id,
        "target_run_id": b.id,
        "reason": "Cross-population connected validation unavailable; acute iAUC cannot be substituted for chronic HOMA-IR, HbA1c or psychiatric outcomes",
    }


@router.post("/patients/{patient_id}/hypotheses", status_code=201)
def hypothesis(patient_id: UUID, body: HypothesisInput, user=AUTH, db: Session = DB):
    research_patient(db, user, patient_id)
    version = 1
    if body.supersedes_id:
        old = db.get(ClinicalHypothesis, body.supersedes_id)
        if not old or old.patient_id != patient_id:
            raise HTTPException(404, "Hypothesis not found")
        version = old.version + 1
    row = ClinicalHypothesis(
        patient_id=patient_id, author_id=user.id, version=version, **body.model_dump()
    )
    db.add(row)
    db.flush()
    audit(db, user, "research.hypothesis.record", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/patients/{patient_id}/hypotheses")
def hypotheses(patient_id: UUID, user=AUTH, db: Session = DB):
    research_patient(db, user, patient_id)
    return {
        "items": [
            encoded(r)
            for r in db.scalars(
                select(ClinicalHypothesis).where(ClinicalHypothesis.patient_id == patient_id)
            )
        ],
        "notice": "Competing metabolic, sleep, medication, psychological, environmental and other medical explanations remain revisable; no fabricated diagnostic probabilities",
    }


@router.post("/patients/{patient_id}/experiments", status_code=201)
def experiment(patient_id: UUID, body: ExperimentInput, user=AUTH, db: Session = DB):
    research_patient(db, user, patient_id)
    if (
        not body.baseline_start
        < body.baseline_end
        <= body.intervention_start
        < body.intervention_end
    ):
        raise HTTPException(422, "Ordered non-overlapping baseline/intervention periods required")
    if "keto" in body.protocol.intervention.lower() and not body.protocol.safety_authorization:
        raise HTTPException(422, "Explicit clinical ketogenic safety authorization required")
    row = NOf1Experiment(
        patient_id=patient_id,
        clinician_id=user.id,
        **body.model_dump(exclude={"protocol"}),
        protocol=body.protocol.model_dump(),
    )
    db.add(row)
    db.flush()
    audit(db, user, "research.experiment.plan", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.post("/experiments/{experiment_id}/analyze")
def analyze_experiment(experiment_id: UUID, user=AUTH, db: Session = DB):
    row = db.get(NOf1Experiment, experiment_id)
    if not row:
        raise HTTPException(404, "Experiment not found")
    research_patient(db, user, row.patient_id)
    observations = [
        {"code": r.code, "value": r.value, "unit": r.unit, "measured_at": r.measured_at}
        for r in db.scalars(current_observations(row.patient_id))
    ]
    result = n_of_1_analysis(
        observations,
        row.protocol,
        [row.baseline_start, row.baseline_end, row.intervention_start, row.intervention_end],
    )
    run = ResearchRun(
        org_id=user.org_id,
        patient_id=row.patient_id,
        actor_id=user.id,
        kind="n_of_1",
        version="n-of-1-v1",
        status="experimental",
        manifest={
            "research_only": True,
            "experiment_id": str(row.id),
            "patient_id": str(row.patient_id),
        },
        result=result,
    )
    db.add(run)
    db.flush()
    audit(db, user, "research.experiment.analyze", run.id, row.patient_id)
    db.commit()
    return encoded(run)


@router.post("/patients/{patient_id}/beliefs", status_code=201)
def belief(patient_id: UUID, body: BeliefInput, user=AUTH, db: Session = DB):
    research_patient(db, user, patient_id)
    row = IndividualBelief(
        patient_id=patient_id,
        clinician_id=user.id,
        parameter=body.parameter,
        unit=body.unit,
        state={"mean": body.mean, "variance": body.variance, "n_updates": 0},
        provenance=body.provenance,
    )
    db.add(row)
    db.flush()
    audit(db, user, "research.belief.create", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.post("/beliefs/{belief_id}/update")
def update_belief(belief_id: UUID, body: UpdateInput, user=AUTH, db: Session = DB):
    row = db.scalar(
        select(IndividualBelief).where(IndividualBelief.id == belief_id).with_for_update()
    )
    if not row:
        raise HTTPException(404, "Belief not found")
    research_patient(db, user, row.patient_id)
    obs = db.get(Observation, body.observation_id)
    if not obs or obs.patient_id != row.patient_id:
        raise HTTPException(404, "Observation not found")
    if obs.code != row.parameter or obs.unit != row.unit:
        raise HTTPException(422, "Belief variable and unit must match original observation")
    old = db.scalar(
        select(BeliefUpdate).where(
            BeliefUpdate.belief_id == row.id, BeliefUpdate.observation_id == obs.id
        )
    )
    if old:
        return {"posterior": old.posterior, "duplicate": True}
    result = normal_update(
        row.state["mean"], row.state["variance"], obs.value, body.independent_measurement_variance
    )
    row.state = {**result, "n_updates": row.state["n_updates"] + 1}
    db.add(
        BeliefUpdate(
            belief_id=row.id,
            observation_id=obs.id,
            posterior={**result, "independence_justification": body.independence_justification},
        )
    )
    audit(db, user, "research.belief.update", row.id, row.patient_id)
    db.commit()
    return {"posterior": result, "duplicate": False}


@router.post("/value-of-information")
def voi(body: VOIInput, user=AUTH, db: Session = DB):
    row = db.get(IndividualBelief, body.belief_id)
    if not row:
        raise HTTPException(404, "Belief not found")
    research_patient(db, user, row.patient_id)
    result = value_of_information(row.state["variance"], [c.model_dump() for c in body.candidates])
    audit(db, user, "research.voi.evaluate", row.id, row.patient_id)
    db.commit()
    return result


@router.post("/patients/{patient_id}/recommendations", status_code=201)
def recommendation(patient_id: UUID, body: RecommendationInput, user=AUTH, db: Session = DB):
    research_patient(db, user, patient_id)
    if body.run_id:
        run = tenant_run(db, user, body.run_id)
        if run.patient_id is not None and run.patient_id != patient_id:
            raise HTTPException(404, "Run not found for patient")
    row = ResearchRecommendation(patient_id=patient_id, author_id=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    audit(db, user, "research.recommendation.draft", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.post("/recommendations/{recommendation_id}/review")
def review(recommendation_id: UUID, user=AUTH, db: Session = DB):
    row = db.get(ResearchRecommendation, recommendation_id)
    if not row:
        raise HTTPException(404, "Recommendation not found")
    research_patient(db, user, row.patient_id)
    row.status = "research_reviewed"
    row.reviewed_by = user.id
    audit(db, user, "research.recommendation.review", row.id, row.patient_id)
    db.commit()
    return {
        "record": encoded(row),
        "clinical_authorization": False,
        "notice": "Research review does not authorize diagnosis, prescribing or clinical model promotion",
    }


@router.get("/runs/{run_id}/phenotypes")
def run_phenotypes(run_id: UUID, user=AUTH, db: Session = DB):
    row = tenant_run(db, user, run_id)
    if "phenotypes" not in row.result:
        raise HTTPException(409, "Run has no phenotype analysis")
    return {"research_only": True, "clinical_use": False, "analysis": row.result["phenotypes"]}


@router.post("/runs/{run_id}/predict")
def experimental_predict(run_id: UUID, body: ResearchPredictionInput, user=AUTH, db: Session = DB):
    import hashlib

    import joblib
    import numpy as np
    import pandas as pd

    from app.core.config import get_settings

    row = tenant_run(db, user, run_id)
    if row.kind not in {"nhanes-baselines", "public_nhanes_baseline"} or row.status != "completed":
        raise HTTPException(409, "No compatible experimental model")
    key = f"nhanes-{body.model}.joblib"
    expected = row.manifest.get("artifacts", {}).get(key)
    if not expected:
        return {
            "status": "abstained",
            "reason": "No registered artifact integrity record",
            "clinical_use": False,
        }
    root = Path(get_settings().research_root).resolve() / "artifacts"
    path = (root / row.manifest.get("artifact_subdir", "") / key).resolve()
    if not path.is_relative_to(root):
        return {"status": "abstained", "reason": "Artifact scope invalid", "clinical_use": False}
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        return {
            "status": "abstained",
            "reason": "Artifact unavailable or integrity mismatch",
            "clinical_use": False,
        }
    artifact = joblib.load(path)  # trusted local operator-managed artifact, never an uploaded model
    features = artifact["features"]
    if any(set(record) != set(features) for record in body.rows):
        raise HTTPException(
            422, "Exact trained feature names required; units specified by harmonized schema"
        )
    data = pd.DataFrame(body.rows, columns=features).replace({None: np.nan})
    if (data.isna().mean(axis=1) > 0.5).any():
        return {
            "status": "abstained",
            "reason": "More than half of trained features are missing",
            "clinical_use": False,
        }
    predictions = artifact["model"].predict(data)
    result = {
        "status": "experimental_prediction",
        "clinical_use": False,
        "outcome": "PHQ9 symptom score, not diagnosis",
        "items": [
            {
                "mean": float(v),
                "interval90": [float(v - artifact["radius"]), float(v + artifact["radius"])],
            }
            for v in predictions
        ],
        "limitations": "Observational survey model; unbounded continuous approximation; calibration/transfer limitations in run report. No treatment selection.",
    }
    audit(db, user, "research.predict", row.id)
    db.commit()
    return result
