from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from app.models.entities import Job, Observation
from app.nutrition.composition import composition
from sqlalchemy import select
from synthetic_credentials import TEST_PASSWORD

P = "/api/v1"


def test_auth_refresh_revoke(setup):
    c, h, ids, _ = setup
    assert c.get(P + "/patients").status_code == 401
    r = c.post(P + "/auth/login", json={"email": "patient@example.com", "password": "wrong"})
    assert r.status_code == 401
    r = c.post(
        P + "/auth/login",
        json={"email": "patient@example.com", "password": TEST_PASSWORD},
    ).json()
    fresh = c.post(P + "/auth/refresh", json={"token": r["refresh_token"]})
    assert fresh.status_code == 200
    assert c.post(P + "/auth/refresh", json={"token": r["refresh_token"]}).status_code == 401
    assert (
        c.get(P + "/users/me", headers={"Authorization": "Bearer " + r["access_token"]}).status_code
        == 401
    )
    assert c.post(P + "/auth/logout", headers=h["p"]).status_code == 200
    assert c.get(P + "/users/me", headers=h["p"]).status_code == 401


@pytest.mark.parametrize("role", ["a", "u"])
@pytest.mark.parametrize(
    "route",
    [
        "/patients/{pid}",
        "/glucose",
        "/microbiome",
        "/nutrition/plans",
        "/patients/{pid}/timeline",
        "/patients/{pid}/export",
        "/audit",
    ],
)
def test_object_isolation(setup, role, route):
    c, h, ids, _ = setup
    path = route.replace("{pid}", ids["patient"])
    assert (
        c.get(P + path, params={"patient_id": ids["patient"]}, headers=h[role]).status_code == 404
    )


def test_consent_revocation_and_onboarding(setup, onboard):
    c, h, ids, _ = setup
    params = {"patient_id": ids["patient"]}
    assert c.post(P + "/onboarding", params=params, headers=h["p"], json=onboard).status_code == 201
    assert (
        c.post(
            P + "/consents",
            params=params,
            headers=h["p"],
            json={"kind": "research", "granted": False, "version": "v1"},
        ).status_code
        == 201
    )
    assert c.get(P + "/glucose", params=params, headers=h["p"]).status_code == 200
    c.post(
        P + "/consents",
        params=params,
        headers=h["p"],
        json={"kind": "data_processing", "granted": False, "version": "v1"},
    )
    assert c.get(P + "/glucose", params=params, headers=h["p"]).status_code == 403
    assert c.get(P + f"/patients/{ids['patient']}/export", headers=h["p"]).status_code == 200


def test_observation_idempotency_correction_and_validation(setup, timed):
    c, h, ids, factory = setup
    params = {"patient_id": ids["patient"]}
    body = {**timed, "code": "steps", "value": 3000, "unit": "count", "external_id": "event1"}
    r = c.post(P + "/activity", params=params, headers=h["p"], json=body)
    assert r.status_code == 201, r.text
    first = r.json()["id"]
    assert c.post(P + "/activity", params=params, headers=h["p"], json=body).json()["id"] == first
    assert (
        c.post(
            P + "/activity", params=params, headers=h["p"], json={**body, "value": 4000}
        ).status_code
        == 422
    )
    new = {**body, "external_id": "event2", "value": 4000, "supersedes_id": first}
    assert c.post(P + "/activity", params=params, headers=h["p"], json=new).status_code == 201
    assert len(c.get(P + "/activity", params=params, headers=h["p"]).json()["items"]) == 1
    assert (
        c.post(
            P + "/activity",
            params=params,
            headers=h["p"],
            json={**body, "measured_at": "2026-01-01"},
        ).status_code
        == 422
    )
    with factory() as db:
        assert len(list(db.scalars(select(Observation)))) == 2


