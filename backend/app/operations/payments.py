import hashlib
import json
import time
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.authentication.security import audit, current_user
from app.core.config import get_settings
from app.database.session import get_db, utcnow
from app.integrations.payments import StripeTestProvider, verified_event
from app.integrations.providers import ProviderUnavailable
from app.operations.models import Invoice, PaymentAttempt
from app.product.commerce import process_event, signature
from app.product.models import Checkout, Entitlement, Offer, WebhookReceipt
from app.product.routes import owned

router = APIRouter(prefix="/payments", tags=["payment test adapter"])
DB = Depends(get_db)
AUTH = Depends(current_user)


def invoice_for(db, checkout, provider_reference=None, extra=None):
    reference = provider_reference or "local-" + str(checkout.id)
    row = db.scalar(select(Invoice).where(Invoice.provider_reference == reference))
    if not row:
        row = Invoice(
            patient_id=checkout.patient_id,
            checkout_id=checkout.id,
            provider_reference=reference,
            number="BH-TEST-" + hashlib.sha256(reference.encode()).hexdigest()[:16].upper(),
            amount_centimes=checkout.amount_centimes,
            status=checkout.status,
            details={
                "sandbox": True,
                "tax_rate": None,
                "legally_issued_tax_invoice": False,
                "notice": "Sandbox payment statement; no real charge or tax invoice",
                **(extra or {}),
            },
        )
        db.add(row)
    else:
        row.status = checkout.status
    return row


def provider():
    if get_settings().payment_provider != "stripe_test":
        raise HTTPException(503, "Stripe test provider is not selected")
    try:
        return StripeTestProvider()
    except ProviderUnavailable as exc:
        raise HTTPException(503, str(exc)) from None


@router.post("/checkouts/{checkout_id}/session")
def session(checkout_id: UUID, user=AUTH, db: Session = DB):
    row = owned(db, user, Checkout, checkout_id)
    if row.status != "pending":
        raise HTTPException(409, "Checkout is no longer pending")
    prior = db.scalar(select(PaymentAttempt).where(PaymentAttempt.checkout_id == row.id))
    if prior:
        return {"url": prior.url, "provider": "stripe_test", "session_id": prior.session_id}
    offer = db.get(Offer, row.offer_id)
    try:
        result = provider().create(row, offer)
    except ProviderUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    attempt = PaymentAttempt(
        patient_id=row.patient_id,
        checkout_id=row.id,
        provider="stripe_test",
        session_id=result["id"],
        url=result["url"],
    )
    db.add(attempt)
    audit(db, user, "payment.stripe_test.session", row.id, row.patient_id)
    db.commit()
    return {"url": attempt.url, "provider": "stripe_test", "session_id": attempt.session_id}


