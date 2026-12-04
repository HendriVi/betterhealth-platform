"""Unit tests for responses-v2, features-v2, food-response memory, random slopes and planner-v1."""

import math
import random
from datetime import UTC, datetime, timedelta

import pytest
from app.glucose import processing
from app.precision import memory

T = datetime(2026, 3, 2, 12, tzinfo=UTC)


def curve(peak=2.0, pre=5.0, minutes=range(-60, 181, 5), gap=None, step=None):
    rows = []
    for m in minutes:
        if gap and gap[0] <= m < gap[1]:
            continue
        rise = peak * math.exp(-(((m - 45) / 30) ** 2)) if m >= 0 else 0.0
        rows.append((T + timedelta(minutes=m), pre + rise + (step or 0) * (m < 0) * m / 60))
    return rows


def test_v1_convention_preserved_and_zeevi_convention_explicit():
    rows = curve()
    v1 = processing.meal_response(rows, T)
    profile = processing.response_profile(rows, T)
    assert processing.CONVENTION == "iauc-v1-premeal15min-positive-linear-maxgap15"
    assert profile["status"] == "ok"
    assert profile["iauc_positive"] == pytest.approx(v1["iauc"])
    z = processing.response_profile(rows, T, convention=processing.ZEEVI_CONVENTION)
    assert z["status"] == "ok" and z["convention"] == processing.ZEEVI_CONVENTION
    assert profile["time_to_peak_minutes"] == pytest.approx(45, abs=5)
    assert profile["quality"]["grade"] == "A"
    with pytest.raises(ValueError):
        processing.response_profile(rows, T, convention="unknown")


def test_response_statuses_never_impute():
    gap = processing.response_profile(curve(gap=(30, 70)), T)
    assert gap["status"] in {"insufficient_coverage", "insufficient_data"}
    assert gap.get("iauc_positive") is None
    contaminated = processing.response_profile(curve(), T, [T + timedelta(minutes=60)])
    assert contaminated["status"] == "contaminated_window"
    previous = processing.response_profile(curve(), T, [T - timedelta(minutes=45)])
    assert previous["status"] == "contaminated_previous_meal"


def test_rising_premeal_trend_is_flagged():
    rows = curve(step=3.0)
    trend = processing.premeal_trend(rows, T)
    assert trend == pytest.approx(3.0, abs=0.4)
    profile = processing.response_profile(rows, T)
    assert "unstable_premeal_trend" in profile["quality"]["flags"]


def test_reproducibility_and_sensitivity():
    out = processing.reproducibility({"a": [100, 120, 110], "b": [40, 50], "c": [70]})
    assert out["groups"]["a"]["n"] == 3 and "c" not in out["groups"]
    assert out["icc1"] is not None and out["icc1"] > 0.5
    s1 = processing.sensitivity(curve(), T, [])
    s2 = processing.sensitivity(curve(), T, [])
    assert s1 == s2  # deterministic seed
    assert s1["status"] == "ok" and s1["reference_iauc_positive"] > 0


def test_features_v2_leakage_and_unavailable_distinct_from_zero():
    from ml.feature_engineering.features_v2 import FEATURES, build_features_v2

    nutrients = {
        "carbohydrate": 50,
        "fat": 10,
        "protein": 12,
        "fiber": 4,
        "sugar": 5,
        "energy": 340,
    }
    prior = [
        {
            "consumed_at": T - timedelta(hours=2),
            "nutrients": {"carbohydrate": 30, "energy": 200, "fiber": 2},
        },
        {
            "consumed_at": T + timedelta(hours=1),
            "nutrients": {"carbohydrate": 99, "energy": 999, "fiber": 9},
        },
    ]
    glucose = curve()
    fv = build_features_v2(
        T,
        "UTC",
        nutrients,
        [{"food_id": "x", "grams": 100}],
        "boiled",
        glucose,
        prior,
        profile={"age": 40, "sex": "female"},
        logging_started_at=T - timedelta(days=2),
    )
    assert fv.provenance["leakage_guard"]["future_records_ignored"] > 0
    assert fv.values["carb_prior_3h"] == 30  # future meal excluded
    assert math.isnan(fv.values["med_insulin"])  # medication list not reviewed -> unknown
    assert math.isnan(fv.values["hba1c"])
    assert set(fv.values) <= set(FEATURES)
    late = build_features_v2(
        T, "UTC", nutrients, [], "", glucose, prior[:1], logging_started_at=T - timedelta(hours=1)
    )
    assert math.isnan(late.values["carb_prior_3h"])  # partial logging window is not zero
    reviewed = build_features_v2(T, "UTC", nutrients, [], profile={"medications_reviewed": True})
    assert reviewed.values["med_insulin"] == 0.0
    row = fv.row(["carbohydrate", "hba1c"], indicators=True)
    assert row["hba1c__available"] == 0.0 and row["carbohydrate__available"] == 1.0


