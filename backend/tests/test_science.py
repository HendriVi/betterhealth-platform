from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from app.core.units import convert, glucose, homa_ir
from app.glucose.processing import meal_response, metrics, parse_csv, parse_time
from app.microbiome.processing import clr, parse_profile
from app.psychometrics.scoring import EMA_FIELDS, score
from app.schemas.inputs import ObservationInput
from pydantic import ValidationError

from ml.feature_engineering.features import FEATURES, build_features
from ml.glucose_prediction.training import chronological_indices, compare, estimators, fit_conformal
from ml.longitudinal_analysis.analysis import adjust_multiple, analyze
from ml.nutritional_optimization.optimizer import optimize

T = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)


@pytest.mark.parametrize("unit,value,expected", [("mg/dL", 180.182, 10), ("mmol/L", 5, 5)])
def test_glucose_units(unit, value, expected):
    assert glucose(value, unit) == pytest.approx(expected)


@pytest.mark.parametrize("unit", ["mg", "unknown", "mgdl"])
def test_ambiguous_units(unit):
    with pytest.raises(ValueError):
        glucose(100, unit)


def test_units_and_homa():
    assert convert(1000, "mg", "g") == 1
    assert homa_ir(90.091, "mg/dL", 9, "uIU/mL", True) == pytest.approx(2)
    with pytest.raises(ValueError):
        homa_ir(5, "mmol/L", 9, "pmol/L", True)
    with pytest.raises(ValueError):
        homa_ir(5, "mmol/L", 9, "uIU/mL", False)


def triangle():
    # Independent triangle: height 2 mmol/L, base 120 min = 120 mmol/L*min.
    return [
        (T + timedelta(minutes=i), 5 if i < 0 else 5 + 2 * (1 - abs(i - 60) / 60))
        for i in range(-15, 121, 5)
    ]


def test_independent_iauc_triangle():
    result = meal_response(triangle(), T)
    assert result["status"] == "ok"
    assert result["iauc"] == pytest.approx(120)
    assert result["time_to_peak_minutes"] == 60


def test_signed_iauc_and_zero_crossings():
    rows = [
        (T + timedelta(minutes=i), 5 if i <= 0 else 5 + 2 * np.sin(2 * np.pi * i / 120))
        for i in range(-15, 121, 5)
    ]
    assert abs(meal_response(rows, T, signed=True)["iauc"]) < 1e-10
    assert meal_response(rows, T)["iauc"] > 70
    assert meal_response(rows, T, [T + timedelta(minutes=30)])["status"] == "contaminated_window"
    assert meal_response(rows[:8], T)["status"] == "insufficient_data"


def test_gap_rejection():
    rows = [
        (t, v)
        for t, v in triangle()
        if not T + timedelta(minutes=30) < t < T + timedelta(minutes=60)
    ]
    assert meal_response(rows, T)["status"] == "insufficient_coverage"


def test_metrics_time_weighted():
    rows = [(T + timedelta(minutes=i), 5) for i in range(0, 1441, 5)]
    r = metrics(rows)
    assert r["status"] == "ok"
    assert r["time_in_range_percent"] == 100
    assert r["coverage"] == 1
    assert r["cv_percent"] == 0
    assert metrics(rows[::12])["status"] == "insufficient_data"
    with pytest.raises(ValueError):
        metrics([*rows, rows[0]])


@pytest.mark.parametrize(
    "provider,content",
    [
        (
            "generic",
            "timestamp,glucose\n2026-01-01T12:00:00Z,100\n2026-01-01T12:00:00Z,100\nbad,400\n",
        ),
        (
            "libreview",
            "Patient Export\nDevice Timestamp,Historic Glucose mg/dL\n2026-01-01T12:00:00Z,100\n2026-01-01T12:00:00Z,100\nbad,400\n",
        ),
        (
            "dexcom",
            "Timestamp (YYYY-MM-DDThh:mm:ss),Event Type,Glucose Value (mg/dL)\n2026-01-01T12:00:00Z,EGV,100\n2026-01-01T12:00:00Z,EGV,100\nbad,EGV,400\n",
        ),
    ],
)
def test_importers(provider, content):
    rows, r = parse_csv(content, provider, "mg/dL", "UTC")
    assert len(rows) == 1 and r["duplicates"] == 1 and len(r["rejected"]) == 1
    assert rows[0][1] == pytest.approx(100 / 18.0182)


def test_dst_rejects_ambiguous():
    with pytest.raises(ValueError):
        parse_time("2026-10-25T02:30:00", "Europe/Zurich")