@router.post("/stripe/webhook")
async def webhook(request: Request, stripe_signature: str = Header(default=""), db: Session = DB):
    if get_settings().payment_provider != "stripe_test":
        raise HTTPException(503, "Stripe test provider disabled")
    body = await request.body()
    if len(body) > 65536:
        raise HTTPException(413, "Webhook too large")
    try:
        event = verified_event(body, stripe_signature, get_settings().stripe_webhook_secret)
    except ProviderUnavailable as exc:
        raise HTTPException(400, str(exc)) from None
    event_id = "stripe/" + event["id"]
    digest = hashlib.sha256(body).hexdigest()
    prior = db.scalar(select(WebhookReceipt).where(WebhookReceipt.event_id == event_id))
    if prior:
        if prior.payload_hash != digest:
            raise HTTPException(409, "Event identity conflict")
        return {"duplicate": True}
    obj = event["data"]["object"]
    kind = event["type"]
    attempt = None
    if kind.startswith("checkout.session."):
        attempt = db.scalar(
            select(PaymentAttempt)
            .where(PaymentAttempt.session_id == obj.get("id"))
            .with_for_update()
        )
    elif kind.startswith("invoice.") or kind == "customer.subscription.deleted":
        sub = obj.get("subscription") if kind.startswith("invoice.") else obj.get("id")
        attempt = (
            db.scalar(
                select(PaymentAttempt)
                .where(PaymentAttempt.subscription_id == sub)
                .with_for_update()
            )
            if sub
            else None
        )
    elif kind == "charge.refunded":
        attempt = db.scalar(
            select(PaymentAttempt)
            .where(PaymentAttempt.payment_intent_id == obj.get("payment_intent"))
            .with_for_update()
        )
    supported = {
        "checkout.session.completed",
        "checkout.session.expired",
        "invoice.paid",
        "invoice.payment_failed",
        "customer.subscription.deleted",
        "charge.refunded",
    }
    if kind not in supported:
        return {"ignored": True, "reason": "Unsupported event; no entitlement changed"}
    if not attempt:
        raise HTTPException(409, "Known local payment attempt required; retry after checkout event")
    row = db.get(Checkout, attempt.checkout_id)
    if not row:
        raise HTTPException(409, "Local checkout unavailable")
    if kind == "checkout.session.completed":
        if (
            obj.get("payment_status") != "paid"
            or obj.get("currency") != "chf"
            or obj.get("amount_total") != row.amount_centimes
            or obj.get("client_reference_id") != str(row.id)
        ):
            raise HTTPException(400, "Payment amount, currency or checkout identity mismatch")
        attempt.subscription_id = obj.get("subscription")
        attempt.payment_intent_id = obj.get("payment_intent")
        db.flush()
        if row.status == "pending":
            payload = json.dumps(
                {
                    "event_id": "completed-" + row.id.hex,
                    "checkout_id": str(row.id),
                    "status": "paid",
                },
                sort_keys=True,
            ).encode()
            stamp = int(time.time())
            process_event(db, payload, f"{stamp}.{signature(payload, stamp)}")
        if not attempt.subscription_id:
            invoice_for(db, row, attempt.session_id, {"payment_intent": attempt.payment_intent_id})
    elif kind in {"invoice.paid", "invoice.payment_failed", "customer.subscription.deleted"}:
        grant = db.scalar(
            select(Entitlement).where(Entitlement.checkout_id == row.id).with_for_update()
        )
        if not grant:
            raise HTTPException(409, "Subscription checkout must complete first")
        if kind == "invoice.paid":
            if obj.get("currency") != "chf" or obj.get("amount_paid") != row.amount_centimes:
                raise HTTPException(400, "Subscription amount or currency mismatch")
            lines = obj.get("lines", {}).get("data", [])
            end = lines[0].get("period", {}).get("end") if len(lines) == 1 else None
            if (
                not isinstance(end, int)
                or not int(time.time()) < end < int(time.time()) + 40 * 86400
            ):
                raise HTTPException(400, "Valid paid period required")
            grant.ends_at = max(grant.ends_at, datetime.fromtimestamp(end, timezone.utc))
            grant.status = "active"
            attempt.payment_intent_id = obj.get("payment_intent")
            invoice_for(
                db,
                row,
                obj["id"],
                {"paid_period_end": end, "payment_intent": attempt.payment_intent_id},
            )
        elif kind == "invoice.payment_failed":
            grant.status = "past_due"
        else:
            grant.status = "cancelled"
            grant.ends_at = utcnow()
    elif kind == "charge.refunded":
        if not obj.get("refunded") or obj.get("amount_refunded") != row.amount_centimes:
            raise HTTPException(400, "Only confirmed full refunds supported")
        if row.status == "paid":
            payload = json.dumps(
                {
                    "event_id": "refunded-" + row.id.hex,
                    "checkout_id": str(row.id),
                    "status": "refunded",
                },
                sort_keys=True,
            ).encode()
            stamp = int(time.time())
            process_event(db, payload, f"{stamp}.{signature(payload, stamp)}")
        for inv in db.scalars(select(Invoice).where(Invoice.checkout_id == row.id)):
            if inv.details.get("payment_intent") == attempt.payment_intent_id:
                inv.status = "refunded"
    elif row.status == "pending":
        row.status = "failed"
    db.add(WebhookReceipt(event_id=event_id, payload_hash=digest))
    db.commit()
    return {"accepted": True, "sandbox": True}
