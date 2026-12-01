import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import numpy as np
import pandas as pd
import pytest
from app.models.entities import User
from app.research.models import ResearchRun

from ml.research.bayesian import evidence_prior, normal_update, propagate_connected
from ml.research.causal import estimate_effect, identify
from ml.research.harmonize import align_daily, join_components, read_xport
from ml.research.individual import n_of_1_analysis, value_of_information
from ml.research.synthetic import assess_generator, fit_generator, generate_population
from scripts.research_import_registry import import_registry

P = "/api/v1/research"


def grant_research(c, h, pid):
    response = c.post(
        "/api/v1/consents",
        params={"patient_id": pid},
        headers=h["p"],
        json={"kind": "research", "granted": True, "version": "v1"},
    )
    assert response.status_code == 201


def test_registry_import_and_access(setup):
    c, h, ids, factory = setup
    with factory() as db:
        import_registry(db)
    assert len(c.get(P + "/datasets", headers=h["c"]).json()["items"]) >= 14
    assert c.get(P + "/datasets", headers=h["p"]).status_code == 403
    evidence = c.get(P + "/evidence", headers=h["c"]).json()["items"]
    assert len(evidence) >= 12
    assert all(not e["prior_eligible"] for s in evidence for e in s["estimates"])
    cohort = c.post(
        P + "/cohorts",
        headers=h["c"],
        json={
            "dataset_key": "nhanes",
            "name": "public cohort",
            "definition": {"cycle": "2013-2014"},
        },
    )
    assert cohort.status_code == 201
    assert c.get(P + "/cohorts", headers=h["a"]).json()["items"] == []
    assert (
        c.post(
            P + "/cohorts",
            headers=h["c"],
            json={"dataset_key": "cgmacros", "name": "blocked", "definition": {}},
        ).status_code
        == 409
    )


def test_research_patient_consent_and_belief(setup, timed):
    c, h, ids, factory = setup
    pid = ids["patient"]
    body = {
        "parameter": "sleep_hours",
        "unit": "h",
        "mean": 7,
        "variance": 1,
        "provenance": {"assumption": "stable individual mean"},
    }
    assert c.post(P + f"/patients/{pid}/beliefs", headers=h["c"], json=body).status_code == 403
    grant_research(c, h, pid)
    r = c.post(P + f"/patients/{pid}/beliefs", headers=h["c"], json=body)
    assert r.status_code == 201, r.text
    bid = r.json()["id"]
    obs = c.post(
        "/api/v1/sleep",
        params={"patient_id": pid},
        headers=h["p"],
        json={**timed, "code": "sleep_hours", "value": 8, "unit": "h"},
    ).json()
    update = {
        "observation_id": obs["id"],
        "independent_measurement_variance": 1,
        "independence_justification": "independent nightly measurement after review",
    }
    result = c.post(P + "/beliefs/" + bid + "/update", headers=h["c"], json=update)
    assert result.status_code == 200, result.text
    assert result.json()["posterior"]["mean"] == 7.5
    assert (
        c.post(P + "/beliefs/" + bid + "/update", headers=h["c"], json=update).json()["duplicate"]
        is True
    )
    assert c.post(P + "/beliefs/" + bid + "/update", headers=h["u"], json=update).status_code == 404
    assert c.post(P + "/beliefs/" + bid + "/update", headers=h["a"], json=update).status_code == 404
    voi = {
        "belief_id": bid,
        "candidates": [
            {
                "name": "additional sleep assessment",
                "sensitivity": 1,
                "noise_variance": 1,
                "reliability": 0.8,
                "relevance": 1,
                "cost": 0,
                "burden": 0,
                "cost_weight": 0.01,
                "burden_weight": 0.01,
            }
        ],
    }
    assert (
        c.post(P + "/value-of-information", headers=h["c"], json=voi).json()["preferred"]
        == "additional sleep assessment"
    )
    assert c.get("/api/v1/patients/" + pid + "/export", headers=h["p"]).json()["records"][
        "individual_belief_updates"
    ]


