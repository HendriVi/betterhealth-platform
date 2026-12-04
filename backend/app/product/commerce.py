"""Local payment sandbox. No real payment provider or laboratory is contacted."""

import hashlib
import hmac
import json
import time
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes import encoded
from app.authentication.security import access_patient, audit, clinician, current_user
from app.core.config import get_settings
from app.database.session import get_db, utcnow
from app.models.entities import Observation
from app.product.models import (
    Checkout,
    DiagnosticOrder,
    Entitlement,
    LabReview,
    Offer,
    OrderEvent,
    WebhookReceipt,
)
from app.product.routes import owned
from app.product.schemas import CheckoutInput, Fulfill, OrderInput, PackageInput, Review

router = APIRouter(prefix="/commerce", tags=["sandbox commerce"])
DB = Depends(get_db)
AUTH = Depends(current_user)


def sandbox():
    if (
        get_settings().environment not in {"development", "test"}
        and not get_settings().synthetic_preview
    ):
        raise HTTPException(503, "Production commerce is not activated")


def active_entitlements(db, pid):
    return list(
        db.scalars(
            select(Entitlement).where(
                Entitlement.patient_id == pid,
                Entitlement.status.in_(["active", "cancelling"]),
                Entitlement.starts_at <= utcnow(),
                Entitlement.ends_at > utcnow(),
            )
        )
    )


@router.get("/catalog")
def catalog(user=AUTH, db: Session = DB):
    sandbox()
    return {
        "items": [
            encoded(o)
            for o in db.scalars(
                select(Offer).where(Offer.approved.is_(True), Offer.sandbox_only.is_(True))
            )
        ],
        "mode": "sandbox",
        "provider": get_settings().payment_provider,
        "notice": "Illustrative CHF prices; no real charge, medical order or partner integration",
    }


@router.get("/patients/{patient_id}/entitlements")
def entitlements(patient_id: UUID, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id, False)
    rows = active_entitlements(db, patient_id)
    return {
        "premium": any("premium" in e.features for e in rows),
        "items": [
            encoded(e)
            for e in db.scalars(select(Entitlement).where(Entitlement.patient_id == patient_id))
        ],
        "always_available": [
            "own_records",
            "medication_diary",
            "safety_information",
            "clinical_communication",
            "export",
        ],
        "mode": "sandbox",
    }


