"""Unit tests for individual-only learners, quality-v1 and the calibration-protocol designer."""

import math
import random
from datetime import UTC, datetime, timedelta

import pytest
from app.glucose.processing import CONVENTION, HARMONIZED_CONVENTION, response_profile
from app.glucose.quality import (
    contamination,
    decimate,
    reproducibility_assessment,
    rise_onset,
    sensor_metadata,
    timestamp_confidence,
    usable_for_learning,
)

from ml.individual import learners as L
from ml.individual import protocol

T0 = datetime(2026, 5, 1, 6, 0, tzinfo=UTC)


def trace(meal_offsets, step=5, hours=8, amp=2.0, seed=1):
    rng = random.Random(seed)
    rows = []
    for k in range(int(hours * 60 / step)):
        t = T0 + timedelta(minutes=step * k)
        v = 5.0
        for start in meal_offsets:
            dt = (t - (T0 + timedelta(minutes=start))).total_seconds() / 60
            if dt >= 0:
                v += amp * math.exp(-(((dt - 45) / 30) ** 2))
        rows.append((t, v + rng.gauss(0, 0.02)))
    return rows


def people(n_meals, slope=2.0, intercept=20.0, noise=15.0, seed=3, keys=4):
    rng = random.Random(seed)
    out = []
    for i in range(n_meals):
        carb = rng.uniform(10, 90)
        out.append(
            {
                "y": max(0.0, intercept + slope * carb + rng.gauss(0, noise)),
                "carbohydrate": carb,
                "fat": rng.uniform(5, 30),
                "protein": rng.uniform(5, 30),
                "fiber": None,
                "baseline_glucose": 5 + rng.gauss(0, 0.3),
                "key": f"meal{i % keys}",
            }
        )
    return out


def test_learners_abstain_on_insufficient_history():
    h = people(2)
    q = people(1, seed=9)[0]
    for name, fn in L.ALL.items():
        r = fn(h, q)
        assert r["status"] == "abstained", name
        assert r["reason"]


def test_bayes_learns_carbohydrate_sensitivity_and_is_calibrated():
    hits, errs_bayes, errs_mean = 0, [], []
    total = 0
    for seed in range(20):
        data = people(40, seed=seed)
        for i in range(25, 40):
            b = L.individual_bayes(data[:i], data[i])
            m = L.individual_mean(data[:i], data[i])
            assert b["status"] == "estimated"
            lo, hi = b["interval90"]
            hits += lo <= data[i]["y"] <= hi
            total += 1
            errs_bayes.append(abs(b["estimate"] - data[i]["y"]))
            errs_mean.append(abs(m["estimate"] - data[i]["y"]))
    # Conservative (over-covering) when residual noise is far below the prior scale.
    assert hits / total >= 0.8
    assert sum(errs_bayes) < 0.6 * sum(errs_mean)
    effects = L.individual_bayes(people(60), people(1, seed=7)[0])["effects"]
    assert 70 < effects["carbohydrate"] < 130  # 2 per g = 100 per 50 g


def test_repeated_and_similar_meal_memory():
    h = people(12, keys=3)
    q = dict(h[0])
    r = L.repeated_meal(h, q)
    assert r["status"] == "estimated" and r["n_matches"] == 4
    assert L.repeated_meal(h, {**q, "key": "never"})["status"] == "abstained"
    far = {**q, "carbohydrate": 400.0, "fat": 200.0, "protein": 200.0}
    assert L.similar_meal(h, far)["status"] == "abstained"


def test_out_of_range_and_auto_never_forces():
    h = people(30)
    q = {**people(1, seed=11)[0], "carbohydrate": 600.0}
    for name in ["individual-ridge-v1", "individual-bayes-v1", "sequential-kalman-v1"]:
        assert "range" in L.ALL[name](h, q)["reason"]
    assert L.individual_auto(h, q)["status"] == "abstained"
    ok = L.individual_auto(h, people(1, seed=11)[0])
    assert ok["status"] == "estimated" and ok["selected"] in L.ALL
    assert all("mae_minus_mean" in t or t["n"] < 5 for t in ok["track_record"].values())


