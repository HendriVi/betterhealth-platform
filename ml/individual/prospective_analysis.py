"""Pre-specified analysis code for the prospective validation protocol (draft v0.1, Primary 2).

Fixed before any participant is enrolled; mirrors documentation/prospective-validation-protocol.md
section 6. Nothing here has been run on client data.

Primary 2 (prospective prediction), per participant:
  1. history = usable measured responses before the split (weeks 1-10);
  2. each scorable test meal after the split (weeks 11-12) is predicted by the learner and by the
     participant's own mean, sequentially: earlier test meals join the history (own_track_record
     convention);
  3. d = mean over answered test meals of (|error learner| - |error own mean|); benefit = d < 0;
  4. across participants: exact one-sided sign test of P(benefit) > 0.5 at alpha 0.05, plus the
     mean d with a participant-bootstrap 95% CI, 90% interval coverage and abstention rate.
Participants with no test meal answered by both methods are non-evaluable and reported as such.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.stats import binom

from ml.individual import learners

VERSION = "prospective-sap-v0.1"
PRIMARY_LEARNER = "individual-bayes-v1"
REFERENCE = "individual-mean-v1"
ALPHA = 0.05
COVERAGE_RANGE = (0.85, 0.95)


def sign_test_p(n_benefit: int, n: int) -> float:
    """Exact one-sided P(X >= n_benefit) for X ~ Binomial(n, 0.5)."""
    if n == 0:
        return 1.0
    return float(binom.sf(n_benefit - 1, n, 0.5))


def critical_value(n: int, alpha: float = ALPHA) -> int:
    """Smallest k with P(X >= k | p = 0.5) <= alpha."""
    for k in range(n + 1):
        if sign_test_p(k, n) <= alpha:
            return k
    return n + 1


def power(n: int, p_true: float, alpha: float = ALPHA) -> float:
    k = critical_value(n, alpha)
    return float(binom.sf(k - 1, n, p_true)) if k <= n else 0.0


def wilson(k: int, n: int, z: float = 1.959964) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    centre = (p + z**2 / (2 * n)) / (1 + z**2 / n)
    half = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / (1 + z**2 / n)
    return [max(0.0, centre - half), min(1.0, centre + half)]


def evaluate_participant(
    history: list[dict], test: list[dict], learner: str = PRIMARY_LEARNER
) -> dict[str, Any]:
    """Sequential prospective evaluation for one participant (rows as in individual.history)."""
    method = learners.ALL[learner]
    reference = learners.ALL[REFERENCE]
    past = list(history)
    diffs, covered, answered = [], [], 0
    for row in test:
        a = method(past, row)
        b = reference(past, row)
        if a["status"] == "estimated":
            answered += 1
            lo, hi = a["interval90"]
            covered.append(lo <= row["y"] <= hi)
            if b["status"] == "estimated":
                diffs.append(abs(row["y"] - a["estimate"]) - abs(row["y"] - b["estimate"]))
        past.append(row)
    return {
        "n_history": len(history),
        "n_test": len(test),
        "n_answered": answered,
        "n_paired": len(diffs),
        "mean_difference": float(np.mean(diffs)) if diffs else None,
        "benefit": bool(np.mean(diffs) < 0) if diffs else None,
        "coverage90": float(np.mean(covered)) if covered else None,
        "abstention_rate": 1 - answered / len(test) if test else None,
        "evaluable": bool(diffs),
    }


def primary2(per_participant: list[dict], seed: int = 7, reps: int = 2000) -> dict[str, Any]:
    ev = [p for p in per_participant if p.get("evaluable")]
    n = len(ev)
    k = sum(1 for p in ev if p["benefit"])
    d = np.array([p["mean_difference"] for p in ev], float)
    rng = np.random.default_rng(seed)
    boot = [float(d[rng.integers(0, n, n)].mean()) for _ in range(reps)] if n >= 2 else []
    cov = [p["coverage90"] for p in ev if p["coverage90"] is not None]
    abst = [p["abstention_rate"] for p in per_participant if p["abstention_rate"] is not None]
    p_value = sign_test_p(k, n)
    coverage = float(np.mean(cov)) if cov else None
    return {
        "version": VERSION,
        "learner": PRIMARY_LEARNER,
        "reference": REFERENCE,
        "n_participants": len(per_participant),
        "n_evaluable": n,
        "n_benefit": k,
        "proportion_benefit": k / n if n else None,
        "proportion_benefit_wilson95": wilson(k, n),
        "sign_test_one_sided_p": p_value,
        "critical_value": critical_value(n) if n else None,
        "mean_difference": float(d.mean()) if n else None,
        "mean_difference_ci95_bootstrap": [
            float(np.percentile(boot, 2.5)),
            float(np.percentile(boot, 97.5)),
        ]
        if boot
        else None,
        "coverage90_mean": coverage,
        "abstention_rate_mean": float(np.mean(abst)) if abst else None,
        "decision_rule_1": {
            "primary_met": p_value < ALPHA,
            "coverage_in_range": coverage is not None
            and COVERAGE_RANGE[0] <= coverage <= COVERAGE_RANGE[1],
            "note": "Also requires no safety signal, independent replication and regulatory "
            "assessment before any use beyond research (protocol section 6).",
        },
    }


def feasibility(n_randomised: int, n_completed: int, n_reached_10: int) -> dict[str, Any]:
    return {
        "completion": {
            "k": n_completed,
            "n": n_randomised,
            "proportion": n_completed / n_randomised if n_randomised else None,
            "wilson95": wilson(n_completed, n_randomised),
            "target": 0.75,
        },
        "reached_10_scorable_calibration_responses": {
            "k": n_reached_10,
            "n": n_randomised,
            "proportion": n_reached_10 / n_randomised if n_randomised else None,
            "wilson95": wilson(n_reached_10, n_randomised),
            "target": 0.75,
        },
    }


def power_table(ns=(30, 45), ps=(0.78, 0.70, 0.65)) -> dict[str, Any]:
    return {
        str(n): {"critical_value": critical_value(n), **{str(p): power(n, p) for p in ps}}
        for n in ns
    }
