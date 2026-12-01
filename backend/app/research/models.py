"""Research records are distinct from clinical predictions and prescribing tables."""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base, UTCDateTime
from app.models.entities import Identity, PatientOwned


class ResearchDataset(Identity, Base):
    __tablename__ = "research_datasets"
    key: Mapped[str] = mapped_column(String(100), unique=True)
    version: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(Text)
    access: Mapped[str] = mapped_column(String(40))
    license: Mapped[str] = mapped_column(String(200))
    commercial_use: Mapped[str] = mapped_column(String(60))
    metadata_record: Mapped[dict] = mapped_column(JSON)


class EvidenceStudy(Identity, Base):
    __tablename__ = "evidence_studies"
    doi: Mapped[str] = mapped_column(String(160), unique=True)
    title: Mapped[str] = mapped_column(Text)
    design: Mapped[str] = mapped_column(String(80))
    population: Mapped[str] = mapped_column(Text)
    sample_size: Mapped[int | None] = mapped_column(Integer)
    cohort_family: Mapped[str] = mapped_column(String(120))
    evidence: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (CheckConstraint("sample_size IS NULL OR sample_size > 0"),)


class EvidenceEstimate(Identity, Base):
    __tablename__ = "evidence_estimates"
    study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence_studies.id"), index=True)
    outcome: Mapped[str] = mapped_column(String(160))
    estimate: Mapped[dict] = mapped_column(JSON)
    prior_eligible: Mapped[bool] = mapped_column(Boolean, default=False)


class ResearchCohort(Identity, Base):
    __tablename__ = "research_cohorts"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("research_datasets.id"))
    name: Mapped[str] = mapped_column(String(200))
    definition: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[dict] = mapped_column(JSON)
    # Paths are operator-controlled, never arbitrary client paths or URLs.
    artifact_key: Mapped[str | None] = mapped_column(String(200))


class ResearchRun(Identity, Base):
    __tablename__ = "research_runs"
    patient_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("patients.id"), index=True)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    cohort_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("research_cohorts.id"))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(100))
    version: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(40), default="experimental")
    manifest: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)


class ClinicalHypothesis(Identity, PatientOwned, Base):
    __tablename__ = "research_hypotheses"
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    family: Mapped[str] = mapped_column(String(60))
    statement: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="proposed")
    evidence: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("research_hypotheses.id"), unique=True
    )


class NOf1Experiment(Identity, PatientOwned, Base):
    __tablename__ = "n_of_1_experiments"
    clinician_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    protocol: Mapped[dict] = mapped_column(JSON)
    baseline_start: Mapped[datetime] = mapped_column(UTCDateTime)
    baseline_end: Mapped[datetime] = mapped_column(UTCDateTime)
    intervention_start: Mapped[datetime] = mapped_column(UTCDateTime)
    intervention_end: Mapped[datetime] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(40), default="planned")
    __table_args__ = (
        CheckConstraint("baseline_end > baseline_start"),
        CheckConstraint("intervention_end > intervention_start"),
        CheckConstraint("intervention_start >= baseline_end"),
    )


class IndividualBelief(Identity, PatientOwned, Base):
    __tablename__ = "individual_bayesian_beliefs"
    clinician_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    parameter: Mapped[str] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(50))
    state: Mapped[dict] = mapped_column(JSON)
    provenance: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("patient_id", "parameter"),)


class BeliefUpdate(Identity, Base):
    __tablename__ = "individual_belief_updates"
    belief_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("individual_bayesian_beliefs.id"), index=True
    )
    observation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("observations.id"))
    posterior: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("belief_id", "observation_id"),)


class ResearchRecommendation(Identity, PatientOwned, Base):
    __tablename__ = "research_recommendations"
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("research_runs.id"))
    content: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(30), default="draft")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
