import hashlib
import hmac
import json
import time
from uuid import UUID

import httpx
import pytest
from app.core.config import Settings, get_settings
from app.integrations.payments import StripeTestProvider
from app.models.entities import Audit, Patient, User
from app.operations.models import CareSite, Invoice, PaymentAttempt, PilotVisit
from app.product.models import Offer
from sqlalchemy import select
from synthetic_credentials import TEST_PASSWORD

P = "/api/v1"


def test_appointments_invoices_and_authorization(setup):
    c, h, ids, factory = setup
    pid = ids["patient"]
    body = {
        "kind": "bloodwork",
        "preferred_at": "2026-12-05T09:00:00Z",
        "timezone": "Europe/Zurich",
    }
    r = c.post(P + f"/operations/patients/{pid}/appointments", headers=h["p"], json=body)
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    update = {"status": "confirmed", "expected_version": 1, "confirmed_at": "2026-12-06T09:00:00Z"}
    assert (
        c.patch(P + "/operations/appointments/" + aid, headers=h["p"], json=update).status_code
        == 403
    )
    assert (
        c.patch(P + "/operations/appointments/" + aid, headers=h["a"], json=update).status_code
        == 404
    )
    assert (
        c.patch(P + "/operations/appointments/" + aid, headers=h["c"], json=update).status_code
        == 200
    )
    assert (
        c.patch(P + "/operations/appointments/" + aid, headers=h["c"], json=update).status_code
        == 409
    )
    assert (
        c.patch(
            P + "/operations/appointments/" + aid,
            headers=h["p"],
            json={"status": "cancelled", "expected_version": 2},
        ).status_code
        == 200
    )
    with factory() as db:
        offer = Offer(
            key="premium",
            name="SYNTHETIC premium",
            kind="subscription",
            price_centimes=2990,
            approved=True,
            sandbox_only=True,
            terms={},
        )
        db.add(offer)
        db.commit()
        oid = str(offer.id)
    r = c.post(
        P + f"/commerce/patients/{pid}/checkouts",
        headers=h["p"],
        json={"offer_id": oid, "price_confirmed": True, "idempotency_key": "phase5-local-invoice"},
    )
    assert r.status_code == 201, r.text
    checkout = r.json()["id"]
    assert (
        c.post(P + f"/commerce/checkouts/{checkout}/sandbox-confirm", headers=h["p"]).status_code
        == 200
    )
    invoices = c.get(P + f"/operations/patients/{pid}/invoices", headers=h["p"]).json()["items"]
    assert (
        len(invoices) == 1
        and invoices[0]["amount_centimes"] == 2990
        and invoices[0]["details"]["legally_issued_tax_invoice"] is False
    )
    assert c.get(P + f"/operations/patients/{pid}/invoices", headers=h["a"]).status_code == 404
    assert (
        c.post(
            P + f"/commerce/checkouts/{checkout}/refund",
            headers=h["p"],
            json={"reference": "SYNTHETIC refund review"},
        ).status_code
        == 200
    )
    assert (
        c.get(P + f"/operations/patients/{pid}/invoices", headers=h["p"]).json()["items"][0][
            "status"
        ]
        == "refunded"
    )
    assert c.get(P + f"/patients/{pid}/export", headers=h["p"]).status_code == 200


def test_signed_audit_checkpoint_detects_edits_and_deletions(setup):
    c, h, ids, factory = setup
    assert c.post(P + "/operations/audit/checkpoint", headers=h["p"]).status_code == 403
    assert c.post(P + "/operations/audit/checkpoint", headers=h["c"]).status_code == 201
    assert c.get(P + "/operations/audit/verify", headers=h["c"]).json()["valid"] is True
    with factory() as db:
        record = db.scalar(select(Audit).where(Audit.org_id == UUID(ids["org"])))
        record.action = "TAMPERED"
        db.commit()
    assert c.get(P + "/operations/audit/verify", headers=h["c"]).json()["valid"] is False
    assert c.get(P + "/operations/audit/verify", headers=h["a"]).json()["checkpoints"] == 0


