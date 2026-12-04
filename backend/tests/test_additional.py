import json
from uuid import UUID

import numpy as np
import openpyxl
import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings
from app.database.session import make_engine
from app.integrations.providers import (
    DisabledRecognition,
    ProviderUnavailable,
    SyntheticRecognition,
    SyntheticWearable,
)
from app.models.entities import Food, Nutrient, Observation, Patient, User
from app.nutrition.swiss import import_workbook
from pydantic import ValidationError
from sqlalchemy import select
from synthetic_credentials import TEST_PASSWORD

from ml.feature_engineering.features import FEATURES
from ml.glucose_prediction.training import compare
from ml.longitudinal_analysis.analysis import mixed_effects


def test_migration_round_trip(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "migration.db")
    import app.core.config as config_module

    monkeypatch.setattr(config_module, "get_settings", lambda: Settings(database_url=url))
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    command.check(cfg)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    from sqlalchemy import inspect

    tables = inspect(make_engine(url)).get_table_names()
    assert "clinical_approvals" in tables and "observations" in tables


def test_swiss_import_preserves_unknowns(setup, tmp_path):
    _, _, _, factory = setup
    path = tmp_path / "swiss-synthetic.xlsx"
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Generic Foods"
    sheet.append(["Name", "Energy", "Fiber"])
    sheet.append(["SYNTHETIC apple", 50, None])
    sheet.append(["SYNTHETIC food", 100, 0])
    book.save(path)
    with factory() as db:
        report = import_workbook(
            db,
            path,
            "synthetic-v1",
            "Generic Foods",
            1,
            "Name",
            {
                "energy": {"column": "Energy", "unit": "kcal"},
                "fiber": {"column": "Fiber", "unit": "g"},
            },
        )
        db.commit()
        assert report["imported"] == 2
        food = db.scalar(select(Food).where(Food.name == "SYNTHETIC apple"))
        assert db.get(Nutrient, (food.id, "fiber")) is None
        assert food.allergen_reviewed is False
        assert (
            import_workbook(db, path, "synthetic-v1", "Generic Foods", 1, "Name", {})["imported"]
            == 0
        )


def test_provider_gates():
    with pytest.raises(ProviderUnavailable):
        DisabledRecognition().recognize(b"", "image/jpeg")
    assert SyntheticRecognition().recognize(b"", "image/jpeg")["confirmed"] is False
    assert SyntheticWearable().fetch("synthetic")[0]["synthetic"]
    with pytest.raises(ValidationError):
        Settings(environment="production")
    with pytest.raises(ValidationError):
        Settings(clinical_activation=True)


def test_wearable_cross_provider_duplicates(setup, timed):
    c, h, ids, _ = setup
    params = {"patient_id": ids["patient"]}
    obs = {
        **timed,
        "code": "sleep_hours",
        "value": 7,
        "unit": "h",
        "details": {"methodology": "estimated wearable"},
        "provenance": {"original_measurement_id": "synthetic-upstream-1"},
    }
    a = c.post(
        "/api/v1/wearables/ingest",
        params=params,
        headers=h["p"],
        json={"provider": "healthkit", "observations": [obs]},
    )
    assert a.status_code == 201, a.text
    b = c.post(
        "/api/v1/wearables/ingest",
        params=params,
        headers=h["p"],
        json={"provider": "oura", "observations": [obs]},
    )
    assert b.json()["duplicates"] == 1
    assert (
        c.post(
            "/api/v1/wearables/ingest",
            params=params,
            headers=h["p"],
            json={"provider": "oura", "observations": [{**obs, "unit": "min"}]},
        ).status_code
        == 422
    )


