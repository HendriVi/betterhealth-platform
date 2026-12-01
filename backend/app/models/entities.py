import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base, UTCDateTime, utcnow


class Identity:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Organization(Identity, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(200))


class User(Identity, Base):
    __tablename__ = "users"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(30))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    mfa_secret: Mapped[str | None] = mapped_column(Text)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (
        CheckConstraint("role IN ('admin','clinician','dietitian','patient','researcher')"),
    )


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role: Mapped[str] = mapped_column(String(30), primary_key=True)
    permission: Mapped[str] = mapped_column(String(60), primary_key=True)


class Patient(Identity, Base):
    __tablename__ = "patients"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), unique=True)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    label: Mapped[str] = mapped_column(String(200))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(50))
    __table_args__ = (CheckConstraint("age IS NULL OR (age >= 18 AND age <= 120)"),)


class Assignment(Base):
    __tablename__ = "assignments"
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id"), primary_key=True)
    clinician_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)


class SessionToken(Identity, Base):
    __tablename__ = "sessions"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class ActionToken(Identity, Base):
    __tablename__ = "action_tokens"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    purpose: Mapped[str] = mapped_column(String(30))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class PatientOwned:
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id"), index=True)


class Consent(Identity, PatientOwned, Base):
    __tablename__ = "consents"
    kind: Mapped[str] = mapped_column(String(30))
    granted: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[str] = mapped_column(String(40))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("kind IN ('data_processing','research')"),)


class Onboarding(Identity, PatientOwned, Base):
    __tablename__ = "onboarding"
    details: Mapped[dict] = mapped_column(JSON)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)


class Observation(Identity, PatientOwned, Base):
    """Atomic numeric clinical observation; domain-specific records link to this common envelope."""

    __tablename__ = "observations"
    kind: Mapped[str] = mapped_column(String(60), index=True)
    code: Mapped[str] = mapped_column(String(100), index=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(40))
    measured_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    timezone: Mapped[str] = mapped_column(String(60))
    source: Mapped[str] = mapped_column(String(100))
    quality: Mapped[str] = mapped_column(String(30), default="unverified")
    provenance: Mapped[dict] = mapped_column(JSON)
    external_id: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("observations.id"), unique=True
    )
    __table_args__ = (
        UniqueConstraint("patient_id", "source", "external_id"),
        Index("ix_observation_patient_kind_time", "patient_id", "kind", "measured_at"),
    )


class MedicalHistory(Identity, PatientOwned, Base):
    __tablename__ = "medical_history"
    code: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)
    onset_at: Mapped[datetime] = mapped_column(UTCDateTime)
    source: Mapped[str] = mapped_column(String(100))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class Medication(Identity, PatientOwned, Base):
    __tablename__ = "medications"
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(40))
    dose: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(40))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    source: Mapped[str] = mapped_column(String(100))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class Sensor(Identity, PatientOwned, Base):
    __tablename__ = "sensors"
    provider: Mapped[str] = mapped_column(String(100))
    external_id: Mapped[str] = mapped_column(String(100))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    __table_args__ = (UniqueConstraint("patient_id", "provider", "external_id"),)


class GlucoseReading(Base):
    __tablename__ = "glucose_readings"
    observation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("observations.id"), primary_key=True
    )
    sensor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sensors.id"))


class LabResult(Base):
    __tablename__ = "lab_results"
    observation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("observations.id"), primary_key=True
    )
    fasting: Mapped[bool] = mapped_column(Boolean, default=False)
    specimen_id: Mapped[str] = mapped_column(String(100))
    methodology: Mapped[str] = mapped_column(String(200))
    reference_low: Mapped[float | None] = mapped_column(Float)
    reference_high: Mapped[float | None] = mapped_column(Float)


class MicrobiomeSample(Identity, PatientOwned, Base):
    __tablename__ = "microbiome_samples"
    collected_at: Mapped[datetime] = mapped_column(UTCDateTime)
    timezone: Mapped[str] = mapped_column(String(60))
    methodology: Mapped[str] = mapped_column(String(100))
    database_version: Mapped[str] = mapped_column(String(100))
    batch: Mapped[str] = mapped_column(String(100))
    provenance: Mapped[dict] = mapped_column(JSON)
    quality: Mapped[str] = mapped_column(String(40), default="unverified")


class MicrobiomeFeature(Identity, Base):
    __tablename__ = "microbiome_features"
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("microbiome_samples.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(500))
    abundance: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(40))
    __table_args__ = (
        UniqueConstraint("sample_id", "kind", "name"),
        CheckConstraint("abundance >= 0"),
    )


class Food(Identity, Base):
    __tablename__ = "foods"
    name: Mapped[str] = mapped_column(String(300), index=True)
    barcode: Mapped[str | None] = mapped_column(String(80), index=True)
    source: Mapped[str] = mapped_column(String(100))
    source_version: Mapped[str] = mapped_column(String(100))
    source_record: Mapped[dict] = mapped_column(JSON)
    license: Mapped[str] = mapped_column(String(200))
    allergen_reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    allergens: Mapped[list] = mapped_column(JSON, default=list)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    price_per_100g: Mapped[float | None] = mapped_column(Float)
    __table_args__ = (UniqueConstraint("source", "source_version", "name"),)