def test_pilot_baseline_weekly_revisions_consent_and_research_withdrawal(setup):
    c, h, ids, factory = setup
    pid = ids["patient"]
    config = {
        "name": "SYNTHETIC feasibility protocol",
        "target_size": 40,
        "cgm_days": 14,
        "function_scale_definition": "Patient-defined functioning 0 unable to function, 10 usual optimal functioning",
        "clinical_owner_reference": "SYNTHETIC clinical owner",
        "stop_rules": "Clinical owner reviews adverse events and discontinues burdensome monitoring",
    }
    r = c.post(P + "/pilot/protocols", headers=h["c"], json=config)
    assert r.status_code == 201, r.text
    protocol = r.json()["id"]
    enroll = {
        "patient_id": pid,
        "starts_at": "2026-01-01T10:00:00Z",
        "arm": "conventional",
        "research": True,
    }
    assert (
        c.post(P + f"/pilot/protocols/{protocol}/enroll", headers=h["c"], json=enroll).status_code
        == 409
    )
    review = {
        k: "SYNTHETIC independent review reference"
        for k in ["reference", "governance_review", "operational_safety_review"]
    }
    assert (
        c.post(P + f"/pilot/protocols/{protocol}/review", headers=h["c"], json=review).status_code
        == 200
    )
    assert (
        c.post(P + f"/pilot/protocols/{protocol}/enroll", headers=h["c"], json=enroll).status_code
        == 403
    )
    assert (
        c.post(
            P + f"/consents?patient_id={pid}",
            headers=h["p"],
            json={"kind": "research", "granted": True, "version": "synthetic-v1"},
        ).status_code
        == 201
    )
    r = c.post(P + f"/pilot/protocols/{protocol}/enroll", headers=h["c"], json=enroll)
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    visit = {
        "week": 0,
        "measured_at": "2026-01-01T10:00:00Z",
        "timezone": "UTC",
        "fatigue": 6,
        "function": 4,
        "adherence_percent": 70,
        "satisfaction": 3,
    }
    r = c.post(
        P + f"/pilot/enrollments/{eid}/visits",
        headers=h["p"],
        json={**visit, "clinician_minutes": 10},
    )
    assert r.status_code == 403
    r = c.post(P + f"/pilot/enrollments/{eid}/visits", headers=h["p"], json=visit)
    assert r.status_code == 201, r.text
    assert (
        c.post(P + f"/pilot/enrollments/{eid}/visits", headers=h["p"], json=visit).status_code
        == 409
    )
    corrected = c.post(
        P + f"/pilot/enrollments/{eid}/visits",
        headers=h["p"],
        json={**visit, "fatigue": 5, "supersedes_id": r.json()["id"]},
    )
    assert corrected.status_code == 201 and corrected.json()["revision"] == 2
    assert (
        c.post(P + f"/pilot/enrollments/{eid}/visits", headers=h["a"], json=visit).status_code
        == 404
    )
    data = c.get(P + f"/pilot/patients/{pid}/enrollments", headers=h["p"]).json()["items"][0]
    assert (
        len(data["schedule"]) == 13
        and len(data["visits"]) == 1
        and data["visits"][0]["details"]["fatigue"] == 5
    )
    assert (
        c.get(P + f"/pilot/protocols/{protocol}/summary?research=true", headers=h["c"]).json()[
            "enrolled_in_authorized_scope"
        ]
        == 1
    )
    assert (
        c.post(
            P + f"/consents?patient_id={pid}",
            headers=h["p"],
            json={"kind": "research", "granted": False, "version": "withdrawn-v1"},
        ).status_code
        == 201
    )
    assert (
        c.get(P + f"/pilot/protocols/{protocol}/summary?research=true", headers=h["c"]).json()[
            "enrolled_in_authorized_scope"
        ]
        == 0
    )
    assert c.get(P + f"/pilot/patients/{pid}/enrollments", headers=h["p"]).status_code == 200
    with factory() as db:
        assert len(list(db.scalars(select(PilotVisit)))) == 2