def test_kalman_tracks_drift():
    data = people(30, intercept=20.0)
    for i, d in enumerate(data):
        if i >= 15:
            d["y"] += 120.0  # abrupt change in the person's response level
    k = L.sequential_kalman(data, {**data[-1]})
    m = L.individual_mean(data, {**data[-1]})
    assert abs(k["estimate"] - data[-1]["y"]) < abs(m["estimate"] - data[-1]["y"])


def test_quality_timestamp_confidence_and_onset():
    rows = trace([60])
    meal = T0 + timedelta(minutes=60)
    onset = rise_onset(rows, meal)
    assert onset["status"] == "ok" and -6 <= onset["onset_minutes"] <= 15
    assert timestamp_confidence(rows, meal, 50)["confidence"] == "high"
    # Logged 25 min after eating started: glucose already rising before the logged time.
    late = timestamp_confidence(rows, meal + timedelta(minutes=25), 50)
    assert late["confidence"] == "low" and late["suggested_offset_minutes_for_review"] < 0
    # Logged 40 min late: the baseline itself is contaminated and no clear rise remains.
    assert timestamp_confidence(rows, meal + timedelta(minutes=40), 50)["confidence"] == "low"
    flat = trace([])
    assert timestamp_confidence(flat, meal, 60)["confidence"] == "low"
    assert timestamp_confidence(flat, meal, 5)["confidence"] == "unverifiable"
    assert timestamp_confidence(flat, meal, 60)["response_shape"] == "flat"
    assert timestamp_confidence(rows, meal, 50)["response_shape"] == "rise"


def test_quality_v2_separates_flat_response_from_timing():
    from app.glucose.quality import QUALITY_V2, timestamp_confidence_versioned

    rows = trace([60])
    meal = T0 + timedelta(minutes=60)
    v2 = timestamp_confidence_versioned(rows, meal, 50, QUALITY_V2)
    assert v2["confidence"] == "high" and v2["version"] == QUALITY_V2
    # Known v2 limitation (results section 13): logged 25 min late, the pre-meal baseline already
    # contains the rise, the crossing falls at -5 min and v2 does NOT flag it; v1 does.
    late = timestamp_confidence_versioned(rows, meal + timedelta(minutes=25), 50, QUALITY_V2)
    assert late["confidence"] == "high"
    assert timestamp_confidence(rows, meal + timedelta(minutes=25), 50)["confidence"] == "low"
    flat = timestamp_confidence_versioned(trace([]), meal, 60, QUALITY_V2)
    assert flat["confidence"] == "unverifiable" and flat["response_shape"] == "flat"
    assert "expected" in flat["reason"]
    # v1 stays the default and is unchanged.
    assert timestamp_confidence_versioned(trace([]), meal, 60)["confidence"] == "low"
    with pytest.raises(ValueError):
        timestamp_confidence_versioned(rows, meal, 50, "quality-v9")


def test_contamination_flags_and_policy():
    rows = trace([60])
    meal = T0 + timedelta(minutes=60)
    rows = [
        (t, v - 2.5)
        if meal + timedelta(minutes=50) <= t <= meal + timedelta(minutes=60)
        else (t, v)
        for t, v in rows
    ]
    flags = contamination(rows, meal, [meal + timedelta(minutes=60)])["flags"]
    assert "compression_artefact_suspected" in flags
    assert "other_meal_within_2h_after" in flags
    decision = usable_for_learning("ok", "high", flags)
    assert decision["usable"] is False
    assert usable_for_learning("ok", "low", [])["usable"]  # default keeps low-confidence meals
    strict = {"exclude_low_timestamp_confidence": True}
    assert not usable_for_learning("ok", "low", [], strict)["usable"]
    sensor = contamination(
        trace([60]), meal, sensor_started_at=meal - timedelta(hours=3), warmup_hours=2
    )
    assert "first_sensor_day" in sensor["flags"]