def test_mfa(setup):
    from urllib.parse import parse_qs, urlparse

    import pyotp

    c, h, _, _ = setup
    r = c.post("/api/v1/auth/mfa/setup", headers=h["c"])
    assert r.status_code == 200
    secret = parse_qs(urlparse(r.json()["provisioning_uri"]).query)["secret"][0]
    assert (
        c.post(
            "/api/v1/auth/mfa/enable", headers=h["c"], json={"token": pyotp.TOTP(secret).now()}
        ).status_code
        == 200
    )
    assert (
        c.post(
            "/api/v1/auth/login",
            json={"email": "clinician@example.com", "password": TEST_PASSWORD},
        ).status_code
        == 401
    )
    assert c.get("/api/v1/users/me", headers=h["c"]).status_code == 401
    assert (
        c.post(
            "/api/v1/auth/login",
            json={
                "email": "clinician@example.com",
                "password": TEST_PASSWORD,
                "otp": pyotp.TOTP(secret).now(),
            },
        ).status_code
        == 200
    )


def test_erasure_removes_health_data(setup, timed):
    c, h, ids, factory = setup
    pid = ids["patient"]
    c.post(
        "/api/v1/sleep",
        params={"patient_id": pid},
        headers=h["p"],
        json={**timed, "code": "sleep_hours", "value": 7, "unit": "h"},
    )
    r = c.post("/api/v1/patients/" + pid + "/deletion-request", headers=h["p"])
    assert r.status_code == 202
    # An administrator must approve retention and backup exclusion; a patient cannot self-approve.
    approval = {
        "retention_review_reference": "synthetic legal review",
        "legal_basis_for_minimal_audit": "synthetic testing only",
        "backup_tombstone_recorded": True,
    }
    assert (
        c.post(
            "/api/v1/jobs/" + r.json()["id"] + "/approve-erasure", headers=h["p"], json=approval
        ).status_code
        == 403
    )
    with factory() as db:
        user = db.get(User, UUID(ids["clinician"]))
        user.role = "admin"
        db.commit()
    approved = c.post(
        "/api/v1/jobs/" + r.json()["id"] + "/approve-erasure", headers=h["c"], json=approval
    )
    assert approved.status_code == 200, approved.text
    with factory() as db:
        assert not list(db.scalars(select(Observation).where(Observation.patient_id == UUID(pid))))
        assert db.get(Patient, UUID(pid)).deleted_at is not None
    assert c.get("/api/v1/patients/" + pid, headers=h["p"]).status_code == 401


def test_boosted_models_synthetic_only():
    rng = np.random.default_rng(42)
    X = rng.normal(size=(60, len(FEATURES)))
    y = X[:, 1] * 3 + rng.normal(size=60)
    result = compare(X, y, np.repeat(np.arange(6), 10), include_boosting=True)
    assert set(result) == {"carbohydrate", "ridge", "xgboost", "catboost"}


def test_mixed_effects_within_between():
    rng = np.random.default_rng(42)
    rows = []
    for p in range(8):
        for day in range(20):
            x = p + rng.normal()
            rows.append({"patient_id": p, "x": x, "y": 2 * x + rng.normal()})
    r = mixed_effects(pd.DataFrame(rows), "x", "y")
    assert r["n"] == 160 and "within" in r["estimates"]


def test_synthetic_dataset_manifest():
    manifest = json.load(open("documentation/synthetic-manifest.json"))
    assert manifest["synthetic"] and len(manifest["cases"]) >= 20
    assert all(c["days"] >= 14 and c["glucose_readings"] >= 4000 for c in manifest["cases"])
    assert manifest["cases"][0]["profile"] != manifest["cases"][1]["profile"]


