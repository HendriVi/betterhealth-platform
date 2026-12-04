"""The full 14-day `recommended` calibration, then 2 evaluation days, run only through the API.

Synthetic participant. The server clock is simulated (patched `utcnow`) so that real-time
start-of-meal confirmations can happen on past study days; everything else is real API use:
design -> study periods -> challenge protocols -> scheduled challenges -> meal-start
confirmations (real-time, offline, supervised, corrected) -> meals -> delayed CGM uploads ->
challenge records -> calibration progress -> timing -> research export.
"""

from __future__ import annotations

import math
import random
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.authentication.security import hasher
from app.models.entities import User
from synthetic_credentials import TEST_PASSWORD

P = "/api/v1"
T0 = datetime(2026, 3, 2, 0, 0, tzinfo=UTC)
CONDITIONS = {
    "fasting_confirmed": True,
    "no_food_after_confirmed": True,
    "no_strenuous_activity_confirmed": True,
}


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def food(c, h, name, carb, fat=0.5, fiber=0.5, protein=5.0):
    body = {
        "name": "SYNTHETIC " + name,
        "source": "synthetic",
        "source_version": "v1",
        "source_record": {"synthetic": True},
        "license": "CC0 synthetic",
        "allergens": [],
        "allergen_reviewed": True,
        "tags": [],
        "nutrients": [
            {"code": k, "per_100g": v, "unit": u}
            for k, v, u in [
                ("energy", 4 * (carb + protein) + 9 * fat, "kcal"),
                ("protein", protein, "g"),
                ("fiber", fiber, "g"),
                ("carbohydrate", carb, "g"),
                ("fat", fat, "g"),
                ("sugar", carb / 5, "g"),
            ]
        ],
    }
    r = c.post(P + "/foods", json=body, headers=h["c"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


def cgm(meals, start, end, seed=5):
    rng = random.Random(seed)
    rows = ["timestamp,glucose"]
    t = start
    while t < end:
        v = 5.0
        for at, carb in meals:
            dt = (t - at).total_seconds() / 60
            if 0 <= dt <= 150:
                v += carb / 25 * math.exp(-(((dt - 45) / 30) ** 2))
        rows.append(f"{t.isoformat()},{v + rng.gauss(0, 0.03):.3f}")
        t += timedelta(minutes=5)
    return "\n".join(rows)


@pytest.fixture
def clock(monkeypatch):
    from app.precision import study_routes

    clk = Clock(T0)
    monkeypatch.setattr(study_routes, "utcnow", clk)
    return clk


def test_fourteen_day_calibration_through_api(setup, onboard, clock):
    c, h, ids, factory = setup
    pid, params = ids["patient"], {"patient_id": ids["patient"]}
    r = c.post(P + "/onboarding", params=params, headers=h["p"], json=onboard)
    assert (
        c.post(P + "/onboarding/" + r.json()["id"] + "/verify", headers=h["c"]).status_code == 200
    )
    r = c.post(
        P + "/consents",
        params=params,
        headers=h["p"],
        json={"kind": "research", "granted": True, "version": "v1"},
    )
    assert r.status_code == 201

    # 1. Protocol design and study periods
    design = c.post(
        P + "/precision/calibration-protocols/design",
        headers=h["c"],
        json={"preset": "recommended"},
    ).json()
    schedule = design["schedule"]["days"]
    periods = [
        ("calibration", T0, T0 + timedelta(days=14)),
        ("evaluation", T0 + timedelta(days=14), T0 + timedelta(days=16)),
    ]
    for phase, a, b in periods:
        body = {
            "study_key": "bh-pilot-synthetic",
            "phase": phase,
            "starts_at": a.isoformat(),
            "ends_at": b.isoformat(),
            "arm": "B",
            "protocol_preset": "recommended",
        }
        r = c.post(P + f"/precision/patients/{pid}/study-periods", headers=h["c"], json=body)
        assert r.status_code == 201, r.text
    overlap = {**body, "starts_at": (T0 + timedelta(days=15)).isoformat()}
    assert (
        c.post(
            P + f"/precision/patients/{pid}/study-periods", headers=h["c"], json=overlap
        ).status_code
        == 409
    )

    # 2. Challenge protocols for the structured meals (reference: low fat, low fibre, 50 g)
    rice = food(c, h, "rice cereal", carb=80)  # 62.5 g -> 50 g carbohydrate, 0.3 g fat
    mixed = food(c, h, "mixed plate", carb=30, fat=12, protein=12, fiber=2)
    protocols = {}
    for key, fid, grams, repeats in [
        ("reference-50g", rice, 62.5, 3),
        ("contrast-25g", rice, 31.25, 1),
        ("contrast-75g", rice, 93.75, 1),
        ("mixed-45g", mixed, 150, 1),
    ]:
        r = c.post(
            P + "/precision/challenge-protocols",
            headers=h["c"],
            json={
                "key": key,
                "name": "SYNTHETIC " + key,
                "items": [{"food_id": fid, "grams": grams}],
                "instructions": "After an overnight fast of at least 8 hours; nothing for 2 h.",
                "target_repeats": repeats,
            },
        )
        assert r.status_code == 201, r.text
        protocols[key] = (r.json()["id"], fid, grams, r.json()["available_carbohydrate_g"])
    kind_key = {
        "reference_challenge": "reference-50g",
        "mixed_macronutrient_contrast": "mixed-45g",
    }

    # 3. Days 1-14 and evaluation days 15-16
    eaten: list[tuple[datetime, float]] = []
    structured_ids = []
    rng = random.Random(11)

    def log_meal(at, fid, grams, carb):
        r = c.post(
            P + "/meals",
            params=params,
            headers=h["p"],
            json={
                "measured_at": at.isoformat(),
                "timezone": "UTC",
                "source": "synthetic",
                "quality": "synthetic",
                "provenance": {"synthetic": True},
                "items": [{"food_id": fid, "grams": grams}],
                "preparation": "plain",
                "confirmed": True,
            },
        )
        assert r.status_code == 201, r.text
        eaten.append((at, carb))
        return r.json()["meal"]["id"]

    supervised_done = False
    for entry in schedule:
        day0 = T0 + timedelta(days=entry["day"] - 1)
        for s in entry["structured"]:
            key = kind_key.get(s["kind"]) or f"contrast-{int(s['carbohydrate'])}g"
            protocol_id, fid, grams, carb = protocols[key]
            at = day0 + timedelta(hours=7, minutes=30)
            r = c.post(
                P + f"/precision/patients/{pid}/challenges",
                headers=h["c"],
                json={
                    "protocol_id": protocol_id,
                    "scheduled_for": at.isoformat(),
                    "clinical_authorization": "Synthetic eligibility review",
                },
            )
            assert r.status_code == 201, r.text
            challenge_id = r.json()["id"]
            # real-time confirmation at the first bite, with a photo
            clock.now = at + timedelta(seconds=40)
            r = c.post(
                P + f"/precision/patients/{pid}/meal-starts",
                headers=h["p"],
                json={
                    "challenge_id": challenge_id,
                    "photo": {"captured_at": (at - timedelta(minutes=1)).isoformat()},
                },
            )
            assert r.status_code == 201, r.text
            confirmation = r.json()
            assert confirmation["verification"]["class"] == "verified_server_receipt"
            if s["kind"] == "reference_challenge" and not supervised_done:
                clock.now = at + timedelta(minutes=2)
                r = c.post(
                    P + f"/precision/patients/{pid}/meal-starts/supervised",
                    headers=h["c"],
                    json={
                        "observed_start_at": at.isoformat(),
                        "mode": "video_call",
                        "confirmation_id": confirmation["id"],
                    },
                )
                assert r.status_code == 201, r.text
                assert r.json()["verification"]["class"] == "verified_supervised"
                supervised_done = True
            meal_id = log_meal(at, fid, grams, carb)
            r = c.post(
                P + f"/precision/challenges/{challenge_id}/record",
                headers=h["p"],
                json={"meal_id": meal_id, "conditions": CONDITIONS},
            )
            assert r.status_code == 200, r.text
            structured_ids.append(meal_id)
        if "habitual" in entry and entry["day"] < 14:
            for hour in (12.5, 18.5):
                carb = rng.choice([15, 30, 45, 60, 90])
                log_meal(day0 + timedelta(hours=hour), rice, carb / 0.8, carb)
    for d in (14, 15):
        log_meal(T0 + timedelta(days=d, hours=12), rice, 60 / 0.8, 60)

    # 4. An offline confirmation uploaded late, and a self-reported time corrected
    clock.now = T0 + timedelta(days=15, hours=20)
    eval_meal_time = T0 + timedelta(days=15, hours=12)
    r = c.post(
        P + f"/precision/patients/{pid}/meal-starts",
        headers=h["p"],
        json={
            "capture_mode": "offline_queue",
            "reported_start_at": (eval_meal_time + timedelta(minutes=20)).isoformat(),
            "device_recorded_at": (eval_meal_time + timedelta(minutes=20)).isoformat(),
        },
    )
    assert r.status_code == 201
    offline = r.json()
    assert "delayed_upload" in offline["verification"]["flags"]
    assert offline["verification"]["class"] == "self_reported"
    r = c.post(
        P + f"/precision/meal-starts/{offline['id']}/corrections",
        headers=h["p"],
        json={"reported_start_at": eval_meal_time.isoformat(), "reason": "tapped after eating"},
    )
    assert r.status_code == 201
    corrected = r.json()
    assert (
        c.post(
            P + f"/precision/meal-starts/{offline['id']}/corrections",
            headers=h["p"],
            json={"reported_start_at": eval_meal_time.isoformat(), "reason": "again"},
        ).status_code
        == 409
    )  # superseded rows cannot be changed
    meals = c.get(P + "/meals", params={**params, "limit": 200}, headers=h["p"]).json()["items"]
    eval_meal = next(
        m
        for m in meals
        if datetime.fromisoformat(m["consumed_at"].replace("Z", "+00:00")) == eval_meal_time
    )
    r = c.post(
        P + f"/precision/meal-starts/{corrected['id']}/link",
        headers=h["p"],
        json={"meal_id": eval_meal["id"]},
    )
    assert r.status_code == 200, r.text
    future = {"reported_start_at": (clock.now + timedelta(hours=1)).isoformat()}
    assert (
        c.post(
            P + f"/precision/patients/{pid}/meal-starts",
            headers=h["p"],
            json={"capture_mode": "offline_queue", **future},
        ).status_code
        == 422
    )

    # 5. CGM arrives late, in two uploads; responses are recomputed when data arrive
    url = P + f"/precision/patients/{pid}/calibration-progress"
    before = c.get(url, headers=h["c"]).json()
    assert before["status"] == "insufficient"
    assert before["data_completeness"]["usable_responses"] == 0
    for a, b in [(T0, T0 + timedelta(days=7)), (T0 + timedelta(days=7), T0 + timedelta(days=16))]:
        body = {"content": cgm(eaten, a, b), "unit": "mmol/L"}
        r = c.post(P + "/glucose/import", params=params, headers=h["p"], json=body)
        assert r.status_code == 200, r.text
        if b == T0 + timedelta(days=7):
            mid = c.get(url, headers=h["c"]).json()
            assert mid["data_completeness"]["usable_responses"] > 0
            assert mid["missing_observations"]["cgm_days_without_readings"] == 0

    # 6. Calibration progress after the full protocol
    out = c.get(url, headers=h["c"]).json()
    assert out["status"] == "informative_for_experimental_estimates", out["remaining_requirements"]
    assert out["met"]["calibration_days"] and out["met"]["usable_responses"]
    assert out["met"]["reliable_repeated_meals"]
    tv = out["timestamp_verification"]
    assert tv["class_counts"]["verified_supervised"] == 1
    assert tv["class_counts"]["verified_server_receipt"] == len(structured_ids) - 1
    assert tv["verified_scored_meals"] >= 5
    assert out["missing_observations"]["overdue_structured_meals"] == 0
    challenges = out["clinical_prerequisites"]["standardized_challenges"]
    assert all(v["scored"] >= v["target_repeats"] for v in challenges.values())

    timing = c.get(P + f"/precision/patients/{pid}/meal-timing", headers=h["p"]).json()
    by_id = {m["meal_id"]: m for m in timing["meals"]}
    assert all(by_id[m]["verified"] for m in structured_ids)
    assert by_id[eval_meal["id"]]["class"] == "self_reported"
    assert by_id[eval_meal["id"]]["meal_stated_minus_reference_minutes"] == 0.0

    # 7. Research export: pseudonymised, calibration and evaluation meals separated
    export_url = P + "/precision/research/studies/bh-pilot-synthetic/export"
    assert c.get(export_url, headers=h["c"]).status_code == 403
    with factory() as db:
        db.add(
            User(
                org_id=uuid.UUID(ids["org"]),
                email="researcher@example.com",
                role="researcher",
                verified=True,
                password_hash=hasher.hash(TEST_PASSWORD),
            )
        )
        db.commit()
    token = c.post(
        P + "/auth/login",
        json={"email": "researcher@example.com", "password": TEST_PASSWORD},
    ).json()["access_token"]
    researcher = {"Authorization": "Bearer " + token}
    r = c.get(export_url, headers=researcher)
    assert r.status_code == 200, r.text
    export = r.json()
    assert export["manifest"]["contains_predictions"] is False
    assert export["manifest"]["n_participants"] == 1
    part = export["participants"][0]
    assert part["participant"].startswith("P-") and pid not in str(export)
    assert "SYNTHETIC Case" not in str(export)
    n_structured = len(structured_ids)
    habitual_days = sum("habitual" in e and e["day"] < 14 for e in schedule)
    assert habitual_days == 8  # warm-up day + 7 logging days
    assert len(part["calibration_meals"]) == n_structured + 2 * habitual_days
    assert len(part["evaluation_meals"]) == 2
    assert sum(m["structured"] for m in part["calibration_meals"]) == n_structured
    assert all(m["minutes_from_enrolment"] >= 0 for m in part["calibration_meals"])
    assert min(m["minutes_from_enrolment"] for m in part["evaluation_meals"]) >= 14 * 1440
    assert {m["timing_class"] for m in part["evaluation_meals"]} >= {"self_reported"}
    assert part["glucose"] and part["glucose"][0][0] == 0.0
    # withdrawn research consent removes the participant from later exports
    c.post(
        P + "/consents",
        params=params,
        headers=h["p"],
        json={"kind": "research", "granted": False, "version": "v1"},
    )
    later = c.get(export_url, headers=researcher).json()
    assert (
        later["participants"] == [] and later["excluded_participants"]["no_research_consent"] == 1
    )
