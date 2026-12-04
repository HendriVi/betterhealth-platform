"""Experimental individual response models beyond the hierarchical offset baseline.

random-slopes-eb-v1
    y = x'beta + z'b_i + e,  b_i ~ N(0, Tau),  e ~ N(0, sigma2).
    beta: ridge fit on population-training patients only. Tau (diagonal) by method of moments
    from per-patient ridge estimates minus their sampling variance, floored at a small value.
    A patient's posterior for b_i uses only that patient's chronologically earlier meals.
    The number of individual effects is capped at floor(n_history / 5) (intercept first, then
    slopes in order of estimated between-patient variance) so a handful of meals never fits
    many personal parameters.

ridge-to-population-v1
    Patient-specific ridge regression shrunk towards the population coefficients with a fixed
    prior strength; a simpler parsimonious comparator.

Both abstain on insufficient history, missing core inputs or out-of-distribution meals. Neither
is validated for clinical use. State dictionaries are JSON-serializable for audit storage.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.stats import chi2

VERSION = "random-slopes-eb-v1"
RIDGE_VERSION = "ridge-to-population-v1"
FIXED_FEATURES = [
    "carbohydrate",
    "fiber",
    "fat",
    "protein",
    "hour_sin",
    "hour_cos",
    "baseline_glucose",
]
SLOPE_CANDIDATES = ["carbohydrate", "fiber", "fat", "protein", "hour_sin", "baseline_glucose"]
CORE = ["carbohydrate"]


def _design(rows, state, names):
    X = np.array([[r.get(n, math.nan) for n in names] for r in rows], dtype=float)
    center = np.array([state["center"][n] for n in names])
    scale = np.array([state["scale"][n] for n in names])
    X = np.where(np.isfinite(X), X, center)
    return (X - center) / scale


def fit_population(rows, y, groups, ridge=5.0, tau_floor=1.0, min_meals=8):
    """Population fixed effects and random-effect variances from training patients only."""
    y = np.asarray(y, float)
    groups = np.asarray(groups)
    if len(set(groups)) < 5 or len(y) < 50:
        raise ValueError("At least 50 meals from five independent patients required")
    raw = np.array([[r.get(n, math.nan) for n in FIXED_FEATURES] for r in rows], float)
    center = np.nanmedian(raw, axis=0)
    center = np.where(np.isfinite(center), center, 0.0)
    filled = np.where(np.isfinite(raw), raw, center)
    scale = np.maximum(filled.std(0), 1e-6)
    state = {
        "version": VERSION,
        "features": FIXED_FEATURES,
        "center": dict(zip(FIXED_FEATURES, center.tolist())),
        "scale": dict(zip(FIXED_FEATURES, scale.tolist())),
        "outcome_mean": float(y.mean()),
        "training_patients": sorted(map(str, set(groups))),
    }
    X = (filled - center) / scale
    D = np.column_stack([np.ones(len(X)), X])
    penalty = np.eye(D.shape[1]) * ridge
    penalty[0, 0] = 1e-6
    beta = np.linalg.solve(D.T @ D + penalty, D.T @ (y - state["outcome_mean"]))
    residual = y - state["outcome_mean"] - D @ beta
    zcols = ["intercept", *SLOPE_CANDIDATES]
    Z = np.column_stack(
        [np.ones(len(X)), X[:, [FIXED_FEATURES.index(s) for s in SLOPE_CANDIDATES]]]
    )
    estimates, variances, within = [], [], []
    for g in np.unique(groups):
        m = groups == g
        if m.sum() < min_meals:
            continue
        Zi, ri = Z[m], residual[m]
        A = Zi.T @ Zi + np.eye(Z.shape[1]) * 1.0
        b = np.linalg.solve(A, Zi.T @ ri)
        res = ri - Zi @ b
        dof = max(m.sum() - Z.shape[1], 1)
        s2 = float(res @ res / dof)
        within.append((s2, dof))
        estimates.append(b)
        variances.append(np.diag(np.linalg.inv(A)))
    if len(estimates) < 5:
        raise ValueError("Too few patients with sufficient meals to estimate individual variance")
    sigma2 = sum(s * d for s, d in within) / sum(d for _, d in within)
    est = np.array(estimates)
    sampling = np.array(variances).mean(0) * sigma2
    tau = np.maximum(est.var(0, ddof=1) - sampling, tau_floor)
    state.update(
        beta=beta.tolist(),
        sigma2=float(max(sigma2, 25.0)),
        tau=dict(zip(zcols, tau.tolist())),
        n_training_meals=int(len(y)),
        n_tau_patients=len(estimates),
        mean=center.tolist(),
        covariance_inv=np.linalg.pinv(np.cov(X.T) + np.eye(X.shape[1]) * 1e-6).tolist(),
    )
    return state


def population_predict(state, rows):
    X = _design(rows, state, state["features"])
    D = np.column_stack([np.ones(len(X)), X])
    return state["outcome_mean"] + D @ np.array(state["beta"])


def out_of_distribution(state, row, quantile=0.999, max_abs_z=4.0):
    if any(not np.isfinite(row.get(c, math.nan)) for c in CORE):
        return "missing_core_input"
    x = _design([row], state, state["features"])[0]
    if np.abs(x).max() > max_abs_z:
        return "feature_outside_training_range"
    d2 = float(x @ np.array(state["covariance_inv"]) @ x)
    if d2 > chi2.ppf(quantile, len(x)):
        return "multivariate_outlier"
    return None


def select_effects(state, n_history):
    k = max(0, n_history // 5)
    ranked = sorted(SLOPE_CANDIDATES, key=lambda s: -state["tau"][s])
    return (["intercept"] + ranked)[: min(k, 1 + len(ranked))]


def individual_posterior(state, history_rows, history_y, min_history=5):
    n = len(history_y)
    if n < min_history:
        return {"status": "abstained", "reason": "insufficient_individual_history", "n_history": n}
    effects = select_effects(state, n)
    pred = population_predict(state, history_rows)
    r = np.asarray(history_y, float) - pred
    X = _design(history_rows, state, state["features"])
    Z = np.column_stack(
        [np.ones(n) if e == "intercept" else X[:, state["features"].index(e)] for e in effects]
    )
    tau = np.array([state["tau"][e] for e in effects])
    precision = np.diag(1 / tau) + Z.T @ Z / state["sigma2"]
    cov = np.linalg.inv(precision)
    mean = cov @ Z.T @ r / state["sigma2"]
    return {
        "status": "fitted",
        "version": VERSION,
        "effects": effects,
        "mean": mean.tolist(),
        "covariance": cov.tolist(),
        "n_history": n,
        "shrinkage": {e: float(1 - cov[i, i] / tau[i]) for i, e in enumerate(effects)},
    }


def individual_predict(state, posterior, rows, interval_scale=1.959964):
    out = []
    pop = population_predict(state, rows)
    X = _design(rows, state, state["features"])
    for i, row in enumerate(rows):
        reason = out_of_distribution(state, row)
        if reason:
            out.append({"status": "abstained", "reason": reason, "estimate": None})
            continue
        if posterior.get("status") != "fitted":
            out.append({"status": "abstained", "reason": posterior.get("reason"), "estimate": None})
            continue
        z = np.array(
            [
                1.0 if e == "intercept" else X[i, state["features"].index(e)]
                for e in posterior["effects"]
            ]
        )
        estimate = float(pop[i] + z @ np.array(posterior["mean"]))
        sd = math.sqrt(state["sigma2"] + float(z @ np.array(posterior["covariance"]) @ z))
        out.append(
            {
                "status": "estimated",
                "estimate": max(0.0, estimate),
                "sd": sd,
                "interval": [
                    max(0.0, estimate - interval_scale * sd),
                    estimate + interval_scale * sd,
                ],
                "population_component": float(pop[i]),
            }
        )
    return out


def ridge_to_population(state, history_rows, history_y, strength=20.0, min_history=5):
    n = len(history_y)
    if n < min_history:
        return {"status": "abstained", "reason": "insufficient_individual_history", "n_history": n}
    X = _design(history_rows, state, state["features"])
    D = np.column_stack([np.ones(n), X])
    prior = np.array([state["outcome_mean"] + state["beta"][0], *state["beta"][1:]])
    penalty = np.eye(D.shape[1]) * strength
    coef = np.linalg.solve(D.T @ D + penalty, D.T @ np.asarray(history_y, float) + penalty @ prior)
    return {"status": "fitted", "version": RIDGE_VERSION, "coef": coef.tolist(), "n_history": n}


def ridge_predict(state, fitted, rows):
    if fitted.get("status") != "fitted":
        return [math.nan] * len(rows)
    X = _design(rows, state, state["features"])
    return np.maximum(0, np.column_stack([np.ones(len(X)), X]) @ np.array(fitted["coef"])).tolist()