def test_trusted_model_inference_and_abstention(tmp_path):
    import hashlib
    from types import SimpleNamespace

    from app.glucose.processing import CONVENTION
    from sklearn.linear_model import Ridge

    from ml.feature_engineering.features import VERSION
    from ml.glucose_prediction.training import save_artifact
    from ml.model_registry.inference import LocalArtifactProvider

    rng = np.random.default_rng(42)
    X = rng.normal(size=(30, len(FEATURES)))
    y = X[:, 0] * 3
    model = Ridge().fit(X, y)
    path = tmp_path / "trusted.joblib"
    manifest = {
        "dataset_license": "CC0 synthetic",
        "dataset_hash": "synthetic-test",
        "population": "fictional adults",
        "target_convention": CONVENTION,
        "validation": {"synthetic": True},
        "synthetic": True,
        "allowed_uses": ["engineering_tests"],
        "age_range": [18, 80],
        "feature_version": VERSION,
    }
    save_artifact(model, 2, path, manifest)
    manifest["artifact_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    version = SimpleNamespace(
        manifest=manifest,
        artifact_path="trusted.joblib",
        status="experimental",
        approved_by=None,
        version="synthetic-v1",
    )
    provider = LocalArtifactProvider(tmp_path)
    assert provider.predict(version, X[0], "experimental", 35, True)["status"] == "predicted"
    assert provider.predict(version, X[0], "experimental", 35, False)["status"] == "abstained"
    assert provider.predict(version, X[0], "clinical", 35, True)["status"] == "abstained"
    path.write_bytes(b"changed")
    assert provider.predict(version, X[0], "experimental", 35, True)["status"] == "abstained"


def test_rate_limiting(setup):
    c, _, _, _ = setup
    codes = [
        c.post("/api/v1/auth/login", json={"email": "invalid", "password": "invalid"}).status_code
        for _ in range(35)
    ]
    assert 429 in codes


def test_object_encryption(setup, monkeypatch):
    import io

    from app.integrations.providers import ObjectStore

    store = ObjectStore()
    captured = {}

    class LocalSyntheticS3:
        def put_object(self, **kwargs):
            captured.update(kwargs)

        def get_object(self, **kwargs):
            return {"Body": io.BytesIO(captured["Body"])}

    store.client = LocalSyntheticS3()
    store.put("synthetic-key", b"%PDF-SYNTHETIC", "application/pdf")
    assert b"%PDF-SYNTHETIC" not in captured["Body"]
    assert store.get("synthetic-key") == b"%PDF-SYNTHETIC"


def test_nested_validation_and_subgroups():
    from ml.glucose_prediction.training import estimators
    from ml.validation.evaluation import (
        ablation_missingness,
        nested_patient_validation,
        subgroup_metrics,
    )

    rng = np.random.default_rng(42)
    X = rng.normal(size=(90, 5))
    y = X[:, 0] + rng.normal(size=90)
    result = nested_patient_validation(X, y, np.repeat(np.arange(9), 10))
    assert len(result["parameters"]) == 3
    assert subgroup_metrics(y, y, np.repeat(["a", "b", "c"], 30))["a"]["metrics"]["mae"] == 0
    ablation = ablation_missingness(
        estimators()["ridge"], X, y, np.arange(60), np.arange(60, 90), [4]
    )
    assert "no_microbiome" in ablation and "missing20percent" in ablation


def test_scientific_code_unit_contracts(setup, timed):
    c, h, ids, _ = setup
    r = c.post(
        "/api/v1/sleep",
        params={"patient_id": ids["patient"]},
        headers=h["p"],
        json={**timed, "code": "sleep_hours", "value": 420, "unit": "min"},
    )
    assert r.status_code == 422


def test_shap_and_mlflow_helpers(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import mlflow

    from ml.glucose_prediction.training import estimators, explain, track_mlflow

    rng = np.random.default_rng(42)
    X = rng.normal(size=(30, 4))
    y = 2 * X[:, 0]
    model = estimators()["ridge"].fit(X, y)
    values = explain(model, X[:5])
    assert len(values) == 5 and len(values[0]) == 4
    uri = "sqlite:///" + str(tmp_path / "tracking.db")
    track_mlflow({"dataset_hash": "synthetic-only"}, {"synthetic_mae": 0.1}, uri)
    client = mlflow.MlflowClient(tracking_uri=uri)
    assert client.search_runs(["0"])[0].data.metrics["synthetic_mae"] == 0.1