def test_harmonized_convention_comparable_across_sampling():
    rows = trace([60])
    meal = T0 + timedelta(minutes=60)
    dense = response_profile(rows, meal, (), HARMONIZED_CONVENTION)
    sparse = response_profile(decimate(rows, 15), meal, (), HARMONIZED_CONVENTION)
    v1 = response_profile(rows, meal, (), CONVENTION)
    assert dense["status"] == sparse["status"] == "ok" and v1["status"] == "ok"
    assert abs(dense["iauc_positive"] - sparse["iauc_positive"]) / sparse["iauc_positive"] < 0.1
    assert len(decimate(rows, 15)) < len(rows) / 2.5
    meta = sensor_metadata("libre", decimate(rows, 15))
    assert meta["native_interval_minutes"] == 15 and meta["mismatch"] is False


def test_reproducibility_assessment():
    r = reproducibility_assessment({"a": [100, 110, 95], "b": [50, 150], "c": [80]})
    assert r["groups"]["a"]["status"] == "reproducible"
    assert r["groups"]["b"]["status"] == "not_reproducible"
    assert r["groups"]["c"]["status"] == "single_measurement"


def test_protocol_designer():
    plan = protocol.schedule()
    days = {d["day"]: d for d in plan["days"]}
    refs = [
        d for d in plan["days"] if any(s["kind"] == "reference_challenge" for s in d["structured"])
    ]
    assert len(refs) == 2 and refs[-1]["day"] - refs[0]["day"] >= 7
    assert days[1]["structured"] == [] and days[14]["structured"] == []
    assert all(len(d["structured"]) <= 1 for d in plan["days"])
    cmp = protocol.compare()["designs"]
    assert (
        cmp["default"]["expected_scorable_responses"]["median"]
        > cmp["habitual_logging_only"]["expected_scorable_responses"]["median"]
    )
    assert cmp["default"]["expected_posterior_sd"]["carbohydrate_per_50g_mmol_l_min"] < 150
    with pytest.raises(ValueError):
        protocol.schedule({"days": 7, "contrast_carb_g": list(range(10, 100, 10))})


def test_protocol_recommended_preset():
    plan = protocol.schedule(protocol.PRESETS["recommended"])
    assert plan["structured_meals"] == 6
    ref_days = [
        d["day"]
        for d in plan["days"]
        for s in d["structured"]
        if s["kind"] == "reference_challenge"
    ]
    assert len(ref_days) == 3 and ref_days[0] <= 3 and ref_days[-1] >= 12
    assert min(b - a for a, b in zip(ref_days, ref_days[1:])) >= 4  # spread, not clustered
    habitual = [d["day"] for d in plan["days"] if "habitual" in d]
    assert habitual == list(range(1, 9))  # warm-up day + 7 logging days
    structured = [s for d in plan["days"] for s in d["structured"]]
    assert all("timestamp_capture" in s for s in structured)
    supervised = [s for s in structured if s["timestamp_capture"].startswith("supervised")]
    assert len(supervised) == 1 and supervised[0]["repeat"] == 1
    info = protocol.expected_information(protocol.PRESETS["recommended"])
    assert info["expected_scorable_responses"]["median"] >= 10


def test_dataset_rights_registry():
    from ml.research.cohort_series import LICENSES

    assert LICENSES["cgmacros"]["commercial_use"] is False
    assert LICENSES["duke"]["commercial_use"] and LICENSES["but"]["commercial_use"]
    assert LICENSES["hall"]["license"] == "CC-BY-4.0" and LICENSES["hall"]["commercial_use"]


def test_hall_standardized_meals_transcription():
    from app.glucose.quality import SENSORS

    from ml.research.cohort_series import HALL_MEALS, SENSOR

    # S5 Table of Hall et al. 2018 (whole meal, grams / kcal)
    assert HALL_MEALS["PB"]["carbohydrate"] == 51 and HALL_MEALS["Bar"]["carbohydrate"] == 48
    assert HALL_MEALS["CF"] == {
        "energy": 280.0,
        "fat": 2.5,
        "carbohydrate": 54.0,
        "fiber": 3.3,
        "protein": 11.0,
    }
    assert SENSOR["hall"] in SENSORS


def test_protocol_reports_assumption_basis():
    from ml.individual import protocol

    info = protocol.expected_information()
    basis = info["assumptions"]["basis"]
    assert basis["structured_after_overnight_fast"]["status"] == "measured"
    assert basis["habitual_with_spacing_instruction"]["status"] == "assumed"
    for key, entry in basis.items():
        if key in protocol.DEFAULTS["expected_scorable_fraction"]:
            assert entry["value"] == protocol.DEFAULTS["expected_scorable_fraction"][key]