def test_hypotheses_experiment_and_isolation(setup):
    c, h, ids, factory = setup
    pid = ids["patient"]
    grant_research(c, h, pid)
    hyp = {
        "family": "sleep",
        "statement": "Sleep disruption may contribute to fatigue",
        "evidence": {"source": "patient report"},
    }
    first = c.post(P + f"/patients/{pid}/hypotheses", headers=h["c"], json=hyp)
    assert first.status_code == 201
    revised = c.post(
        P + f"/patients/{pid}/hypotheses",
        headers=h["c"],
        json={**hyp, "status": "rejected", "supersedes_id": first.json()["id"]},
    )
    assert revised.json()["version"] == 2
    t = datetime(2026, 1, 1, tzinfo=timezone.utc)
    protocol = {
        "outcome_code": "fatigue",
        "unit": "score/10",
        "anticipated_direction": "decrease",
        "hypotheses": ["Sleep-related", "Medication-related"],
        "intervention": "clinician-directed sleep optimization",
        "confounder_codes": [],
        "adherence": 0.9,
        "review_reference": "supervised synthetic protocol",
    }
    body = {
        "protocol": protocol,
        "baseline_start": t.isoformat(),
        "baseline_end": (t + timedelta(days=7)).isoformat(),
        "intervention_start": (t + timedelta(days=7)).isoformat(),
        "intervention_end": (t + timedelta(days=14)).isoformat(),
    }
    exp = c.post(P + f"/patients/{pid}/experiments", headers=h["c"], json=body)
    assert exp.status_code == 201, exp.text
    run = c.post(P + "/experiments/" + exp.json()["id"] + "/analyze", headers=h["c"])
    assert run.status_code == 200
    rid = run.json()["id"]
    assert run.json()["result"]["status"] == "insufficient_data"
    assert c.get(P + "/runs/" + rid, headers=h["u"]).status_code == 404
    assert c.get(P + "/runs/" + rid, headers=h["a"]).status_code == 404
    with factory() as db:
        researcher = User(
            org_id=UUID(ids["org"]),
            email="researcher@example.com",
            role="researcher",
            verified=True,
            password_hash="not-login",
        )
        db.add(researcher)
        db.flush()
        from app.authentication.security import tokens

        token = tokens(db, researcher)
        db.commit()
    assert (
        c.get(
            P + "/runs/" + rid, headers={"Authorization": "Bearer " + token["access_token"]}
        ).status_code
        == 403
    )
    assert c.get("/api/v1/patients/" + pid + "/export", headers=h["p"]).json()["records"][
        "research_runs"
    ]
    wrong = {**body, "protocol": {**protocol, "intervention": "ketogenic diet"}}
    assert c.post(P + f"/patients/{pid}/experiments", headers=h["c"], json=wrong).status_code == 422


def test_normal_updating_and_information():
    r = normal_update(0, 1, 2, 1)
    assert r["mean"] == 1 and r["variance"] == 0.5
    with pytest.raises(ValueError):
        normal_update(0, 0, 1, 1)
    out = value_of_information(
        1,
        [
            {
                "name": "burdensome test",
                "sensitivity": 1,
                "noise_variance": 1,
                "reliability": 1,
                "relevance": 1,
                "cost": 100,
                "burden": 100,
                "cost_weight": 1,
                "burden_weight": 1,
            }
        ],
    )
    assert out["preferred"] is None


def test_causal_gates_and_reverse_causality():
    edges = [("C", "T"), ("C", "Y"), ("T", "Y")]
    assumptions = {
        "no_unmeasured_confounding",
        "temporal_order",
        "positivity",
        "consistency",
        "selection_justified",
    }
    assert identify(edges, "T", "Y", [], assumptions)["status"] == "hypothesis_only"
    assert identify(edges, "T", "Y", ["C"], assumptions)["status"] == "identified_under_assumptions"
    assert identify(edges, "T", "Y", ["C"], set())["status"] == "hypothesis_only"
    with pytest.raises(ValueError):
        identify([("T", "Y"), ("Y", "T")], "T", "Y", [], assumptions)
    rng = np.random.default_rng(1)
    conf = rng.normal(size=300)
    t = rng.binomial(1, 0.5, 300)
    y = 2 * t + conf + rng.normal(size=300)
    r = estimate_effect(
        pd.DataFrame({"C": conf, "T": t, "Y": y}), "T", "Y", ["C"], edges, assumptions
    )
    assert r["effect"] == pytest.approx(2, abs=0.4) and r["clinical_use"] is False


