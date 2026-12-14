"""Pre-specified analysis for the 14-day glucose-response prototype validation (draft v0.1).

Protocol: ``documentation/glucose-response-validation-protocol.md``. Fixed before enrolment;
nothing here has been run on client data. It complements (does not replace) the individual-
learning SAP in ``ml/individual/prospective_analysis.py``.

Two questions are answered separately, because the evidence so far says they behave differently
(the per-person offset improves the level of predictions but cannot change their order):

* **absolute accuracy** - how close is the predicted 2-h iAUC to the measured one;
* **ranking accuracy** - for one person, does the method order that person's meals correctly.

Methods compared on the same evaluation meals:

``carbohydrate``  carbohydrate grams; for absolute error a line fitted on *other* participants'
                  calibration meals (leave-one-participant-out);
``population``    the frozen prototype bundle's population prediction;
``personal_history``  mean measured response of the same meal key in the person's calibration
                  meals, else the person's calibration mean (marked ``fallback``);
``calibrated``    population + empirical-Bayes offset estimated from calibration meals only
                  (switches on at >= 10 calibration meals, as in the product).

Leakage rules (``check_leakage`` raises on violation): every evaluation meal starts at least
``GUARD_MIN`` after the last calibration meal of that person (no shared 2-h windows); no meal is in
both sets; the model bundle was created before the study started and its training data contain no
study participant; calibration parameters use calibration meals only.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.stats import binom, spearmanr

VERSION = "glucose-response-sap-v0.1"
GUARD_MIN = 120.0  # an evaluation meal may not start inside a calibration meal's 2-h window
MIN_CALIBRATION = 10
MIN_EVALUATION = 6
TIE_MARGIN = 10.0  # mg/dl*h: observed pairs closer than this are not scored for ranking
METHODS = ["carbohydrate", "population", "personal_history", "calibrated"]
RANGE_COVERAGE_TARGET = 0.8


@dataclass
class Meal:
    participant: str
    meal_id: str
    t_min: float  # minutes on a common study clock (e.g. since enrolment, UTC)
    y: float  # measured 2-h iAUC, mg/dl*h
    carbohydrate: float
    population: float  # frozen-model prediction, computed from pre-meal information only
    meal_key: str | None = None  # identical-meal key (standard meals, repeated recipes)
    range_low: float | None = None  # product's pooled_residual_range_80 at prediction time
    range_high: float | None = None
    abstained: bool = False  # the product abstained for this meal


class LeakageError(ValueError):
    pass


def check_leakage(
    calibration: list[Meal],
    evaluation: list[Meal],
    manifest: dict,
    study_start_iso: str,
    study_participants: list[str],
) -> dict:
    """Raise ``LeakageError`` on any temporal, meal-level or participant-level leakage."""
    if set(m.meal_id for m in calibration) & set(m.meal_id for m in evaluation):
        raise LeakageError("A meal appears in both calibration and evaluation sets")
    people = {m.participant for m in calibration} | {m.participant for m in evaluation}
    for p in people:
        cal_t = [m.t_min for m in calibration if m.participant == p]
        ev_t = [m.t_min for m in evaluation if m.participant == p]
        if cal_t and ev_t and min(ev_t) < max(cal_t) + GUARD_MIN:
            raise LeakageError(f"{p}: evaluation starts within {GUARD_MIN} min of calibration")
    if manifest.get("created_at", "9999") >= study_start_iso:
        raise LeakageError("Model bundle must be frozen (created) before the study starts")
    if manifest.get("contains_customer_data"):
        ids = "\n".join(sorted(study_participants))
        if manifest.get("study_ids_sha256") != "none-overlap-verified:" + _sha(ids):
            raise LeakageError(
                "Bundle contains customer data; overlap with study participants not excluded"
            )
    return {"temporal_guard_min": GUARD_MIN, "people": len(people), "status": "no leakage found"}


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


# ---------------------------------------------------------------- predictions


def eb_offset(cal: list[Meal], tau2: float, sigma_w2: float) -> tuple[float, float, bool]:
    k = len(cal)
    if k < MIN_CALIBRATION:
        return 0.0, 0.0, False
    shrink = k / (k + sigma_w2 / tau2)
    return shrink * float(np.mean([m.y - m.population for m in cal])), shrink, True


def predict(
    participant: str,
    calibration: list[Meal],
    evaluation: list[Meal],
    tau2: float,
    sigma_w2: float,
) -> dict[str, Any]:
    cal = [m for m in calibration if m.participant == participant]
    ev = [m for m in evaluation if m.participant == participant]
    others = [m for m in calibration if m.participant != participant]
    if len(others) >= 2 and np.std([m.carbohydrate for m in others]) > 0:
        b, a = np.polyfit([m.carbohydrate for m in others], [m.y for m in others], 1)
    else:
        a, b = float(np.mean([m.y for m in others] or [0.0])), 0.0
    offset, shrink, active = eb_offset(cal, tau2, sigma_w2)
    by_key: dict[str, list[float]] = {}
    for m in cal:
        if m.meal_key:
            by_key.setdefault(m.meal_key, []).append(m.y)
    person_mean = float(np.mean([m.y for m in cal])) if cal else np.nan
    out: dict[str, list] = {k: [] for k in METHODS}
    out |= {"personal_history_fallback": [], "abstained": []}
    for m in ev:
        out["carbohydrate"].append(max(a + b * m.carbohydrate, 0.0))
        out["population"].append(max(m.population, 0.0))
        hist = by_key.get(m.meal_key or "")
        out["personal_history"].append(float(np.mean(hist)) if hist else person_mean)
        out["personal_history_fallback"].append(not hist)
        out["calibrated"].append(max(m.population + offset, 0.0))
        out["abstained"].append(m.abstained)
    return {
        "y": [m.y for m in ev],
        "carb_grams": [m.carbohydrate for m in ev],
        "ranges": [(m.range_low, m.range_high) for m in ev],
        "n_calibration": len(cal),
        "calibration_active": active,
        "shrinkage": shrink,
        **out,
    }


# ---------------------------------------------------------------- metrics


def pair_concordance(y, p, margin: float = TIE_MARGIN) -> tuple[float | None, int]:
    """Share of meal pairs (|y_i - y_j| > margin) ordered correctly; prediction ties count 0.5."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    i, j = np.triu_indices(len(y), 1)
    keep = np.abs(y[i] - y[j]) > margin
    if not keep.any():
        return None, 0
    i, j = i[keep], j[keep]
    s = np.sign(y[i] - y[j]) * np.sign(p[i] - p[j])
    return float(np.mean(np.where(s == 0, 0.5, s > 0))), int(keep.sum())