def test_payment_test_adapter_and_signed_webhooks(setup, monkeypatch):
    c, h, ids, factory = setup
    pid = ids["patient"]
    cfg = get_settings()
    monkeypatch.setattr(cfg, "payment_provider", "stripe_test")
    monkeypatch.setattr(cfg, "stripe_secret_key", "sk_test_synthetic_fixture")
    monkeypatch.setattr(cfg, "stripe_webhook_secret", "whsec_synthetic_fixture")
    with factory() as db:
        offer = Offer(
            key="stripe-premium",
            name="SYNTHETIC",
            kind="subscription",
            price_centimes=2990,
            approved=True,
            sandbox_only=True,
            terms={},
        )
        db.add(offer)
        db.commit()
        oid = str(offer.id)
    r = c.post(
        P + f"/commerce/patients/{pid}/checkouts",
        headers=h["p"],
        json={"offer_id": oid, "price_confirmed": True, "idempotency_key": "phase5-stripe-session"},
    )
    assert r.status_code == 201
    checkout = r.json()["id"]
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": "cs_test_fixture",
                "livemode": False,
                "url": "https://checkout.stripe.com/c/pay/cs_test_fixture",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr("app.operations.payments.provider", lambda: StripeTestProvider(client))
    r = c.post(P + f"/payments/checkouts/{checkout}/session", headers=h["p"])
    assert r.status_code == 200, r.text
    assert (
        len(requests) == 1
        and "patient_id" not in requests[0].content.decode()
        and ids["patient"] not in requests[0].content.decode()
    )
    assert (
        c.post(P + f"/commerce/checkouts/{checkout}/sandbox-confirm", headers=h["p"]).status_code
        == 409
    )

    def event(identifier, kind, obj, valid=True):
        raw = json.dumps(
            {
                "id": identifier,
                "api_version": "2024-06-20",
                "livemode": False,
                "type": kind,
                "data": {"object": obj},
            }
        ).encode()
        stamp = str(int(time.time()))
        mac = hmac.new(
            cfg.stripe_webhook_secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256
        ).hexdigest()
        return c.post(
            P + "/payments/stripe/webhook",
            content=raw,
            headers={"Stripe-Signature": f"t={stamp},v1={mac if valid else 'invalid'}"},
        )

    obj = {
        "id": "cs_test_fixture",
        "payment_status": "paid",
        "currency": "chf",
        "amount_total": 2990,
        "client_reference_id": checkout,
        "subscription": "sub_test_fixture",
        "payment_intent": None,
    }
    assert event("evt_bad", "checkout.session.completed", obj, False).status_code == 400
    assert (
        event("evt_wrong", "checkout.session.completed", {**obj, "amount_total": 1}).status_code
        == 400
    )
    assert event("evt_paid", "checkout.session.completed", obj).status_code == 200
    assert event("evt_paid", "checkout.session.completed", obj).json()["duplicate"]
    end = int(time.time() + 31 * 86400)
    invoice = {
        "id": "in_test_fixture",
        "subscription": "sub_test_fixture",
        "currency": "chf",
        "amount_paid": 2990,
        "payment_intent": "pi_test_fixture",
        "lines": {"data": [{"period": {"end": end}}]},
    }
    assert event("evt_invoice", "invoice.paid", invoice).status_code == 200
    with factory() as db:
        inv = db.scalar(select(Invoice))
        assert inv.provider_reference == "in_test_fixture"
        assert db.scalar(select(PaymentAttempt)).payment_intent_id == "pi_test_fixture"
    assert c.get(P + f"/commerce/patients/{pid}/entitlements", headers=h["p"]).json()["premium"]
    assert (
        event(
            "evt_refund",
            "charge.refunded",
            {
                "id": "ch_test",
                "payment_intent": "pi_test_fixture",
                "refunded": True,
                "amount_refunded": 2990,
            },
        ).status_code
        == 200
    )
    assert not c.get(P + f"/commerce/patients/{pid}/entitlements", headers=h["p"]).json()["premium"]
    assert (
        c.get(P + f"/operations/patients/{pid}/invoices", headers=h["p"]).json()["items"][0][
            "status"
        ]
        == "refunded"
    )


