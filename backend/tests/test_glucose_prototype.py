"""[PROTOTYPE] Full chain on SYNTHETIC data: customer exports -> import -> features -> pooled
CatBoost bundle -> per-person calibration -> API prediction -> mode-C planner ranking.

Everything here is generated test data; nothing measures real glucose physiology. A small model
(few iterations, synthetic people only) keeps the test fast; the real bundle is produced by
``scripts/zeevi_prototype_train.py``.
"""

import json
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from test_precision import T0, P, _recipes, consent_research
from test_precision import journey as journey  # noqa: F401  (pytest fixture)

from ml.zeevi2015.betterhealth import (
    ImportReport,
    canonical_lab,
    detect_unit,
    load_betterhealth,
    read_blood_panel,
    read_meal_log,
)
from ml.zeevi2015.features import build_table
from ml.zeevi2015.prototype import (
    CALIBRATION_MIN_MEALS,
    PROTOTYPE_FEATURES,
    PrototypePredictor,
    fit_bundle,
    licence_refusal,
)
from ml.zeevi2015.synthetic import write_synthetic_export

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def export(tmp_path_factory):
    d = tmp_path_factory.mktemp("bh-synthetic")
    truth = write_synthetic_export(d, people=8, days=10, seed=1)
    return d, truth


@pytest.fixture(scope="module")
def bundle(export, tmp_path_factory):
    d, _ = export
    cohort, _ = load_betterhealth(d)
    table, _ = build_table(cohort)
    out = tmp_path_factory.mktemp("bundle") / "precision" / "zeevi-prototype"
    for c in PROTOTYPE_FEATURES:
        if c not in table:
            table[c] = np.nan
    fit_bundle(table, out, iterations=150, synthetic_sources=("betterhealth",))
    return out, table


# --- import pipeline


def test_lab_unit_conversions():
    assert canonical_lab("HbA1c", 48, "mmol/mol")[1] == pytest.approx(6.54, abs=0.01)
    assert canonical_lab("glucose", 5.0, "mmol/L") == ("fasting_glucose", pytest.approx(90.091))
    assert canonical_lab("insulin", 60, "pmol/L")[1] == pytest.approx(10.0)
    assert canonical_lab("triglycerides", 1.0, "mmol/L")[1] == pytest.approx(88.57)
    assert canonical_lab("ldl", 3.0, "mmol/L")[1] == pytest.approx(116.01)
    with pytest.raises(ValueError):
        canonical_lab("hba1c", 6, "mg/dL")  # never guessed
    with pytest.raises(ValueError):
        canonical_lab("ferritin", 50, "ng/mL")


def test_unit_detection_refuses_ambiguity():
    assert detect_unit("Device,Device Timestamp,Historic Glucose mmol/L\n") == "mmol/L"
    with pytest.raises(ValueError):
        detect_unit("timestamp,glucose\n")


def test_meal_log_and_panel_report_bad_rows():
    rep = ImportReport()
    meals = read_meal_log(
        "participant_id,timestamp,timezone,energy_kcal,carbohydrate_g,protein_g,fat_g\n"
        "a,2026-03-02 08:00,Europe/Amsterdam,400,50,20,10\n"
        "a,2026-03-02 13:00,Europe/Amsterdam,,50,20,10\n",
        rep,
    )
    assert len(meals) == 1 and len(rep.meals_rejected) == 1
    assert meals.loc[0, "hour"] == 8.0 and str(meals.loc[0, "at"].tz) == "UTC"
    panel = read_blood_panel(
        "participant_id,analyte,value,unit\na,hba1c,5.5,%\na,hdl,50,mg/dl?\n", rep
    )
    assert panel.loc[0, "hba1c"] == 5.5 and len(rep.labs_rejected) == 1


def test_synthetic_exports_import_to_public_feature_format(export):
    d, truth = export
    cohort, report = load_betterhealth(d)
    assert cohort.name == "betterhealth-synthetic"
    assert report["participants"] == 8 and report["meals_rejected_count"] == 0
    assert report["labs_rejected_count"] == 0
    libre = [s for s, t in truth.items() if t["sensor"] == "libre"]
    assert all(cohort.interval_for(s) == 15.0 for s in libre)
    table, counts = build_table(cohort)
    assert counts["scored_ok"] > 150
    public = {"iauc", "subject_id", "dataset", *PROTOTYPE_FEATURES} - {"sugars"}
    assert public <= set(table.columns)
    # Caffeine is recorded with the meal (context only; not a model feature).
    assert cohort.meals["caffeine"].gt(0).any()
    assert "caffeine" not in PROTOTYPE_FEATURES
    # Libre (15-min) people still get pre-meal CGM features.
    lib = table[table.subject_id.isin(libre)]
    assert lib["cgm_trend_prior_1h"].notna().mean() > 0.8
    # mmol/L and mg/dL exports land on the same mg/dl scale.
    assert table.groupby("subject_id")["glucose_premeal_median"].median().between(70, 140).all()


