import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import numpy as np
import pandas as pd
import pytest
from app.brain_health.learning import drift
from app.brain_health.models import LearningCandidate, ModelDeployment
from app.brain_health.neuro import (
    compare_recordings,
    eeg_features,
    erp_features,
    fnirs_features,
    hrv_features,
)
from app.models.entities import (
    Assignment,
    Consent,
    Food,
    Meal,
    MealItem,
    Nutrient,
    Observation,
    Patient,
)
from sqlalchemy import select

from ml.adaptive.personalization import chronological_split, fit_population, personal_prediction

P = "/api/v1"
T = datetime(2026, 1, 1, tzinfo=timezone.utc)


def population_frame():
    rng = np.random.default_rng(42)
    rows = []
    for p in range(6):
        for k in range(50):
            carb = float(rng.uniform(10, 100))
            rows.append(
                {
                    "subject_id": str(p),
                    "measured_at": T + timedelta(days=k),
                    "carbohydrate": carb,
                    "protein": 20.0,
                    "fat": 10.0,
                    "energy": 400.0,
                    "hour": 12.0,
                    "baseline_glucose": 5.0,
                    "iauc": carb + 10 * p + rng.normal(0, 5),
                }
            )
    return pd.DataFrame(rows)


def test_patient_exclusion_chronology_and_future_invariance():
    d = population_frame()
    fit = d[d.subject_id != "5"]
    target = d[d.subject_id == "5"]
    prior = fit_population(fit)
    history, test = chronological_split(target, 20)
    prediction = personal_prediction(prior, history, test)
    changed = test.copy()
    changed["iauc"] = 1000000
    assert np.allclose(prediction["mean"], personal_prediction(prior, history, changed)["mean"])
    assert prediction["offset_variance"] < prior.between_variance
    with pytest.raises(ValueError):
        personal_prediction(prior, fit.iloc[:5], test)
    with pytest.raises(ValueError):
        personal_prediction(prior, target.iloc[-10:], target.iloc[:5])
    for n in [5, 10, 20, 40]:
        _, same = chronological_split(target, n)
        assert same.measured_at.tolist() == test.measured_at.tolist()


def test_eeg_known_alpha_units_and_mne():
    fs = 200
    t = np.arange(fs * 20) / fs
    x = np.array([20 * np.sin(2 * np.pi * 10 * t)])
    result = eeg_features(x, fs, "uV", ["Cz"])
    bands = result["channels"]["Cz"]["bands"]
    assert bands["alpha"]["absolute"] > bands["theta"]["absolute"] * 100
    volts = eeg_features(x * 1e-6, fs, "V", ["Cz"])
    assert volts["channels"]["Cz"]["bands"]["alpha"]["absolute"] == pytest.approx(
        bands["alpha"]["absolute"]
    )
    import mne

    raw = mne.io.RawArray(x * 1e-6, mne.create_info(["Cz"], fs, "eeg"), verbose="ERROR")
    assert raw.n_times == 4000
    with pytest.raises(ValueError):
        eeg_features(x, fs, "mV", ["Cz"])
    with pytest.raises(ValueError):
        eeg_features(np.array([[np.nan] * 4000]), fs, "uV", ["Cz"])


def test_erp_fnirs_hrv_and_quality_comparison():
    fs = 200
    t = -0.2 + np.arange(160) / fs
    epochs = np.zeros((20, 1, 160))
    epochs[:, :, (t >= 0.25) & (t <= 0.5)] = 5
    r = erp_features(epochs, fs, -0.2, "uV")
    assert r["mean_amplitude_uV"][0] == pytest.approx(5)
    f = fnirs_features(np.ones((2, 200)) * 2, 10, "uM", "HbO")
    assert f["mean_uM"] == [2, 2]
    h = hrv_features(np.repeat(1000.0, 310))
    assert h["rmssd_ms"] == 0 and h["mean_hr_bpm"] == 60
    with pytest.raises(ValueError):
        hrv_features([1000] * 50)
    a = SimpleNamespace(
        modality="EEG",
        processing_version="v1",
        protocol={"id": "eyes-closed"},
        device={"methodology": "eeg"},
        quality={"status": "accepted"},
        features={"alpha": 1.0},
    )
    b = SimpleNamespace(**{**a.__dict__, "features": {"alpha": 2.0}})
    assert compare_recordings(a, b)["differences"]["alpha"] == 1
    b.protocol = {"id": "eyes-open"}
    assert compare_recordings(a, b)["status"] == "not_comparable"