def test_quarantine_fail_closed_and_scan_provider(setup, monkeypatch):
    from app.models.entities import Upload

    c, h, ids, factory = setup
    data = b"%PDF-1.4\nSYNTHETIC\n%%EOF"

    class Store:
        def get(self, key):
            return data

    monkeypatch.setattr("app.integrations.providers.object_store", lambda: Store())
    with factory() as db:
        row = Upload(
            patient_id=UUID(ids["patient"]),
            object_key="synthetic/document",
            content_type="application/pdf",
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
        )
        db.add(row)
        db.commit()
        uid = str(row.id)
    assert c.get(P + f"/uploads/{uid}/download", headers=h["p"]).status_code == 409
    assert c.post(P + f"/operations/uploads/{uid}/scan", headers=h["p"]).status_code == 403
    assert c.post(P + f"/operations/uploads/{uid}/scan", headers=h["c"]).status_code == 503
    monkeypatch.setattr("app.integrations.malware.scan", lambda data: "clean")
    assert c.post(P + f"/operations/uploads/{uid}/scan", headers=h["c"]).json()["status"] == "clean"
    assert c.get(P + f"/uploads/{uid}/download", headers=h["p"]).content == data
    assert c.get(P + f"/uploads/{uid}/download", headers=h["a"]).status_code == 404


def test_release_gates_metrics_and_staff_mfa(setup, monkeypatch):
    c, h, ids, factory = setup
    cfg = get_settings()
    with pytest.raises(ValueError):
        Settings(environment="production", synthetic_preview=True)
    with pytest.raises(ValueError):
        Settings(stripe_secret_key="sk_live_forbidden")
    assert c.get("/metrics").status_code == 401
    monkeypatch.setattr(cfg, "ops_token", "synthetic-ops-test")
    r = c.get("/metrics", headers={"Authorization": "Bearer synthetic-ops-test"})
    assert r.status_code == 200 and ids["patient"] not in r.text
    from app.authentication import security

    monkeypatch.setattr(security.settings, "enforce_staff_mfa", True)
    assert c.get(P + "/patients", headers=h["c"]).status_code == 403
    assert c.post(P + "/auth/mfa/setup", headers=h["c"]).status_code == 200
    assert c.get(P + "/users/me", headers=h["p"]).status_code == 200


def test_external_care_referral_explicit_transfer_and_isolation(setup):
    c, h, ids, factory = setup
    with factory() as db:
        from app.models.entities import Organization

        site = CareSite(org_id=UUID(ids["org"]), name="SYNTHETIC clinical service", active=True)
        db.add(site)
        external = Organization(name="SYNTHETIC external personal account")
        db.add(external)
        db.flush()
        patient = db.get(Patient, UUID(ids["patient"]))
        user = db.get(User, patient.user_id)
        patient.org_id = external.id
        user.org_id = external.id
        from app.models.entities import Assignment

        db.delete(db.get(Assignment, (patient.id, UUID(ids["clinician"]))))
        db.commit()
        sid = str(site.id)
    assert c.get(P + f"/patients/{ids['patient']}", headers=h["c"]).status_code == 404
    r = c.post(
        P + f"/operations/patients/{ids['patient']}/referrals",
        headers=h["p"],
        json={
            "site_id": sid,
            "consent_to_transfer": True,
            "consent_reference": "SYNTHETIC explicit consent to transfer care records",
        },
    )
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert c.post(P + f"/operations/referrals/{rid}/accept", headers=h["a"]).status_code == 404
    assert c.post(P + f"/operations/referrals/{rid}/accept", headers=h["c"]).status_code == 200
    assert c.get(P + f"/patients/{ids['patient']}/export", headers=h["p"]).status_code == 200
    assert c.get(P + f"/patients/{ids['patient']}", headers=h["c"]).status_code == 200
    assert c.post(P + f"/operations/referrals/{rid}/accept", headers=h["c"]).status_code == 409