# --- model bundle, calibration


def test_bundle_manifest_and_checksum(bundle):
    out, _ = bundle
    pred = PrototypePredictor(out)
    m = pred.manifest
    assert m["synthetic_data_included"] and m["contains_customer_data"]
    assert m["allowed_uses"] == ["research", "internal-prototype"]
    assert licence_refusal(m, "development") is None
    assert "synthetic" in licence_refusal(m, "production")
    nc = {**m, "commercial_use_permitted": False, "non_commercial_sources": ["cgmacros"]}
    assert "non-commercial" in licence_refusal(nc, "staging")
    real = {**m, "synthetic_data_included": False}
    assert m["rights_verification"]["status"] == "pending"
    assert "not verified" in licence_refusal(real, "production")
    ok = {**real, "rights_verification": {"status": "verified", "verified_by": "x"}}
    assert licence_refusal(ok, "production") is None
    raw = (out / "model.cbm").read_bytes()
    (out / "model.cbm").write_bytes(raw + b"x")
    with pytest.raises(ValueError):
        PrototypePredictor(out)
    (out / "model.cbm").write_bytes(raw)


def test_calibration_turns_on_at_ten_meals(bundle):
    out, table = bundle
    pred = PrototypePredictor(out)
    person = table[table.subject_id == table.subject_id.iloc[0]].sort_values("t_min")
    assert not pred.calibration(person.head(CALIBRATION_MIN_MEALS - 1)).active
    cal = pred.calibration(person.head(CALIBRATION_MIN_MEALS))
    assert cal.active and 0 < cal.shrinkage < 1 and cal.meals == 10
    meal = {"energy": 500, "carbohydrate": 70, "protein": 20, "fat": 12, "fiber": 5, "hour": 12.5}
    before = pred.predict_proposed([meal], history=person.head(9))
    after = pred.predict_proposed([meal], history=person.head(10))
    assert not before["calibration"]["active"] and after["calibration"]["active"]
    assert after["predictions"][0]["population_estimate"] == pytest.approx(
        before["predictions"][0]["population_estimate"], abs=0.2
    )
    shift = after["predictions"][0]["estimate"] - after["predictions"][0]["population_estimate"]
    assert shift == pytest.approx(cal.offset, abs=0.2) or after["predictions"][0]["estimate"] == 0


def test_ranges_ordered_valid_and_qualified(bundle):
    from ml.zeevi2015.prototype import RANGE_QUALIFICATION, pooled_range

    iv = {"residual_q10": -20.0, "residual_q90": 30.0}
    for est in (-80.0, -25.0, -5.0, 0.0, 3.0, 40.0, 500.0):
        lo, hi = pooled_range(est, iv)
        assert 0 <= lo <= max(est, 0) <= hi and np.isfinite([lo, hi]).all()
    out, _ = bundle
    pred = PrototypePredictor(out)
    meals = [
        {"energy": e, "carbohydrate": c, "protein": 10, "fat": 5, "fiber": 2, "hour": h}
        for e, c, h in [(120, 5, 7), (500, 60, 12), (900, 140, 19)]
    ]
    res = pred.predict_proposed(meals)
    assert "not a validated individual" in res["range_qualification"] == RANGE_QUALIFICATION
    for p in res["predictions"]:
        if p["status"] == "abstained":
            assert p["estimate"] is None and p["abstention_reasons"]
            continue
        lo, hi = p["pooled_residual_range_80"]
        assert 0 <= lo <= p["estimate"] <= hi
        assert "interval_80" not in p


def test_abstains_outside_training_range_and_without_content(bundle):
    out, _ = bundle
    pred = PrototypePredictor(out)
    huge = {"energy": 9000, "carbohydrate": 1200, "protein": 10, "fat": 5, "hour": 12}
    blank = {"energy": 400, "carbohydrate": 40, "hour": 12}
    res = pred.predict_proposed([huge, blank])["predictions"]
    assert (
        res[0]["status"] == "abstained"
        and "outside training range" in res[0]["abstention_reasons"][0]
    )
    assert (
        res[1]["status"] == "abstained"
        and "missing meal content" in res[1]["abstention_reasons"][0]
    )
    assert all(p["estimate"] is None for p in res)


