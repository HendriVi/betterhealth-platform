"""Precision-nutrition persistence. Reuses patients, meals, foods, observations, episodes, plans.

No table here duplicates a patient, food, meal or measurement. Response records are derived,
recomputable caches keyed to an existing meal and an explicit convention version.
"""

import uuid
from datetime import datetime

from app.database.session import Base, UTCDateTime
from app.models.entities import Identity, PatientOwned
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column


class ChallengeProtocol(Identity, Base):
    """Organization-level standardized meal challenge definition (never auto-prescribed)."""

    __tablename__ = "meal_challenge_protocols"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    key: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = mapped_column(String(200))
    items: Mapped[list] = mapped_column(JSON)  # [{food_id, grams}]
    available_carbohydrate_g: Mapped[float | None] = mapped_column(Float)
    instructions: Mapped[str] = mapped_column(Text)
    eligibility: Mapped[dict] = mapped_column(JSON)
    recording_requirements: Mapped[dict] = mapped_column(JSON)
    target_repeats: Mapped[int] = mapped_column(Integer, default=2)
    repeatability_criteria: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (
        UniqueConstraint("org_id", "key", "version"),
        CheckConstraint("target_repeats >= 1 AND target_repeats <= 6"),
    )


class MealChallenge(Identity, PatientOwned, Base):
    """A clinician-authorized challenge occasion for one patient, linked to a recorded meal."""

    __tablename__ = "meal_challenges"
    protocol_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meal_challenge_protocols.id"))
    episode_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("care_episodes.id"))
    scheduled_for: Mapped[datetime] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(30), default="scheduled")
    authorized_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    eligibility_review: Mapped[dict] = mapped_column(JSON)
    meal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("meals.id"), unique=True)
    conditions: Mapped[dict] = mapped_column(JSON, default=dict)
    __table_args__ = (
        CheckConstraint("status IN ('scheduled','recorded','invalidated','cancelled','declined')"),
    )


class MealResponseRecord(Identity, PatientOwned, Base):
    """Derived measured response of a confirmed meal under one convention (recomputable)."""

    __tablename__ = "meal_response_records"
    meal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meals.id"), index=True)
    convention: Mapped[str] = mapped_column(String(100))
    engine_version: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(40))
    iauc_positive: Mapped[float | None] = mapped_column(Float)
    quality_grade: Mapped[str | None] = mapped_column(String(4))
    fingerprint: Mapped[str] = mapped_column(String(64))
    composition: Mapped[dict] = mapped_column(JSON)
    response: Mapped[dict] = mapped_column(JSON)
    context: Mapped[dict] = mapped_column(JSON)
    input_sha256: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("meal_id", "convention"),)


class ProspectiveAnalysis(Identity, PatientOwned, Base):
    """A comparison of proposed (NOT consumed) meals. Never creates a Meal row."""

    __tablename__ = "prospective_meal_analyses"
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    mode: Mapped[str] = mapped_column(String(30))
    request: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (CheckConstraint("consumed = false"),)


class IndividualCalibration(Identity, PatientOwned, Base):
    """Experimental individual response model state. Research-only until independently validated."""

    __tablename__ = "individual_calibrations"
    method: Mapped[str] = mapped_column(String(60))
    target_convention: Mapped[str] = mapped_column(String(100))
    feature_version: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), default="experimental")
    n_meals: Mapped[int] = mapped_column(Integer)
    state: Mapped[dict] = mapped_column(JSON)
    evaluation: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("individual_calibrations.id"), unique=True
    )
    __table_args__ = (CheckConstraint("status IN ('experimental','abstained','retired')"),)


class RecipeProfile(Base):
    """Planning attributes for an existing recipe (meal slots, preparation time, tags)."""

    __tablename__ = "recipe_profiles"
    recipe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipes.id"), primary_key=True)
    meal_types: Mapped[list] = mapped_column(JSON)
    prep_minutes: Mapped[int | None] = mapped_column(Integer)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    cuisine: Mapped[str | None] = mapped_column(String(80))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("prep_minutes IS NULL OR prep_minutes >= 0"),)


class MealStartConfirmation(Identity, PatientOwned, Base):
    """Start-of-meal confirmation. `server_received_at` is set by the server, never the client.

    Self-reported times (`reported_start_at`, `device_recorded_at`, photo metadata) are kept
    separate from the server receipt and from an independently observed (supervised) start.
    Append-only: corrections create a new row that supersedes the previous one.
    """

    __tablename__ = "meal_start_confirmations"
    server_received_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    reported_start_at: Mapped[datetime] = mapped_column(UTCDateTime)
    device_recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    capture_mode: Mapped[str] = mapped_column(String(30))
    photo: Mapped[dict | None] = mapped_column(JSON)
    challenge_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("meal_challenges.id"))
    meal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("meals.id"), index=True)
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    supervised_start_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    supervised_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    supervised_recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    supervision_mode: Mapped[str | None] = mapped_column(String(30))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("meal_start_confirmations.id"), unique=True
    )
    correction_reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint("capture_mode IN ('realtime','offline_queue','supervised_only')"),
        CheckConstraint(
            "supervision_mode IS NULL OR supervision_mode IN ('in_person','video_call')"
        ),
    )


class StudyPeriod(Identity, PatientOwned, Base):
    """A participant's phase in a prospective study (calibration, intervention, evaluation)."""

    __tablename__ = "study_periods"
    study_key: Mapped[str] = mapped_column(String(80), index=True)
    phase: Mapped[str] = mapped_column(String(30))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    arm: Mapped[str | None] = mapped_column(String(40))
    protocol_preset: Mapped[str | None] = mapped_column(String(30))
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("study_periods.id"), unique=True
    )
    __table_args__ = (
        CheckConstraint("phase IN ('calibration','intervention','evaluation','follow_up')"),
        CheckConstraint("ends_at > starts_at"),
    )
