"""[EXTENSION] Individual adaptation on top of a population model (not part of Zeevi 2015).

What Zeevi 2015 did (for contrast): the population predictor is trained once; in the dietary
intervention "prediction arm" each participant's profiling-week meals were ranked "in a
leave-one-out scheme" - i.e. the training data included that person's *other* meals. That is
the ``retrain_with_history`` method below. The paper reports no curve of accuracy vs number of
personal meals; this module measures one.

Methods (all use only the person's strictly earlier meals as history):
* ``individual_mean``: mean of the k observed iAUCs (no model).
* ``eb_offset``: population prediction + shrunken mean residual. Shrinkage
  ``k / (k + sigma_w^2 / tau^2)`` uses variance components estimated from *other* people's
  out-of-person residuals (a normal-normal hierarchical model, empirical Bayes).
* ``eb_carb_slope``: residual = a + b * (carbohydrate - 50 g) with a conjugate Gaussian prior
  centred on 0 whose variances are estimated from other people (individual carbohydrate
  sensitivity, Figure 4B of the paper motivates it).
"""

from __future__ import annotations

import numpy as np


def variance_components(resid: np.ndarray, groups: np.ndarray) -> tuple[float, float]:
    """Return (tau^2 between-person, sigma_w^2 within-person) by method of moments."""
    people = np.unique(groups)
    means, ns, ss = [], [], 0.0
    for s in people:
        r = resid[groups == s]
        if len(r) < 2:
            continue
        means.append(r.mean())
        ns.append(len(r))
        ss += np.sum((r - r.mean()) ** 2)
    ns_a = np.array(ns, float)
    sigma_w2 = ss / max(np.sum(ns_a - 1), 1)
    tau2 = float(np.var(means, ddof=1) - np.mean(sigma_w2 / ns_a))
    return max(tau2, 1e-6), float(sigma_w2)


def eb_offset(pop_hist, y_hist, pop_test, tau2, sigma_w2):
    k = len(y_hist)
    if k == 0:
        return pop_test.copy(), 0.0
    shrink = k / (k + sigma_w2 / tau2)
    return pop_test + shrink * float(np.mean(y_hist - pop_hist)), shrink


def slope_prior(resid, carbs, groups, min_n=6):
    """Prior variances for (intercept, slope) from other people's per-person OLS fits."""
    coefs, ses = [], []
    for s in np.unique(groups):
        m = groups == s
        if m.sum() < min_n or np.std(carbs[m]) < 1:
            continue
        X = np.column_stack([np.ones(m.sum()), carbs[m] - 50.0])
        beta, res, *_ = np.linalg.lstsq(X, resid[m], rcond=None)
        dof = m.sum() - 2
        s2 = float(res[0] / dof) if len(res) else np.var(resid[m])
        cov = s2 * np.linalg.inv(X.T @ X)
        coefs.append(beta)
        ses.append(np.diag(cov))
    coefs_a, ses_a = np.array(coefs), np.array(ses)
    var = np.maximum(np.var(coefs_a, axis=0, ddof=1) - np.mean(ses_a, axis=0), 1e-6)
    return var  # [var_intercept, var_slope]


def eb_carb_slope(pop_hist, y_hist, carb_hist, pop_test, carb_test, prior_var, sigma_w2):
    if len(y_hist) == 0:
        return pop_test.copy()
    X = np.column_stack([np.ones(len(y_hist)), carb_hist - 50.0])
    P0 = np.diag(1.0 / prior_var)
    post_prec = P0 + X.T @ X / sigma_w2
    beta = np.linalg.solve(post_prec, X.T @ (y_hist - pop_hist) / sigma_w2)
    Xt = np.column_stack([np.ones(len(carb_test)), carb_test - 50.0])
    return pop_test + Xt @ beta