def test_more_carbohydrate_predicts_more_response(bundle):
    out, _ = bundle
    pred = PrototypePredictor(out)
    lo = {"energy": 300, "carbohydrate": 10, "protein": 25, "fat": 15, "fiber": 3, "hour": 12}
    hi = {"energy": 600, "carbohydrate": 120, "protein": 10, "fat": 5, "fiber": 2, "hour": 12}
    res = pred.predict_proposed([lo, hi])
    p = res["predictions"]
    assert p[1]["estimate"] > p[0]["estimate"]
    assert all(x["context_source"] == "typical_population" for x in p)


def test_retraining_script_reports_unseen_people(export, tmp_path):
    d, _ = export
    out = tmp_path / "retrained"
    proc = subprocess.run(
        [
            sys.executable,
            "scripts/zeevi_prototype_train.py",
            "--sources",
            "",
            "--betterhealth-dir",
            str(d),
            "--iterations",
            "60",
            "--folds",
            "4",
            "--out",
            str(out),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**__import__("os").environ, "PYTHONPATH": "backend:."},
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    rep = json.loads((out / "report.json").read_text())
    assert rep["synthetic_data_included"] is True
    unseen = rep["evaluation"]["unseen_people_grouped_cv"]
    assert unseen["betterhealth"]["prototype"]["n_people"] == 8
    assert "carbohydrate_only_line" in unseen["all"]
    assert rep["evaluation"]["calibration_after_10_meals"]["all"]["people"] == 8
    # Never written to the committed reports directory when customer/synthetic data is used.
    for committed in (ROOT / "research" / "zeevi2015" / "reports").glob("prototype*.json"):
        assert "betterhealth" not in committed.read_text()


# --- API and planner


def _empty_root(tmp_path, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "model_artifact_root", str(tmp_path / "empty"))


def _install(bundle_dir, tmp_path, monkeypatch):
    import shutil

    from app.core.config import get_settings

    target = tmp_path / "artifacts"
    shutil.copytree(bundle_dir, target / "precision" / "zeevi-prototype")
    monkeypatch.setattr(get_settings(), "model_artifact_root", str(target))
    return target


def _more_meals(journey, days=3):
    """Extra logged meals + CGM so the patient passes 10 scored meals (all synthetic)."""
    c, h, pid, f = journey["c"], journey["h"], journey["pid"], journey["foods"]
    from test_precision import glucose_csv

    meals = [(a, cg) for a, cg, _ in journey["meals"]]
    for d in range(3, 3 + days):
        for hh, (fid, g, carb) in zip(
            (8, 13, 19),
            [(f["bread"], 100, 50), (f["rice"], 150, 42), (f["lentil"], 200, 40)],
            strict=True,
        ):
            at = T0 + timedelta(days=d, hours=hh)
            r = c.post(
                P + "/meals",
                params={"patient_id": pid},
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
            meals.append((at, carb))
    rows = glucose_csv(meals, days=3 + days + 1, seed=5).splitlines()
    new = [rows[0], *rows[1 + 3 * 288 :]]  # only days not yet imported (no conflicting values)
    imp = {"content": "\n".join(new), "unit": "mmol/L"}
    r = c.post(P + "/glucose/import", params={"patient_id": pid}, headers=h["p"], json=imp)
    assert r.status_code == 200, r.text


def test_prediction_endpoint_gated_and_calibrated(journey, bundle, tmp_path, monkeypatch):
    c, h, pid = journey["c"], journey["h"], journey["pid"]
    url = P + f"/precision/patients/{pid}/glucose-response-predictions"
    body = {
        "research_authorization": "SYNTHETIC research protocol 001",
        "rank": True,
        "meals": [
            {
                "key": "high-carb",
                "nutrients": {"energy": 600, "carbohydrate": 110, "protein": 10, "fat": 5},
                "hour": 12.5,
            },
            {
                "key": "low-carb",
                "nutrients": {"energy": 450, "carbohydrate": 10, "protein": 35, "fat": 25},
                "hour": 12.5,
            },
        ],
    }
    assert c.post(url, headers=h["p"], json=body).status_code == 403  # never to patients
    assert c.post(url, headers=h["c"], json=body).status_code == 403  # no research consent
    consent_research(c, h, pid)
    _empty_root(tmp_path, monkeypatch)
    r = c.post(url, headers=h["c"], json=body)
    assert r.status_code == 409 and "not installed" in r.text  # never auto-installed
    _install(bundle[0], tmp_path, monkeypatch)
    meals_before = c.get(P + "/meals", params={"patient_id": pid}, headers=h["c"]).json()
    r = c.post(url, headers=h["c"], json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["evidence_class"] == "experimental_prediction"
    assert out["calibration"]["active"] is False  # 6 logged meals < 10
    assert out["ranking"] == ["low-carb", "high-carb"]
    assert out["manifest"]["synthetic_data_included"] is True
    assert c.get(P + "/meals", params={"patient_id": pid}, headers=h["c"]).json() == meals_before
    _more_meals(journey)
    out = c.post(url, headers=h["c"], json=body).json()
    assert out["scored_meals_available"] >= CALIBRATION_MIN_MEALS
    assert out["calibration"]["active"] is True
    assert {p["context_source"] for p in out["predictions"]} == {"typical_personal"}
    bad = {**body, "meals": [{"key": "x", "nutrients": {"carbohydrate": 40}, "hour": 9}]}
    assert c.post(url, headers=h["c"], json=bad).status_code == 422
    from app.core.config import get_settings
    from app.precision import glucose_model
    from fastapi import HTTPException

    def _no_catboost(path, mtime):  # the default Docker image has no `ml` extra
        raise ModuleNotFoundError("No module named 'catboost'")

    with monkeypatch.context() as m:
        m.setattr(glucose_model, "_load", _no_catboost)
        with pytest.raises(HTTPException) as missing:
            glucose_model.load_predictor()
    assert missing.value.status_code == 409 and "`ml` extra" in missing.value.detail
    monkeypatch.setattr(get_settings(), "environment", "production")
    with pytest.raises(HTTPException) as refused:
        glucose_model.load_predictor()
    assert refused.value.status_code == 409 and "synthetic" in refused.value.detail


def test_planner_ranks_by_prototype_prediction(journey, bundle, tmp_path, monkeypatch):
    c, h, pid, f = journey["c"], journey["h"], journey["pid"], journey["foods"]
    recipes = _recipes(c, h, f)
    consent_research(c, h, pid)
    body = {
        "mode": "C",
        "response_model": "zeevi-prototype",
        "research_authorization": "SYNTHETIC research protocol 001",
        "energy_min": 1300,
        "energy_max": 2600,
        "protein_min": 40,
        "fiber_min": 10,
        "max_recipe_repeats_per_week": 7,
    }
    url = P + f"/precision/patients/{pid}/plans/weekly"
    _empty_root(tmp_path, monkeypatch)
    assert c.post(url, headers=h["c"], json=body).status_code == 409  # bundle not installed
    _install(bundle[0], tmp_path, monkeypatch)
    r = c.post(url, headers=h["c"], json=body)
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["status"] == "research_draft"
    ranking = plan["content"]["predicted_response_ranking_by_slot"]
    assert ranking["evidence_class"] == "experimental_prediction"
    assert set(ranking["slots"]) <= {"breakfast", "lunch", "dinner"} and ranking["slots"]
    for entries in ranking["slots"].values():
        est = [e["estimate"] for e in entries]
        assert est == sorted(est)
    ranked_ids = {e["recipe_id"] for v in ranking["slots"].values() for e in v}
    abstained_ids = {a["recipe_id"] for a in ranking["abstained"]}
    # Meal eligibility rules apply before ranking: the allergen-excluded recipe is never scored.
    assert recipes["peanut plate"] not in ranked_ids | abstained_ids
    assert any(
        e["recipe_id"] == recipes["peanut plate"] for e in plan["content"]["excluded_recipes"]
    )
    lunch = {e["recipe_id"] for e in ranking["slots"]["lunch"]}
    abstained = {(a["recipe_id"], a["slot"]): a for a in ranking["abstained"]}
    # Every lunch recipe is either ranked or explicitly abstained (outside training range).
    key = (recipes["lentil lunch"], "lunch")
    assert recipes["lentil lunch"] in lunch or abstained[key]["abstention_reasons"]
    assert "not a validated individual" in ranking["range_qualification"]
    meals = [m for d in plan["content"]["days"] for m in d["meals"]]
    assert any(m.get("evidence_class") == "experimental_prediction" for m in meals)
    ok = c.post(
        P + f"/nutrition/plans/{plan['id']}/approve", headers=h["c"], json={"rationale": "x"}
    )
    assert ok.status_code in {404, 409, 422}  # research drafts are never approvable
    # Default mode C path (patient calibration) is unchanged.
    r = c.post(url, headers=h["c"], json={**body, "response_model": "calibration"})
    assert r.status_code == 409 and "calibration" in r.text


def test_synthetic_marker_is_honest(export):
    d, _ = export
    assert (d / "SYNTHETIC").exists()
    assert "SYNTHETIC" in next((d / "cgm").glob("*__libre.csv")).read_text()
    assert pd.read_csv(d / "participants.csv")["participant_id"].str.startswith("synthetic").all()
