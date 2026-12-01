import json
from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from app.schemas.inputs import Strict

DOMAINS = Literal[
    "metabolic_psychiatry",
    "tbi_neurorehabilitation",
    "cognition_longevity",
    "stress_allostasis",
    "sleep",
    "neuroinflammation",
    "vascular",
]


class MechanismInput(Strict):
    domain: DOMAINS
    statement: str = Field(min_length=10, max_length=3000)
    family: Literal[
        "metabolic",
        "sleep",
        "medication",
        "psychological",
        "vascular",
        "injury",
        "neuroinflammatory",
        "neurodegenerative",
        "network",
        "environmental",
        "unknown",
    ]
    supporting_observation_ids: list[UUID]
    counterevidence_observation_ids: list[UUID]
    uncertainty: str = Field(min_length=10)
    discriminating_measure: str
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)
    cost_burden: str = "Not assessed"
    expected_timescale: str = "Not specified"
    review_criterion: str = "Clinical review required"
    status: Literal["proposed", "uncertain", "supported", "rejected"] = "proposed"
    supersedes_id: UUID | None = None

    @field_validator("evidence_ids")
    @classmethod
    def registered_evidence_ids(cls, values):
        allowed = {f"A{i}" for i in range(1, 68)}
        if not set(values) <= allowed:
            raise ValueError("Unknown evidence inventory identifier")
        return values


class FormulationInput(Strict):
    domains: list[DOMAINS] = Field(min_length=1, max_length=7)
    goal: str = Field(min_length=10)
    hypothesis_ids: list[UUID] = Field(min_length=2, max_length=7)
    outcome_codes: list[str] = Field(min_length=1, max_length=7)
    review_at: datetime
    uncertainty: str = Field(min_length=10)
    supersedes_id: UUID | None = None

    @field_validator("hypothesis_ids")
    @classmethod
    def distinct(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Distinct competing hypotheses required")
        return value

    @field_validator("review_at")
    @classmethod
    def aware(cls, value):
        if value.tzinfo is None:
            raise ValueError("Timezone offset required")
        return value


class NeuroInput(Strict):
    modality: Literal[
        "EEG",
        "qEEG",
        "ERP",
        "fNIRS",
        "neurofeedback",
        "HRV_biofeedback",
        "cognition",
        "rTMS",
        "TBS",
    ]
    measured_at: datetime
    timezone: str
    device: dict = Field(min_length=1)
    protocol: dict = Field(min_length=1)
    quality: dict = Field(min_length=1)
    provenance: dict = Field(min_length=1)
    raw_upload_id: UUID | None = None
    features: dict = Field(default_factory=dict)
    samples: list[list[float]] | None = None
    epochs: list[list[list[float]]] | None = None
    rr_ms: list[float] | None = None
    sampling_hz: float | None = Field(default=None, gt=0, le=5000)
    unit: str = Field(min_length=1, max_length=40)
    channel_names: list[str] = Field(default_factory=list, max_length=32)
    tmin: float = -0.2
    window: tuple[float, float] = (0.25, 0.5)
    chromophore: Literal["HbO", "HbR"] | None = None

    @field_validator("features", "device", "protocol", "quality", "provenance")
    @classmethod
    def finite_json(cls, value):
        try:
            json.dumps(value, allow_nan=False)
        except (ValueError, TypeError) as error:
            raise ValueError("Finite JSON metadata required") from error
        return value

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("An IANA timezone is required") from error
        return value

    @field_validator("measured_at")
    @classmethod
    def aware(cls, v):
        if v.tzinfo is None:
            raise ValueError("Offset required")
        return v


class SnapshotInput(Strict):
    version: str = Field(min_length=3, max_length=100)
    patient_ids: list[UUID] = Field(min_length=5, max_length=50)
    purpose: str = Field(min_length=10)
    permitted_use: Literal["research_only"] = "research_only"


class CandidateInput(Strict):
    snapshot_id: UUID
    version: str = Field(min_length=3, max_length=100)


class ValidationInput(Strict):
    validation_snapshot_id: UUID
    maximum_mae: float = Field(gt=0)
    minimum_coverage: float = Field(ge=0.5, le=1)
    protocol_reference: str = Field(min_length=10)


class ReviewInput(Strict):
    review_reference: str = Field(min_length=10)


class DeploymentInput(ReviewInput):
    slot: str = Field(min_length=1, max_length=80)
    mode: Literal["research_shadow"] = "research_shadow"


class DriftInput(Strict):
    reference: list[float] = Field(min_length=20, max_length=10000)
    recent: list[float] = Field(min_length=20, max_length=10000)
    reference_method: str
    recent_method: str
    reference_unit: str
    recent_unit: str
