"""Empirical-Bayes hierarchical Gaussian regression, with strict patient chronology.

Population coefficients have a Normal posterior conditional on training-estimated
within/between-patient variance. Individual offsets have a conjugate Normal prior.
Hyperparameter estimation uncertainty is not fully integrated; held-out calibration
is reported separately and never fitted using the target patient's future outcomes.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import norm

FEATURES = ["carbohydrate", "protein", "fat", "energy", "hour", "baseline_glucose"]
VERSION = "hierarchical-offset-v1"


@dataclass
class PopulationPrior:
    mean_x: np.ndarray
    scale_x: np.ndarray
    beta: np.ndarray
    covariance: np.ndarray
    noise_variance: float
    between_variance: float
    patient_ids: tuple
    outcome_mean: float


def fit_population(frame):
    if len(frame) < 30 or frame.subject_id.nunique() < 3:
        raise ValueError("At least 30 meals from three independent patients required")
    X = frame[FEATURES].to_numpy(dtype=float)
    y = frame.iauc.to_numpy(dtype=float)
    if not np.isfinite(y).all():
        raise ValueError("Finite measured response targets required")
    center = np.nanmedian(X, axis=0)
    center = np.where(np.isfinite(center), center, 0.0)
    X = np.where(np.isfinite(X), X, center)
    scale = np.maximum(X.std(0), 1.0)
    design = np.column_stack([np.ones(len(X)), (X - center) / scale])
    ym = float(y.mean())
    target = y - ym
    penalty = np.eye(design.shape[1]) * 10
    penalty[0, 0] = 0.01
    preliminary = np.linalg.solve(design.T @ design + penalty, design.T @ target)
    residual = target - design @ preliminary
    groups = frame.subject_id.to_numpy()
    means = np.array([residual[groups == g].mean() for g in np.unique(groups)])
    within = np.concatenate(
        [residual[groups == g] - residual[groups == g].mean() for g in np.unique(groups)]
    )
    noise = max(float(np.var(within, ddof=1)), 25.0)
    sizes = np.array([(groups == g).sum() for g in np.unique(groups)])
    between = max(float(np.var(means, ddof=1) - np.mean(noise / sizes)), 1.0)
    # Block inverse: (sigma² I + tau² 11')^-1 via Sherman–Morrison.
    precision = np.eye(design.shape[1]) / 10000
    rhs = np.zeros(design.shape[1])
    for group in np.unique(groups):
        mask = groups == group
        d = design[mask]
        t = target[mask]
        n = len(t)
        coefficient = between / (noise * (noise + n * between))
        precision += d.T @ d / noise - coefficient * np.outer(d.sum(0), d.sum(0))
        rhs += d.T @ t / noise - coefficient * d.sum(0) * t.sum()
    cov = np.linalg.inv(precision)
    beta = cov @ rhs
    return PopulationPrior(center, scale, beta, cov, noise, between, tuple(sorted(set(groups))), ym)


def population_prediction(prior, frame):
    X = frame[FEATURES].to_numpy(dtype=float)
    X = np.where(np.isfinite(X), X, prior.mean_x)
    d = np.column_stack([np.ones(len(X)), (X - prior.mean_x) / prior.scale_x])
    mean = prior.outcome_mean + d @ prior.beta
    variance = (
        prior.noise_variance
        + prior.between_variance
        + np.einsum("ij,jk,ik->i", d, prior.covariance, d)
    )
    return mean, variance


def personal_prediction(prior, history, future):
    if set(history.subject_id) & set(prior.patient_ids) or set(future.subject_id) & set(
        prior.patient_ids
    ):
        raise ValueError("Target patient contaminated the population fit")
    if len(set(future.subject_id)) != 1 or (
        not history.empty and set(history.subject_id) != set(future.subject_id)
    ):
        raise ValueError("One consistent target patient required")
    if (
        not history.empty
        and pd.to_datetime(history.measured_at, utc=True).max() + pd.Timedelta(hours=2)
        > pd.to_datetime(future.measured_at, utc=True).min()
    ):
        raise ValueError("History must precede every test outcome")
    prior_mean, prior_var = population_prediction(prior, future)
    residual_mean = 0.0
    residual_var = prior.between_variance
    if not history.empty:
        hmean, _ = population_prediction(prior, history)
        for residual in history.iauc.to_numpy() - hmean:
            precision = 1 / residual_var + 1 / prior.noise_variance
            residual_mean = (
                residual_mean / residual_var + residual / prior.noise_variance
            ) / precision
            residual_var = 1 / precision
    variance = prior_var - prior.between_variance + residual_var
    return {
        "mean": np.maximum(0, prior_mean + residual_mean),
        "sd": np.sqrt(variance),
        "offset_mean": float(residual_mean),
        "offset_variance": float(residual_var),
        "n_observed": len(history),
        "version": VERSION,
    }


def chronological_split(frame, n, horizon=5):
    frame = frame.sort_values("measured_at").reset_index(drop=True)
    if frame.subject_id.nunique() != 1 or len(frame) < n + horizon:
        raise ValueError("Insufficient independent chronological responses")
    # Fixed final horizon for every n: comparison never shifts the test set forward.
    history = frame.iloc[:n]
    test = frame.iloc[-horizon:]
    if (
        pd.to_datetime(history.measured_at, utc=True).max() + pd.Timedelta(hours=2)
        > pd.to_datetime(test.measured_at, utc=True).min()
    ):
        raise ValueError("Chronological windows overlap")
    return history, test


def calibrator(prior, calibration, n):
    scores = []
    patients = 0
    for _, frame in calibration.groupby("subject_id"):
        if len(frame) < n + 5:
            continue
        history, test = chronological_split(frame, n)
        prediction = personal_prediction(prior, history, test)
        scores.extend(np.abs(test.iauc.to_numpy() - prediction["mean"]) / prediction["sd"])
        patients += 1
    if len(scores) < 20 or patients < 3:
        return {
            "factor": None,
            "n_scores": len(scores),
            "n_patients": patients,
            "status": "insufficient_independent_calibration",
        }
    rank = int(np.ceil((len(scores) + 1) * 0.95))
    return {
        "factor": float(np.partition(scores, rank - 1)[rank - 1]),
        "n_scores": len(scores),
        "n_patients": patients,
        "status": "experimental_standardized_conformal",
        "limitation": "Meal scores are correlated within people; chronological/population shift voids nominal guarantees",
    }


def evaluate_dataset(frame, seed=42):
    frame = frame.copy()
    frame["measured_at"] = pd.to_datetime(frame.measured_at, utc=True)
    if frame[["subject_id", "measured_at"]].duplicated().any():
        raise ValueError("Resolve duplicate response records")
    ids = sorted(frame.subject_id.unique())
    records = []
    for held in ids:
        others = [p for p in ids if p != held]
        rng = np.random.default_rng(seed)
        rng.shuffle(others)
        count = max(3, len(others) // 4)
        cal_ids = set(others[:count])
        fit_ids = set(others[count:])
        if len(fit_ids) < 3:
            continue
        fit = frame[frame.subject_id.isin(fit_ids)]
        cal = frame[frame.subject_id.isin(cal_ids)]
        prior = fit_population(fit)
        target = frame[frame.subject_id == held]
        for n in [5, 10, 20, 40]:
            if len(target) < n + 5:
                continue
            history, test = chronological_split(target, n)
            pred = personal_prediction(prior, history, test)
            pmean, pvar = population_prediction(prior, test)
            calibration = calibrator(prior, cal, n)
            factor = calibration["factor"]
            y = test.iauc.to_numpy()
            mean_baseline = np.repeat(history.iauc.mean(), len(test))
            population = np.maximum(0, pmean)
            # A simple individual response mean is a required comparator, not a learned population effect.
            records.append(
                {
                    "patient": held,
                    "n": n,
                    "n_available": len(target),
                    "n_test": len(test),
                    "population_mae": float(np.abs(y - population).mean()),
                    "individual_mean_mae": float(np.abs(y - mean_baseline).mean()),
                    "personal_mae": float(np.abs(y - pred["mean"]).mean()),
                    "bayesian95_coverage": float(
                        np.mean(np.abs(y - pred["mean"]) <= norm.ppf(0.975) * pred["sd"])
                    ),
                    "calibrated95_coverage": float(
                        np.mean(np.abs(y - pred["mean"]) <= factor * pred["sd"])
                    )
                    if factor is not None
                    else None,
                    "mean_interval_width": float((2 * norm.ppf(0.975) * pred["sd"]).mean()),
                    "calibration": calibration,
                    "history_end": history.measured_at.max().isoformat(),
                    "test_start": test.measured_at.min().isoformat(),
                    "fit_patients": sorted(fit_ids),
                    "calibration_patients": sorted(cal_ids),
                }
            )

    def summarize(rows):
        if not rows:
            return {"status": "unavailable", "n_patients": 0}
        improvement = np.array([r["population_mae"] - r["personal_mae"] for r in rows])
        rng = np.random.default_rng(seed)
        ci = (
            np.quantile(
                [
                    rng.choice(improvement, len(improvement), replace=True).mean()
                    for _ in range(1000)
                ],
                [0.025, 0.975],
            ).tolist()
            if len(rows) >= 5
            else None
        )
        return {
            "n_patients": len(rows),
            "n_test_meals": sum(r["n_test"] for r in rows),
            **{
                k: float(np.mean([r[k] for r in rows]))
                for k in [
                    "population_mae",
                    "individual_mean_mae",
                    "personal_mae",
                    "bayesian95_coverage",
                    "mean_interval_width",
                ]
            },
            "mae_improvement_vs_population": float(improvement.mean()),
            "patient_bootstrap_ci95": ci,
            "calibrated95_coverage": float(
                np.mean(
                    [
                        r["calibrated95_coverage"]
                        for r in rows
                        if r["calibrated95_coverage"] is not None
                    ]
                )
            )
            if any(r["calibrated95_coverage"] is not None for r in rows)
            else None,
            "warning": "Fewer than five independent patients: no reliable improvement interval"
            if len(rows) < 5
            else "Exploratory patient bootstrap; no clinical validity",
        }

    common = set(frame.groupby("subject_id").size().loc[lambda s: s >= 45].index)
    return {
        "version": VERSION,
        "research_only": True,
        "unit": "mmol/L*min",
        "test_horizon": 5,
        "all_available": {
            str(n): summarize([r for r in records if r["n"] == n]) for n in [5, 10, 20, 40]
        },
        "common_patients_40": {
            str(n): summarize([r for r in records if r["n"] == n and r["patient"] in common])
            for n in [5, 10, 20, 40]
        },
        "records": records,
        "limitations": [
            "Patient and future-outcome exclusion is enforced",
            "Population hyperparameters estimated from other fit patients only",
            "Calibration patients are disjoint from population fit and target",
            "Available-patient cohorts change with n; use common-patient comparison for learning claims",
            "Between-patient variance and Gaussian likelihood assumptions may fail",
            "Known cohort dates are shifted/local; no global prospective deployment validation",
        ],
    }
