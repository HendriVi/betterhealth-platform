"""Engineering evaluation primitives; no validation claim follows from synthetic results."""

import numpy as np
from sklearn.base import clone
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.model_selection import GridSearchCV, GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.glucose_prediction.training import chronological_indices, evaluate, fit_conformal


def nested_patient_validation(X, y, patients):
    groups = np.asarray(patients)
    X = np.asarray(X)
    y = np.asarray(y)
    if len(set(groups)) < 6:
        raise ValueError("At least six patient groups required")
    estimator = make_pipeline(SimpleImputer(add_indicator=True), StandardScaler(), Ridge())
    pred = np.full(len(y), np.nan)
    chosen = []
    for train, test in GroupKFold(3).split(X, y, groups):
        search = GridSearchCV(
            estimator,
            {"ridge__alpha": [1, 10, 100]},
            cv=GroupKFold(3),
            scoring="neg_mean_absolute_error",
        )
        search.fit(X[train], y[train], groups=groups[train])
        pred[test] = search.predict(X[test])
        chosen.append(search.best_params_)
    return {
        "metrics": evaluate(y, pred),
        "parameters": chosen,
        "split": "nested patient-separated 3x3",
    }


def individual_calibration(X, population_predictions, y, times):
    # Patient history only; calibrator never observes prospective targets during fitting.
    data = np.asarray(population_predictions).reshape(-1, 1)
    y = np.asarray(y)
    train, cal, test = chronological_indices(times)
    model, radius, result = fit_conformal(Ridge(alpha=10), data, y, train, cal, test)
    return (
        model,
        radius,
        {
            "chronological_holdout": result,
            "n_train": len(train),
            "n_calibration": len(cal),
            "n_test": len(test),
        },
    )


def subgroup_metrics(y, pred, labels, min_size=20):
    y = np.asarray(y)
    pred = np.asarray(pred)
    labels = np.asarray(labels)
    return {
        str(label): {
            "n": int((labels == label).sum()),
            "metrics": evaluate(y[labels == label], pred[labels == label])
            if (labels == label).sum() >= min_size
            else None,
            "limitation": "Exploratory; small subgroups cannot establish fairness or clinical validity",
        }
        for label in np.unique(labels)
    }


def ablation_missingness(estimator, X, y, train, test, microbiome_columns=(), seed=42):
    X = np.asarray(X, dtype=float)
    y = np.asarray(y)
    rng = np.random.default_rng(seed)
    result = {}
    variants = {"full": X.copy(), "no_microbiome": np.delete(X, list(microbiome_columns), axis=1)}
    missing = X.copy()
    missing[rng.random(X.shape) < 0.2] = np.nan
    variants["missing20percent"] = missing
    for name, data in variants.items():
        model = clone(estimator).fit(data[train], y[train])
        result[name] = evaluate(y[test], model.predict(data[test]))
    return result
