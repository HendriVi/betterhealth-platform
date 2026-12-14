"""Validation utilities: leave-one-person-out (LOPO) CV, metrics, participant bootstrap.

[PAPER] "a standard leave-one-out cross validation scheme, whereby PPGRs of each participant were
predicted using a model trained on the data of all other participants"; Pearson R is computed
over all held-out meals pooled (Figure 3B-E).

Leakage controls: every fitted object (imputer, scaler, feature selector, model) is created and
fitted inside the training fold; the held-out person contributes nothing to training, including
microbiome feature selection.
"""

from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd
from scipy.stats import pearsonr, spearmanr


def lopo_predict(
    df: pd.DataFrame,
    make: Callable,
    features: list[str] | Callable[[pd.DataFrame], list[str]],
    target: str = "iauc",
    seed: int = 0,
    n_jobs: int = 1,
) -> np.ndarray:
    from joblib import Parallel, delayed

    pred = np.full(len(df), np.nan)
    groups = df["subject_id"].to_numpy()

    def fold(s):
        te = groups == s
        train = df[~te]
        feats = features(train) if callable(features) else features
        m = make(seed)
        m.fit(train[feats].to_numpy(float), train[target].to_numpy(float))
        return te, m.predict(df.loc[te, feats].to_numpy(float))

    for te, p in Parallel(n_jobs=n_jobs)(delayed(fold)(s) for s in np.unique(groups)):
        pred[te] = p
    return pred


def _pairwise_concordance(y, p):
    i, j = np.triu_indices(len(y), 1)
    dy, dp = np.sign(y[i] - y[j]), np.sign(p[i] - p[j])
    m = dy != 0
    return float(np.mean(dy[m] == dp[m])) if m.any() else np.nan


def point_metrics(y, p, g, min_meals=5) -> dict:
    y, p, g = np.asarray(y, float), np.asarray(p, float), np.asarray(g)
    resid = y - p
    sst = np.sum((y - y.mean()) ** 2)
    out = {
        "pearson_r": float(pearsonr(y, p).statistic) if np.std(p) > 0 else np.nan,
        "r2": float(1 - np.sum(resid**2) / sst),
        "mae": float(np.mean(np.abs(resid))),
        "rmse": float(np.sqrt(np.mean(resid**2))),
    }
    if np.std(p) > 0:
        slope, intercept = np.polyfit(p, y, 1)
        out["calibration_slope"] = float(slope)
        out["calibration_intercept"] = float(intercept)
    rho, conc = [], []
    for s in np.unique(g):
        m = g == s
        if m.sum() >= min_meals and np.std(p[m]) > 0 and np.std(y[m]) > 0:
            rho.append(spearmanr(y[m], p[m]).statistic)
            conc.append(_pairwise_concordance(y[m], p[m]))
    out["within_person_spearman_median"] = float(np.median(rho)) if rho else np.nan
    out["within_person_pair_concordance"] = float(np.mean(conc)) if conc else np.nan
    out["n_meals"] = int(len(y))
    out["n_people"] = int(len(np.unique(g)))
    return out


def bootstrap(y, preds: dict[str, np.ndarray], g, reps=1000, seed=0, ref: str | None = None):
    """Participant (cluster) bootstrap: 95% CIs for each metric and paired differences vs ref."""
    rng = np.random.default_rng(seed)
    y, g = np.asarray(y, float), np.asarray(g)
    people = np.unique(g)
    idx_by = {s: np.nonzero(g == s)[0] for s in people}
    keys = ["pearson_r", "r2", "mae", "rmse"]
    draws: dict[str, dict[str, list]] = {k: {m: [] for m in keys} for k in preds}
    diffs: dict[str, dict[str, list]] = {k: {m: [] for m in keys} for k in preds if k != ref}
    for _ in range(reps):
        pick = rng.choice(people, len(people), replace=True)
        idx = np.concatenate([idx_by[s] for s in pick])
        yy = y[idx]
        sst = np.sum((yy - yy.mean()) ** 2)
        vals = {}
        for k, p in preds.items():
            pp = p[idx]
            r = yy - pp
            vals[k] = {
                "pearson_r": np.corrcoef(yy, pp)[0, 1] if np.std(pp) > 0 else np.nan,
                "r2": 1 - np.sum(r**2) / sst,
                "mae": np.mean(np.abs(r)),
                "rmse": np.sqrt(np.mean(r**2)),
            }
            for m in keys:
                draws[k][m].append(vals[k][m])
        if ref:
            for k in diffs:
                for m in keys:
                    diffs[k][m].append(vals[k][m] - vals[ref][m])
    ci = lambda a: [float(np.nanpercentile(a, 2.5)), float(np.nanpercentile(a, 97.5))]  # noqa: E731
    out = {k: {m: ci(v) for m, v in d.items()} for k, d in draws.items()}
    dif = {k: {m: ci(v) for m, v in d.items()} for k, d in diffs.items()}
    return out, dif


def lopo_conformal(y, p, g, level=0.8) -> dict:
    """Interval for each person from the absolute residuals of all *other* people (LOPO)."""
    y, p, g = np.asarray(y, float), np.asarray(p, float), np.asarray(g)
    r = np.abs(y - p)
    cover, width = [], []
    for s in np.unique(g):
        m = g == s
        q = np.quantile(r[~m], level)
        cover.append(np.mean(r[m] <= q))
        width.append(2 * q)
    return {
        "nominal": level,
        "coverage_mean_over_people": float(np.mean(cover)),
        "coverage_min_person": float(np.min(cover)),
        "interval_width_mean": float(np.mean(width)),
    }