def test_brain_mechanisms_neuro_and_frontend_isolation(setup, timed):
    c, h, ids, _ = setup
    pid = ids["patient"]
    hypotheses = []
    for domain, family, statement in [
        ("tbi_neurorehabilitation", "injury", "Prior injury may contribute to attention problems"),
        ("sleep", "sleep", "Sleep disruption may contribute to attention problems"),
    ]:
        r = c.post(
            P + f"/brain-health/patients/{pid}/mechanisms",
            headers=h["c"],
            json={
                "domain": domain,
                "family": family,
                "statement": statement,
                "supporting_observation_ids": [],
                "counterevidence_observation_ids": [],
                "uncertainty": "No causal attribution established",
                "discriminating_measure": "Repeated standardized attention assessment",
            },
        )
        assert r.status_code == 201, r.text
        hypotheses.append(r.json()["id"])
    form = {
        "domains": ["tbi_neurorehabilitation", "sleep"],
        "goal": "Improve daily sustained attention",
        "hypothesis_ids": hypotheses,
        "outcome_codes": ["reaction_time"],
        "review_at": "2027-01-01T10:00:00Z",
        "uncertainty": "Competing explanations need clinical review",
    }
    r = c.post(P + f"/brain-health/patients/{pid}/formulations", headers=h["c"], json=form)
    assert r.status_code == 201, r.text
    assert (
        c.get(P + f"/brain-health/patients/{pid}/formulations", headers=h["u"]).status_code == 404
    )
    fs = 100
    x = np.sin(2 * np.pi * 10 * np.arange(1000) / fs).tolist()
    body = {
        "modality": "EEG",
        "measured_at": timed["measured_at"],
        "timezone": "UTC",
        "device": {
            "manufacturer": "SYNTHETIC",
            "model": "demo",
            "firmware": "v1",
            "methodology": "EEG",
        },
        "protocol": {
            "id": "eyes-closed",
            "version": "1",
            "conditions": {},
            "reference": "average",
            "montage": "10-20",
        },
        "quality": {"status": "accepted"},
        "provenance": {"synthetic": True},
        "unit": "uV",
        "samples": [x],
        "sampling_hz": fs,
        "channel_names": ["Cz"],
    }
    r = c.post(P + f"/neurotechnology/patients/{pid}/recordings", headers=h["c"], json=body)
    assert r.status_code == 201, r.text
    assert r.json()["validation_status"] == "experimental"
    assert (
        c.post(
            P + f"/neurotechnology/patients/{pid}/recordings", headers=h["a"], json=body
        ).status_code
        == 404
    )
    assert (
        c.get(P + f"/frontend/patients/{pid}/workspace", headers=h["p"]).json()["health_model"][
            "clinical_prediction_active"
        ]
        is False
    )
    assert c.get(P + f"/frontend/patients/{pid}/workspace", headers=h["u"]).status_code == 404


