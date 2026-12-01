"""Offline experimental framework. No production model or licensed dataset is bundled."""

import json
from pathlib import Path

import joblib
import numpy as np
from scipy.stats import pearsonr, spearmanr
from sklearn.base import clone
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.feature_engineering.features import FEATURES, VERSION


def estimators(include_boosting=False):
    models = {
        "carbohydrate": make_pipeline(SimpleImputer(), LinearRegression()),
        "ridge": make_pipeline(
            SimpleImputer(add_indicator=True), StandardScaler(), Ridge(alpha=10)
        ),
    }
    if include_boosting:
        from catboost import CatBoostRegressor
        from xgboost import XGBRegressor

        models.update(
            xgboost=make_pipeline(
                SimpleImputer(add_indicator=True),
                XGBRegressor(n_estimators=100, max_depth=3, random_state=42, n_jobs=1),
            ),
            catboost=make_pipeline(
                SimpleImputer(add_indicator=True),
                CatBoostRegressor(
                    iterations=100,
                    depth=4,
                    random_seed=42,
                    verbose=False,
                    thread_count=1,
                    allow_writing_files=False,
                ),
            ),
        )
    return models


def evaluate(y, pred):
    return {
        "mae": float(mean_absolute_error(y, pred)),
        "rmse": float(np.sqrt(mean_squared_error(y, pred))),
        "r2": float(r2_score(y, pred)),
        "pearson": float(pearsonr(y, pred).statistic)
        if np.std(pred) > 0 and np.std(y) > 0
        else None,
        "spearman": float(spearmanr(y, pred).statistic)
        if np.std(pred) > 0 and np.std(y) > 0
        else None,
    }


def compare(X, y, patients, include_boosting=False):
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    patients = np.asarray(patients)
    if len(set(patients)) < 3:
        raise ValueError("At least three patients required for engineering validation")
    result = {}
    for name, model in estimators(include_boosting).items():
        data = X[:, [FEATURES.index("carbohydrate")]] if name == "carbohydrate" else X
        pred = np.zeros(len(y))
        for train, test in GroupKFold(min(5, len(set(patients)))).split(data, y, patients):
            assert not set(patients[train]) & set(patients[test])
            pred[test] = clone(model).fit(data[train], y[train]).predict(data[test])
        result[name] = evaluate(y, pred)
    return result


def fit_conformal(model, X, y, train, calibration, test, alpha=0.1):
    sets = [set(train), set(calibration), set(test)]
    if any(sets[i] & sets[j] for i in range(3) for j in range(i + 1, 3)):
        raise ValueError("Partitions overlap")
    if len(calibration) < 10:
        raise ValueError("Insufficient calibration samples")
    fitted = clone(model).fit(X[train], y[train])
    residual = np.abs(y[calibration] - fitted.predict(X[calibration]))
    q = min(1, np.ceil((len(residual) + 1) * (1 - alpha)) / len(residual))
    radius = float(np.quantile(residual, q, method="higher"))
    pred = fitted.predict(X[test])
    return (
        fitted,
        radius,
        {"coverage": float(np.mean(np.abs(y[test] - pred) <= radius)), **evaluate(y[test], pred)},
    )


def chronological_indices(times):
    idx = np.argsort(times)
    n = len(idx)
    if n < 30:
        raise ValueError("Insufficient individual history")
    return idx[: int(n * 0.6)], idx[int(n * 0.6) : int(n * 0.8)], idx[int(n * 0.8) :]


def save_artifact(model, radius, path, manifest):
    required = {
        "dataset_license",
        "dataset_hash",
        "population",
        "target_convention",
        "validation",
        "synthetic",
        "allowed_uses",
    }
    if not required <= manifest.keys():
        raise ValueError("Incomplete training manifest")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {"model": model, "radius": radius, "features": FEATURES, "feature_version": VERSION}, path
    )
    path.with_suffix(".json").write_text(json.dumps(manifest, indent=2))


def explain(model, X):
    import shap

    # Pipeline transforms remain part of the artifact; attributions are associative.
    transformed = model[:-1].transform(X) if hasattr(model, "steps") else X
    estimator = model[-1] if hasattr(model, "steps") else model
    return shap.Explainer(estimator, transformed)(transformed).values.tolist()


def track_mlflow(manifest, metrics, tracking_uri):
    import mlflow

    mlflow.set_tracking_uri(tracking_uri)
    with mlflow.start_run():
        mlflow.log_params({"feature_version": VERSION, "dataset_hash": manifest["dataset_hash"]})
        mlflow.log_metrics({k: v for k, v in metrics.items() if isinstance(v, (int, float))})
        mlflow.log_dict(manifest, "manifest.json")