def test_memory_relations():
    q = {
        "items": [{"food_id": "a", "grams": 100, "category": "bread"}],
        "preparation": "",
        "macros": {"carbohydrate": 50, "protein": 8, "fat": 2, "fiber": 3},
        "local_hour": 8,
    }
    same = {**q}
    more = {**q, "items": [{"food_id": "a", "grams": 150, "category": "bread"}]}
    other = {
        **q,
        "items": [{"food_id": "z", "grams": 100, "category": "meat"}],
        "macros": {"carbohydrate": 0, "protein": 25, "fat": 15, "fiber": 0},
    }
    assert memory.relation(q, same)["relation"] == "identical"
    assert memory.relation(q, more)["relation"] == "same_foods_different_quantities"
    assert memory.relation(q, other)["applicability"] in {"none", "low"}
    a = memory.fingerprint([{"food_id": "a", "grams": 100.0}], "")
    assert a == memory.fingerprint([{"food_id": "a", "grams": 100.0}], "")
    assert a != memory.fingerprint([{"food_id": "a", "grams": 100.0}], "fried")


def _population_data(seed=5, patients=14, meals=20, slope_sd=0.8):
    rng = random.Random(seed)
    rows, y, groups, truth = [], [], [], {}
    for p in range(patients):
        offset, slope = rng.gauss(0, 25), 2.5 + rng.gauss(0, slope_sd)
        truth[p] = (offset, slope)
        for _ in range(meals):
            carb, hour = rng.uniform(5, 90), rng.choice([8, 13, 19])
            rows.append(
                {
                    "carbohydrate": carb,
                    "fiber": rng.uniform(0, 10),
                    "fat": rng.uniform(0, 30),
                    "protein": rng.uniform(5, 40),
                    "hour_sin": math.sin(2 * math.pi * hour / 24),
                    "hour_cos": math.cos(2 * math.pi * hour / 24),
                    "baseline_glucose": rng.gauss(5, 0.3),
                }
            )
            y.append(max(0.0, 40 + slope * carb + offset + rng.gauss(0, 15)))
            groups.append(p)
    return rows, y, groups, truth


def test_random_slopes_shrinkage_abstention_and_ood():
    from ml.adaptive import random_slopes as rs

    rows, y, groups, _ = _population_data()
    train = [i for i, g in enumerate(groups) if g < 12]
    state = rs.fit_population(
        [rows[i] for i in train], [y[i] for i in train], [groups[i] for i in train]
    )
    with pytest.raises(ValueError):
        rs.fit_population(rows[:20], y[:20], groups[:20])
    test = [i for i, g in enumerate(groups) if g == 12]
    hist, fut = test[:15], test[15:]
    few = rs.individual_posterior(state, [rows[i] for i in hist[:3]], [y[i] for i in hist[:3]])
    assert few["status"] == "abstained"
    post = rs.individual_posterior(state, [rows[i] for i in hist], [y[i] for i in hist])
    assert post["status"] == "fitted" and len(post["effects"]) <= 3
    assert all(0 <= v <= 1 for v in post["shrinkage"].values())
    preds = rs.individual_predict(state, post, [rows[i] for i in fut])
    assert all(p["status"] == "estimated" and p["interval"][0] <= p["estimate"] for p in preds)
    weird = {**rows[0], "carbohydrate": 900}
    assert rs.out_of_distribution(state, weird) == "feature_outside_training_range"
    assert (
        rs.out_of_distribution(state, {**rows[0], "carbohydrate": math.nan}) == "missing_core_input"
    )
    ridge = rs.ridge_to_population(state, [rows[i] for i in hist], [y[i] for i in hist])
    assert all(math.isfinite(v) for v in rs.ridge_predict(state, ridge, [rows[i] for i in fut]))


def _recipe(i, slot, energy, allergens=(), reviewed=True, nutrients=None):
    return {
        "id": f"r{i}",
        "name": f"recipe {i}",
        "meal_types": [slot],
        "prep_minutes": 10,
        "tags": [],
        "items": [{"food_id": f"f{i}", "grams": 100, "name": f"food {i}"}],
        "nutrients": nutrients
        or {"energy": energy, "protein": 25, "fiber": 8, "carbohydrate": 50, "fat": 10, "sugar": 5},
        "allergens": list(allergens),
        "allergen_reviewed": reviewed,
        "price_per_serving": 3.0,
    }


