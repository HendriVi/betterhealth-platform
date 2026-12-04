import json
import time
from uuid import UUID

from app.models.entities import Food, Nutrient
from app.product.commerce import signature
from app.product.models import Entitlement, Offer
from sqlalchemy import select
from synthetic_credentials import TEST_PASSWORD

P = "/api/v1"


def offer(factory, kind="subscription"):
    with factory() as db:
        row = Offer(
            key=kind,
            name="SYNTHETIC test offer",
            kind=kind,
            price_centimes=2990 if kind == "subscription" else 59000,
            requires_authorization=kind == "diagnostic",
            approved=True,
            sandbox_only=True,
            terms={"synthetic": True},
        )
        db.add(row)
        db.commit()
        return str(row.id)


def test_browser_signup_csrf_verification_recovery_and_saved_diary(setup, timed):
    c, h, ids, factory = setup
    nonce = c.get(P + "/auth/browser/config").json()["csrf"]
    body = {
        "email": "external@example.com",
        "password": TEST_PASSWORD,
        "label": "SYNTHETIC external",
        "age": 30,
        "consent": True,
    }
    assert c.post(P + "/auth/browser/register", json=body).status_code == 403
    headers = {"X-BH-CSRF": nonce, "Origin": "http://testserver"}
    registered = c.post(P + "/auth/browser/register", json=body, headers=headers)
    assert registered.status_code == 201, registered.text
    token = registered.json()["development_token"]
    assert (
        c.post(
            P + "/auth/browser/login",
            headers=headers,
            json={"email": body["email"], "password": body["password"]},
        ).status_code
        == 401
    )
    assert (
        c.post(P + "/auth/browser/verify", headers=headers, json={"token": token}).status_code
        == 200
    )
    assert (
        c.post(P + "/auth/browser/verify", headers=headers, json={"token": token}).status_code
        == 400
    )
    logged = c.post(
        P + "/auth/browser/login",
        headers=headers,
        json={"email": body["email"], "password": body["password"]},
    )
    assert logged.status_code == 200 and "access_token" not in logged.json()
    assert "HttpOnly" in logged.headers.get_list("set-cookie")[0]
    session = c.get(P + "/product/session").json()
    pid = session["patients"][0]["id"]
    assert len(session["patients"]) == 1 and session["user"]["role"] == "patient"
    assert c.get(P + "/patients/" + ids["patient"]).status_code == 404
    diary = {
        **timed,
        "kind": "checkin",
        "details": {"mood": 4, "energy": 6, "concentration": 7, "recovery": 3},
        "external_id": "synthetic-once-1",
    }
    path = P + f"/product/patients/{pid}/diary"
    assert c.post(path, json=diary).status_code == 403
    first = c.post(path, headers=headers, json=diary)
    assert first.status_code == 201, first.text
    assert c.post(path, headers=headers, json=diary).json()["id"] == first.json()["id"]
    changed = {**diary, "details": {**diary["details"], "mood": 8}}
    assert c.post(path, headers=headers, json=changed).status_code == 409
    series = c.get(P + f"/product/patients/{pid}/progress").json()["series"]
    assert series["energy"][0]["value"] == 6
    for day, value in [(1, 7), (2, 6)]:
        saved = c.post(
            path,
            headers=headers,
            json={
                **timed,
                "measured_at": f"2026-01-0{day}T10:00:00Z",
                "kind": "sleep",
                "details": {"sleep_hours": value},
                "external_id": f"synthetic-sleep-{day}",
            },
        )
        assert saved.status_code == 201
    series = c.get(P + f"/product/patients/{pid}/progress").json()["series"]
    assert [r["value"] for r in series["sleep_hours"]] == [7, 6]

    wrong_origin = {**headers, "Origin": "https://attacker.invalid"}
    assert (
        c.post(
            path, headers=wrong_origin, json={**diary, "external_id": "synthetic-attack"}
        ).status_code
        == 403
    )
    r = c.post(P + "/auth/browser/recovery", headers=headers, json={"email": body["email"]})
    assert "development_token" in r.json()
    assert (
        c.post(
            P + "/auth/browser/reset",
            headers=headers,
            json={"token": r.json()["development_token"], "password": "ChangedSyntheticPass123!"},
        ).status_code
        == 200
    )
    assert c.get(P + "/product/session").status_code == 401