class Nutrient(Base):
    __tablename__ = "nutrients"
    food_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("foods.id"), primary_key=True)
    code: Mapped[str] = mapped_column(String(80), primary_key=True)
    per_100g: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(30))
    __table_args__ = (CheckConstraint("per_100g >= 0"),)


class Recipe(Identity, Base):
    __tablename__ = "recipes"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    servings: Mapped[int] = mapped_column(Integer)
    preparation: Mapped[str] = mapped_column(Text)
    __table_args__ = (CheckConstraint("servings > 0"),)


class RecipeIngredient(Base):
    __tablename__ = "recipe_ingredients"
    recipe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipes.id"), primary_key=True)
    food_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("foods.id"), primary_key=True)
    grams: Mapped[float] = mapped_column(Float)
    __table_args__ = (CheckConstraint("grams > 0"),)


class Meal(Identity, PatientOwned, Base):
    __tablename__ = "meals"
    consumed_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    timezone: Mapped[str] = mapped_column(String(60))
    source: Mapped[str] = mapped_column(String(80))
    quality: Mapped[str] = mapped_column(String(40))
    provenance: Mapped[dict] = mapped_column(JSON)
    preparation: Mapped[str] = mapped_column(Text)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("meals.id"), unique=True)


class MealItem(Identity, Base):
    __tablename__ = "meal_items"
    meal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meals.id"), index=True)
    food_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("foods.id"))
    grams: Mapped[float] = mapped_column(Float)
    __table_args__ = (CheckConstraint("grams > 0"),)


class Assessment(Identity, PatientOwned, Base):
    __tablename__ = "assessments"
    instrument: Mapped[str] = mapped_column(String(60))
    version: Mapped[str] = mapped_column(String(80))
    completed_at: Mapped[datetime] = mapped_column(UTCDateTime)
    timezone: Mapped[str] = mapped_column(String(60))
    responses: Mapped[dict] = mapped_column(JSON)
    score: Mapped[float | None] = mapped_column(Float)
    conditions: Mapped[dict] = mapped_column(JSON)
    review_required: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(80))


class Escalation(Identity, PatientOwned, Base):
    __tablename__ = "escalations"
    assessment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assessments.id"))
    status: Mapped[str] = mapped_column(String(40), default="pending")
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    policy_version: Mapped[str] = mapped_column(String(80))


class Treatment(Identity, PatientOwned, Base):
    __tablename__ = "treatments"
    kind: Mapped[str] = mapped_column(String(100))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    clinician_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    parameters: Mapped[dict] = mapped_column(JSON)
    adherence: Mapped[float | None] = mapped_column(Float)
    adverse_effects: Mapped[str] = mapped_column(Text, default="")


class Outcome(Identity, PatientOwned, Base):
    __tablename__ = "outcomes"
    treatment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("treatments.id"))
    observation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("observations.id"))
    period: Mapped[str] = mapped_column(String(30))


class ModelVersion(Identity, Base):
    __tablename__ = "model_versions"
    name: Mapped[str] = mapped_column(String(100))
    version: Mapped[str] = mapped_column(String(100), unique=True)
    status: Mapped[str] = mapped_column(String(30), default="experimental")
    manifest: Mapped[dict] = mapped_column(JSON)
    artifact_path: Mapped[str | None] = mapped_column(Text)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class Prediction(Identity, PatientOwned, Base):
    __tablename__ = "predictions"
    model_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_versions.id"))
    meal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meals.id"))
    mode: Mapped[str] = mapped_column(String(40))
    result: Mapped[dict] = mapped_column(JSON)


class Analysis(Identity, PatientOwned, Base):
    __tablename__ = "analyses"
    version: Mapped[str] = mapped_column(String(60))
    result: Mapped[dict] = mapped_column(JSON)
    adjustment_variables: Mapped[list] = mapped_column(JSON)


class NutritionPlan(Identity, PatientOwned, Base):
    __tablename__ = "nutrition_plans"
    version: Mapped[int] = mapped_column(Integer, default=1)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("nutrition_plans.id"), unique=True
    )
    strategy: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(40), default="draft")
    content: Mapped[dict] = mapped_column(JSON)
    constraints: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class ClinicalApproval(Identity, Base):
    __tablename__ = "clinical_approvals"
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("nutrition_plans.id"), unique=True)
    clinician_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    rationale: Mapped[str] = mapped_column(Text)


class Upload(Identity, PatientOwned, Base):
    __tablename__ = "uploads"
    object_key: Mapped[str] = mapped_column(String(300), unique=True)
    content_type: Mapped[str] = mapped_column(String(100))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(40), default="quarantined")


class Job(Identity, PatientOwned, Base):
    __tablename__ = "jobs"
    kind: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(30), default="queued")
    result: Mapped[dict] = mapped_column(JSON, default=dict)


class Audit(Identity, Base):
    __tablename__ = "audit_logs"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    patient_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("patients.id"), index=True)
    action: Mapped[str] = mapped_column(String(100))
    resource_id: Mapped[str] = mapped_column(String(100))