def prepare_learning_data(factory, ids):
    with factory() as db:
        food = Food(
            name="SYNTHETIC cohort food",
            source="synthetic-learning",
            source_version="v1",
            source_record={"synthetic": True},
            license="CC0 synthetic",
            allergen_reviewed=True,
            allergens=[],
            tags=[],
        )
        db.add(food)
        db.flush()
        for code, value, unit in [
            ("energy", 400, "kcal"),
            ("carbohydrate", 50, "g"),
            ("protein", 20, "g"),
            ("fat", 10, "g"),
        ]:
            db.add(Nutrient(food_id=food.id, code=code, per_100g=value, unit=unit))
        patients = []
        all_meals = {}
        for index in range(11):
            if index == 10:
                patient = db.get(Patient, UUID(ids["patient"]))
            else:
                patient = Patient(
                    org_id=UUID(ids["org"]),
                    label=f"SYNTHETIC cohort {index}",
                    age=30,
                    sex="female",
                    synthetic=True,
                )
                db.add(patient)
                db.flush()
                db.add(Assignment(patient_id=patient.id, clinician_id=UUID(ids["clinician"])))
                db.add(
                    Consent(
                        patient_id=patient.id,
                        kind="data_processing",
                        granted=True,
                        version="synthetic-v1",
                        actor_id=UUID(ids["clinician"]),
                    )
                )
            db.add(
                Consent(
                    patient_id=patient.id,
                    kind="research",
                    granted=True,
                    version="synthetic-v1",
                    actor_id=UUID(ids["clinician"]),
                )
            )
            patients.append(str(patient.id))
            all_meals[str(patient.id)] = []
            for k in range(6):
                meal = Meal(
                    patient_id=patient.id,
                    consumed_at=T + timedelta(minutes=30 + k * 240),
                    timezone="UTC",
                    source="synthetic-learning",
                    quality="synthetic",
                    provenance={"synthetic": True},
                    preparation="synthetic",
                    confirmed=True,
                )
                db.add(meal)
                db.flush()
                db.add(MealItem(meal_id=meal.id, food_id=food.id, grams=100))
                all_meals[str(patient.id)].append(str(meal.id))
            for minute in range(0, 1601, 5):
                excursion = sum(
                    max(0, 1 - abs(minute - (30 + k * 240) - 60) / 60) for k in range(6)
                )
                db.add(
                    Observation(
                        patient_id=patient.id,
                        kind="glucose",
                        code="glucose",
                        value=5 + excursion,
                        unit="mmol/L",
                        measured_at=T + timedelta(minutes=minute),
                        timezone="UTC",
                        source="synthetic-learning",
                        quality="synthetic",
                        external_id=str(minute),
                        provenance={"synthetic": True},
                        details={},
                    )
                )
        db.commit()
        return patients, all_meals