def create_food(c, h):
    body = {
        "name": "SYNTHETIC complete food",
        "source": "synthetic",
        "source_version": "v1",
        "source_record": {"synthetic": True},
        "license": "CC0 synthetic",
        "nutrients": [
            {"code": k, "per_100g": v, "unit": u}
            for k, v, u in [
                ("energy", 500, "kcal"),
                ("protein", 20, "g"),
                ("fiber", 10, "g"),
                ("carbohydrate", 60, "g"),
            ]
        ],
        "allergens": [],
        "allergen_reviewed": True,
    }
    r = c.post(P + "/foods", json=body, headers=h["c"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_food_composition_missing_stays_unknown(setup):
    c, h, _, factory = setup
    fid = create_food(c, h)
    with factory() as db:
        from app.models.entities import Food

        f = Food(
            name="SYNTHETIC incomplete",
            source="synthetic",
            source_version="v1",
            source_record={},
            license="CC0",
        )
        db.add(f)
        db.flush()
        r = composition(db, [(UUID(fid), 50), (f.id, 50)])
        assert r["energy"]["value"] is None
        assert composition(db, [(UUID(fid), 50)])["energy"]["value"] == 250


def test_acceptance_workflow(setup, timed, onboard):
    c, h, ids, factory = setup
    pid = ids["patient"]
    params = {"patient_id": pid}
    # Clinician creates and invites a separate fictional patient; acceptance verifies email ownership.
    created = c.post(
        P + "/patients",
        headers=h["c"],
        json={"label": "SYNTHETIC invited", "age": 30, "sex": "male", "synthetic": True},
    )
    assert created.status_code == 201
    inv = c.post(
        P + "/auth/invitations",
        headers=h["c"],
        json={
            "email": "invited@example.com",
            "role": "patient",
            "patient_id": created.json()["id"],
        },
    )
    assert inv.status_code == 201, inv.text
    tok = inv.json()["invitation_token"]
    assert (
        c.post(
            P + "/auth/invitations/accept", json={"token": tok, "password": "NewSyntheticPass123!"}
        ).status_code
        == 200
    )
    assert (
        c.post(
            P + "/auth/invitations/accept", json={"token": tok, "password": "NewSyntheticPass123!"}
        ).status_code
        == 400
    )
    # Continue every remaining acceptance step on the same newly invited fictional patient.
    pid = created.json()["id"]
    params = {"patient_id": pid}
    login = c.post(
        P + "/auth/login", json={"email": "invited@example.com", "password": "NewSyntheticPass123!"}
    )
    assert login.status_code == 200
    h["p"] = {"Authorization": "Bearer " + login.json()["access_token"]}
    assert (
        c.post(
            P + "/consents",
            params=params,
            headers=h["p"],
            json={"kind": "data_processing", "granted": True, "version": "v1"},
        ).status_code
        == 201
    )
    r = c.post(P + "/onboarding", params=params, headers=h["p"], json=onboard)
    assert r.status_code == 201, r.text
    assert (
        c.post(P + "/onboarding/" + r.json()["id"] + "/verify", headers=h["c"]).status_code == 200
    )
    lab = {
        **timed,
        "code": "fasting_glucose",
        "value": 5,
        "unit": "mmol/L",
        "fasting": True,
        "specimen_id": "syn1",
        "methodology": "synthetic laboratory",
    }
    g = c.post(P + "/biomarkers", params=params, headers=h["c"], json=lab)
    assert g.status_code == 201, g.text
    i = c.post(
        P + "/biomarkers",
        params=params,
        headers=h["c"],
        json={**lab, "code": "fasting_insulin", "value": 9, "unit": "uIU/mL"},
    )
    assert i.status_code == 201
    assert (
        c.get(
            P + "/biomarkers/homa-ir",
            headers=h["c"],
            params={"glucose_id": g.json()["id"], "insulin_id": i.json()["id"]},
        ).json()["homa_ir"]
        == 2
    )
    micro = {
        "collected_at": timed["measured_at"],
        "timezone": "UTC",
        "methodology": "synthetic shotgun",
        "database_version": "synthetic-v1",
        "batch": "syn",
        "provenance": {"synthetic": True},
        "format": "metaphlan",
        "content": "s__A\t0.4\ns__B\t0.6",
        "kind": "species",
        "unit": "relative",
    }
    assert (
        c.post(P + "/microbiome/import", params=params, headers=h["c"], json=micro).status_code
        == 201
    )
    t = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    rows = ["timestamp,glucose"] + [
        f"{(t + timedelta(minutes=m)).isoformat()},{5 if m < 0 else 5 + 2 * (1 - abs(m - 60) / 60)}"
        for m in range(-15, 121, 5)
    ]
    imp = {"content": "\n".join(rows), "provider": "generic", "unit": "mmol/L", "timezone": "UTC"}
    assert (
        c.post(P + "/glucose/import", params=params, headers=h["p"], json=imp).json()["imported"]
        == 28
    )
    assert (
        c.post(P + "/glucose/import", params=params, headers=h["p"], json=imp).json()["existing"]
        == 28
    )
    fid = create_food(c, h)
    m = c.post(
        P + "/meals",
        params=params,
        headers=h["p"],
        json={
            **timed,
            "measured_at": t.isoformat(),
            "items": [{"food_id": fid, "grams": 100}],
            "preparation": "boiled",
            "confirmed": True,
        },
    )
    assert m.status_code == 201, m.text
    mid = m.json()["meal"]["id"]
    assert c.get(P + "/glucose/meal-response/" + mid, headers=h["c"]).json()[
        "iauc"
    ] == pytest.approx(120)
    assert (
        c.post(
            P + "/predictions/glucose",
            params={"meal_id": mid, "mode": "experimental"},
            headers=h["c"],
        ).json()["status"]
        == "abstained"
    )
    for k, code, val, unit in [
        ("activity", "activity_minutes", 30, "min"),
        ("sleep", "sleep_hours", 7, "h"),
    ]:
        assert (
            c.post(
                P + "/" + k,
                params=params,
                headers=h["p"],
                json={**timed, "code": code, "value": val, "unit": unit},
            ).status_code
            == 201
        )
    from app.psychometrics.scoring import EMA_FIELDS

    r = c.post(
        P + "/psychometrics",
        params=params,
        headers=h["p"],
        json={
            "instrument": "EMA",
            "version": "v1",
            "completed_at": timed["measured_at"],
            "timezone": "UTC",
            "source": "synthetic",
            "responses": {k: 5 for k in EMA_FIELDS},
            "conditions": {"scale_version": "ema-0-10-v1"},
        },
    )
    assert r.status_code == 201, r.text
    assert c.get(P + f"/patients/{pid}/timeline", headers=h["c"]).json()["total"] > 30
    assert (
        c.post(
            P + "/analysis/metabolic-psychiatry",
            params=params,
            headers=h["c"],
            json={"x_code": "glucose", "y_code": "fatigue"},
        ).json()["result"]["status"]
        == "insufficient_data"
    )
    plan = c.post(P + "/nutrition/plans", params=params, headers=h["c"], json={"food_ids": [fid]})
    assert plan.status_code == 201, plan.text
    planid = plan.json()["id"]
    assert c.get(P + "/nutrition/plans", params=params, headers=h["p"]).json()["items"] == []
    assert (
        c.post(
            P + "/nutrition/plans/" + planid + "/approve",
            headers=h["p"],
            json={"rationale": "Reviewed by patient"},
        ).status_code
        == 403
    )
    assert (
        c.post(
            P + "/nutrition/plans/" + planid + "/approve",
            headers=h["c"],
            json={"rationale": "Reviewed synthetic nutrient constraints"},
        ).status_code
        == 200
    )
    assert len(c.get(P + "/nutrition/plans", params=params, headers=h["p"]).json()["items"]) == 1
    tr = c.post(
        P + "/treatments",
        params=params,
        headers=h["c"],
        json={"kind": "nutrition", "started_at": t.isoformat(), "parameters": {"plan_id": planid}},
    )
    assert tr.status_code == 201
    assert (
        c.get(
            P + "/treatments/" + tr.json()["id"] + "/comparison",
            params={"code": "glucose"},
            headers=h["c"],
        ).status_code
        == 200
    )
    exp = c.get(P + f"/patients/{pid}/export", headers=h["p"]).json()
    assert exp["synthetic"] is True
    assert exp["records"]["meal_items"]
    assert exp["records"]["clinical_approvals"]
    assert exp["records"]["microbiome_features"]
    assert c.get(P + "/audit", params=params, headers=h["c"]).json()["items"]


def test_self_harm_flag_and_security(setup, timed):
    c, h, ids, _ = setup
    params = {"patient_id": ids["patient"]}
    vals = {str(i): 0 for i in range(1, 10)}
    vals["9"] = 1
    r = c.post(
        P + "/assessments",
        params=params,
        headers=h["p"],
        json={
            "instrument": "PHQ-9",
            "version": "scoring-only-v1",
            "completed_at": timed["measured_at"],
            "responses": vals,
            "conditions": {},
            "source": "synthetic",
        },
    )
    assert r.status_code == 201 and r.json()["assessment"]["review_required"]
    queue = c.get(P + "/dashboards/clinician", headers=h["c"]).json()["review_queue"]
    assert len(queue) == 1
    assert (
        c.post(
            P + "/assessments/escalations/" + queue[0]["id"] + "/acknowledge", headers=h["c"]
        ).status_code
        == 200
    )
    r = c.post(
        P + "/uploads",
        params=params,
        headers=h["p"],
        files={"file": ("evil.pdf", b"not-pdf", "application/pdf")},
    )
    assert r.status_code == 415
    assert c.get("/health/live").headers["cache-control"] == "no-store"
    r = c.post(P + "/auth/login", json={"email": "bad", "password": "secret-value"})
    assert "secret-value" not in r.text


def test_background_processing(setup, monkeypatch):
    c, h, ids, factory = setup
    import app.workers.tasks as tasks

    monkeypatch.setattr(tasks, "SessionLocal", factory)
    with factory() as db:
        row = Job(patient_id=UUID(ids["patient"]), kind="descriptive_report")
        db.add(row)
        db.commit()
        jid = row.id
    tasks.generate_report.run(str(jid))
    tasks.generate_report.run(str(jid))
    assert c.get(P + "/jobs/" + str(jid), headers=h["p"]).json()["status"] == "completed"


def test_openapi(setup):
    c, _, _, _ = setup
    schema = c.get(P + "/openapi.json").json()
    assert "/api/v1/glucose/import" in schema["paths"]
    assert schema["components"]["securitySchemes"]["HTTPBearer"]
