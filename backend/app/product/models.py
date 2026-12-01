import uuid
from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base, UTCDateTime
from app.models.entities import Identity, PatientOwned


class Episode(Identity, PatientOwned, Base):
    __tablename__ = "care_episodes"
    state: Mapped[str] = mapped_column(String(40), default="invited")
    version: Mapped[int] = mapped_column(Integer, default=1)
    goal: Mapped[str] = mapped_column(Text)
    requirements: Mapped[dict] = mapped_column(JSON, default=dict)
    challenges: Mapped[list] = mapped_column(JSON, default=list)
    review_at: Mapped[datetime] = mapped_column(UTCDateTime)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class EpisodeEvent(Identity, PatientOwned, Base):
    __tablename__ = "care_episode_events"
    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("care_episodes.id"))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    from_state: Mapped[str] = mapped_column(String(40))
    to_state: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("episode_id", "version"),)


class DiaryEntry(Identity, PatientOwned, Base):
    __tablename__ = "care_diary"
    kind: Mapped[str] = mapped_column(String(40))
    measured_at: Mapped[datetime] = mapped_column(UTCDateTime)
    timezone: Mapped[str] = mapped_column(String(60))
    details: Mapped[dict] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(String(80))
    quality: Mapped[str] = mapped_column(String(40), default="self_reported")
    external_id: Mapped[str] = mapped_column(String(80))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("care_diary.id"), unique=True
    )
    status: Mapped[str] = mapped_column(String(30), default="recorded")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("patient_id", "external_id"),)


class LabReview(Identity, PatientOwned, Base):
    __tablename__ = "care_lab_reviews"
    observation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("observations.id"), unique=True)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    reference: Mapped[str] = mapped_column(Text)


class Offer(Identity, Base):
    __tablename__ = "commerce_offers"
    key: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30))
    price_centimes: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="CHF")
    requires_authorization: Mapped[bool] = mapped_column(default=True)
    approved: Mapped[bool] = mapped_column(default=False)
    sandbox_only: Mapped[bool] = mapped_column(default=True)
    terms: Mapped[dict] = mapped_column(JSON, default=dict)


class Entitlement(Identity, PatientOwned, Base):
    __tablename__ = "commerce_entitlements"
    source: Mapped[str] = mapped_column(String(30))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(30), default="active")
    features: Mapped[list] = mapped_column(JSON, default=list)
    coverage: Mapped[list] = mapped_column(JSON, default=list)
    reference: Mapped[str] = mapped_column(Text)
    checkout_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("commerce_checkouts.id"), unique=True
    )


class Checkout(Identity, PatientOwned, Base):
    __tablename__ = "commerce_checkouts"
    offer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("commerce_offers.id"))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    amount_centimes: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[str] = mapped_column(String(80))
    __table_args__ = (UniqueConstraint("patient_id", "idempotency_key"),)


class WebhookReceipt(Identity, Base):
    __tablename__ = "commerce_webhook_receipts"
    event_id: Mapped[str] = mapped_column(String(100), unique=True)
    payload_hash: Mapped[str] = mapped_column(String(64))


class DiagnosticOrder(Identity, PatientOwned, Base):
    __tablename__ = "diagnostic_orders"
    offer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("commerce_offers.id"))
    state: Mapped[str] = mapped_column(String(40), default="screening")
    checkout_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("commerce_checkouts.id"), unique=True
    )
    authorized_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class OrderEvent(Identity, PatientOwned, Base):
    __tablename__ = "diagnostic_order_events"
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("diagnostic_orders.id"))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    state: Mapped[str] = mapped_column(String(40))
    note: Mapped[str] = mapped_column(Text)
