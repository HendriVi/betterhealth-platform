from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import EmailStr, Field, field_validator

from app.schemas.inputs import Strict, Timed


class Register(Strict):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    label: str = Field(min_length=1, max_length=120)
    age: int = Field(ge=18, le=120)
    consent: Literal[True]


class Reset(Strict):
    token: str
    password: str = Field(min_length=12, max_length=128)


class EmailInput(Strict):
    email: EmailStr


class EpisodeInput(Strict):
    goal: str = Field(min_length=10, max_length=2000)
    requirements: dict[
        str,
        Literal[
            "missing",
            "not_ordered",
            "not_applicable",
            "refused",
            "failed_quality",
            "pending",
            "available",
        ],
    ] = Field(default_factory=dict)
    challenges: list[dict] = Field(default_factory=list, max_length=10)
    review_at: datetime

    @field_validator("review_at")
    @classmethod
    def aware(cls, v):
        if v.tzinfo is None:
            raise ValueError("UTC offset required")
        return v


class Transition(Strict):
    state: Literal[
        "consented",
        "intake_complete",
        "baseline_collecting",
        "data_review",
        "plan_draft",
        "clinician_approved",
        "intervention_active",
        "reassessment_due",
        "maintenance",
        "closed",
        "paused",
        "withdrawn",
    ]
    version: int = Field(ge=1)
    reason: str = Field(min_length=10, max_length=2000)


class DiaryInput(Timed):
    kind: Literal[
        "checkin", "sleep", "activity", "medication_adherence", "plan_adherence", "adverse_event"
    ]
    details: dict
    external_id: str = Field(min_length=8, max_length=80)
    supersedes_id: UUID | None = None


class Review(Strict):
    reference: str = Field(min_length=10, max_length=2000)


class PackageInput(Strict):
    days: int = Field(ge=1, le=366)
    coverage: list[str] = Field(default_factory=list)
    reference: str = Field(min_length=10)


class CheckoutInput(Strict):
    offer_id: UUID
    idempotency_key: str = Field(min_length=8, max_length=80)
    order_id: UUID | None = None
    price_confirmed: Literal[True]


class OrderInput(Strict):
    offer_id: UUID
    question: str = Field(min_length=10, max_length=2000)


class Fulfill(Review):
    state: Literal[
        "authorized",
        "scheduled",
        "collected",
        "received",
        "verified",
        "reviewed",
        "released",
        "cancelled",
        "failed",
    ]
    result_observation_ids: list[UUID] = Field(default_factory=list)