def participant_metrics(r: dict) -> dict[str, Any]:
    y = np.asarray(r["y"], float)
    out: dict[str, Any] = {
        "n_calibration": r["n_calibration"],
        "n_evaluation": len(y),
        "calibration_active": r["calibration_active"],
        "evaluable": r["n_calibration"] >= MIN_CALIBRATION and len(y) >= MIN_EVALUATION,
        "personal_history_fallback_share": float(np.mean(r["personal_history_fallback"]))
        if len(y)
        else None,
        "abstention_rate": float(np.mean(r["abstained"])) if len(y) else None,
    }
    for meth in METHODS:
        p = np.asarray(r[meth], float)
        rank_p = np.asarray(r["carb_grams"], float) if meth == "carbohydrate" else p
        conc, pairs = pair_concordance(y, rank_p)
        rho = (
            float(spearmanr(y, rank_p).statistic)
            if len(y) >= 3 and np.unique(y).size > 1 and np.unique(rank_p).size > 1
            else None
        )
        out[meth] = {
            "mae": float(np.mean(np.abs(y - p))) if len(y) else None,
            "bias": float(np.mean(p - y)) if len(y) else None,
            "concordance": conc,
            "scored_pairs": pairs,
            "spearman": rho,
        }
    covered = [
        lo <= yy <= hi
        for yy, (lo, hi), ab in zip(y, r["ranges"], r["abstained"], strict=True)
        if lo is not None and hi is not None and not ab
    ]
    out["pooled_range_coverage"] = float(np.mean(covered)) if covered else None
    widths = [hi - lo for lo, hi in r["ranges"] if lo is not None and hi is not None]
    out["pooled_range_mean_width"] = float(np.mean(widths)) if widths else None
    return out


def _boot_ci(values, seed: int, reps: int = 2000) -> list[float] | None:
    v = np.asarray([x for x in values if x is not None], float)
    if len(v) < 2:
        return None
    rng = np.random.default_rng(seed)
    b = [float(v[rng.integers(0, len(v), len(v))].mean()) for _ in range(reps)]
    return [float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))]


def _sign_p(k: int, n: int) -> float | None:
    return float(binom.sf(k - 1, n, 0.5)) if n else None


def _calibration_line(y, p) -> dict[str, float | None]:
    y, p = np.asarray(y, float), np.asarray(p, float)
    if len(y) < 3 or np.std(p) == 0:
        return {"slope": None, "intercept": None}
    slope, intercept = np.polyfit(p, y, 1)
    return {"slope": float(slope), "intercept": float(intercept)}


