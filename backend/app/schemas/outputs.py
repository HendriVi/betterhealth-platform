from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PatientOutput(Output):
    id: UUID
    org_id: UUID
    user_id: UUID | None
    label: str
    age: int | None
    sex: str | None
    synthetic: bool
    created_at: datetime
    deleted_at: datetime | None


class ObservationOutput(Output):
    id: UUID
    patient_id: UUID
    kind: str
    code: str
    value: float
    unit: str
    measured_at: datetime
    timezone: str
    source: str
    quality: str
    provenance: dict
    details: dict
    external_id: str
    supersedes_id: UUID | None
    created_at: datetime


class PlanOutput(Output):
    id: UUID
    patient_id: UUID
    version: int
    supersedes_id: UUID | None
    strategy: str
    status: str
    content: dict
    constraints: dict
    created_by: UUID
    created_at: datetime


class TokenOutput(Output):
    access_token: str
    refresh_token: str
    token_type: str
    expires_in: int


class ErrorDetail(Output):
    code: str
    message: str


class ErrorOutput(Output):
    error: ErrorDetail
