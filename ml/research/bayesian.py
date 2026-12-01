"""Experimental probabilistic research. No diagnosis or treatment-selection authority."""

import os
from dataclasses import dataclass

import numpy as np


def dependencies():
    os.environ.setdefault("XDG_CACHE_HOME", "/tmp/betterhealth-cache")
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/betterhealth-mpl")
    os.environ.setdefault("PYTENSOR_FLAGS", "base_compiledir=/tmp/betterhealth-pytensor")
    import arviz as az
    import pymc as pm

    return pm, az


@dataclass
class HierarchicalFit:
    posterior: object
    x_mean: np.ndarray
    x_scale: np.ndarray
    y_mean: float
    y_scale: float
    groups: list
    diagnostics: dict


def fit_hierarchical(X, y, groups, draws=300, tune=300, seed=42, chains=4):
    pm, az = dependencies()
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    if (
        len(y) < 20
        or X.ndim != 2
        or len(X) != len(y)
        or not np.isfinite(X).all()
        or not np.isfinite(y).all()
    ):
        raise ValueError(
            "At least 20 finite complete observations required; preprocess on training only"
        )
    levels = list(dict.fromkeys(groups))
    lookup = {g: i for i, g in enumerate(levels)}
    g = np.array([lookup[v] for v in groups])
    if len(levels) < 2:
        raise ValueError("At least two hierarchy groups required")
    xm = X.mean(0)
    xs = np.maximum(X.std(0), 1e-8)
    ym = float(y.mean())
    ys = max(float(y.std()), 1e-8)
    with pm.Model():
        alpha = pm.Normal("alpha", 0, 1)
        tau = pm.HalfNormal("tau", 0.5)
        z = pm.Normal("group_z", 0, 1, shape=len(levels))
        beta = pm.Normal("beta", 0, 0.5, shape=X.shape[1])
        sigma = pm.HalfNormal("sigma", 1)
        pm.StudentT(
            "outcome",
            nu=4,
            mu=alpha + z[g] * tau + pm.math.dot((X - xm) / xs, beta),
            sigma=sigma,
            observed=(y - ym) / ys,
        )
        idata = pm.sample(
            draws=draws,
            tune=tune,
            chains=chains,
            cores=1,
            target_accept=0.93,
            random_seed=seed,
            progressbar=False,
        )
    summary = az.summary(idata, var_names=["alpha", "beta", "tau", "sigma"])
    diagnostics = {
        "chains": chains,
        "draws_per_chain": draws,
        "max_rhat": float(summary.r_hat.max()),
        "min_ess_bulk": float(summary.ess_bulk.min()),
        "divergences": int(idata.sample_stats.diverging.sum()),
        "prior": "weakly regularizing standardized Normal(0,0.5) slopes; no case-report effects borrowed",
    }
    diagnostics["usable_for_research"] = bool(
        diagnostics["max_rhat"] <= 1.01
        and diagnostics["min_ess_bulk"] >= 400
        and diagnostics["divergences"] == 0
    )
    return HierarchicalFit(idata, xm, xs, ym, ys, levels, diagnostics)


def posterior_predict(fit, X, groups, seed=44):
    X = np.asarray(X, dtype=float)
    p = fit.posterior.posterior.stack(sample=("chain", "draw"))
    alpha = p.alpha.values
    beta = p.beta.values.T
    tau = p.tau.values
    sigma = p.sigma.values
    z = p.group_z.values
    rng = np.random.default_rng(seed)
    group_draws = {}
    pred = []
    for i, group in enumerate(groups):
        if group in fit.groups:
            offset = z[fit.groups.index(group)] * tau
        else:
            if group not in group_draws:
                group_draws[group] = rng.normal(size=len(alpha)) * tau
            offset = group_draws[group]
        mu = alpha + offset + beta @ ((X[i] - fit.x_mean) / fit.x_scale)
        pred.append((mu + rng.standard_t(4, len(alpha)) * sigma) * fit.y_scale + fit.y_mean)
    return np.asarray(pred)


