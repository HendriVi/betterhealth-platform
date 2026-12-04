"""Precision-nutrition workflow: challenges, measured memory, prospective comparison, planning,
experimental calibration gating and privacy. All data are synthetic."""

import math
import random
from datetime import UTC, datetime, timedelta

import pytest

P = "/api/v1"
T0 = datetime(2026, 3, 2, 0, 0, tzinfo=UTC)


def food(c, h, name, carb, fiber=2.0, protein=5.0, fat=3.0, allergens=(), reviewed=True, tags=()):
    body = {
        "name": "SYNTHETIC " + name,
        "source": "synthetic",
        "source_version": "v1",
        "source_record": {
            "synthetic": True,
            "Category": "test-" + ("starch" if carb > 30 else "other"),
        },
        "license": "CC0 synthetic",
        "allergens": list(allergens),
        "allergen_reviewed": reviewed,
        "tags": list(tags),
        "price_per_100g": 0.5,
        "nutrients": [
            {"code": k, "per_100g": v, "unit": u}
            for k, v, u in [
                ("energy", 4 * (carb + protein) + 9 * fat + 2 * fiber, "kcal"),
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


def glucose_csv(meals, days=3, seed=3):
    """5-min synthetic CGM with responses ~ carbohydrate grams; flat 5.0 baseline."""
    rng = random.Random(seed)
    rows = ["timestamp,glucose"]
    for k in range(days * 288):
        t = T0 + timedelta(minutes=5 * k)
        v = 5.0
        for at, carb in meals:
            dt = (t - at).total_seconds() / 60
            if 0 <= dt <= 150:
                v += carb / 25 * math.exp(-(((dt - 45) / 30) ** 2))
        rows.append(f"{t.isoformat()},{v + rng.gauss(0, 0.03):.3f}")
    return "\n".join(rows)


def consent_research(c, h, pid, granted=True):
    r = c.post(
        P + "/consents",
        params={"patient_id": pid},
        headers=h["p"],
        json={"kind": "research", "granted": granted, "version": "v1"},
    )
    assert r.status_code == 201, r.text


@pytest.fixture
def journey(setup, onboard):
    c, h, ids, factory = setup
    pid = ids["patient"]
    params = {"patient_id": pid}
    r = c.post(P + "/onboarding", params=params, headers=h["p"], json=onboard)
    assert r.status_code == 201, r.text
    assert (
        c.post(P + "/onboarding/" + r.json()["id"] + "/verify", headers=h["c"]).status_code == 200
    )
    bread = food(c, h, "bread", 50, tags=["vegetarian"])
    rice = food(c, h, "rice", 28, fiber=0.5, tags=["vegetarian"])
    yogurt = food(c, h, "yogurt", 5, protein=10, fat=4, tags=["vegetarian"])
    peanut = food(c, h, "peanut", 15, protein=25, fat=50, allergens=["peanut"])
    lentil = food(c, h, "lentil", 20, fiber=8, protein=9, fat=0.4, tags=["vegetarian"])
    meals = []
    plan = [(bread, 100), (rice, 150), (bread, 100), (yogurt, 200), (bread, 100), (rice, 150)]
    times = [T0 + timedelta(days=d, hours=hh) for d in range(3) for hh in (8, 13)]
    for (fid, g), at in zip(plan, times):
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
                "items": [{"food_id": fid, "grams": g}],
                "preparation": "plain",
                "confirmed": True,
            },
        )
        assert r.status_code == 201, r.text
        carb = {bread: 50, rice: 28, yogurt: 5}[fid] * g / 100
        meals.append((at, carb, r.json()["meal"]["id"]))
    imp = {"content": glucose_csv([(a, cg) for a, cg, _ in meals]), "unit": "mmol/L"}
    assert c.post(P + "/glucose/import", params=params, headers=h["p"], json=imp).status_code == 200
    return {
        "c": c,
        "h": h,
        "pid": pid,
        "params": params,
        "factory": factory,
        "foods": {
            "bread": bread,
            "rice": rice,
            "yogurt": yogurt,
            "peanut": peanut,
            "lentil": lentil,
        },
        "meals": meals,
    }


def test_measured_memory_and_conventions(journey):
    c, h, pid = journey["c"], journey["h"], journey["pid"]
    r = c.get(P + f"/precision/patients/{pid}/responses", headers=h["c"])
    assert r.status_code == 200, r.text
    out = r.json()
    ok = [e for e in out["items"] if e["status"] == "ok"]
    assert len(ok) == 6
    assert out["predictions"] is None and out["mode"] == "measured"
    bread = [g for g in out["groups"].values() if g["repeat_count"] == 3]
    assert bread, out["groups"]
    # Bread meals (50 g carbohydrate) respond more than yogurt (10 g).
    by_carb = sorted(ok, key=lambda e: e["iauc_positive"])
    assert by_carb[0]["fingerprint"] != by_carb[-1]["fingerprint"]
    z = c.get(
        P + f"/precision/patients/{pid}/responses",
        params={"convention": "iauc-zeevi2015op-premeal30min-positive-linear-maxgap20"},
        headers=h["c"],
    )
    assert z.status_code == 200
    assert z.json()["convention"].startswith("iauc-zeevi")
    assert (
        c.get(
            P + f"/precision/patients/{pid}/responses", params={"convention": "x"}, headers=h["c"]
        ).status_code
        == 422
    )
    s = c.get(
        P + f"/precision/patients/{pid}/responses/{journey['meals'][0][2]}/sensitivity",
        headers=h["c"],
    )
    assert s.status_code == 200
    assert s.json()["status"] == "ok" and s.json()["reference_iauc_positive"] > 0
    assert (
        c.get(
            P + f"/precision/patients/{pid}/responses/{journey['meals'][0][2]}/sensitivity",
            headers=h["p"],
        ).status_code
        == 403
    )


def test_prospective_never_records_meal_and_gates_experimental(journey):
    c, h, pid, f = journey["c"], journey["h"], journey["pid"], journey["foods"]
    with journey["factory"]() as db:
        from app.models.entities import Meal
        from sqlalchemy import func, select

        before = db.scalar(select(func.count()).select_from(Meal))
    body = {
        "alternatives": [
            {
                "label": "bread",
                "items": [{"food_id": f["bread"], "grams": 100}],
                "preparation": "plain",
            },
            {
                "label": "more bread",
                "items": [{"food_id": f["bread"], "grams": 140}],
                "preparation": "plain",
            },
            {"label": "peanut", "items": [{"food_id": f["peanut"], "grams": 30}]},
            {"label": "lentil", "items": [{"food_id": f["lentil"], "grams": 150}]},
        ],
        "planned_at": (T0 + timedelta(days=4, hours=8)).isoformat(),
    }
    r = c.post(P + f"/precision/patients/{pid}/prospective-meals", headers=h["p"], json=body)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["consumed"] is False and out["comparison"]["ranking"] is None
    by = {a["label"]: a for a in out["alternatives"]}
    assert "measured_evidence_available" in by["bread"]["evidence_status"]
    assert by["bread"]["measured"]["distribution"]["n"] == 3
    assert "comparable_observed_responses_available" in by["more bread"]["evidence_status"]
    assert by["peanut"]["safety"]["status"] != "ok"
    assert "insufficient_evidence" in by["lentil"]["evidence_status"]
    assert by["bread"]["evidence_class"] in {"observed_reliable", "observed_variable"}
    assert by["more bread"]["evidence_class"] == "estimated_from_own_comparable_meals"
    assert by["lentil"]["evidence_class"] == "no_individual_evidence"
    assert "experimental_prediction" in out["evidence_classes"]["classes"]
    assert by["bread"]["experimental"] is None
    assert not any("score" in k for a in out["alternatives"] for k in a)
    for s in by["bread"]["substitutions"] or []:
        assert "peanut" not in [a.lower() for a in s.get("allergens", [])]
    with journey["factory"]() as db:
        assert db.scalar(select(func.count()).select_from(Meal)) == before
    body["mode"] = "experimental"
    assert (
        c.post(
            P + f"/precision/patients/{pid}/prospective-meals", headers=h["p"], json=body
        ).status_code
        == 403
    )
    assert (
        c.post(
            P + f"/precision/patients/{pid}/prospective-meals", headers=h["c"], json=body
        ).status_code
        == 403
    )
    consent_research(c, h, pid)
    r = c.post(P + f"/precision/patients/{pid}/prospective-meals", headers=h["c"], json=body)
    assert r.status_code == 201
    assert all(
        "prediction_abstained" in a["evidence_status"] for a in r.json()["alternatives"]
    )  # no calibration fitted
    assert (
        c.post(
            P + f"/precision/patients/{pid}/prospective-meals", headers=h["a"], json=body
        ).status_code
        == 404
    )
    assert (
        c.post(
            P + f"/precision/patients/{pid}/prospective-meals", headers=h["u"], json=body
        ).status_code
        == 404
    )
    export = c.get(P + f"/patients/{pid}/export", headers=h["c"]).json()
    for r in export["records"]["prospective_meal_analyses"]:
        assert "result" not in r and r["output_status"].startswith("experimental_output_withheld")


def test_challenges_eligibility_record_and_repeatability(journey):
    c, h, pid, f, meals = (
        journey["c"],
        journey["h"],
        journey["pid"],
        journey["foods"],
        journey["meals"],
    )
    body = {
        "key": "white-bread-50g",
        "name": "White bread 50 g available carbohydrate",
        "items": [{"food_id": f["bread"], "grams": 100}],
        "instructions": "Eat after an overnight fast of at least 8 hours; no food for 2 hours.",
        "eligibility": {
            "contraindicated_allergens": ["gluten"],
            "required_confirmations": ["not_pregnant"],
        },
        "target_repeats": 3,
    }
    assert (
        c.post(P + "/precision/challenge-protocols", headers=h["p"], json=body).status_code == 403
    )
    r = c.post(P + "/precision/challenge-protocols", headers=h["c"], json=body)
    assert r.status_code == 201, r.text
    protocol = r.json()
    assert protocol["available_carbohydrate_g"] == pytest.approx(50)
    sched = {
        "protocol_id": protocol["id"],
        "scheduled_for": meals[0][0].isoformat(),
        "clinical_authorization": "Clinician reviewed eligibility for synthetic case",
    }
    r = c.post(P + f"/precision/patients/{pid}/challenges", headers=h["c"], json=sched)
    assert r.status_code == 422 and "not_pregnant" in r.text
    sched["conditions"] = {"not_pregnant": True}
    ids = []
    for at, _, mid in [m for m in meals if m[1] == 50]:
        r = c.post(
            P + f"/precision/patients/{pid}/challenges",
            headers=h["c"],
            json={**sched, "scheduled_for": at.isoformat()},
        )
        assert r.status_code == 201, r.text
        ids.append((r.json()["id"], mid))
    confirmations = {
        "fasting_confirmed": True,
        "no_food_after_confirmed": True,
        "no_strenuous_activity_confirmed": True,
    }
    rice_meal = [m for m in meals if m[1] == 42][0][2]
    assert (
        c.post(
            P + f"/precision/challenges/{ids[0][0]}/record",
            headers=h["p"],
            json={"meal_id": rice_meal},
        ).status_code
        == 422
    )
    for cid, mid in ids:
        r = c.post(
            P + f"/precision/challenges/{cid}/record",
            headers=h["p"],
            json={"meal_id": mid, "conditions": confirmations},
        )
        assert r.status_code == 200, r.text
        assert r.json()["valid_for_repeatability"]
    out = c.get(P + f"/precision/patients/{pid}/challenges", headers=h["c"]).json()
    summary = out["protocols"][protocol["id"]]
    assert summary["scored_repeats"] == 3 and summary["repeatable"] is True
    assert (
        c.post(
            P + f"/precision/challenges/{ids[0][0]}/invalidate",
            headers=h["c"],
            json={"reason": "vomiting"},
        ).status_code
        == 200
    )
    out = c.get(P + f"/precision/patients/{pid}/challenges", headers=h["c"]).json()
    assert out["protocols"][protocol["id"]]["scored_repeats"] == 2
    cal = c.get(P + f"/precision/patients/{pid}/calibration", headers=h["c"])
    assert cal.status_code == 200, cal.text
    cal = cal.json()
    assert "at least 10 scored meal responses" in cal["missing"]
    assert cal["requirements"]["verified_intake"] is True


def _recipes(c, h, f):
    out = {}
    specs = [
        ("bread breakfast", [(f["bread"], 80), (f["yogurt"], 150)], ["breakfast"]),
        ("yogurt bowl", [(f["yogurt"], 250), (f["lentil"], 50)], ["breakfast"]),
        ("lentil lunch", [(f["lentil"], 300), (f["rice"], 100)], ["lunch", "dinner"]),
        ("rice dinner", [(f["rice"], 250), (f["yogurt"], 100)], ["lunch", "dinner"]),
        ("lentil bread", [(f["lentil"], 200), (f["bread"], 80)], ["lunch", "dinner"]),
        ("peanut plate", [(f["peanut"], 80), (f["rice"], 200)], ["lunch", "dinner"]),
    ]
    for name, items, slots in specs:
        r = c.post(
            P + "/recipes",
            headers=h["c"],
            json={
                "name": "SYNTHETIC " + name,
                "servings": 1,
                "preparation": "plain",
                "items": [{"food_id": i, "grams": g} for i, g in items],
            },
        )
        assert r.status_code == 201, r.text
        rid = r.json()["recipe"]["id"]
        assert (
            c.post(
                P + f"/precision/recipes/{rid}/profile",
                headers=h["c"],
                json={"meal_types": slots, "prep_minutes": 15, "tags": ["vegetarian"]},
            ).status_code
            == 200
        )
        out[name] = rid
    return out


def test_weekly_plan_modes_and_approval(journey):
    c, h, pid, f = journey["c"], journey["h"], journey["pid"], journey["foods"]
    recipes = _recipes(c, h, f)
    targets = c.get(P + f"/precision/patients/{pid}/nutrient-targets", headers=h["c"]).json()
    assert targets["status"].startswith("conventional_estimate")
    body = {
        "mode": "A",
        "energy_min": 1300,
        "energy_max": 2600,
        "protein_min": 40,
        "fiber_min": 10,
        "max_recipe_repeats_per_week": 7,
    }
    assert (
        c.post(P + f"/precision/patients/{pid}/plans/weekly", headers=h["p"], json=body).status_code
        == 403
    )
    r = c.post(P + f"/precision/patients/{pid}/plans/weekly", headers=h["c"], json=body)
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["status"] == "draft"
    content = plan["content"]
    assert len(content["days"]) == 7
    used = {m["recipe_id"] for d in content["days"] for m in d["meals"]}
    assert recipes["peanut plate"] not in used
    assert any(e["recipe_id"] == recipes["peanut plate"] for e in content["excluded_recipes"])
    for d in content["days"]:
        assert 1300 - 1e-6 <= d["totals"]["energy"] <= 2600 + 1e-6
    assert (
        c.get(P + f"/precision/plans/{plan['id']}/explanation", headers=h["p"]).status_code == 404
    )
    explanation = c.get(P + f"/precision/plans/{plan['id']}/explanation", headers=h["c"]).json()
    assert explanation["rationale"]
    ok = c.post(
        P + f"/nutrition/plans/{plan['id']}/approve",
        headers=h["c"],
        json={"rationale": "Reviewed synthetic plan"},
    )
    assert ok.status_code == 200, ok.text
    assert (
        c.get(P + f"/precision/plans/{plan['id']}/explanation", headers=h["p"]).status_code == 200
    )
    b = c.post(
        P + f"/precision/patients/{pid}/plans/weekly", headers=h["c"], json={**body, "mode": "B"}
    )
    assert b.status_code == 201, b.text
    bc = b.json()["content"]
    assert bc["mode"] == "measured_response"
    assert bc["observed_evidence_admitted"] == ["observed_reliable"]
    assert "observed_single" in bc["evidence_classes"]["classes"]
    meals_b = [m for d in bc["days"] for m in d["meals"]]
    assert all(
        m["evidence_class"] in {"observed_reliable", "no_individual_evidence"} for m in meals_b
    )
    assert all(
        (m["response_information"] == "measured") == (m["evidence_class"] == "observed_reliable")
        for m in meals_b
    )
    wide = {**body, "mode": "B", "include_variable_observed_responses": True}
    bw = c.post(P + f"/precision/patients/{pid}/plans/weekly", headers=h["c"], json=wide)
    assert bw.status_code == 201
    assert bw.json()["content"]["observed_evidence_admitted"] == [
        "observed_reliable",
        "observed_variable",
    ]
    keto = {**body, "strategy": "ketogenic"}
    assert (
        c.post(P + f"/precision/patients/{pid}/plans/weekly", headers=h["c"], json=keto).status_code
        == 422
    )
    mode_c = {**body, "mode": "C"}
    assert (
        c.post(
            P + f"/precision/patients/{pid}/plans/weekly", headers=h["c"], json=mode_c
        ).status_code
        == 403
    )
    consent_research(c, h, pid)
    mode_c["research_authorization"] = "SYNTHETIC research protocol 001"
    r = c.post(P + f"/precision/patients/{pid}/plans/weekly", headers=h["c"], json=mode_c)
    assert r.status_code == 409 and "calibration" in r.text


def test_medication_acknowledgement_required(journey):
    c, h, pid, f = journey["c"], journey["h"], journey["pid"], journey["foods"]
    _recipes(c, h, f)
    r = c.post(
        P + "/medications",
        params={"patient_id": pid},
        headers=h["c"],
        json={
            "name": "Insulin glargine",
            "category": "medication",
            "started_at": "2025-01-01T00:00:00+00:00",
            "source": "synthetic",
        },
    )
    assert r.status_code == 201, r.text
    body = {
        "energy_min": 1300,
        "energy_max": 2600,
        "protein_min": 40,
        "fiber_min": 10,
        "max_recipe_repeats_per_week": 7,
    }
    r = c.post(P + f"/precision/patients/{pid}/plans/weekly", headers=h["c"], json=body)
    assert r.status_code == 422 and "insulin" in r.text
    r = c.post(
        P + f"/precision/patients/{pid}/plans/weekly",
        headers=h["c"],
        json={**body, "medication_acknowledgements": ["insulin"]},
    )
    assert r.status_code == 201, r.text
    assert r.json()["content"]["medication_considerations"][0]["category"] == "insulin"


def _population(seed=11):
    from ml.adaptive import random_slopes

    rng = random.Random(seed)
    rows, y, g = [], [], []
    for p in range(12):
        offset = rng.gauss(0, 20)
        for k in range(15):
            carb = rng.uniform(5, 80)
            hour = rng.choice([8, 13, 19])
            row = {
                "carbohydrate": carb,
                "fiber": rng.uniform(0, 10),
                "fat": rng.uniform(0, 30),
                "protein": rng.uniform(5, 40),
                "hour_sin": math.sin(2 * math.pi * hour / 24),
                "hour_cos": math.cos(2 * math.pi * hour / 24),
                "baseline_glucose": rng.gauss(5.0, 0.3),
            }
            rows.append(row)
            y.append(max(0.0, 2.5 * carb + offset + rng.gauss(0, 15)))
            g.append(f"syn{p}")
    state = random_slopes.fit_population(rows, y, g)
    state["manifest"] = {
        "dataset_license": "synthetic CC0",
        "allowed_uses": ["research"],
        "target_convention": "iauc-v1-premeal15min-positive-linear-maxgap15",
    }
    return state


def test_individual_calibration_gated_and_abstains(journey, monkeypatch):
    c, h, pid = journey["c"], journey["h"], journey["pid"]
    body = {"research_reference": "SYNTHETIC research protocol 001"}
    assert (
        c.post(P + f"/precision/patients/{pid}/calibrations", headers=h["c"], json=body).status_code
        == 403
    )
    consent_research(c, h, pid)
    r = c.post(P + f"/precision/patients/{pid}/calibrations", headers=h["c"], json=body)
    assert r.status_code == 201
    assert r.json()["status"] == "abstained" and "population prior" in r.json()["reason"]
    from app.precision import routes

    monkeypatch.setattr(routes, "_population_state", _population)
    r = c.post(P + f"/precision/patients/{pid}/calibrations", headers=h["c"], json=body)
    assert r.status_code == 201, r.text
    cal = r.json()
    assert cal["status"] == "experimental" and cal["n_meals"] == 6
    assert cal["effects"] == ["intercept"]  # 6 meals -> at most one individual effect
    patient_view = c.get(P + f"/precision/patients/{pid}/calibrations", headers=h["p"]).json()[
        "items"
    ]
    assert all("effects" not in i for i in patient_view)
    assert (
        c.get(P + f"/precision/patients/{pid}/model-uncertainty", headers=h["p"]).status_code == 403
    )
    unc = c.get(P + f"/precision/patients/{pid}/model-uncertainty", headers=h["c"]).json()
    assert unc["residual_sd"] > 0
    f = journey["foods"]
    body = {
        "mode": "experimental",
        "planned_at": (T0 + timedelta(days=2, hours=23, minutes=55)).isoformat(),
        "alternatives": [
            {"label": "bread", "items": [{"food_id": f["bread"], "grams": 100}]},
            {"label": "huge", "items": [{"food_id": f["bread"], "grams": 2000}]},
        ],
    }
    out = c.post(
        P + f"/precision/patients/{pid}/prospective-meals", headers=h["c"], json=body
    ).json()
    by = {a["label"]: a for a in out["alternatives"]}
    assert by["bread"]["experimental"]["status"] == "experimental_prediction_available"
    assert by["bread"]["experimental"]["validation"].startswith("Not validated")
    assert by["huge"]["experimental"]["status"] == "out_of_distribution_meal"
    _recipes(c, h, f)
    plan = c.post(
        P + f"/precision/patients/{pid}/plans/weekly",
        headers=h["c"],
        json={
            "mode": "C",
            "research_authorization": "SYNTHETIC research protocol 001",
            "energy_min": 1300,
            "energy_max": 2600,
            "protein_min": 40,
            "fiber_min": 10,
            "max_recipe_repeats_per_week": 7,
        },
    )
    assert plan.status_code == 201, plan.text
    assert plan.json()["status"] == "research_draft"
    approve = c.post(
        P + f"/nutrition/plans/{plan.json()['id']}/approve",
        headers=h["c"],
        json={"rationale": "Attempted approval of research draft"},
    )
    assert approve.status_code == 409
    export = c.get(P + f"/patients/{pid}/export", headers=h["c"]).json()
    for row in export["records"]["individual_calibrations"]:
        assert "state" not in row


def test_progress_report_and_metabolic_psychiatry(journey):
    c, h, pid = journey["c"], journey["h"], journey["pid"]
    for d in range(3):
        for kind, code, value, unit in [
            ("sleep", "sleep_hours", 6 + d, "h"),
            ("activity", "activity_minutes", 20 * d, "min"),
        ]:
            assert (
                c.post(
                    P + "/" + kind,
                    params=journey["params"],
                    headers=h["p"],
                    json={
                        "measured_at": (T0 + timedelta(days=d, hours=7)).isoformat(),
                        "timezone": "UTC",
                        "source": "synthetic",
                        "quality": "synthetic",
                        "provenance": {"synthetic": True},
                        "code": code,
                        "value": value,
                        "unit": unit,
                    },
                ).status_code
                == 201
            )
    progress = c.get(P + f"/precision/patients/{pid}/progress", headers=h["p"]).json()
    assert progress["weekly_glucose"][0]["status"] == "ok"
    assert progress["causal_interpretation"] is None
    report = c.get(P + f"/precision/patients/{pid}/report", headers=h["p"])
    assert report.status_code == 200, report.text
    report = report.json()
    assert report["experimental_outputs_included"] is False
    mp = c.post(
        P + f"/precision/patients/{pid}/metabolic-psychiatry",
        headers=h["c"],
        json={"pairs": [["sleep_hours", "glucose_daily_mean"]], "lag_days": 0},
    )
    assert mp.status_code == 200, mp.text
    out = mp.json()
    assert out["autonomous_decisions"] is None
    assert any("allostatic" in x for x in out["limits"])
    assert (
        c.post(
            P + f"/precision/patients/{pid}/metabolic-psychiatry",
            headers=h["p"],
            json={"pairs": [["a", "b"]]},
        ).status_code
        == 403
    )
    assert c.get(P + "/precision/research/ablation", headers=h["p"]).status_code == 403
    assert c.get(P + "/precision/research/unknown", headers=h["c"]).status_code == 404


def test_openapi_lists_precision(setup):
    c, _, _, _ = setup
    paths = c.get("/api/v1/openapi.json").json()["paths"]
    for p in [
        "/api/v1/precision/patients/{patient_id}/prospective-meals",
        "/api/v1/precision/patients/{patient_id}/plans/weekly",
        "/api/v1/precision/patients/{patient_id}/calibrations",
        "/api/v1/precision/challenges/{challenge_id}/record",
    ]:
        assert p in paths


def test_individual_only_calibration_without_population_prior(journey):
    """Learns from the patient's own measured responses only; gated; never forced."""
    c, h, pid, f = journey["c"], journey["h"], journey["pid"], journey["foods"]
    body = {
        "method": "individual-only-v1",
        "research_reference": "SYNTHETIC research protocol 002",
        "exclude_low_timestamp_confidence": False,
    }
    url = P + f"/precision/patients/{pid}/calibrations"
    assert c.post(url, headers=h["c"], json=body).status_code == 403  # no research consent
    consent_research(c, h, pid)
    assert c.post(url, headers=h["p"], json=body).status_code == 403  # patient role
    r = c.post(url, headers=h["c"], json=body)
    assert r.status_code == 201, r.text
    cal = r.json()
    assert cal["status"] == "experimental" and cal["method"] == "individual-only-v1"
    assert cal["n_meals"] == 6 and cal["research_only"] is True
    unc = c.get(P + f"/precision/patients/{pid}/model-uncertainty", headers=h["c"]).json()
    assert unc["population_prior_used"] is False
    assert unc["evaluation"]["methods"]["individual-mean-v1"]["n_predictions"] >= 1
    patient_view = c.get(url, headers=h["p"]).json()["items"]
    assert all("evaluation" not in i for i in patient_view)
    planned = (T0 + timedelta(days=2, hours=23, minutes=55)).isoformat()
    out = c.post(
        P + f"/precision/patients/{pid}/prospective-meals",
        headers=h["c"],
        json={
            "mode": "experimental",
            "planned_at": planned,
            "alternatives": [
                {
                    "label": "bread",
                    "items": [{"food_id": f["bread"], "grams": 100}],
                    "preparation": "plain",
                },
                {"label": "huge", "items": [{"food_id": f["bread"], "grams": 2000}]},
            ],
        },
    ).json()
    by = {a["label"]: a for a in out["alternatives"]}
    bread = by["bread"]["experimental"]
    assert bread["status"] == "experimental_prediction_available", bread
    assert bread["interval90"][0] <= bread["estimate"] <= bread["interval90"][1]
    assert bread["selected_learner"] and "Individual-only" in bread["validation"]
    assert by["huge"]["experimental"]["status"] == "prediction_abstained"
    assert "range" in by["huge"]["experimental"]["reason"]
    assert out["consumed"] is False and out["comparison"]["ranking"] is None
    export = c.get(P + f"/patients/{pid}/export", headers=h["c"]).json()
    for row in export["records"]["individual_calibrations"]:
        assert "state" not in row


def test_individual_only_abstains_without_enough_own_data(setup):
    c, h, ids, _ = setup
    pid = ids["patient"]
    consent_research(c, h, pid)
    r = c.post(
        P + f"/precision/patients/{pid}/calibrations",
        headers=h["c"],
        json={"method": "individual-only-v1", "research_reference": "SYNTHETIC protocol 003"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "abstained" and "at least 3" in r.json()["reason"]


def test_response_quality_and_protocol_design(journey):
    c, h, pid = journey["c"], journey["h"], journey["pid"]
    r = c.get(P + f"/precision/patients/{pid}/response-quality", headers=h["c"])
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["version"] == "quality-v1" and len(q["meals"]) == 6
    for m in q["meals"]:
        assert m["timestamp"]["confidence"] in {"high", "medium", "low", "unverifiable"}
        assert isinstance(m["contamination_flags"], list)
    assert q["sensor"]["observed_median_interval_minutes"] == 5.0
    assert any(g["n"] == 3 for g in q["reproducibility"]["groups"].values())
    assert "never changed automatically" in q["notice"]
    assert all(m["timestamp"]["response_shape"] in {"flat", "rise", None} for m in q["meals"])
    q2 = c.get(
        P + f"/precision/patients/{pid}/response-quality",
        headers=h["c"],
        params={"quality_version": "quality-v2"},
    )
    assert q2.status_code == 200 and q2.json()["version"] == "quality-v2"
    bad = {"quality_version": "quality-v9"}
    url = P + f"/precision/patients/{pid}/response-quality"
    assert c.get(url, headers=h["c"], params=bad).status_code == 422
    design = P + "/precision/calibration-protocols/design"
    assert c.post(design, headers=h["p"], json={}).status_code == 403
    d = c.post(design, headers=h["c"], json={})
    assert d.status_code == 200, d.text
    out = d.json()
    assert len(out["schedule"]["days"]) == 14 and out["schedule"]["structured_meals"] == 6
    assert out["schedule"]["days"][0]["structured"] == []  # warm-up day
    assert set(out["alternatives"]["designs"]) >= {"habitual_logging_only", "default"}
    assert c.post(design, headers=h["c"], json={"days": 40}).status_code == 422
    too_many = {"days": 7, "contrast_carb_g": [10, 20, 30, 40, 50, 60, 70, 80]}
    assert c.post(design, headers=h["c"], json=too_many).status_code == 422
    rec = c.post(design, headers=h["c"], json={"preset": "recommended"}).json()
    assert rec["preset"] == "recommended" and rec["schedule"]["structured_meals"] == 6
    assert sum("habitual" in d for d in rec["schedule"]["days"]) == 8
    override = {"preset": "recommended", "habitual_logging_days": 13}
    assert (
        c.post(design, headers=h["c"], json=override).json()["schedule"]["config"][
            "habitual_logging_days"
        ]
        == 13
    )
    assert c.post(design, headers=h["c"], json={"preset": "nope"}).status_code == 422
    assert c.post(design, headers=h["c"], json={"habitual_logging_days": 40}).status_code == 422


def test_prospective_evaluation_endpoint(journey):
    c, h, pid = journey["c"], journey["h"], journey["pid"]
    q = c.get(P + f"/precision/patients/{pid}/response-quality", headers=h["c"]).json()
    times = sorted(m["consumed_at"] for m in q["meals"])
    url = P + f"/precision/patients/{pid}/prospective-evaluation"
    params = {"split_at": times[3]}
    assert c.get(url, headers=h["c"], params=params).status_code == 403  # no research consent
    consent_research(c, h, pid)
    assert c.get(url, headers=h["p"], params=params).status_code == 403  # patient role
    r = c.get(url, headers=h["c"], params=params)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["version"] == "prospective-sap-v0.1"
    assert out["classification"] == "research_only_not_for_clinical_use"
    assert out["status"] == "evaluated" and out["n_test"] + out["n_history"] <= 6
    assert out["n_test"] >= 1 and out["n_answered"] <= out["n_test"]
    late = c.get(url, headers=h["c"], params={"split_at": "2100-01-01T00:00:00Z"}).json()
    assert late["status"] == "no_test_meals"


def test_population_prior_licence_guard(tmp_path, monkeypatch):
    import json as _json

    from app.core.config import get_settings
    from app.precision import routes

    target = tmp_path / "precision" / "population-state.json"
    target.parent.mkdir(parents=True)
    settings = get_settings()
    monkeypatch.setattr(settings, "model_artifact_root", str(tmp_path))
    nc = {"manifest": {"dataset_license": "CC-BY-NC-SA-4.0", "allowed_uses": ["research"]}}
    target.write_text(_json.dumps(nc))
    assert routes._population_state() is not None  # development: research use allowed
    monkeypatch.setattr(settings, "environment", "production")
    assert routes._population_state() is None
    commercial = {
        "manifest": {
            "dataset_license": "ODC-By-1.0 AND CC-BY-4.0",
            "allowed_uses": ["research"],
            "source_datasets": [{"key": "duke", "commercial_use": True}],
        }
    }
    target.write_text(_json.dumps(commercial))
    assert routes._population_state() is not None


def test_committed_commercial_prior_manifest():
    import json as _json
    from pathlib import Path

    path = (
        Path(__file__).resolve().parents[2]
        / "research/metabolic-intelligence/artifacts/population-prior-duke-but-v1.json"
    )
    state = _json.loads(path.read_text())
    m = state["manifest"]
    assert m["clinical_use"] is False and m["allowed_uses"] == ["research"]
    assert {d["key"] for d in m["source_datasets"]} == {"duke", "but"}
    assert all(d["commercial_use"] for d in m["source_datasets"])
    assert "cgmacros" in {d["key"] for d in m["excluded_datasets"]}
    assert "training_patients" not in state
    assert m["target_convention"] == "iauc-v1-premeal15min-positive-linear-maxgap15"


def test_calibration_progress_endpoint(journey):
    c, h, pid = journey["c"], journey["h"], journey["pid"]
    url = P + f"/precision/patients/{pid}/calibration-progress"
    r = c.get(url, headers=h["p"])  # descriptive: the patient may see their own progress
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["version"] == "calibration-progress-v1"
    # 3 days of data: short of the evidence-based 7 calibration days
    assert out["status"] == "observed_responses_only"
    assert out["met"]["calibration_days"] is False
    names = {x["requirement"] for x in out["remaining_requirements"]}
    assert {"usable_responses", "calibration_days"} <= names
    assert all(x["basis"] and x["source"] for x in out["remaining_requirements"])
    dc = out["data_completeness"]
    assert dc["logged_meals"] == 6 and dc["usable_responses"] <= dc["scored_responses"] <= 6
    assert sum(v["logged"] for v in dc["meals_by_day"].values()) == 6
    groups = out["repeated_meals"]["groups"]
    assert groups and all(g["n"] >= 2 for g in groups.values())
    assert all(
        g["evidence_class"] in {"observed_reliable", "observed_variable"} for g in groups.values()
    )
    assert "experimental_prediction" in out["evidence_classes"]["classes"]
    assert out["not_established"] and "clinical_prerequisites" in out
    assert c.get(url, headers=h["c"], params={"days": 3}).status_code == 422


def test_evidence_classification():
    from app.precision import evidence

    assert evidence.classify_observed([])["evidence_class"] == "no_individual_evidence"
    assert evidence.classify_observed([100])["evidence_class"] == "observed_single"
    assert evidence.classify_observed([100, 110])["evidence_class"] == "observed_reliable"
    assert evidence.classify_observed([50, 150])["evidence_class"] == "observed_variable"
    assert evidence.classify_observed([0, 0])["evidence_class"] == "observed_variable"


def test_meal_start_and_study_access_control(journey):
    c, h, pid = journey["c"], journey["h"], journey["pid"]
    url = P + f"/precision/patients/{pid}/meal-starts"
    for who in ("a", "u"):  # other organization; unassigned clinician
        assert c.post(url, headers=h[who], json={}).status_code == 404
        assert (
            c.get(P + f"/precision/patients/{pid}/meal-timing", headers=h[who]).status_code == 404
        )
    r = c.post(url, headers=h["p"], json={})
    assert r.status_code == 201
    conf = r.json()
    assert conf["verification"]["class"] == "verified_server_receipt"
    # the client cannot set the server receipt time
    bad = c.post(url, headers=h["p"], json={"server_received_at": "2020-01-01T00:00:00Z"})
    assert bad.status_code == 422
    naive = c.post(
        url,
        headers=h["p"],
        json={"capture_mode": "offline_queue", "reported_start_at": "2026-03-02T08:00:00"},
    )
    assert naive.status_code == 422
    sup = P + f"/precision/patients/{pid}/meal-starts/supervised"
    body = {"observed_start_at": conf["server_received_at"], "mode": "in_person"}
    assert c.post(sup, headers=h["p"], json=body).status_code == 403  # patients cannot supervise
    assert c.post(sup, headers=h["a"], json=body).status_code == 404
    assert (
        c.post(
            P + f"/precision/meal-starts/{conf['id']}/corrections",
            headers=h["a"],
            json={"reported_start_at": conf["server_received_at"], "reason": "x" * 5},
        ).status_code
        == 404
    )
    period = {
        "study_key": "access-test",
        "phase": "calibration",
        "starts_at": "2026-03-01T00:00:00+00:00",
        "ends_at": "2026-03-15T00:00:00+00:00",
    }
    sp = P + f"/precision/patients/{pid}/study-periods"
    assert c.post(sp, headers=h["c"], json=period).status_code == 403  # no research consent
    consent_research(c, h, pid)
    assert c.post(sp, headers=h["p"], json=period).status_code == 403  # patient role
    assert c.post(sp, headers=h["a"], json=period).status_code == 404
    reversed_period = {**period, "ends_at": "2026-02-01T00:00:00+00:00"}
    assert c.post(sp, headers=h["c"], json=reversed_period).status_code == 422
    assert c.post(sp, headers=h["c"], json=period).status_code == 201
    export = P + "/precision/research/studies/access-test/export"
    for who in ("p", "c", "a", "u"):
        assert c.get(export, headers=h[who]).status_code == 403