def test_prospective_analysis_statistics():
    from ml.individual import prospective_analysis as pa

    table = pa.power_table()
    assert table["30"]["critical_value"] == 20 and table["45"]["critical_value"] == 29
    assert abs(table["30"]["0.78"] - 0.95) < 0.01 and abs(table["45"]["0.7"] - 0.84) < 0.01
    assert pa.sign_test_p(20, 30) <= 0.05 < pa.sign_test_p(19, 30)
    lo, hi = pa.wilson(30, 40)
    assert 0.59 < lo < 0.61 and 0.85 < hi < 0.87
    assert pa.feasibility(40, 30, 31)["completion"]["proportion"] == 0.75


def test_prospective_evaluation_participant_and_primary2():
    import numpy as np

    from ml.individual import prospective_analysis as pa

    rng = np.random.default_rng(3)

    def row(c):
        return {
            "y": 40 + 2.0 * c + rng.normal(0, 5),
            "carbohydrate": c,
            "fat": 10.0,
            "protein": 15.0,
            "fiber": 3.0,
            "baseline_glucose": 5.4,
            "key": None,
        }

    parts = []
    for _ in range(12):
        hist = [row(float(c)) for c in rng.uniform(10, 90, 15)]
        test = [row(float(c)) for c in rng.uniform(10, 90, 6)]
        parts.append(pa.evaluate_participant(hist, test))
    assert all(p["evaluable"] and p["n_paired"] == 6 for p in parts)
    res = pa.primary2(parts, reps=200)
    # Strong carbohydrate dependence: the learner must beat the own mean for everyone.
    assert res["n_benefit"] == 12 and res["decision_rule_1"]["primary_met"]
    empty = pa.evaluate_participant([], [row(50.0)])
    assert not empty["evaluable"] and empty["abstention_rate"] == 1.0
    assert pa.primary2([empty])["n_evaluable"] == 0


def test_meal_timing_classes():
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from app.precision import timing

    t = datetime(2026, 3, 2, 7, 30, tzinfo=UTC)

    def row(**kw):
        base = dict(
            id=1,
            server_received_at=t,
            reported_start_at=t,
            device_recorded_at=None,
            capture_mode="realtime",
            photo=None,
            supervised_start_at=None,
        )
        return SimpleNamespace(**{**base, **kw})

    assert timing.classify(row())["class"] == "verified_server_receipt"
    late = row(server_received_at=t + timedelta(minutes=6))
    assert timing.classify(late)["class"] == "self_reported"
    offline = row(
        capture_mode="offline_queue",
        device_recorded_at=t,
        server_received_at=t + timedelta(hours=3),
        photo={"captured_at": (t + timedelta(minutes=3)).isoformat()},
    )
    out = timing.classify(offline)
    assert out["class"] == "self_reported_photo_corroborated" and "delayed_upload" in out["flags"]
    conflict = row(
        capture_mode="offline_queue", photo={"captured_at": (t + timedelta(hours=1)).isoformat()}
    )
    assert timing.classify(conflict)["class"] == "self_reported"
    assert "photo_time_conflict" in timing.classify(conflict)["flags"]
    sup = row(supervised_start_at=t - timedelta(minutes=12))
    out = timing.classify(sup)
    assert out["class"] == "verified_supervised"
    assert "reported_differs_from_supervised" in out["flags"]
    assert out["reference_start_at"] == (t - timedelta(minutes=12)).isoformat()
    now = t
    assert timing.validate_client_times(now, t + timedelta(minutes=5))
    assert timing.validate_client_times(now, t - timedelta(days=15))
    assert timing.validate_client_times(now, t - timedelta(days=3), None) == []
    meal = SimpleNamespace(consumed_at=t, created_at=t + timedelta(hours=2), supersedes_id=None)
    only = timing.meal_timing(meal)
    assert only["class"] == "self_reported_meal_log_only" and "logged_late" in only["flags"]
    assert not only["verified"]
