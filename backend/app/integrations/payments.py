"""Stripe REST test adapter; live keys and live events are deliberately refused."""

import hashlib
import hmac
import json
import time
from typing import Protocol
from urllib.parse import urlparse

import httpx

from app.core.config import get_settings
from app.integrations.providers import ProviderUnavailable


class PaymentProvider(Protocol):
    def create(self, checkout, offer) -> dict: ...
    def cancel(self, subscription_id: str) -> dict: ...
    def refund(self, payment_intent_id: str, reference: str) -> dict: ...


class StripeTestProvider:
    def __init__(self, client=None):
        self.settings = get_settings()
        if not self.settings.stripe_secret_key.startswith("sk_test_"):
            raise ProviderUnavailable("Stripe test credentials are not configured")
        self.client = client

    def request(self, method, path, data, key):
        headers = {
            "Authorization": "Bearer " + self.settings.stripe_secret_key,
            "Stripe-Version": "2024-06-20",
            "Idempotency-Key": key,
        }
        try:
            if self.client:
                r = self.client.request(
                    method,
                    "https://api.stripe.com/v1/" + path,
                    data=data,
                    headers=headers,
                    timeout=15,
                )
            else:
                with httpx.Client() as client:
                    r = client.request(
                        method,
                        "https://api.stripe.com/v1/" + path,
                        data=data,
                        headers=headers,
                        timeout=15,
                    )
            r.raise_for_status()
            result = r.json()
            if result.get("livemode") is True:
                raise ValueError("Live response refused")
            return result
        except (httpx.HTTPError, ValueError):
            raise ProviderUnavailable(
                "Payment test provider unavailable; no local payment success was recorded"
            ) from None

    def create(self, checkout, offer):
        cfg = self.settings
        data = {
            "mode": "subscription" if offer.kind == "subscription" else "payment",
            "success_url": cfg.public_url + "/client/settings?checkout=returned",
            "cancel_url": cfg.public_url + "/client/settings?checkout=cancelled",
            "client_reference_id": str(checkout.id),
            "metadata[checkout_id]": str(checkout.id),
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": "chf",
            "line_items[0][price_data][unit_amount]": str(checkout.amount_centimes),
            "line_items[0][price_data][product_data][name]": "BetterHealth software"
            if offer.kind == "subscription"
            else "BetterHealth service",
        }
        if offer.kind == "subscription":
            data["line_items[0][price_data][recurring][interval]"] = "month"
        else:
            data["payment_intent_data[metadata][checkout_id]"] = str(checkout.id)
        out = self.request("POST", "checkout/sessions", data, "bh-checkout-" + str(checkout.id))
        if urlparse(out.get("url", "")).hostname != "checkout.stripe.com":
            raise ProviderUnavailable("Unexpected payment-provider redirect")
        return out

    def cancel(self, subscription_id):
        return self.request(
            "POST",
            "subscriptions/" + subscription_id,
            {"cancel_at_period_end": "true"},
            "bh-cancel-" + subscription_id,
        )

    def refund(self, payment_intent_id, reference):
        return self.request(
            "POST",
            "refunds",
            {"payment_intent": payment_intent_id},
            "bh-refund-" + payment_intent_id,
        )


def verified_event(body, header, secret, now=None):
    try:
        if not secret.startswith("whsec_"):
            raise ValueError()
        entries = [s.split("=", 1) for s in header.split(",")]
        stamp = next(v for k, v in entries if k == "t")
        signatures = [v for k, v in entries if k == "v1"]
        if abs((time.time() if now is None else now) - int(stamp)) > 300:
            raise ValueError()
        expected = hmac.new(
            secret.encode(), stamp.encode() + b"." + body, hashlib.sha256
        ).hexdigest()
        if not any(hmac.compare_digest(expected, s) for s in signatures):
            raise ValueError()
        event = json.loads(body)
        if (
            event.get("livemode") is not False
            or not str(event["id"]).startswith("evt_")
            or event.get("api_version") != "2024-06-20"
        ):
            raise ValueError()
        return event
    except (ValueError, KeyError, TypeError, StopIteration):
        raise ProviderUnavailable("Invalid, expired or live payment event") from None