def analyse(
    per_participant: dict[str, dict], raw: dict[str, dict], seed: int = 11
) -> dict[str, Any]:
    """Aggregate across evaluable participants; every comparison is paired within participant."""
    ev = {p: m for p, m in per_participant.items() if m["evaluable"]}
    res: dict[str, Any] = {
        "version": VERSION,
        "n_participants": len(per_participant),
        "n_evaluable": len(ev),
        "absolute": {},
        "ranking": {},
        "comparisons_vs_calibrated": {},
    }
    for meth in METHODS:
        maes = [m[meth]["mae"] for m in ev.values()]
        conc = [m[meth]["concordance"] for m in ev.values()]
        rho = [m[meth]["spearman"] for m in ev.values()]
        ys = np.concatenate([raw[p]["y"] for p in ev]) if ev else np.array([])
        ps = np.concatenate([raw[p][meth] for p in ev]) if ev else np.array([])
        res["absolute"][meth] = {
            "mean_participant_mae": float(np.mean(maes)) if maes else None,
            "ci95": _boot_ci(maes, seed),
            "pooled_calibration": _calibration_line(ys, ps),
            "mean_bias": float(np.mean(ps - ys)) if len(ys) else None,
        }
        cvals = [c for c in conc if c is not None]
        res["ranking"][meth] = {
            "mean_within_person_concordance": float(np.mean(cvals)) if cvals else None,
            "ci95": _boot_ci(cvals, seed),
            "median_within_person_spearman": float(np.median([r for r in rho if r is not None]))
            if any(r is not None for r in rho)
            else None,
            "participants_scored": len(cvals),
            "chance_level": 0.5,
        }
    for base in ["carbohydrate", "population", "personal_history"]:
        d_abs = [m["calibrated"]["mae"] - m[base]["mae"] for m in ev.values()]
        d_rank = [
            m["calibrated"]["concordance"] - m[base]["concordance"]
            for m in ev.values()
            if m["calibrated"]["concordance"] is not None and m[base]["concordance"] is not None
        ]
        k_abs = sum(d < 0 for d in d_abs)
        k_rank = sum(d > 0 for d in d_rank)
        res["comparisons_vs_calibrated"][base] = {
            "absolute_mae_difference_mean": float(np.mean(d_abs)) if d_abs else None,
            "absolute_ci95": _boot_ci(d_abs, seed),
            "absolute_participants_better": k_abs,
            "absolute_sign_test_p": _sign_p(k_abs, len(d_abs)),
            "ranking_concordance_difference_mean": float(np.mean(d_rank)) if d_rank else None,
            "ranking_ci95": _boot_ci(d_rank, seed),
            "ranking_participants_better": k_rank,
            "ranking_sign_test_p": _sign_p(k_rank, len(d_rank)),
            "n": len(d_abs),
        }
    cov = [
        m["pooled_range_coverage"] for m in ev.values() if m["pooled_range_coverage"] is not None
    ]
    res["uncertainty"] = {
        "pooled_range_coverage_mean": float(np.mean(cov)) if cov else None,
        "pooled_range_coverage_worst_participant": float(np.min(cov)) if cov else None,
        "participants_below_0_6": int(sum(c < 0.6 for c in cov)),
        "nominal": RANGE_COVERAGE_TARGET,
        "note": "Pooled ranges are evaluated, not assumed: per-participant coverage is reported "
        "because pooled coverage can hide individuals with far lower coverage.",
    }
    abst = [
        m["abstention_rate"] for m in per_participant.values() if m["abstention_rate"] is not None
    ]
    res["abstention"] = {
        "mean_rate": float(np.mean(abst)) if abst else None,
        "non_evaluable_participants": len(per_participant) - len(ev),
        "note": "Abstained meals are kept in the evaluation set for baselines; the product's "
        "numbers above use its own prediction where it abstained only if the protocol's "
        "sensitivity analysis says so (default: excluded from range coverage only).",
    }
    res["decision_rules"] = decision_rules(res)
    return res


def decision_rules(res: dict) -> dict[str, Any]:
    """Pre-specified; every rule is reported whether met or not (negative results included)."""
    comp = res["comparisons_vs_calibrated"]

    def better(base, kind):
        c = comp.get(base, {})
        ci = c.get(f"{kind}_ci95")
        if not ci:
            return False
        return ci[1] < 0 if kind == "absolute" else ci[0] > 0

    cal_rank = res["ranking"]["calibrated"]["mean_within_person_concordance"]
    cov = res["uncertainty"]["pooled_range_coverage_mean"]
    return {
        "R1_absolute_beats_carbohydrate": better("carbohydrate", "absolute"),
        "R2_absolute_beats_personal_history": better("personal_history", "absolute"),
        "R3_ranking_beats_carbohydrate": better("carbohydrate", "ranking"),
        "R4_ranking_beats_personal_history": better("personal_history", "ranking"),
        "R5_ranking_above_chance": bool((res["ranking"]["calibrated"]["ci95"] or [0, 0])[0] > 0.5),
        "R6_pooled_range_coverage_0_7_to_0_9": cov is not None and 0.7 <= cov <= 0.9,
        "R7_at_most_10pct_participants_below_0_6_coverage": res["n_evaluable"] > 0
        and res["uncertainty"]["participants_below_0_6"] <= 0.1 * res["n_evaluable"],
        "calibrated_mean_concordance": cal_rank,
        "interpretation": (
            "Meal ranking may be offered as clinician-facing research decision support only if "
            "R3, R4 and R5 are met; absolute values only if R1 and R2 are met; ranges may be "
            "described as calibrated only if R6 and R7 hold. Failing rules are reported as negative results. No rule permits "
            "patient-facing predictions."
        ),
    }