def test_planner_hard_constraints_and_modes():
    from ml.nutritional_optimization.planner import plan_week, screen

    recipes = [
        _recipe(1, "breakfast", 400),
        _recipe(2, "breakfast", 450),
        _recipe(3, "lunch", 650),
        _recipe(4, "lunch", 600),
        _recipe(5, "dinner", 650),
        _recipe(6, "dinner", 700),
        _recipe(7, "dinner", 700, allergens=["peanut"]),
        _recipe(8, "lunch", 700, reviewed=False),
        _recipe(9, "lunch", 700, nutrients={"energy": 700, "protein": None, "fiber": 5}),
    ]
    constraints = {
        "energy_min": 1600,
        "energy_max": 2400,
        "protein_min": 60,
        "fiber_min": 20,
        "excluded_allergens": ["Peanut"],
        "max_recipe_repeats_per_week": 4,
    }
    eligible, excluded = screen(recipes, constraints)
    assert {e["recipe_id"] for e in excluded} == {"r7", "r8", "r9"}
    plan = plan_week(recipes, constraints, "A")
    assert plan["status"] == "candidate" and len(plan["days"]) == 7
    for day in plan["days"]:
        assert 1600 - 1e-6 <= day["totals"]["energy"] <= 2400 + 1e-6
        assert day["totals"]["protein"] >= 60 - 1e-6
    for d in range(6):
        for slot in ["breakfast", "lunch", "dinner"]:
            a = [m["recipe_id"] for m in plan["days"][d]["meals"] if m["slot"] == slot]
            b = [m["recipe_id"] for m in plan["days"][d + 1]["meals"] if m["slot"] == slot]
            assert a != b
    with pytest.raises(PermissionError):
        plan_week(recipes, constraints, "C")
    measured = [
        {**r, "response": {"measured": {"n": 3, "mean": 100 * (i + 1)}}}
        for i, r in enumerate(recipes)
    ]
    b = plan_week(measured, constraints, "B")
    assert b["status"] == "candidate" and b["response_information_used"]
    # Mode C: experimental estimate where available; reliable observed response where the
    # model abstains; nothing otherwise.
    mixed = []
    for i, r in enumerate(recipes):
        response: dict = {"experimental": None}
        if i % 3 == 0:
            response["experimental"] = {"estimate": 50.0 * (i + 1)}
        elif i % 3 == 1:
            response["measured"] = {"n": 2, "mean": 80.0, "evidence_class": "observed_reliable"}
        mixed.append({**r, "response": response})
    c = plan_week(mixed, constraints, "C", research_authorization="SYNTHETIC")
    used = c["response_evidence_by_recipe"]
    assert set(used.values()) == {"experimental_prediction", "observed_reliable"}
    for meal in (m for d in c["days"] for m in d["meals"]):
        expected = used.get(meal["recipe_id"], "no_individual_evidence")
        assert meal["evidence_class"] == expected
        if expected == "observed_reliable":
            assert meal["response_information"] == "measured"
    single = [{**r, "response": {"measured": {"n": 1, "mean": 10.0}}} for r in recipes]
    assert plan_week(single, constraints, "B")["response_information_used"] == []
    tight = plan_week(recipes, {**constraints, "protein_min": 500}, "A")
    assert tight["status"] == "infeasible"


def test_synthetic_journeys_deterministic_with_ground_truth():
    from ml.research.journeys import Scenario, generate, measured_meal_table

    a, b = generate(3, seed=11), generate(3, seed=11)
    assert [j["truth"] for j in a] == [j["truth"] for j in b]
    assert a[0]["cgm"][:50] == b[0]["cgm"][:50]
    assert all(j["synthetic"] and len(j["meals"]) == 12 * 7 * 3 for j in a)
    rows = [r for r in measured_meal_table(a[:1]) if r["status"] == "ok"]
    assert len(rows) >= 20
    from scipy.stats import spearmanr

    assert (
        spearmanr([r["true_iauc"] for r in rows], [r["measured_iauc"] for r in rows]).statistic
        > 0.9
    )
    null = generate(2, seed=11, scenario=Scenario(individual_variation=False))
    assert null[0]["truth"]["carb_slope"] == null[1]["truth"]["carb_slope"]