def test_connected_uncertainty_and_prior_overlap():
    rng = np.random.default_rng(42)
    a = np.column_stack([rng.normal(size=100), np.ones(100), np.ones(100)])
    b = a.copy()
    assert propagate_connected(a, b, 1)["status"] == "hypothesis_only"
    out = propagate_connected(a, b, 1, transport_validated=True)
    assert out["psychiatric"]["sd"] > 1
    assert evidence_prior([], "TRD", "PHQ9")["status"] == "weak_prior_only"
    record = {
        "design": "randomized_trial",
        "population": "TRD",
        "outcome": "PHQ9",
        "effect_scale": "mean_difference",
        "standard_error": 1,
        "effect": -2,
        "cohort_family": "trial1",
        "approved_for_prior": True,
    }
    assert evidence_prior([record], "TRD", "PHQ9")["variance"] == 4
    with pytest.raises(ValueError):
        evidence_prior([record, record], "TRD", "PHQ9")


def test_harmonization_boundaries_and_xport_zero(monkeypatch):
    monkeypatch.setattr(
        pd, "read_sas", lambda *a, **kw: pd.DataFrame({"DPQ010": [5.397605e-79, 1.0]})
    )
    assert read_xport("synthetic.xpt").DPQ010.tolist() == [0, 1]
    t = "2026-01-01T10:00:00Z"
    rows = [
        {
            "dataset": s,
            "cohort": "1",
            "subject_id": "1",
            "measured_at": t,
            "code": "x",
            "value": v,
            "unit": "g",
        }
        for s, v in [("a", 1), ("b", 9)]
    ]
    assert len(align_daily(rows)) == 2
    with pytest.raises(ValueError):
        join_components(pd.DataFrame({"subject_id": [1]}), pd.DataFrame({"subject_id": [1]}))


def test_n_of_1_daily_effect_and_confounders():
    t = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(28):
        rows.append(
            {
                "measured_at": t + timedelta(days=i),
                "code": "fatigue",
                "value": 6 if i < 14 else 3,
                "unit": "score/10",
            }
        )
    protocol = {
        "outcome_code": "fatigue",
        "unit": "score/10",
        "anticipated_direction": "decrease",
        "hypotheses": ["sleep", "medication"],
        "confounder_codes": [],
        "adherence": 1,
        "intervention": "supervised sleep",
        "review_reference": "test",
    }
    r = n_of_1_analysis(
        rows, protocol, [t, t + timedelta(days=14), t + timedelta(days=14), t + timedelta(days=28)]
    )
    assert r["adjusted_period_difference"] == pytest.approx(-3) and r["causal_effect"] is None


def test_empirical_generator_fidelity_and_assumptions():
    rng = np.random.default_rng(42)
    real = pd.DataFrame(
        {
            "age": rng.uniform(18, 80, 200),
            "bmi": rng.normal(25, 3, 200),
            "phq9": rng.integers(0, 28, 200),
            "fasting_glucose_mmol_l": rng.uniform(4, 8, 200),
            "fasting_insulin_uiu_ml": rng.uniform(2, 20, 200),
        }
    )
    state = fit_generator(real, list(real))
    sample, manifest = generate_population(state, 100, 42, "bipolar")
    assert sample.synthetic.all() and manifest["assumptions"]
    assert sample.bmi.between(12, 65).all()
    assert assess_generator(real, sample, list(real))["exact_complete_row_matches"] == 0
    assert (
        sample.homa_ir == sample.fasting_glucose_mmol_l * sample.fasting_insulin_uiu_ml / 22.5
    ).all()