def normal_update(mean, variance, value, measurement_variance):
    if (
        not all(np.isfinite(v) for v in [mean, variance, value, measurement_variance])
        or min(variance, measurement_variance) <= 0
    ):
        raise ValueError("Finite values and positive independent variances required")
    var = 1 / (1 / variance + 1 / measurement_variance)
    mu = var * (mean / variance + value / measurement_variance)
    return {
        "mean": float(mu),
        "variance": float(var),
        "ci95": [float(mu - 1.96 * np.sqrt(var)), float(mu + 1.96 * np.sqrt(var))],
        "assumptions": "Independent Normal measurement of a stable parameter; not an etiologic or psychiatric diagnosis",
    }


def propagate_connected(
    a_draws, b_draws, nutrition, direct_draws=None, transport_validated=False, seed=42
):
    """a: [alpha,beta,sigma], b: [alpha,beta_metabolism,sigma]. Never pair people across cohorts."""
    if not transport_validated:
        return {
            "status": "hypothesis_only",
            "reason": "Cross-population transport not established",
            "clinical_use": False,
        }
    a = np.asarray(a_draws)
    b = np.asarray(b_draws)
    if (
        a.ndim != 2
        or b.ndim != 2
        or a.shape[1] != 3
        or b.shape[1] != 3
        or min(len(a), len(b)) < 20
        or not np.isfinite(a).all()
        or not np.isfinite(b).all()
    ):
        raise ValueError("Finite posterior draws [intercept,slope,residual_sigma] required")
    rng = np.random.default_rng(seed)
    n = max(len(a), len(b))
    a = a[rng.integers(len(a), size=n)]
    b = b[rng.integers(len(b), size=n)]
    if (a[:, 2] < 0).any() or (b[:, 2] < 0).any():
        raise ValueError("Nonnegative residual SD required")
    metabolic = a[:, 0] + a[:, 1] * nutrition + rng.normal(size=n) * a[:, 2]
    psychiatric = b[:, 0] + b[:, 1] * metabolic + rng.normal(size=n) * b[:, 2]
    if direct_draws is not None:
        psychiatric += rng.choice(np.asarray(direct_draws), n) * nutrition
    return {
        "status": "experimental_simulation",
        "clinical_use": False,
        "metabolic": distribution(metabolic),
        "psychiatric": distribution(psychiatric),
        "limitations": "Requires compatible variables, populations and time scales; no treatment effect is identified by connecting observational models",
    }


def distribution(draws):
    d = np.asarray(draws)
    return {
        "mean": float(d.mean()),
        "sd": float(d.std()),
        "interval95": np.quantile(d, [0.025, 0.975]).tolist(),
        "n_draws": len(d),
    }


def evidence_prior(estimates, population, outcome, discount=0.25):
    if not 0 < discount <= 1:
        raise ValueError("Prior discount must be in (0,1]")
    eligible = [
        e
        for e in estimates
        if e.get("design") == "randomized_trial"
        and e.get("population") == population
        and e.get("outcome") == outcome
        and e.get("effect_scale") == "mean_difference"
        and e.get("standard_error", 0) > 0
        and e.get("approved_for_prior")
    ]
    if not eligible:
        return {
            "status": "weak_prior_only",
            "reason": "No approved compatible independent study estimate",
        }
    families = [e["cohort_family"] for e in eligible]
    if len(set(families)) != len(families):
        raise ValueError("Overlapping study populations cannot be counted twice")
    precision = np.array(
        [
            discount / (e["standard_error"] ** 2 + e.get("heterogeneity_variance", 0))
            for e in eligible
        ]
    )
    mean = float(np.average([e["effect"] for e in eligible], weights=precision))
    return {
        "status": "research_prior",
        "mean": mean,
        "variance": float(1 / precision.sum()),
        "discount": discount,
        "studies": families,
        "clinical_use": False,
    }
