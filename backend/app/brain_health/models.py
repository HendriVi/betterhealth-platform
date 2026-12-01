import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base, UTCDateTime
from app.models.entities import Identity, PatientOwned


class BrainFormulation(Identity, PatientOwned, Base):
    __tablename__ = "brain_formulations"
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    domains: Mapped[list] = mapped_column(JSON)
    goal: Mapped[str] = mapped_column(Text)
    hypothesis_ids: Mapped[list] = mapped_column(JSON)
    outcome_codes: Mapped[list] = mapped_column(JSON)
    review_at: Mapped[datetime] = mapped_column(UTCDateTime)
    version: Mapped[int] = mapped_column(Integer, default=1)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("brain_formulations.id"), unique=True
    )
    uncertainty: Mapped[str] = mapped_column(Text)


class NeuroRecording(Identity, PatientOwned, Base):
    __tablename__ = "neuro_recordings"
    modality: Mapped[str] = mapped_column(String(40), index=True)
    measured_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    timezone: Mapped[str] = mapped_column(String(60))
    device: Mapped[dict] = mapped_column(JSON)
    protocol: Mapped[dict] = mapped_column(JSON)
    quality: Mapped[dict] = mapped_column(JSON)
    provenance: Mapped[dict] = mapped_column(JSON)
    features: Mapped[dict] = mapped_column(JSON)
    raw_upload_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("uploads.id"))
    processing_version: Mapped[str] = mapped_column(String(100))
    validation_status: Mapped[str] = mapped_column(String(40), default="experimental")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class AdaptiveMealState(Identity, PatientOwned, Base):
    __tablename__ = "adaptive_meal_states"
    model_version: Mapped[str] = mapped_column(String(100))
    state: Mapped[dict] = mapped_column(JSON)
    provenance: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("patient_id", "model_version"),)


class AdaptiveMealUpdate(Identity, Base):
    __tablename__ = "adaptive_meal_updates"
    state_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("adaptive_meal_states.id"), index=True)
    meal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meals.id"))
    measured_response: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("state_id", "meal_id"),)


class LearningSnapshot(Identity, Base):
    __tablename__ = "learning_snapshots"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    version: Mapped[str] = mapped_column(String(100), unique=True)
    manifest: Mapped[dict] = mapped_column(JSON)
    digest: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(40), default="quarantined")


class LearningMember(Base):
    __tablename__ = "learning_members"
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learning_snapshots.id"), primary_key=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id"), primary_key=True)
    research_consent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("consents.id"))
    measurement_ids: Mapped[list] = mapped_column(JSON)


class LearningCandidate(Identity, Base):
    __tablename__ = "learning_candidates"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    snapshot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("learning_snapshots.id"))
    version: Mapped[str] = mapped_column(String(100), unique=True)
    status: Mapped[str] = mapped_column(String(40), default="proposed")
    artifact_hash: Mapped[str | None] = mapped_column(String(64))
    evaluation: Mapped[dict] = mapped_column(JSON, default=dict)
    model_state: Mapped[dict] = mapped_column(JSON, default=dict)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    review_reference: Mapped[str | None] = mapped_column(Text)


class ModelDeployment(Identity, Base):
    __tablename__ = "model_deployments"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    slot: Mapped[str] = mapped_column(String(80))
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("learning_candidates.id"))
    previous_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("learning_candidates.id"))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    mode: Mapped[str] = mapped_column(String(30), default="research_shadow")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (
        Index(
            "uq_active_model_deployment",
            "org_id",
            "slot",
            unique=True,
            postgresql_where=active.is_(True),
            sqlite_where=active.is_(True),
        ),
    )


class DriftEvent(Identity, Base):
    __tablename__ = "model_drift_events"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("learning_candidates.id"))
    result: Mapped[dict] = mapped_column(JSON)
