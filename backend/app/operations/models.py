import uuid
from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base, UTCDateTime
from app.models.entities import Identity, PatientOwned


class AuditCheckpoint(Identity, Base):
    __tablename__ = "audit_checkpoints"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    event_hashes: Mapped[list] = mapped_column(JSON)
    previous_digest: Mapped[str] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))
    signature: Mapped[str] = mapped_column(String(64))
    key_id: Mapped[str] = mapped_column(String(32))


class Appointment(Identity, PatientOwned, Base):
    __tablename__ = "appointment_requests"
    kind: Mapped[str] = mapped_column(String(40))
    preferred_at: Mapped[datetime] = mapped_column(UTCDateTime)
    timezone: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(30), default="requested")
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    clinician_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("diagnostic_orders.id"))
    note: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1)


class Invoice(Identity, PatientOwned, Base):
    __tablename__ = "commerce_invoices"
    checkout_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("commerce_checkouts.id"), index=True)
    provider_reference: Mapped[str] = mapped_column(String(180), unique=True)
    number: Mapped[str] = mapped_column(String(50), unique=True)
    amount_centimes: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="CHF")
    status: Mapped[str] = mapped_column(String(20))
    details: Mapped[dict] = mapped_column(JSON)


class PaymentAttempt(Identity, PatientOwned, Base):
    __tablename__ = "payment_attempts"
    checkout_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("commerce_checkouts.id"), unique=True)
    provider: Mapped[str] = mapped_column(String(30))
    session_id: Mapped[str] = mapped_column(String(150), unique=True)
    subscription_id: Mapped[str | None] = mapped_column(String(150), unique=True)
    payment_intent_id: Mapped[str | None] = mapped_column(String(150))
    url: Mapped[str] = mapped_column(Text)


class CareSite(Identity, Base):
    __tablename__ = "care_sites"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(default=False)


class CareReferral(Identity, PatientOwned, Base):
    __tablename__ = "care_referrals"
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("care_sites.id"))
    source_org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    status: Mapped[str] = mapped_column(String(25), default="requested")
    consent_reference: Mapped[str] = mapped_column(Text)
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class PilotProtocol(Identity, Base):
    __tablename__ = "pilot_protocols"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(120))
    target_size: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(25), default="draft")
    config: Mapped[dict] = mapped_column(JSON)
    review: Mapped[dict] = mapped_column(JSON, default=dict)


class PilotEnrollment(Identity, PatientOwned, Base):
    __tablename__ = "pilot_enrollments"
    protocol_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pilot_protocols.id"))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime)
    arm: Mapped[str] = mapped_column(String(40))
    research: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(25), default="active")
    __table_args__ = (UniqueConstraint("protocol_id", "patient_id"),)


class PilotVisit(Identity, PatientOwned, Base):
    __tablename__ = "pilot_visits"
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pilot_enrollments.id"))
    week: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    measured_at: Mapped[datetime] = mapped_column(UTCDateTime)
    timezone: Mapped[str] = mapped_column(String(60))
    details: Mapped[dict] = mapped_column(JSON)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("enrollment_id", "week", "revision"),)