def test_controlled_learning_and_personalization_lifecycle(setup):
    c, h, ids, factory = setup
    patients, meals = prepare_learning_data(factory, ids)

    def snapshot(version, people):
        r = c.post(
            P + "/learning/snapshots",
            headers=h["c"],
            json={
                "version": version,
                "patient_ids": people,
                "purpose": "Synthetic research validation only",
            },
        )
        assert r.status_code == 201, r.text
        return r.json()["id"]

    train = snapshot("train-v1", patients[:5])
    validation = snapshot("validation-v1", patients[5:10])
    candidates = []
    for version in ["candidate-v1", "candidate-v2"]:
        r = c.post(
            P + "/learning/candidates",
            headers=h["c"],
            json={"snapshot_id": train, "version": version},
        )
        assert r.status_code == 201, r.text
        candidate = r.json()["id"]
        candidates.append(candidate)
        assert (
            c.post(
                P + f"/learning/candidates/{candidate}/approve",
                headers=h["c"],
                json={"review_reference": "Independent synthetic review"},
            ).status_code
            == 409
        )
        assert (
            c.post(P + f"/learning/candidates/{candidate}/train", headers=h["c"]).status_code == 200
        )
        wrong = c.post(
            P + f"/learning/candidates/{candidate}/validate",
            headers=h["c"],
            json={
                "validation_snapshot_id": train,
                "maximum_mae": 20,
                "minimum_coverage": 0.8,
                "protocol_reference": "Synthetic preregistration",
            },
        )
        assert wrong.status_code == 409
        r = c.post(
            P + f"/learning/candidates/{candidate}/validate",
            headers=h["c"],
            json={
                "validation_snapshot_id": validation,
                "maximum_mae": 20,
                "minimum_coverage": 0.8,
                "protocol_reference": "Synthetic preregistration",
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["evaluation"]["passed"]
        assert (
            c.post(
                P + f"/learning/candidates/{candidate}/approve",
                headers=h["c"],
                json={"review_reference": "Reviewed synthetic validation only"},
            ).status_code
            == 200
        )
        r = c.post(
            P + f"/learning/candidates/{candidate}/deploy",
            headers=h["c"],
            json={"slot": "meal-research", "review_reference": "Approved shadow release"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["clinical_activation"] is False
        deployment = r.json()["deployment"]["id"]
    assert (
        c.post(
            P + f"/learning/deployments/{deployment}/rollback",
            headers=h["c"],
            json={"review_reference": "Rollback after synthetic review"},
        ).status_code
        == 200
    )
    target = patients[-1]
    r = c.post(
        P + f"/adaptive/patients/{target}/meal-model",
        params={"candidate_id": candidates[0]},
        headers=h["c"],
    )
    assert r.status_code == 201, r.text
    state = r.json()["id"]
    r = c.post(
        P + f"/adaptive/meal-models/{state}/observe",
        params={"meal_id": meals[target][0]},
        headers=h["c"],
    )
    assert r.status_code == 200, r.text
    assert (
        c.post(
            P + f"/adaptive/meal-models/{state}/observe",
            params={"meal_id": meals[target][0]},
            headers=h["c"],
        ).json()["duplicate"]
        is True
    )
    r = c.post(
        P + f"/adaptive/meal-models/{state}/predict",
        params={"meal_id": meals[target][1]},
        headers=h["c"],
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "experimental_prediction" and r.json()["clinical_use"] is False
    assert (
        c.post(
            P + f"/adaptive/meal-models/{state}/predict",
            params={"meal_id": meals[target][1]},
            headers=h["u"],
        ).status_code
        == 404
    )
    c.post(
        P + "/consents",
        params={"patient_id": patients[5]},
        headers=h["c"],
        json={"kind": "research", "granted": False, "version": "v1"},
    )
    assert c.post(
        P + f"/adaptive/meal-models/{state}/predict",
        params={"meal_id": meals[target][1]},
        headers=h["c"],
    ).status_code in {403, 409}
    with factory() as db:
        assert not list(db.scalars(select(ModelDeployment).where(ModelDeployment.active.is_(True))))
        assert all(r.status == "invalidated_consent" for r in db.scalars(select(LearningCandidate)))


def test_drift_and_executed_notebooks():
    r = drift(np.zeros(30), np.ones(30) * 10, "same", "same", "mmol/L", "mmol/L")
    assert r["abstain"]
    assert drift(np.zeros(30), np.zeros(30), "a", "b", "ms", "ms")["status"] == "measurement_drift"
    report = json.loads(Path("research/phase3/reports/notebook-execution.json").read_text())
    assert len(report) == 4 and all(r["status"] == "executed" for r in report)


def test_independent_posterior_calibration_rank_and_heldout_coverage():
    from ml.adaptive.calibration import calibrate, calibrated_interval, posterior_summary

    rng = np.random.default_rng(42)
    # Deliberately too-narrow predictive distributions, with separate calibration/test outcomes.
    calibration_draws = rng.normal(0, 0.5, (200, 2000))
    calibration_y = rng.normal(0, 1, 200)
    state = calibrate(calibration_draws, calibration_y)
    assert state["rank"] == 191
    assert state["factor"] > 1.5
    test_draws = rng.normal(0, 0.5, (1000, 2000))
    y = rng.normal(0, 1, 1000)
    _, lo, hi = posterior_summary(test_draws)
    clo, chi = calibrated_interval(test_draws, state)
    raw = np.mean((y >= lo) & (y <= hi))
    corrected = np.mean((y >= clo) & (y <= chi))
    assert corrected > raw + 0.15 and 0.9 < corrected < 0.99
    with pytest.raises(ValueError):
        calibrate(calibration_draws[:5], calibration_y[:5])
    with pytest.raises(ValueError):
        calibrate(calibration_draws, np.full(200, np.nan))


def test_neuro_validation_and_nested_longitudinal_comparison():
    from app.brain_health.schemas import NeuroInput
    from pydantic import ValidationError

    a = SimpleNamespace(
        modality="ERP",
        processing_version="v1",
        device={"model": "SYNTHETIC"},
        protocol={"version": "v1"},
        quality={"status": "accepted"},
        features={"mean_amplitude_uV": [1.0, 2.0], "bands": {"alpha": {"absolute": 3.0}}},
    )
    b = SimpleNamespace(
        **{
            **a.__dict__,
            "features": {"mean_amplitude_uV": [2.0, 4.0], "bands": {"alpha": {"absolute": 5.0}}},
        }
    )
    differences = compare_recordings(a, b)["differences"]
    assert differences["mean_amplitude_uV[1]"] == 2.0
    assert differences["bands.alpha.absolute"] == 2.0
    body = dict(
        modality="EEG",
        measured_at=T,
        timezone="Not/AZone",
        device={"model": "SYNTHETIC"},
        protocol={"version": "v1"},
        quality={"status": "accepted"},
        provenance={"synthetic": True},
        unit="uV",
        features={"amplitude": 1.0},
    )
    with pytest.raises(ValidationError):
        NeuroInput(**body)
    body["timezone"] = "Europe/Zurich"
    body["features"] = {"bad": float("nan")}
    with pytest.raises(ValidationError):
        NeuroInput(**body)