def test_sandbox_entitlements_signed_webhooks_and_cancellation(setup):
    c, h, ids, factory = setup
    pid = ids["patient"]
    oid = offer(factory)
    base = P + f"/commerce/patients/{pid}"
    assert c.get(P + f"/product/patients/{pid}/weekly-nutrition", headers=h["p"]).status_code == 403
    body = {"offer_id": oid, "idempotency_key": "checkout-once", "price_confirmed": True}
    checkout = c.post(base + "/checkouts", headers=h["p"], json=body)
    assert checkout.status_code == 201, checkout.text
    cid = checkout.json()["id"]
    assert c.post(base + "/checkouts", headers=h["p"], json=body).json()["id"] == cid
    payload = json.dumps({"event_id": "payment-1", "checkout_id": cid, "status": "paid"}).encode()
    assert c.post(P + "/commerce/webhook", content=payload).status_code == 400
    stamp = int(time.time())
    headers = {"X-BH-Signature": f"{stamp}.{signature(payload, stamp)}"}
    assert c.post(P + "/commerce/webhook", content=payload, headers=headers).status_code == 200
    assert c.post(P + "/commerce/webhook", content=payload, headers=headers).json()["duplicate"]
    assert c.get(base + "/entitlements", headers=h["p"]).json()["premium"]
    assert c.get(P + f"/product/patients/{pid}/weekly-nutrition", headers=h["p"]).status_code == 200
    assert (
        c.post(
            base + "/checkouts",
            headers=h["p"],
            json={**body, "idempotency_key": "not-a-double-charge"},
        ).status_code
        == 409
    )
    grant = c.get(base + "/entitlements", headers=h["p"]).json()["items"][0]
    assert (
        c.post(P + "/commerce/entitlements/" + grant["id"] + "/cancel", headers=h["p"]).json()[
            "status"
        ]
        == "cancelling"
    )
    assert c.get(base + "/entitlements", headers=h["p"]).json()["premium"]
    assert (
        c.post(
            P + "/commerce/checkouts/" + cid + "/refund",
            headers=h["p"],
            json={"reference": "SYNTHETIC sandbox refund request"},
        ).status_code
        == 200
    )
    assert not c.get(base + "/entitlements", headers=h["p"]).json()["premium"]
    assert c.get(P + "/patients/" + pid + "/export", headers=h["p"]).status_code == 200
    assert c.get(base + "/entitlements", headers=h["a"]).status_code == 404
    stale = stamp - 600
    assert (
        c.post(
            P + "/commerce/webhook",
            content=payload,
            headers={"X-BH-Signature": f"{stale}.{signature(payload, stale)}"},
        ).status_code
        == 400
    )


def test_episode_plan_approval_missingness_and_version_history(setup, onboard):
    c, h, ids, factory = setup
    pid = ids["patient"]
    episode = {
        "goal": "SYNTHETIC improve everyday energy",
        "requirements": {"CGM": "not_ordered"},
        "review_at": "2027-01-01T10:00:00Z",
    }
    r = c.post(P + f"/product/patients/{pid}/episodes", headers=h["c"], json=episode)
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    version = 1

    def step(state, expected=200):
        nonlocal version
        r = c.post(
            P + f"/product/episodes/{eid}/transition",
            headers=h["c"],
            json={
                "state": state,
                "version": version,
                "reason": "SYNTHETIC clinical review reference",
            },
        )
        assert r.status_code == expected, r.text
        if expected == 200:
            version = r.json()["version"]

    step("clinician_approved", 409)
    step("consented")
    step("intake_complete", 409)
    assert (
        c.post(P + "/onboarding?patient_id=" + pid, headers=h["p"], json=onboard).status_code == 201
    )
    with factory() as db:
        from app.models.entities import Onboarding

        intake = db.scalar(select(Onboarding).where(Onboarding.patient_id == UUID(pid)))
        intake_id = str(intake.id)
    assert c.post(P + "/onboarding/" + intake_id + "/verify", headers=h["c"]).status_code == 200
    step("intake_complete")
    step("baseline_collecting")
    step("data_review")
    step("plan_draft")
    step("clinician_approved", 409)
    with factory() as db:
        f = Food(
            name="SYNTHETIC adequate food",
            source="synthetic",
            source_version="v1",
            source_record={"synthetic": True},
            license="CC0 synthetic",
            allergens=[],
            allergen_reviewed=True,
            tags=[],
        )
        db.add(f)
        db.flush()
        for code, value, unit in [
            ("energy", 500, "kcal"),
            ("protein", 22, "g"),
            ("carbohydrate", 55, "g"),
            ("fat", 20, "g"),
            ("fiber", 10, "g"),
        ]:
            db.add(Nutrient(food_id=f.id, code=code, per_100g=value, unit=unit))
        db.commit()
        fid = str(f.id)
    drafted = c.post(
        P + "/nutrition/plans?patient_id=" + pid, headers=h["c"], json={"food_ids": [fid]}
    )
    assert drafted.status_code == 201, drafted.text
    planid = drafted.json()["id"]
    assert not c.get(P + "/nutrition/plans?patient_id=" + pid, headers=h["p"]).json()["items"]
    exported = c.get(P + "/patients/" + pid + "/export", headers=h["p"]).json()
    assert not exported["records"].get("nutrition_plans")
    assert (
        c.post(
            P + "/nutrition/plans/" + planid + "/approve",
            headers=h["p"],
            json={"rationale": "SYNTHETIC review"},
        ).status_code
        == 403
    )
    assert (
        c.post(
            P + "/nutrition/plans/" + planid + "/approve",
            headers=h["c"],
            json={"rationale": "SYNTHETIC review of energy and contraindications"},
        ).status_code
        == 200
    )
    step("clinician_approved")
    step("intervention_active")
    assert len(c.get(P + f"/product/episodes/{eid}/history", headers=h["p"]).json()["items"]) == 7
    assert (
        c.post(
            P + f"/product/episodes/{eid}/transition",
            headers=h["a"],
            json={"state": "paused", "version": version, "reason": "SYNTHETIC wrong organization"},
        ).status_code
        == 404
    )
    step("paused")
    step("withdrawn")
    step("baseline_collecting", 409)