def test_input_rejects_naive_and_nan():
    with pytest.raises(ValidationError):
        ObservationInput(
            code="x",
            value=float("nan"),
            unit="x",
            measured_at=T.replace(tzinfo=None),
            source="x",
            provenance={"x": 1},
        )


def test_microbiome():
    assert parse_profile("#comment\nk__Bacteria|s__A\t123|456\t30.0\n", "species", "percent") == [
        ("k__Bacteria|s__A", 30)
    ]
    assert parse_profile("pathway\tabundance\nPWY1\t1.2\n", "pathway", "CPM") == [("PWY1", 1.2)]
    assert clr([0, 2, 3]).sum() == pytest.approx(0, abs=1e-12)
    with pytest.raises(ValueError):
        parse_profile("A\t90\nB\t30", "species", "percent")
    with pytest.raises(ValueError):
        parse_profile("A\t-1", "species", "percent")


def test_assessments():
    vals = {str(i): 0 for i in range(1, 10)}
    vals["9"] = 1
    assert score("PHQ-9", vals, {}) == (1, True)
    assert score("PSS-10", {str(i): 0 for i in range(1, 11)}, {}) == (16, False)
    assert score("EMA", {k: 5 for k in EMA_FIELDS}, {"scale_version": "ema-0-10-v1"}) == (
        None,
        False,
    )
    with pytest.raises(ValueError):
        score("PHQ-9", {"1": 10}, {})


def test_leakage_guard():
    history = [
        {"measured_at": T - timedelta(minutes=1), "code": "glucose", "value": 5},
        {"measured_at": T + timedelta(minutes=1), "code": "glucose", "value": 20},
    ]
    f = build_features(T, {}, 100, history, {})
    assert f[FEATURES.index("baseline_glucose")] == 5
    assert np.isnan(f[FEATURES.index("recent_glucose_sd")])


def test_model_comparison_and_conformal():
    rng = np.random.default_rng(42)
    X = rng.normal(size=(90, len(FEATURES)))
    y = 10 + 2 * X[:, 1] + rng.normal(size=90)
    results = compare(X, y, np.repeat(np.arange(9), 10))
    assert set(results) == {"carbohydrate", "ridge"}
    train, cal, test = chronological_indices(np.arange(90))
    _, radius, evals = fit_conformal(estimators()["ridge"], X, y, train, cal, test)
    assert radius > 0 and 0 <= evals["coverage"] <= 1
    with pytest.raises(ValueError):
        fit_conformal(estimators()["ridge"], X, y, train, train, test)


def test_calendar_lag_and_longitudinal():
    data = []
    for i in range(25):
        data.extend(
            [
                {"measured_at": T + timedelta(days=i), "code": "x", "value": i},
                {"measured_at": T + timedelta(days=i), "code": "y", "value": i * 2 + (i % 3)},
            ]
        )
    r = analyze(data, "x", "y", 1)
    assert r["status"] == "exploratory" and r["n"] == 24
    assert r["effect"] == pytest.approx(2, abs=0.1)
    assert len(adjust_multiple([0.01, 0.04, 0.5])) == 3
    assert analyze(data[:4], "x", "y")["status"] == "insufficient_data"


def candidates():
    return [
        {
            "id": "a",
            "name": "SYNTHETIC balanced food",
            "nutrients": {"energy": 500, "protein": 20, "fiber": 10, "carbohydrate": 60},
            "allergens": [],
            "tags": [],
            "price": 1,
        },
        {
            "id": "b",
            "name": "SYNTHETIC allergenic food",
            "nutrients": {"energy": 500, "protein": 20, "fiber": 10, "carbohydrate": 60},
            "allergens": ["peanut"],
            "tags": [],
            "price": 1,
        },
    ]


def test_optimizer_hard_constraints():
    c = {"energy_min": 1800, "energy_max": 2200, "protein_min": 60, "fiber_min": 25, "budget": 10}
    r = optimize(candidates(), c, ["peanut"])
    assert r["status"] == "candidate"
    assert all(i["food_id"] != "b" for i in r["items"])
    assert 1800 <= r["nutrients"]["energy"] <= 2200
    assert (
        optimize(candidates(), {**c, "energy_min": 10000, "energy_max": 12000})["status"]
        == "infeasible"
    )
    foods = candidates()
    foods[0]["nutrients"]["fiber"] = None
    with pytest.raises(ValueError):
        optimize(foods, c)