@router.post("/patients/{patient_id}/packages", status_code=201)
def package(patient_id: UUID, body: PackageInput, user=AUTH, db: Session = DB):
    clinician(user)
    access_patient(db, user, patient_id, False)
    row = Entitlement(
        patient_id=patient_id,
        source="clinical_package",
        starts_at=utcnow(),
        ends_at=utcnow() + timedelta(days=body.days),
        features=["premium"],
        coverage=body.coverage,
        reference=body.reference,
    )
    db.add(row)
    db.flush()
    audit(db, user, "entitlement.package", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.post("/patients/{patient_id}/orders", status_code=201)
def order(patient_id: UUID, body: OrderInput, user=AUTH, db: Session = DB):
    sandbox()
    access_patient(db, user, patient_id)
    offer = db.get(Offer, body.offer_id)
    if (
        not offer
        or not offer.approved
        or offer.kind not in {"diagnostic", "consultation"}
        or not offer.sandbox_only
    ):
        raise HTTPException(404, "Approved sandbox offer not found")
    row = DiagnosticOrder(
        patient_id=patient_id,
        offer_id=offer.id,
        state="screening",
        details={
            "question": body.question,
            "sandbox": True,
            "partner": "manual test fulfillment; no contracted laboratory",
        },
    )
    db.add(row)
    db.flush()
    audit(db, user, "diagnostic.request", row.id, patient_id)
    db.commit()
    return encoded(row)


@router.get("/patients/{patient_id}/orders")
def orders(patient_id: UUID, user=AUTH, db: Session = DB):
    access_patient(db, user, patient_id, False)
    return {
        "items": [
            encoded(r)
            for r in db.scalars(
                select(DiagnosticOrder).where(DiagnosticOrder.patient_id == patient_id)
            )
        ]
    }


@router.post("/orders/{order_id}/fulfill")
def fulfill(order_id: UUID, body: Fulfill, user=AUTH, db: Session = DB):
    sandbox()
    clinician(user)
    row = owned(db, user, DiagnosticOrder, order_id)
    chain = {
        "screening": "authorized",
        "paid": "scheduled",
        "covered": "scheduled",
        "scheduled": "collected",
        "collected": "received",
        "received": "verified",
        "verified": "reviewed",
        "reviewed": "released",
    }
    offer = db.get(Offer, row.offer_id)
    if not offer:
        raise HTTPException(409, "Offer no longer available")
    if offer.kind == "consultation":
        chain = {
            "screening": "authorized",
            "paid": "scheduled",
            "covered": "scheduled",
            "scheduled": "reviewed",
            "reviewed": "released",
        }
    if body.state not in {"cancelled", "failed"} and chain.get(row.state) != body.state:
        raise HTTPException(409, "Invalid fulfillment transition")
    if row.state in {"cancelled", "failed", "refunded", "released"}:
        raise HTTPException(409, "Order is closed")
    if body.state == "authorized":
        row.authorized_by = user.id
    if body.state in {"verified", "reviewed", "released"} and offer.kind == "diagnostic":
        refs = body.result_observation_ids or [
            UUID(v) for v in row.details.get("result_observation_ids", [])
        ]
        if not refs:
            raise HTTPException(
                409, "Verified result records are required; do not fabricate results"
            )
        for rid in refs:
            observation = db.get(Observation, rid)
            review = db.scalar(select(LabReview).where(LabReview.observation_id == rid))
            if not observation or observation.patient_id != row.patient_id or not review:
                raise HTTPException(409, "Authorized patient laboratory verification required")
        row.details = {**row.details, "result_observation_ids": [str(v) for v in refs]}
    row.state = body.state
    db.add(
        OrderEvent(
            patient_id=row.patient_id,
            order_id=row.id,
            actor_id=user.id,
            state=body.state,
            note=body.reference,
        )
    )
    audit(db, user, "diagnostic." + body.state, row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.post("/patients/{patient_id}/checkouts", status_code=201)
def checkout(patient_id: UUID, body: CheckoutInput, user=AUTH, db: Session = DB):
    sandbox()
    access_patient(db, user, patient_id)
    offer = db.get(Offer, body.offer_id)
    if not offer or not offer.approved or not offer.sandbox_only:
        raise HTTPException(404, "Approved sandbox offer not found")
    prior = db.scalar(
        select(Checkout).where(
            Checkout.patient_id == patient_id, Checkout.idempotency_key == body.idempotency_key
        )
    )
    if prior:
        if prior.offer_id != offer.id:
            raise HTTPException(409, "Idempotency key conflict")
        return encoded(prior)
    active = active_entitlements(db, patient_id)
    if offer.kind == "subscription" and any("premium" in e.features for e in active):
        raise HTTPException(409, "Already covered; no duplicate premium subscription")
    diagnostic = owned(db, user, DiagnosticOrder, body.order_id) if body.order_id else None
    if offer.kind in {"diagnostic", "consultation"} and (
        not diagnostic
        or diagnostic.patient_id != patient_id
        or diagnostic.offer_id != offer.id
        or diagnostic.state != "authorized"
    ):
        raise HTTPException(
            409, "Clinician suitability authorization and price confirmation required"
        )
    if diagnostic and any(offer.key in e.coverage for e in active):
        diagnostic.state = "covered"
        audit(db, user, "diagnostic.package_coverage", diagnostic.id, patient_id)
        db.commit()
        return {
            "covered": True,
            "order": encoded(diagnostic),
            "amount_centimes": 0,
            "status": "covered",
        }
    row = Checkout(
        patient_id=patient_id,
        offer_id=offer.id,
        amount_centimes=offer.price_centimes,
        idempotency_key=body.idempotency_key,
    )
    db.add(row)
    db.flush()
    if diagnostic:
        diagnostic.checkout_id = row.id
    audit(db, user, "checkout.sandbox.create", row.id, patient_id)
    db.commit()
    return encoded(row)


def signature(body, timestamp):
    key = get_settings().secret_key + ":sandbox-payments-v1"
    return hmac.new(key.encode(), str(timestamp).encode() + b"." + body, hashlib.sha256).hexdigest()


def process_event(db, body, header):
    sandbox()
    try:
        stamp, mac = header.split(".", 1)
        if abs(time.time() - int(stamp)) > 300 or not hmac.compare_digest(
            signature(body, stamp), mac
        ):
            raise ValueError()
        payload = json.loads(body)
        if set(payload) != {"event_id", "checkout_id", "status"} or payload["status"] not in {
            "paid",
            "refunded",
            "failed",
        }:
            raise ValueError()
        event_id = str(payload["event_id"])
        if not 1 <= len(event_id) <= 100:
            raise ValueError()
        checkout_id = UUID(payload["checkout_id"])
    except (ValueError, TypeError, KeyError):
        raise HTTPException(400, "Invalid or expired signed sandbox webhook") from None
    digest = hashlib.sha256(body).hexdigest()
    receipt = db.scalar(select(WebhookReceipt).where(WebhookReceipt.event_id == event_id))
    if receipt:
        if receipt.payload_hash != digest:
            raise HTTPException(409, "Webhook identity reused with different content")
        return {"duplicate": True}
    row = db.scalar(select(Checkout).where(Checkout.id == checkout_id).with_for_update())
    if not row:
        raise HTTPException(404, "Checkout not found")
    if (row.status, payload["status"]) not in {
        ("pending", "paid"),
        ("pending", "failed"),
        ("paid", "refunded"),
    }:
        raise HTTPException(409, "Invalid payment transition")
    row.status = payload["status"]
    offer = db.get(Offer, row.offer_id)
    if row.status == "paid" and offer.kind == "subscription":
        db.add(
            Entitlement(
                patient_id=row.patient_id,
                source="subscription",
                starts_at=utcnow(),
                ends_at=utcnow() + timedelta(days=30),
                features=["premium"],
                coverage=[],
                reference="Sandbox payment; no real charge",
                checkout_id=row.id,
            )
        )
    if row.status == "refunded":
        for grant in db.scalars(select(Entitlement).where(Entitlement.checkout_id == row.id)):
            grant.status = "refunded"
    for diagnostic in db.scalars(
        select(DiagnosticOrder).where(DiagnosticOrder.checkout_id == row.id)
    ):
        diagnostic.state = row.status
    db.add(WebhookReceipt(event_id=event_id, payload_hash=digest))
    from app.operations.models import PaymentAttempt
    from app.operations.payments import invoice_for

    if row.status in {"paid", "refunded"} and not db.scalar(
        select(PaymentAttempt).where(PaymentAttempt.checkout_id == row.id)
    ):
        invoice_for(db, row)
    db.commit()
    return {"duplicate": False, "status": row.status, "sandbox": True}


@router.post("/webhook")
async def webhook(request: Request, x_bh_signature: str = Header(default=""), db: Session = DB):
    body = await request.body()
    if len(body) > 4096:
        raise HTTPException(413, "Webhook too large")
    return process_event(db, body, x_bh_signature)


@router.post("/checkouts/{checkout_id}/sandbox-confirm")
def confirm(checkout_id: UUID, user=AUTH, db: Session = DB):
    sandbox()
    if get_settings().payment_provider != "local_sandbox":
        raise HTTPException(409, "Local confirmation is disabled for provider checkouts")
    row = owned(db, user, Checkout, checkout_id)
    from app.operations.models import PaymentAttempt

    if db.scalar(select(PaymentAttempt).where(PaymentAttempt.checkout_id == row.id)):
        raise HTTPException(
            409,
            "Provider checkout requires its signed provider webhook; local confirmation refused",
        )
    body = json.dumps(
        {"event_id": "confirm-" + str(row.id), "checkout_id": str(row.id), "status": "paid"},
        sort_keys=True,
    ).encode()
    stamp = int(time.time())
    result = process_event(db, body, f"{stamp}.{signature(body, stamp)}")
    audit(db, user, "checkout.sandbox.paid", row.id, row.patient_id)
    db.commit()
    return result


@router.post("/checkouts/{checkout_id}/refund")
def refund(checkout_id: UUID, body: Review, user=AUTH, db: Session = DB):
    sandbox()
    row = owned(db, user, Checkout, checkout_id, False)
    from app.operations.models import PaymentAttempt

    attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.checkout_id == row.id))
    if attempt:
        from app.integrations.providers import ProviderUnavailable
        from app.operations.payments import provider

        if not attempt.payment_intent_id:
            raise HTTPException(409, "A confirmed provider payment is required")
        try:
            provider().refund(attempt.payment_intent_id, body.reference)
        except ProviderUnavailable as exc:
            raise HTTPException(503, str(exc)) from None
        audit(db, user, "payment.stripe_test.refund_requested", row.id, row.patient_id)
        db.commit()
        return {
            "status": "refund_requested",
            "notice": "Access changes only after a verified provider refund event",
        }
    payload = json.dumps(
        {"event_id": "refund-" + str(row.id), "checkout_id": str(row.id), "status": "refunded"},
        sort_keys=True,
    ).encode()
    stamp = int(time.time())
    result = process_event(db, payload, f"{stamp}.{signature(payload, stamp)}")
    audit(db, user, "checkout.sandbox.refund", row.id, row.patient_id)
    db.commit()
    return result


