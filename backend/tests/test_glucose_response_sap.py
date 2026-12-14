"""Pre-specified glucose-response validation analysis (ml/validation/glucose_response_sap).
All data are synthetic."""

import numpy as np
import pytest

from ml.validation import glucose_response_sap as sap


def _meals(rng, person, start, n, level, slope, prefix, key=None):
    out = []
    for i in range(n):
        carb = float(rng.uniform(10, 100))
        y = max(0.0, level + slope * carb + rng.normal(0, 5))
        pop = 0.5 * carb + 10  # a population model that knows the order but not the level
        out.append(
            sap.Meal(
                person,
                f"{prefix}{person}-{i}",
                start + 300 * i,
                y,
                carb,
                pop,
                meal_key=key,
                range_low=max(pop - 20, 0),
                range_high=pop + 30,
            )
        )
    return out


def _study(rng, people=12):
    cal, ev = [], []
    for k in range(people):
        p = f"p{k}"
        level = rng.normal(20, 15)
        cal += _meals(rng, p, 0, 12, level, 0.6, "c")
        ev += _meals(rng, p, 12 * 300 + 200, 8, level, 0.6, "e")
    return cal, ev


def test_leakage_guards():
    rng = np.random.default_rng(0)
    cal, ev = _study(rng, 2)
    manifest = {"created_at": "2026-12-01", "contains_customer_data": False}
    assert sap.check_leakage(cal, ev, manifest, "2027-01-01", ["p0", "p1"])["status"]
    with pytest.raises(sap.LeakageError, match="both"):
        sap.check_leakage(cal, ev + [cal[0]], manifest, "2027-01-01", [])
    late = [sap.Meal("p0", "x", cal[-1].t_min + 30, 1, 1, 1)]
    with pytest.raises(sap.LeakageError, match="within"):
        sap.check_leakage(cal, late, manifest, "2027-01-01", [])
    with pytest.raises(sap.LeakageError, match="frozen"):
        sap.check_leakage(cal, ev, {"created_at": "2027-02-01"}, "2027-01-01", [])
    customer = {"created_at": "2026-12-01", "contains_customer_data": True}
    with pytest.raises(sap.LeakageError, match="customer data"):
        sap.check_leakage(cal, ev, customer, "2027-01-01", ["p0"])


def test_offset_needs_ten_calibration_meals_and_uses_them_only():
    rng = np.random.default_rng(1)
    cal = _meals(rng, "a", 0, 9, 50, 0.6, "c")
    assert sap.eb_offset(cal, 400, 800) == (0.0, 0.0, False)
    cal = _meals(rng, "a", 0, 10, 50, 0.6, "c")
    off, shrink, active = sap.eb_offset(cal, 400, 800)
    assert active and 0 < shrink < 1 and off > 0


def test_concordance_ignores_close_pairs_and_counts_ties_half():
    assert sap.pair_concordance([10, 50, 90], [1, 2, 3]) == (1.0, 3)
    assert sap.pair_concordance([10, 50, 90], [3, 2, 1]) == (0.0, 3)
    assert sap.pair_concordance([10, 50, 90], [1, 1, 1]) == (0.5, 3)
    assert sap.pair_concordance([10, 15], [1, 2]) == (None, 0)


def test_analysis_separates_level_from_order():
    rng = np.random.default_rng(2)
    cal, ev = _study(rng)
    per, raw = {}, {}
    for p in sorted({m.participant for m in cal}):
        raw[p] = sap.predict(p, cal, ev, tau2=200.0, sigma_w2=25.0)
        per[p] = sap.participant_metrics(raw[p])
    res = sap.analyse(per, raw)
    assert res["n_evaluable"] == 12
    # The offset fixes the level: absolute error improves over the raw population model ...
    assert (
        res["absolute"]["calibrated"]["mean_participant_mae"]
        < (res["absolute"]["population"]["mean_participant_mae"])
    )
    # ... but cannot change the order: ranking is identical to the population model.
    assert res["ranking"]["calibrated"]["mean_within_person_concordance"] == pytest.approx(
        res["ranking"]["population"]["mean_within_person_concordance"]
    )
    # Without identical meals, personal history is a constant per person: chance-level ranking.
    assert res["ranking"]["personal_history"]["mean_within_person_concordance"] == 0.5
    assert res["uncertainty"]["pooled_range_coverage_worst_participant"] is not None
    rules = res["decision_rules"]
    assert set(rules) >= {"R1_absolute_beats_carbohydrate", "R5_ranking_above_chance"}
    assert "No rule permits patient-facing predictions" in rules["interpretation"]


def test_too_little_data_is_not_evaluable():
    rng = np.random.default_rng(3)
    cal = _meals(rng, "a", 0, 5, 30, 0.5, "c")
    ev = _meals(rng, "a", 5000, 3, 30, 0.5, "e")
    m = sap.participant_metrics(sap.predict("a", cal, ev, 100, 100))
    assert not m["evaluable"]
    res = sap.analyse({"a": m}, {"a": sap.predict("a", cal, ev, 100, 100)})
    assert res["n_evaluable"] == 0 and res["abstention"]["non_evaluable_participants"] == 1
