"""Independent split-conformal calibration of posterior predictive intervals.

Finite-sample marginal coverage requires exchangeable calibration/test observations.
It is not a guarantee under patient, temporal, survey or instrument shift.
"""

import numpy as np


def posterior_summary(draws):
    d = np.asarray(draws, dtype=float)
    if d.ndim != 2 or d.shape[1] < 100 or not np.isfinite(d).all():
        raise ValueError("Finite observation-by-posterior-draw matrix required")
    center = d.mean(axis=1)
    lo, hi = np.quantile(d, [0.025, 0.975], axis=1)
    if ((center <= lo) | (center >= hi)).any():
        raise ValueError("Posterior center must lie inside nondegenerate interval")
    return center, lo, hi


def calibrate(draws, outcomes, alpha=0.05):
    center, lo, hi = posterior_summary(draws)
    y = np.asarray(outcomes, dtype=float)
    if y.shape != center.shape or not np.isfinite(y).all() or not 0 < alpha < 1:
        raise ValueError("Aligned finite calibration outcomes and valid alpha required")
    n = len(y)
    rank = int(np.ceil((n + 1) * (1 - alpha)))
    if rank > n:
        raise ValueError("Too few independent calibration observations for requested coverage")
    widths = np.where(y >= center, hi - center, center - lo)
    scores = np.abs(y - center) / widths
    return {
        "factor": float(np.partition(scores, rank - 1)[rank - 1]),
        "n_calibration": n,
        "alpha": alpha,
        "rank": rank,
        "method": "Asymmetric posterior-width standardized split conformal, finite-sample rank",
        "clinical_use": False,
    }


def calibrated_interval(draws, state):
    center, lo, hi = posterior_summary(draws)
    factor = float(state["factor"])
    if not np.isfinite(factor) or factor < 0:
        raise ValueError("Invalid calibration factor")
    return center - factor * (center - lo), center + factor * (hi - center)