@router.post("/entitlements/{entitlement_id}/cancel")
def cancel(entitlement_id: UUID, user=AUTH, db: Session = DB):
    row = owned(db, user, Entitlement, entitlement_id, False)
    if row.source != "subscription":
        raise HTTPException(409, "Contact your clinical service about package coverage")
    from app.operations.models import PaymentAttempt

    attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.checkout_id == row.checkout_id))
    if attempt:
        from app.integrations.providers import ProviderUnavailable
        from app.operations.payments import provider

        if not attempt.subscription_id:
            raise HTTPException(409, "Provider subscription identity unavailable")
        try:
            provider().cancel(attempt.subscription_id)
        except ProviderUnavailable as exc:
            raise HTTPException(503, str(exc)) from None
    row.status = "cancelling"
    audit(db, user, "subscription.cancel_at_period_end", row.id, row.patient_id)
    db.commit()
    return encoded(row)


@router.get("/business-summary")
def business_summary(user=AUTH, db: Session = DB):
    from collections import Counter

    from app.models.entities import Assignment, Patient

    clinician(user)
    ids = list(
        db.scalars(
            select(Patient.id).where(
                Patient.org_id == user.org_id,
                Patient.id.in_(
                    select(Assignment.patient_id).where(Assignment.clinician_id == user.id)
                ),
            )
        )
    )
    transactions = list(db.scalars(select(Checkout).where(Checkout.patient_id.in_(ids))))
    return {
        "mode": "sandbox",
        "real_revenue_chf": 0,
        "sandbox_paid_centimes": sum(c.amount_centimes for c in transactions if c.status == "paid"),
        "sandbox_refunded_centimes": sum(
            c.amount_centimes for c in transactions if c.status == "refunded"
        ),
        "checkout_states": dict(Counter(c.status for c in transactions)),
        "fulfillment_states": dict(
            Counter(
                db.scalars(select(DiagnosticOrder.state).where(DiagnosticOrder.patient_id.in_(ids)))
            )
        ),
        "clinician_minutes": None,
        "supplier_cost_chf": None,
        "acquisition_cost_chf": None,
        "contribution_margin_chf": None,
        "willingness_to_pay_validated": False,
        "limitations": "Sandbox transactions are not paid demand. Costs and staff time are not inferred from health data.",
    }