def test_diagnostic_package_manual_fulfillment_and_lab_review(setup, timed):
    c, h, ids, factory = setup
    pid = ids["patient"]
    oid = offer(factory, "diagnostic")
    base = P + "/commerce"
    r = c.post(
        base + f"/patients/{pid}/orders",
        headers=h["p"],
        json={"offer_id": oid, "question": "SYNTHETIC question about meal responses"},
    )
    assert r.status_code == 201, r.text
    orderid = r.json()["id"]
    payload = {
        "offer_id": oid,
        "order_id": orderid,
        "price_confirmed": True,
        "idempotency_key": "diagnostic-test-1",
    }
    assert (
        c.post(base + f"/patients/{pid}/checkouts", headers=h["p"], json=payload).status_code == 409
    )

    def advance(state, expected=200, refs=None, actor="c"):
        r = c.post(
            base + "/orders/" + orderid + "/fulfill",
            headers=h[actor],
            json={
                "state": state,
                "reference": "SYNTHETIC authorized manual fulfillment",
                "result_observation_ids": refs or [],
            },
        )
        assert r.status_code == expected, r.text

    advance("authorized", 403, actor="p")
    advance("authorized")
    grant = c.post(
        base + f"/patients/{pid}/packages",
        headers=h["c"],
        json={
            "days": 90,
            "coverage": ["diagnostic"],
            "reference": "SYNTHETIC clinical package includes profiling",
        },
    )
    assert grant.status_code == 201
    result = c.post(base + f"/patients/{pid}/checkouts", headers=h["p"], json=payload)
    assert (
        result.status_code == 201
        and result.json()["covered"]
        and result.json()["amount_centimes"] == 0
    )
    for s in ["scheduled", "collected", "received"]:
        advance(s)
    advance("verified", 409)
    lab = {
        **timed,
        "code": "hba1c",
        "value": 5.4,
        "unit": "%",
        "fasting": False,
        "specimen_id": "SYNTHETIC specimen",
        "methodology": "SYNTHETIC source method",
    }
    imported = c.post(P + "/biomarkers?patient_id=" + pid, headers=h["c"], json=lab)
    assert imported.status_code == 201, imported.text
    obs = imported.json()["id"]
    reviewed = c.post(
        P + "/product/laboratory/" + obs + "/verify",
        headers=h["c"],
        json={"reference": "SYNTHETIC verified source report and units"},
    )
    assert reviewed.status_code == 200, reviewed.text
    for s in ["verified", "reviewed", "released"]:
        advance(s, refs=[obs])
    assert (
        c.get(base + f"/patients/{pid}/orders", headers=h["p"]).json()["items"][0]["state"]
        == "released"
    )


