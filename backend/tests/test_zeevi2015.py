"""Unit tests for the Zeevi 2015 reconstruction (ml/zeevi2015). Synthetic inputs only."""

import numpy as np
import pandas as pd
import pytest

from ml.zeevi2015.evaluation import lopo_predict, point_metrics
from ml.zeevi2015.iauc import iauc_zeevi, positive_incremental_area, premeal_features
from ml.zeevi2015.meals import preprocess_meals
from ml.zeevi2015.models import ZeeviSGB, linear
from ml.zeevi2015.personalization import eb_offset, variance_components

GRID = np.arange(-60, 181, 5.0)


def test_positive_area_rectangle_and_triangle():
    assert positive_incremental_area(np.array([0, 60.0]), np.array([10, 10.0])) == 600
    # Crossing segment: 0..60 min from +10 to -10 -> triangle 30 min * 10 / 2.
    assert positive_incremental_area(np.array([0, 60.0]), np.array([10, -10.0])) == 150
    assert positive_incremental_area(np.array([0, 60.0]), np.array([-5, -5.0])) == 0


def test_iauc_flat_rise_units_and_median_baseline():
    g = np.where(GRID < 0, 100.0, 130.0)
    g[GRID == -10] = 400  # an outlier pre-meal value must not move the median baseline
    r = iauc_zeevi(GRID, g, 0.0)
    assert r.status == "ok" and r.baseline == 100
    # The reading at t=0 is already 130, so the area is 120 min * 30 mg/dl = 60 mg/dl*h.
    expected = 120 * 30 / 60
    assert r.iauc == pytest.approx(expected)


def test_iauc_ignores_area_below_baseline():
    g = np.where(GRID < 0, 100.0, 70.0)
    assert iauc_zeevi(GRID, g, 0.0).iauc == 0


def test_iauc_rejects_gaps_and_uncovered_windows():
    g = np.full_like(GRID, 100.0)
    gap = (GRID < 40) | (GRID > 70)
    assert iauc_zeevi(GRID[gap], g[gap], 0.0).status == "incomplete:gap"
    short = GRID < 100
    assert iauc_zeevi(GRID[short], g[short], 0.0).status == "incomplete:window_not_covered"


def test_premeal_features_use_only_past_readings():
    g = np.where(GRID < 0, 100.0, 300.0)
    f = premeal_features(GRID, g, 0.0)
    assert f["glucose_premeal_median"] == 100
    assert f["cgm_trend_prior_1h"] == pytest.approx(0, abs=1e-9)


def _meals(rows):
    return pd.DataFrame(
        rows, columns=["subject_id", "t_min", "energy", "carbohydrate", "protein", "fat"]
    )


CONN = {"a": (0.0, 10_000.0)}


def test_filter_i_merges_within_30_min_only_if_first_over_50_kcal():
    m = _meals([["a", 1000, 300, 30, 10, 10], ["a", 1020, 100, 10, 1, 1]])
    out, c = preprocess_meals(m, CONN)
    assert c["after_i_merge"] == 1 and out.energy.iloc[0] == 400 and out.t_min.iloc[0] == 1000
    m2 = _meals([["a", 1000, 40, 5, 1, 1], ["a", 1020, 300, 30, 10, 10]])
    _, c2 = preprocess_meals(m2, CONN)
    assert c2["after_i_merge"] == 2


def test_filter_ii_removes_meals_within_90_min_of_another_big_meal():
    m = _meals(
        [["a", 1000, 300, 30, 10, 10], ["a", 1060, 300, 30, 10, 10], ["a", 3000, 300, 30, 10, 10]]
    )
    out, _ = preprocess_meals(m, CONN)
    assert list(out.t_min) == [3000]


def test_filters_iv_v_vi():
    m = _meals(
        [
            ["a", 3000, 300, np.nan, 10, 10],  # incomplete
            ["a", 5000, 60, 10, 1, 1],  # < 70 kcal (no weight known)
            ["a", 300, 300, 30, 10, 10],  # first 12 h
            ["a", 9900, 300, 30, 10, 10],  # last 12 h
            ["a", 7000, 300, 30, 10, 10],
        ]
    )
    out, c = preprocess_meals(m, CONN)
    assert list(out.t_min) == [7000]
    assert c["after_iv_complete"] == 4 and c["after_v_small"] == 3


def test_zeevi_sgb_learns_and_respects_min_leaf():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(400, 5))
    y = 3 * X[:, 0] + rng.normal(scale=0.1, size=400)
    m = ZeeviSGB(n_estimators=300, learning_rate=0.05, random_state=0).fit(X, y)
    assert np.corrcoef(m.predict(X), y)[0, 1] > 0.9
    leaves = [t.tree_.n_node_samples[t.tree_.children_left == -1].min() for t in m.trees_]
    assert min(leaves) >= 60
    assert all(len(c) == 2 for c in m.cols_)  # 40% of 5 features per tree


def test_lopo_never_trains_on_held_out_person():
    seen = []

    class Spy:
        def fit(self, X, y):
            seen.append(set(np.round(X[:, 1]).astype(int)))
            return self

        def predict(self, X):
            return np.zeros(len(X))

    df = pd.DataFrame({"subject_id": np.repeat(["p1", "p2", "p3"], 4), "iauc": np.arange(12.0)})
    df["x"] = 1.0
    df["pid"] = np.repeat([1, 2, 3], 4)
    lopo_predict(df, lambda s: Spy(), ["x", "pid"])
    assert seen == [{2, 3}, {1, 3}, {1, 2}]


def test_point_metrics_perfect_prediction():
    y = np.arange(20.0)
    m = point_metrics(y, y, np.repeat(["a", "b"], 10))
    assert m["pearson_r"] == pytest.approx(1) and m["mae"] == 0
    assert m["within_person_pair_concordance"] == 1


def test_eb_offset_shrinks_towards_population():
    rng = np.random.default_rng(1)
    g = np.repeat(np.arange(50), 10)
    resid = rng.normal(size=50)[g] * 2 + rng.normal(size=500)
    tau2, sw2 = variance_components(resid, g)
    assert 2 < tau2 < 7 and 0.7 < sw2 < 1.3
    pred, shrink = eb_offset(np.zeros(3), np.full(3, 4.0), np.zeros(2), tau2, sw2)
    assert 0 < shrink < 1 and np.allclose(pred, 4 * shrink)


def test_linear_baseline_handles_missing():
    X = np.array([[1.0], [np.nan], [3.0], [4.0]])
    assert np.isfinite(linear().fit(X, [1, 2, 3, 4]).predict(X)).all()