@pytest.mark.parametrize("damage", ["truncate", "mutate", "reorder"])
def test_backup_archive_authentication_rejects_corruption(tmp_path, damage):
    import struct

    from cryptography.fernet import Fernet

    from scripts.runtime_backup import MAGIC, Writer, records

    key = Fernet.generate_key()
    path = tmp_path / "backup.bh5"
    with path.open("wb") as f:
        writer = Writer(f, key)
        writer.write({"kind": "header", "synthetic": True})
        writer.write({"kind": "test", "value": 12})
        writer.finish()
    assert len(list(records(path, key))) == 2
    blob = path.read_bytes()
    if damage == "truncate":
        blob = blob[:-8]
    elif damage == "mutate":
        blob = blob[:70] + bytes([blob[70] ^ 1]) + blob[71:]
    else:
        start = len(MAGIC)
        n = struct.unpack("!I", blob[start : start + 4])[0]
        next_start = start + 4 + n
        m = struct.unpack("!I", blob[next_start : next_start + 4])[0]
        blob = (
            blob[:start]
            + blob[next_start : next_start + 4 + m]
            + blob[start:next_start]
            + blob[next_start + 4 + m :]
        )
    path.write_bytes(blob)
    with pytest.raises(Exception):
        list(records(path, key))


def test_prospective_comparisons_preserve_missingness_and_causal_limits():
    import pandas as pd

    from ml.validation.prospective import compare_followup

    rows = [
        {
            "cohort_id": "SYNTHETIC",
            "patient_id": str(p),
            "arm": "conventional" if p < 2 else "measured_personalized",
            "week": week,
            "revision": 1,
            "function": 4 + week / 12,
        }
        for p in range(4)
        for week in [0, 12]
        if not (p == 3 and week == 12)
    ]
    frame = pd.DataFrame(rows)
    result = compare_followup(frame)
    assert result["paired_patients"] == 3 and result["missing_final_or_outcome"] == 1
    assert result["between_arm_causal_effect"] is None
    assert result["arms"]["conventional"]["mean_change"] == 1
    assert result["arms"]["measured_personalized"]["ci95"] is None
    with pytest.raises(ValueError):
        compare_followup(frame, randomized=True)
    frame.loc[0, "cohort_id"] = "OTHER"
    with pytest.raises(ValueError):
        compare_followup(frame)


def test_synthetic_optional_cgm_bundle_preserves_missing_sensor_data(setup):
    from scripts.seed_synthetic import seed

    _, _, _, factory = setup
    with factory() as db:
        result = seed(db, count=2, days=1, cgm_patient_limit=1)
    assert result["cases"][0]["glucose_readings"] == 289
    assert result["cases"][1]["glucose_readings"] == 0


def test_smtp_adapter_preserves_tls_and_excludes_clinical_details(monkeypatch):
    from app.integrations.email import send_action

    cfg = get_settings()
    monkeypatch.setattr(cfg, "smtp_host", "smtp.synthetic.invalid")
    monkeypatch.setattr(cfg, "mail_mode", "smtp")
    messages = []
    tls = []

    class SMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def starttls(self, context):
            tls.append(context.verify_mode)

        def login(self, *a):
            pass

        def send_message(self, message):
            messages.append(message)

    monkeypatch.setattr("smtplib.SMTP", SMTP)
    assert (
        send_action("synthetic@example.com", "verify", "opaque-synthetic-token")["delivery"]
        == "smtp"
    )
    import ssl

    assert tls == [ssl.CERT_REQUIRED]
    body = messages[0].get_content()
    assert "#purpose=verify&token=opaque-synthetic-token" in body
    assert not any(s in body.lower() for s in ["psychiatric", "glucose", "diagnosis"])


def test_mfa_enrollment_requires_current_password_in_staging(setup, monkeypatch):
    from app.api.auth import MFASetupInput, mfa_setup
    from fastapi import HTTPException

    _, _, ids, factory = setup
    monkeypatch.setattr(get_settings(), "environment", "staging")
    with factory() as db:
        user = db.get(User, UUID(ids["clinician"]))
        with pytest.raises(HTTPException):
            mfa_setup(None, user, db)
        assert mfa_setup(MFASetupInput(password=TEST_PASSWORD), user, db)[
            "provisioning_uri"
        ].startswith("otpauth://")


