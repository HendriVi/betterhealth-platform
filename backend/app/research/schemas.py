from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from app.schemas.inputs import Strict


class CohortInput(Strict):
    dataset_key: str
    name: str = Field(min_length=1, max_length=200)
    definition: dict


class HypothesisInput(Strict):
    family: Literal[
        "metabolic", "sleep", "medication", "psychological", "other_medical", "environmental"
    ]
    statement: str = Field(min_length=10, max_length=3000)
    status: Literal["proposed", "supported", "uncertain", "rejected"] = "proposed"
    evidence: dict
    supersedes_id: UUID | None = None


class Protocol(Strict):
    outcome_code: str
    unit: str
    anticipated_direction: Literal["increase", "decrease", "stability"]
    hypotheses: list[str] = Field(min_length=2, max_length=7)
    intervention: str = Field(min_length=3)
    confounder_codes: list[str] = Field(max_length=5)
    adherence: float = Field(ge=0, le=1)
    review_reference: str = Field(min_length=10)
    safety_authorization: str | None = None


class ExperimentInput(Strict):
    protocol: Protocol
    baseline_start: datetime
    baseline_end: datetime
    intervention_start: datetime
    intervention_end: datetime

    @field_validator("baseline_start", "baseline_end", "intervention_start", "intervention_end")
    @classmethod
    def aware(cls, value):
        if value.tzinfo is None:
            raise ValueError("UTC offset required")
        return value


class BeliefInput(Strict):
    parameter: str
    unit: str
    mean: float
    variance: float = Field(gt=0)
    provenance: dict = Field(min_length=1)


class UpdateInput(Strict):
    observation_id: UUID
    independent_measurement_variance: float = Field(gt=0)
    independence_justification: str = Field(min_length=15)


class MeasurementCandidate(Strict):
    name: str
    sensitivity: float
    noise_variance: float = Field(gt=0)
    reliability: float = Field(ge=0, le=1)
    relevance: float = Field(ge=0, le=1)
    cost: float = Field(ge=0)
    burden: float = Field(ge=0)
    cost_weight: float = Field(ge=0)
    burden_weight: float = Field(ge=0)


class VOIInput(Strict):
    belief_id: UUID
    candidates: list[MeasurementCandidate] = Field(min_length=1, max_length=20)


class RecommendationInput(Strict):
    run_id: UUID | None = None
    content: dict = Field(min_length=1)


class RunInput(Strict):
    kind: Literal["public_nhanes_baseline"]
    cohort_id: UUID


class ConnectionInput(Strict):
    source_run_id: UUID
    target_run_id: UUID


class ResearchPredictionInput(Strict):
    model: Literal["conventional", "plus_metabolic"] = "plus_metabolic"
    rows: list[dict[str, float | None]] = Field(min_length=1, max_length=100)