def test_executed_report_provenance():
    for name in ["nhanes-baselines", "nhanes-bayesian", "duke-meal-models", "synthetic-validation"]:
        report = json.loads((Path("research/reports") / (name + ".json")).read_text())
        assert report
    r = json.loads(Path("research/reports/nhanes-baselines.json").read_text())
    assert r["n_train"] > 1000 and r["n_temporal_holdout"] > 2000
    assert Path("research/registry/checksum-verification.json").exists()


def test_trained_research_prediction_and_hash_gate(setup):
    c, h, ids, factory = setup
    import hashlib

    from ml.research.baselines import CONVENTIONAL, METABOLIC

    path = Path("research/artifacts/nhanes-plus_metabolic.joblib")
    if not path.exists():
        pytest.skip("Offline-trained artifact not present in this checkout")
    with factory() as db:
        row = ResearchRun(
            org_id=UUID(ids["org"]),
            actor_id=UUID(ids["clinician"]),
            kind="nhanes-baselines",
            version="test",
            status="completed",
            manifest={"artifacts": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()}},
            result={"phenotypes": {"counts": {"0": 1}}},
        )
        db.add(row)
        db.commit()
        rid = str(row.id)
    values = {k: 1.0 for k in CONVENTIONAL + METABOLIC}
    values.update(
        age=45,
        bmi=25,
        sleep_hours=7,
        hba1c_percent=5.4,
        homa_ir=1.5,
        fasting_insulin_uiu_ml=6,
        fasting_glucose_mmol_l=5,
        triglycerides_mg_dl=120,
        hdl_mg_dl=50,
        waist_cm=90,
        systolic_mmhg=120,
    )
    missing = {"model": "plus_metabolic", "rows": [{k: None for k in CONVENTIONAL + METABOLIC}]}
    assert (
        c.post(P + "/runs/" + rid + "/predict", headers=h["c"], json=missing).json()["status"]
        == "abstained"
    )
    body = {"model": "plus_metabolic", "rows": [values]}
    r = c.post(P + "/runs/" + rid + "/predict", headers=h["c"], json=body)
    assert r.status_code == 200, r.text
    assert r.json()["clinical_use"] is False and len(r.json()["items"]) == 1
    assert c.post(P + "/runs/" + rid + "/predict", headers=h["a"], json=body).status_code == 404
    with factory() as db:
        row = db.get(ResearchRun, UUID(rid))
        row.manifest = {}
        db.commit()
    assert (
        c.post(P + "/runs/" + rid + "/predict", headers=h["c"], json=body).json()["status"]
        == "abstained"
    )


def test_source_registry_rights_are_not_inferred():
    rows = json.loads(Path("research/registry/datasets.json").read_text())
    assert {r["key"] for r in rows} >= {
        "nhanes",
        "cgmacros",
        "uk-biobank",
        "camp",
        "catie",
        "fgfp",
        "hpp",
        "stanford-pmh",
    }
    blocked = [
        r
        for r in rows
        if r["commercial_use"] in {"unknown_do_not_use", "separate_permission_required"}
    ]
    assert blocked and all(r["access"] != "public_download" for r in blocked)


def test_research_background_job_without_sources(setup, monkeypatch, tmp_path):
    c, h, ids, factory = setup
    import app.research.tasks as tasks

    monkeypatch.setattr(tasks, "SessionLocal", factory)
    monkeypatch.chdir(tmp_path)
    with factory() as db:
        row = ResearchRun(
            org_id=UUID(ids["org"]),
            actor_id=UUID(ids["clinician"]),
            kind="public_nhanes_baseline",
            version="test",
            status="queued",
            manifest={},
            result={},
        )
        db.add(row)
        db.commit()
        rid = row.id
    tasks.public_baseline.run(str(rid))
    with factory() as db:
        row = db.get(ResearchRun, rid)
        assert row.status == "failed"
        assert (
            row.result["reason"]
            == "Eligible harmonized source files or processing dependency unavailable"
        )