def test_diary_corrections_adverse_review_and_evidence_access(setup, timed):
    c, h, ids, factory = setup
    pid = ids["patient"]
    path = P + f"/product/patients/{pid}/diary"
    first = c.post(
        path,
        headers=h["p"],
        json={
            **timed,
            "kind": "sleep",
            "details": {"sleep_hours": 7},
            "external_id": "synthetic-sleep-original",
        },
    ).json()
    revised = c.post(
        path,
        headers=h["p"],
        json={
            **timed,
            "kind": "sleep",
            "details": {"sleep_hours": 8},
            "external_id": "synthetic-sleep-corrected",
            "supersedes_id": first["id"],
        },
    )
    assert revised.status_code == 201, revised.text
    series = c.get(P + f"/product/patients/{pid}/progress", headers=h["p"]).json()["series"][
        "sleep_hours"
    ]
    assert [r["value"] for r in series] == [8] and series[0]["supersedes_id"]
    assert len(c.get(path, headers=h["p"]).json()["items"]) == 1
    timeline = c.get(P + f"/product/patients/{pid}/timeline?kind=sleep", headers=h["p"]).json()
    assert len(timeline["items"]) == 1 and timeline["items"][0]["record"]["value"] == 8
    assert c.get(P + f"/product/patients/{pid}/timeline", headers=h["a"]).status_code == 404

    adverse = c.post(
        path,
        headers=h["p"],
        json={
            **timed,
            "kind": "adverse_event",
            "details": {"note": "SYNTHETIC concerning adverse effect after treatment"},
            "external_id": "synthetic-adverse-once",
        },
    ).json()
    assert adverse["status"] == "needs_review"
    assert (
        c.post(
            P + "/product/diary/" + adverse["id"] + "/review",
            headers=h["p"],
            json={"reference": "SYNTHETIC patient cannot clinically review"},
        ).status_code
        == 403
    )
    r = c.post(
        P + "/product/diary/" + adverse["id"] + "/review",
        headers=h["c"],
        json={"reference": "SYNTHETIC clinician review and follow-up documentation"},
    )
    assert r.status_code == 200 and r.json()["reviewed_by"] == ids["clinician"]
    assert c.get(P + "/product/evidence", headers=h["p"]).status_code == 403
    r = c.get(P + "/product/evidence", headers=h["c"])
    assert r.status_code == 200
    # The 67 Phase-4 records are preserved; the Weizmann extension appends W* records only.
    items = r.json()["items"]
    assert len([i for i in items if i["source_id"].startswith("A")]) == 67
    assert all(i["source_id"].startswith(("A", "W")) for i in items)
    assert not r.json()["clinical_rules_automatically_activated"]
    responses = {str(i): 0 for i in range(1, 10)}
    responses["9"] = 1
    assessed = c.post(
        P + "/assessments?patient_id=" + pid,
        headers=h["p"],
        json={
            "instrument": "PHQ-9",
            "version": "SYNTHETIC test",
            "completed_at": timed["measured_at"],
            "timezone": "UTC",
            "responses": responses,
            "conditions": {},
            "source": "synthetic",
        },
    )
    assert assessed.status_code == 201
    assert c.get(P + f"/frontend/patients/{pid}/workspace", headers=h["p"]).json()[
        "safety_review_required"
    ]
    flagged = c.get(P + f"/frontend/patients/{pid}/workspace", headers=h["c"]).json()[
        "safety_review_queue"
    ]
    assert len(flagged) == 1
    assert (
        c.post(
            P + "/assessments/escalations/" + flagged[0]["id"] + "/acknowledge", headers=h["c"]
        ).status_code
        == 200
    )


def test_phase4_patient_erasure_reaches_new_tables(setup, timed):
    from app.authentication.security import hasher, tokens
    from app.models.entities import User
    from app.product.models import Checkout, DiaryEntry, Episode

    c, h, ids, factory = setup
    pid = ids["patient"]
    c.post(
        P + f"/product/patients/{pid}/diary",
        headers=h["p"],
        json={
            **timed,
            "kind": "adverse_event",
            "details": {"note": "SYNTHETIC data for erasure test"},
            "external_id": "synthetic-erasure-once",
        },
    )
    c.post(
        P + f"/product/patients/{pid}/episodes",
        headers=h["c"],
        json={
            "goal": "SYNTHETIC erasure workflow test",
            "requirements": {},
            "review_at": "2027-01-01T10:00:00Z",
        },
    )
    oid = offer(factory)
    cid = c.post(
        P + f"/commerce/patients/{pid}/checkouts",
        headers=h["p"],
        json={
            "offer_id": oid,
            "price_confirmed": True,
            "idempotency_key": "synthetic-erasure-checkout",
        },
    ).json()["id"]
    c.post(P + "/commerce/checkouts/" + cid + "/sandbox-confirm", headers=h["p"])
    with factory() as db:
        admin = User(
            org_id=UUID(ids["org"]),
            email="privacy@example.com",
            role="admin",
            verified=True,
            password_hash=hasher.hash(TEST_PASSWORD),
        )
        db.add(admin)
        db.flush()
        token = tokens(db, admin)["access_token"]
        db.commit()
    request = c.post(P + f"/patients/{pid}/deletion-request", headers=h["p"]).json()
    r = c.post(
        P + "/jobs/" + request["id"] + "/approve-erasure",
        headers={"Authorization": "Bearer " + token},
        json={
            "retention_review_reference": "SYNTHETIC retention review complete",
            "legal_basis_for_minimal_audit": "SYNTHETIC approved audit tombstone retention",
            "backup_tombstone_recorded": True,
        },
    )
    assert r.status_code == 200, r.text
    with factory() as db:
        for model in [DiaryEntry, Episode, Checkout, Entitlement]:
            assert not list(db.scalars(select(model).where(model.patient_id == UUID(pid))))
    assert c.get(P + "/patients/" + pid + "/export", headers=h["p"]).status_code == 401