@pytest.mark.parametrize(
    "reply,expected",
    [
        (b"stream: OK\0", "clean"),
        (b"stream: Synthetic-Test FOUND\0", "infected"),
        (b"stream: unavailable\0", None),
    ],
)
def test_clamav_instream_protocol_fail_closed(monkeypatch, reply, expected):
    import socket
    import struct
    from concurrent.futures import ThreadPoolExecutor

    from app.integrations.malware import scan
    from app.integrations.providers import ProviderUnavailable

    payload = b"SYNTHETIC PDF bytes" * 6000
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(5)
        cfg = get_settings()
        monkeypatch.setattr(cfg, "clamav_host", "127.0.0.1")
        monkeypatch.setattr(cfg, "clamav_port", listener.getsockname()[1])

        def receive():
            with listener.accept()[0] as conn:

                def exact(n):
                    data = b""
                    while len(data) < n:
                        chunk = conn.recv(n - len(data))
                        if not chunk:
                            raise ValueError("Truncated protocol")
                        data += chunk
                    return data

                assert exact(10) == b"zINSTREAM\0"
                data = b""
                while size := struct.unpack("!I", exact(4))[0]:
                    data += exact(size)
                assert data == payload
                conn.sendall(reply)

        result = pool.submit(receive)
        if expected:
            assert scan(payload) == expected
        else:
            with pytest.raises(ProviderUnavailable):
                scan(payload)
        result.result(timeout=5)


def test_minimized_server_error_never_logs_clinical_payload(caplog):
    from app.operations.telemetry import OperationalTelemetry
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.add_middleware(OperationalTelemetry)
    secret = "SYNTHETIC confidential psychiatric narrative"

    @app.get("/failure")
    def fail():
        raise RuntimeError(secret)

    with TestClient(app) as client:
        response = client.get("/failure", params={"sensitive": secret})
    assert response.status_code == 500
    assert secret not in response.text and secret not in caplog.text
    assert "RuntimeError" in caplog.text
    assert response.headers["x-request-id"] == response.json()["error"]["request_id"]


def test_phase5_patient_export_and_erasure_cover_pilot_and_appointments(setup):
    from app.database.session import utcnow
    from app.operations.models import Appointment, PilotEnrollment, PilotProtocol
    from app.reporting.export import export_patient
    from app.services.privacy import erase_patient

    _, _, ids, factory = setup
    with factory() as db:
        patient = db.get(Patient, UUID(ids["patient"]))
        protocol = PilotProtocol(
            org_id=UUID(ids["org"]),
            owner_id=UUID(ids["clinician"]),
            name="SYNTHETIC",
            target_size=40,
            status="draft",
            config={},
        )
        db.add(protocol)
        db.flush()
        enrollment = PilotEnrollment(
            patient_id=patient.id, protocol_id=protocol.id, starts_at=utcnow(), arm="conventional"
        )
        db.add(enrollment)
        db.flush()
        db.add_all(
            [
                Appointment(
                    patient_id=patient.id,
                    kind="consultation",
                    preferred_at=utcnow(),
                    timezone="UTC",
                ),
                PilotVisit(
                    patient_id=patient.id,
                    enrollment_id=enrollment.id,
                    week=0,
                    measured_at=utcnow(),
                    timezone="UTC",
                    actor_id=UUID(ids["clinician"]),
                    details={"synthetic": True},
                ),
            ]
        )
        db.commit()
        output = export_patient(db, patient)["records"]
        assert len(output["appointment_requests"]) == len(output["pilot_visits"]) == 1
        erase_patient(db, patient)
        db.commit()
        for model in [Appointment, PilotVisit, PilotEnrollment]:
            assert list(db.scalars(select(model).where(model.patient_id == patient.id))) == []
        assert db.get(PilotProtocol, protocol.id) is not None


def test_worker_logs_drop_health_data_credentials_and_tracebacks():
    import logging

    from app.core.logging import MinimizedWorkerFormatter

    message = "SYNTHETIC secret clinical result and redis://private:password@broker"
    error = RuntimeError(message)
    record = logging.LogRecord(
        "celery.worker", logging.ERROR, __file__, 1, message, (), (RuntimeError, error, None)
    )
    output = MinimizedWorkerFormatter().format(record)
    assert message not in output and "password" not in output
    assert json.loads(output)["error_type"] == "RuntimeError"
