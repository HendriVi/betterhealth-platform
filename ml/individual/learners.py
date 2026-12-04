"""Individual-only meal-response learners (individual-only-v1).

Every learner uses exclusively one person's own, strictly earlier measured responses. No
population model, no external dataset and no other person's data enter fitting or prediction.

Target: 2-h positive iAUC (mmol/L*min) under one response convention (the caller must not mix
conventions). Each learner returns either an estimate with a 90% predictive interval or an
explicit abstention with a reason. Nothing is forced: abstention is the expected result when the
person's own evidence is insufficient, the query is outside the person's observed range or an
input is missing.

Learners
    individual-mean-v1     mean of the person's responses (t predictive interval)
    repeated-meal-v1       mean of earlier measured responses to the same meal (key match)
    similar-meal-v1        weighted mean of the person's most similar earlier meals
    individual-ridge-v1    ridge regression on the person's meals (fixed feature scales)
    individual-bayes-v1    conjugate Normal-Inverse-Gamma regression, weakly informative priors
    sequential-kalman-v1   random-walk Kalman filter on intercept + carbohydrate slope (drift)
    individual-auto-v1     sequential calibration of the method choice: the learner with the
                           lowest prequential error on the person's own past meals, or abstain

Priors (individual-bayes-v1, sequential-kalman-v1) are fixed constants in PRIORS, expressed in
target units per fixed feature scale. They were set a priori from the scale of the target, not
fitted to any dataset; the authors had seen pooled response summaries in earlier BetterHealth
reports, so they are not blind to the evaluation data. A prior-sensitivity analysis (x0.5, x2
standard deviations) is part of the evaluation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.stats import t as student_t

VERSION = "individual-only-v1"
LEVEL = 0.90
Z = 1.6448536269514722

# Fixed, documented feature scales (not estimated from data).
SCALES = {
    "carbohydrate": 50.0,
    "fat": 20.0,
    "protein": 20.0,
    "fiber": 5.0,
    "baseline_dev": 1.0,
}
REGRESSION_FEATURES = ["carbohydrate", "fat", "protein", "fiber", "baseline_dev"]

# Weakly informative priors (mean, sd) in mmol/L*min per feature scale unit.
PRIORS: dict[str, Any] = {
    "intercept": (50.0, 150.0),
    "carbohydrate": (100.0, 150.0),
    "fat": (0.0, 75.0),
    "protein": (0.0, 75.0),
    "fiber": (0.0, 75.0),
    "baseline_dev": (0.0, 75.0),
    # Residual variance sigma^2 ~ Inverse-Gamma(a0, b0): prior mean sigma^2 = b0 / (a0 - 1).
    "sigma2_a0": 2.0,
    "sigma2_b0": 100.0**2,
}
KALMAN_PROCESS_SD: dict[str, float] = {"intercept": 10.0, "carbohydrate": 10.0}  # drift per meal

SIMILAR_SCALES = {"carbohydrate": 30.0, "fat": 20.0, "protein": 20.0, "fiber": 5.0}
SIMILAR_MAX_DISTANCE = 1.0
RANGE_MARGIN_G = 15.0


def _finite(x) -> bool:
    return x is not None and isinstance(x, (int, float, np.floating)) and math.isfinite(x)


def _abstain(method: str, reason: str, n: int) -> dict:
    return {"method": method, "status": "abstained", "reason": reason, "n_history": n}


def _estimate(method, est, sd, n, df=None, **extra) -> dict:
    q = student_t.ppf(0.5 + LEVEL / 2, df) if df else Z
    est = float(est)
    return {
        "method": method,
        "status": "estimated",
        "estimate": max(0.0, est),
        "interval90": [max(0.0, est - q * sd), max(0.0, est + q * sd)],
        "predictive_sd": float(sd),
        "n_history": n,
        **extra,
    }


def _y(history):
    return np.array([h["y"] for h in history], float)


def _person_sd(history):
    y = _y(history)
    return float(np.std(y, ddof=1)) if len(y) >= 3 else None


# --- simple memory learners -------------------------------------------------------------------


def individual_mean(history, query, min_n=3):
    m = "individual-mean-v1"
    y = _y(history)
    if len(y) < min_n:
        return _abstain(m, f"fewer than {min_n} measured responses", len(y))
    sd = float(np.std(y, ddof=1)) * math.sqrt(1 + 1 / len(y))
    return _estimate(m, y.mean(), sd, len(y), df=len(y) - 1)


def _within_repeat_sd(history):
    groups: dict[str, list[float]] = {}
    for h in history:
        if h.get("key"):
            groups.setdefault(h["key"], []).append(h["y"])
    reps = [np.var(v, ddof=1) for v in groups.values() if len(v) >= 2]
    return (float(math.sqrt(np.mean(reps))), len(reps)) if reps else (None, 0)


def repeated_meal(history, query, min_pairs=2):
    m = "repeated-meal-v1"
    key = query.get("key")
    if not key:
        return _abstain(m, "meal identity unknown", len(history))
    match = [h["y"] for h in history if h.get("key") == key]
    if not match:
        return _abstain(m, "meal not measured before", len(history))
    within, groups = _within_repeat_sd(history)
    sd = within if within is not None and groups >= min_pairs else _person_sd(history)
    if sd is None:
        return _abstain(m, "spread of repeated responses unknown", len(history))
    return _estimate(
        m, np.mean(match), sd * math.sqrt(1 + 1 / len(match)), len(history), n_matches=len(match)
    )


def similar_meal(history, query, k=5, min_history=3):
    m = "similar-meal-v1"
    if len(history) < min_history:
        return _abstain(m, f"fewer than {min_history} measured responses", len(history))
    if not _finite(query.get("carbohydrate")):
        return _abstain(m, "carbohydrate of the proposed meal unknown", len(history))
    dists = []
    for h in history:
        if not _finite(h.get("carbohydrate")):
            continue
        sq = 0.0
        for f, s in SIMILAR_SCALES.items():
            a, b = query.get(f), h.get(f)
            if _finite(a) and _finite(b):
                sq += ((a - b) / s) ** 2
        dists.append((math.sqrt(sq), h["y"]))
    near = sorted(d for d in dists if d[0] <= SIMILAR_MAX_DISTANCE)[:k]
    if not near:
        return _abstain(m, "no sufficiently similar meal measured", len(history))
    w = np.array([1 / (d + 0.25) for d, _ in near])
    vals = np.array([v for _, v in near])
    est = float(np.sum(w * vals) / w.sum())
    spread = float(np.std(vals, ddof=1)) if len(vals) >= 3 else None
    sd = spread if spread is not None else _person_sd(history)
    if sd is None:
        return _abstain(m, "spread of similar responses unknown", len(history))
    return _estimate(
        m, est, sd * math.sqrt(1 + 1 / len(vals)), len(history), n_neighbours=len(vals)
    )


# --- regression learners ----------------------------------------------------------------------


@dataclass
class Design:
    features: list[str]
    medians: dict
    baseline_median: float | None
    carb_range: tuple[float, float]


def _design(history, require_fraction=0.8) -> Design | None:
    carbs = [h.get("carbohydrate") for h in history if _finite(h.get("carbohydrate"))]
    if len(carbs) < max(3, int(require_fraction * len(history))):
        return None
    baselines = [h["baseline_glucose"] for h in history if _finite(h.get("baseline_glucose"))]
    medians, feats = {}, []
    for f in REGRESSION_FEATURES:
        if f == "baseline_dev":
            vals = baselines
        else:
            vals = [h.get(f) for h in history if _finite(h.get(f))]
        if len(vals) >= require_fraction * len(history) and len(vals) >= 3:
            feats.append(f)
            medians[f] = float(np.median(vals)) if f != "baseline_dev" else 0.0
    return Design(
        feats,
        medians,
        float(np.median(baselines)) if baselines else None,
        (float(min(carbs)), float(max(carbs))),
    )


def _x(row, design: Design) -> np.ndarray:
    out = [1.0]
    for f in design.features:
        if f == "baseline_dev":
            b = row.get("baseline_glucose")
            v = (b - design.baseline_median) if _finite(b) and design.baseline_median else 0.0
        else:
            v = row.get(f)
            v = v if _finite(v) else design.medians[f]
        out.append(v / SCALES[f])
    return np.array(out, float)


def _in_range(design: Design, query) -> str | None:
    c = query.get("carbohydrate")
    if not _finite(c):
        return "carbohydrate of the proposed meal unknown"
    lo, hi = design.carb_range
    if c < lo - RANGE_MARGIN_G or c > hi + RANGE_MARGIN_G + 0.25 * hi:
        return "proposed meal outside the person's measured carbohydrate range"
    return None


def individual_ridge(history, query, min_n=10, penalty=2.0, params_per_meal=5):
    m = "individual-ridge-v1"
    n = len(history)
    if n < min_n:
        return _abstain(m, f"fewer than {min_n} measured responses", n)
    design = _design(history)
    if design is None:
        return _abstain(m, "carbohydrate missing in too many measured meals", n)
    reason = _in_range(design, query)
    if reason:
        return _abstain(m, reason, n)
    design.features = design.features[: max(1, n // params_per_meal)]
    X = np.array([_x(h, design) for h in history])
    y = _y(history)
    pen = np.eye(X.shape[1]) * penalty
    pen[0, 0] = 0.0
    A = np.linalg.inv(X.T @ X + pen)
    beta = A @ X.T @ y
    df = max(n - X.shape[1], 1)
    sigma = math.sqrt(float(np.sum((y - X @ beta) ** 2)) / df)
    x = _x(query, design)
    sd = sigma * math.sqrt(1 + float(x @ A @ x))
    return _estimate(m, float(x @ beta), sd, n, df=df, features=design.features)


def nig_posterior(X, y, scale=1.0):
    """Conjugate Normal-Inverse-Gamma posterior with PRIORS (sd multiplied by `scale`)."""
    names = ["intercept", *X["features"]]
    mean0 = np.array([PRIORS[f][0] for f in names])
    a0, b0 = PRIORS["sigma2_a0"], PRIORS["sigma2_b0"]
    s0sq = b0 / (a0 - 1)
    V0 = np.diag([(scale * PRIORS[f][1]) ** 2 / s0sq for f in names])
    V0inv = np.linalg.inv(V0)
    D = X["matrix"]
    Vn = np.linalg.inv(V0inv + D.T @ D)
    mn = Vn @ (V0inv @ mean0 + D.T @ y)
    an = a0 + len(y) / 2
    bn = b0 + 0.5 * float(y @ y + mean0 @ V0inv @ mean0 - mn @ np.linalg.inv(Vn) @ mn)
    return {"names": names, "mean": mn, "cov_unit": Vn, "a": an, "b": max(bn, 1e-6)}


def individual_bayes(history, query, min_n=5, prior_scale=1.0):
    m = "individual-bayes-v1"
    n = len(history)
    if n < min_n:
        return _abstain(m, f"fewer than {min_n} measured responses", n)
    design = _design(history)
    if design is None:
        return _abstain(m, "carbohydrate missing in too many measured meals", n)
    reason = _in_range(design, query)
    if reason:
        return _abstain(m, reason, n)
    D = np.array([_x(h, design) for h in history])
    post = nig_posterior({"features": design.features, "matrix": D}, _y(history), prior_scale)
    x = _x(query, design)
    scale2 = post["b"] / post["a"] * (1 + float(x @ post["cov_unit"] @ x))
    return _estimate(
        m,
        float(x @ post["mean"]),
        math.sqrt(scale2),
        n,
        df=2 * post["a"],
        effects=dict(zip(post["names"], post["mean"].tolist())),
    )


def sequential_kalman(history, query, min_n=5):
    """Random-walk state [intercept, carbohydrate slope]; observation noise learnt online."""
    m = "sequential-kalman-v1"
    n = len(history)
    if n < min_n:
        return _abstain(m, f"fewer than {min_n} measured responses", n)
    if not _finite(query.get("carbohydrate")):
        return _abstain(m, "carbohydrate of the proposed meal unknown", n)
    usable = [h for h in history if _finite(h.get("carbohydrate"))]
    if len(usable) < min_n:
        return _abstain(m, "carbohydrate missing in too many measured meals", n)
    carbs = [h["carbohydrate"] for h in usable]
    if (
        query["carbohydrate"] < min(carbs) - RANGE_MARGIN_G
        or query["carbohydrate"] > max(carbs) * 1.25 + RANGE_MARGIN_G
    ):
        return _abstain(m, "proposed meal outside the person's measured carbohydrate range", n)
    mean = np.array([PRIORS["intercept"][0], PRIORS["carbohydrate"][0]])
    P = np.diag([PRIORS["intercept"][1] ** 2, PRIORS["carbohydrate"][1] ** 2])
    Q = np.diag([KALMAN_PROCESS_SD["intercept"] ** 2, KALMAN_PROCESS_SD["carbohydrate"] ** 2])
    a0, b0 = PRIORS["sigma2_a0"], PRIORS["sigma2_b0"]
    ssq, count = b0 / (a0 - 1) * a0, a0
    for h in usable:
        P = P + Q
        x = np.array([1.0, h["carbohydrate"] / SCALES["carbohydrate"]])
        R = ssq / count
        innovation = h["y"] - x @ mean
        S = float(x @ P @ x) + R
        K = P @ x / S
        mean = mean + K * innovation
        P = P - np.outer(K, x) @ P
        ssq += max(innovation**2 - float(x @ (P + Q) @ x), 0.05 * R)
        count += 1
    x = np.array([1.0, query["carbohydrate"] / SCALES["carbohydrate"]])
    sd = math.sqrt(float(x @ (P + Q) @ x) + ssq / count)
    return _estimate(
        m,
        float(x @ mean),
        sd,
        n,
        state={"intercept": float(mean[0]), "carb_per_50g": float(mean[1])},
    )


LEARNERS = {
    "individual-mean-v1": individual_mean,
    "repeated-meal-v1": repeated_meal,
    "similar-meal-v1": similar_meal,
    "individual-ridge-v1": individual_ridge,
    "individual-bayes-v1": individual_bayes,
    "sequential-kalman-v1": sequential_kalman,
}
AUTO_CANDIDATES = [
    "repeated-meal-v1",
    "similar-meal-v1",
    "individual-ridge-v1",
    "individual-bayes-v1",
    "sequential-kalman-v1",
]


def prequential_errors(history, method: str, last: int = 15) -> list[tuple[float, float]]:
    """(error of method, error of individual mean) for the person's own recent meals, each
    predicted only from meals before it. Only meals both answered are kept."""
    out = []
    start = max(3, len(history) - last)
    for i in range(start, len(history)):
        past, target = history[:i], history[i]
        a = LEARNERS[method](past, target)
        b = individual_mean(past, target)
        if a["status"] == "estimated" and b["status"] == "estimated":
            out.append((abs(target["y"] - a["estimate"]), abs(target["y"] - b["estimate"])))
    return out


def individual_auto(history, query, min_track=5):
    """Use a learner only once it has beaten the person's own mean on their own past meals."""
    m = "individual-auto-v1"
    base = individual_mean(history, query)
    if base["status"] != "estimated":
        return _abstain(m, base["reason"], len(history))
    carbs = [h["carbohydrate"] for h in history if _finite(h.get("carbohydrate"))]
    q = query.get("carbohydrate")
    if (
        carbs
        and _finite(q)
        and (q < min(carbs) - RANGE_MARGIN_G or q > max(carbs) * 1.25 + RANGE_MARGIN_G)
    ):
        # No learner, including the content-free mean, may speak for an unmeasured meal size.
        return _abstain(
            m, "proposed meal outside the person's measured carbohydrate range", len(history)
        )
    best, best_gain = None, 0.0
    track: dict[str, dict] = {}
    for method in AUTO_CANDIDATES:
        errs = prequential_errors(history, method)
        if len(errs) < min_track:
            track[method] = {"n": len(errs)}
            continue
        gain = float(np.mean([a - b for a, b in errs]))
        track[method] = {"n": len(errs), "mae_minus_mean": gain}
        if gain < best_gain:
            candidate = LEARNERS[method](history, query)
            if candidate["status"] == "estimated":
                best, best_gain = candidate, gain
    if best is None:
        return {**base, "method": m, "selected": "individual-mean-v1", "track_record": track}
    return {**best, "method": m, "selected": best["method"], "track_record": track}


ALL = {**LEARNERS, "individual-auto-v1": individual_auto}


def predict_all(history, query, methods=None) -> dict:
    """Run each requested learner on the same strictly-earlier history."""
    return {name: ALL[name](history, query) for name in (methods or ALL)}
