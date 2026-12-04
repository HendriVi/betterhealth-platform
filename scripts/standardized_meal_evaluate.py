"""Standardized-meal evaluation on Hall et al. 2018 (CC BY 4.0; commercially usable).

Thirty adults each ate three standardized breakfasts (bread + peanut butter, energy bar, cereal +
milk + raisins) twice, with recorded meal starts. This is the clean repeated-meal design that the
free-living datasets lack. Analyses (all settings fixed before running; aggregate outputs only):

  1. Characterisation: scorable fraction of structured meals (replaces an assumption of the
     calibration protocol) and the behaviour of quality-v1 timestamp confidence on meals whose
     start was recorded by the study (a specificity check of the classifier).
  2. Reproducibility of repeated standardized meals (ICC, CV, within-person SD).
  3. Personal meal ranking: does a person's first replicate predict which meal gives their
     lowest/highest response in the second replicate, versus the population ranking?
  4. Prediction of second-replicate responses: individual-only learners (prequential by time)
     versus the population mean for the same meal (leave-one-person-out) and the committed
     commercial Duke+BUT prior (independent external validation; Hall never used for fitting).

Usage: PYTHONPATH=backend:. uv run python scripts/standardized_meal_evaluate.py
"""

from __future__ import annotations

import json
import math
import time
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import kendalltau, spearmanr

from ml.adaptive import random_slopes as rs
from ml.individual import learners as L
from ml.research import cohort_series as cs
from scripts.individual_learning_evaluate import boot_diff, records, reproducibility, rs_rows

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw" / "hall2018"
OUT = ROOT / "research" / "metabolic-intelligence" / "reports"
PRIOR = (
    ROOT / "research" / "metabolic-intelligence" / "artifacts" / "population-prior-duke-but-v1.json"
)
SEED = 11
KINDS = ["standardized:PB", "standardized:Bar", "standardized:CF"]


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    subjects = cs.hall_subjects(RAW)
    events = cs.meal_events(subjects)
    rep = {(s.subject_id, m["at"]): m["replicate"] for s in subjects for m in s.meals}
    events["replicate"] = [
        int(rep[(sid, at.to_pydatetime())].split()[-1])
        for sid, at in zip(events.subject_id, events["at"])
    ]
    events["hour_sin"] = np.sin(2 * np.pi * events.hour / 24)
    events["hour_cos"] = np.cos(2 * np.pi * events.hour / 24)
    ok = events[events.status == "ok"].sort_values(["subject_id", "at"]).reset_index(drop=True)
    return events, ok


def characterise(events: pd.DataFrame, ok: pd.DataFrame) -> dict[str, Any]:
    reasons: dict[str, int] = {}
    for s in cs.hall_subjects(RAW):
        for m in s.meals:
            from app.glucose.quality import timestamp_confidence

            r = timestamp_confidence(s.rows, m["at"], m["carbohydrate"])
            key = f"{r['confidence']}: {r['reason']}"
            reasons[key] = reasons.get(key, 0) + 1
    conf = events.ts_confidence.value_counts(normalize=True).round(3).to_dict()
    return {
        "n_subjects": int(events.subject_id.nunique()),
        "n_meals": len(events),
        "status_counts": events.status.value_counts().to_dict(),
        "fraction_scorable_v1": float((events.status == "ok").mean()),
        "iauc_by_meal": {
            k: {
                "n": int(len(g)),
                "median": float(g.y.median()),
                "iqr": [float(g.y.quantile(0.25)), float(g.y.quantile(0.75))],
            }
            for k, g in ok.groupby("key")
        },
        "timestamp_confidence_on_recorded_meal_starts": conf,
        "timestamp_confidence_reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
        "onset_minutes_median": float(events.onset_minutes.median()),
        "onset_minutes_iqr": [
            float(events.onset_minutes.quantile(0.25)),
            float(events.onset_minutes.quantile(0.75)),
        ],
        "participants": {
            "diagnosis_counts": pd.Series([s.info.get("diagnosis") for s in cs.hall_subjects(RAW)])
            .value_counts()
            .to_dict()
        },
        "note": "Meal starts were set by the study protocol, so 'low' timestamp confidence here "
        "estimates how often quality-v1 flags a correctly timed meal (false-alarm rate).",
    }


def per_meal_type_reproducibility(ok: pd.DataFrame) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for kind, part in ok.groupby("key"):
        out[str(kind)] = reproducibility(part)["all_meals"]
    return out


def ranking(ok: pd.DataFrame) -> dict[str, Any]:
    """Replicate-1 personal ranking vs replicate 2; population ranking leave-one-person-out."""
    table = ok.pivot_table(index="subject_id", columns=["replicate", "key"], values="y")
    complete = [
        s
        for s in table.index
        if all(pd.notna(table.loc[s].get((r, k))) for r in (1, 2) for k in KINDS)
    ]
    rows = []
    for s in complete:
        r1 = np.array([table.loc[s, (1, k)] for k in KINDS])
        r2 = np.array([table.loc[s, (2, k)] for k in KINDS])
        others = ok[ok.subject_id != s]
        pop = np.array([others[others.key == k].y.mean() for k in KINDS])
        rows.append(
            {
                "subject": s,
                "tau_personal": kendalltau(r1, r2).statistic,
                "best_personal": int(np.argmin(r1) == np.argmin(r2)),
                "best_population": int(np.argmin(pop) == np.argmin(r2)),
                "worst_personal": int(np.argmax(r1) == np.argmax(r2)),
                "worst_population": int(np.argmax(pop) == np.argmax(r2)),
                "pairs_personal": np.mean(
                    [
                        np.sign(r1[i] - r1[j]) == np.sign(r2[i] - r2[j])
                        for i, j in combinations(range(3), 2)
                    ]
                ),
                "pairs_population": np.mean(
                    [
                        np.sign(pop[i] - pop[j]) == np.sign(r2[i] - r2[j])
                        for i, j in combinations(range(3), 2)
                    ]
                ),
            }
        )
    d = pd.DataFrame(rows)
    if d.empty:
        return {"n_subjects": 0}
    rng = np.random.default_rng(SEED)

    def ci(col_a, col_b):
        diff = (d[col_a] - d[col_b]).to_numpy(float)
        boots = [diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(2000)]
        return [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]

    return {
        "n_subjects_with_all_six_scorable": len(d),
        "population_order_lowest_to_highest": [
            KINDS[i] for i in np.argsort([ok[ok.key == k].y.mean() for k in KINDS])
        ],
        "kendall_tau_replicate1_vs_2_median": float(d.tau_personal.median()),
        "lowest_response_meal_agreement": {
            "personal_replicate1": float(d.best_personal.mean()),
            "population_ranking": float(d.best_population.mean()),
            "difference_ci95": ci("best_personal", "best_population"),
            "chance": 1 / 3,
        },
        "highest_response_meal_agreement": {
            "personal_replicate1": float(d.worst_personal.mean()),
            "population_ranking": float(d.worst_population.mean()),
            "difference_ci95": ci("worst_personal", "worst_population"),
            "chance": 1 / 3,
        },
        "pairwise_order_agreement": {
            "personal_replicate1": float(d.pairs_personal.mean()),
            "population_ranking": float(d.pairs_population.mean()),
            "difference_ci95": ci("pairs_personal", "pairs_population"),
            "chance": 0.5,
        },
    }


def predictions(ok: pd.DataFrame, prior: dict) -> dict[str, Any]:
    """Prequential within person; queries are the second replicates."""
    out_rows = []
    for sid, g in ok.groupby("subject_id"):
        g = g.sort_values("at").reset_index(drop=True)
        rec = records(g)
        for i in range(len(g)):
            if g.replicate[i] != 2:
                continue
            row: dict[str, Any] = {"subject_id": sid, "y": g.y[i], "n_history": i}
            for name, result in L.predict_all(rec[:i], rec[i]).items():
                ok_ = result["status"] == "estimated"
                row[f"{name}__est"] = result["estimate"] if ok_ else None
                row[f"{name}__cov"] = (
                    result["interval90"][0] <= g.y[i] <= result["interval90"][1] if ok_ else None
                )
            others = ok[(ok.subject_id != sid) & (ok.key == g.key[i])]
            row["population-meal-mean__est"] = float(others.y.mean())
            lo, hi = np.percentile(others.y, [5, 95])
            row["population-meal-mean__cov"] = bool(lo <= g.y[i] <= hi)
            q = rs_rows(g.iloc[[i]])
            pop = rs.population_predict(prior, q)[0]
            ood = rs.out_of_distribution(prior, q[0])
            row["commercial-prior-population__est"] = None if ood else max(0.0, float(pop))
            row["commercial-prior-population__cov"] = None
            post = rs.individual_posterior(
                prior, rs_rows(g.iloc[:i]), g.y.iloc[:i].tolist(), min_history=5
            )
            pr = rs.individual_predict(prior, post, q)[0]
            est = pr["estimate"] if pr["status"] == "estimated" else None
            row["commercial-prior-personalised__est"] = est
            row["commercial-prior-personalised__cov"] = (
                None
                if est is None
                else bool(pr["interval"][0] <= g.y[i] <= pr["interval"][1])  # 95% interval
            )
            out_rows.append(row)
    d = pd.DataFrame(out_rows)
    methods = sorted({c.split("__")[0] for c in d.columns if c.endswith("__est")})
    res: dict[str, Any] = {"n_queries": len(d), "n_subjects": int(d.subject_id.nunique())}
    for m in methods:
        est = d[f"{m}__est"]
        answered = est.notna()
        x = d[answered]
        entry: dict[str, Any] = {
            "answered_fraction": float(answered.mean()),
            "n_answered": int(answered.sum()),
        }
        if len(x) >= 5:
            err = (x.y - x[f"{m}__est"].astype(float)).abs()
            entry["mae"] = float(err.mean())
            cov = x[f"{m}__cov"].dropna()
            entry["interval_coverage"] = float(cov.astype(float).mean()) if len(cov) else None
            for ref in ["individual-mean-v1", "population-meal-mean"]:
                if ref == m:
                    continue
                both = x[x[f"{ref}__est"].notna()]
                if len(both) >= 5:
                    diff = (both.y - both[f"{m}__est"].astype(float)).abs() - (
                        both.y - both[f"{ref}__est"].astype(float)
                    ).abs()
                    entry[f"vs_{ref}"] = {
                        "n": len(both),
                        "mae_difference": float(diff.mean()),
                        "ci95_subject_bootstrap": boot_diff(diff, both.subject_id),
                    }
        res[m] = entry
    res["notes"] = [
        "Intervals: 90% for individual learners, 5-95% of other people's responses for the "
        "population meal mean, 95% for the commercial prior's personalised posterior.",
        "commercial-prior-personalised needs 5 earlier meals (platform default), so it can only "
        "answer the sixth meal of each person.",
    ]
    return res


def external_validation(ok: pd.DataFrame, prior: dict) -> dict[str, Any]:
    rows = rs_rows(ok)
    p = np.maximum(rs.population_predict(prior, rows), 0)
    y = ok.y.to_numpy(float)
    within = [
        spearmanr(sub.y, sub.p).statistic
        for _, sub in ok.assign(p=p).groupby("subject_id")
        if len(sub) >= 5 and sub.p.std() > 0
    ]
    return {
        "artifact": prior["manifest"]["artifact"],
        "n_meals": len(ok),
        "n_subjects": int(ok.subject_id.nunique()),
        "mae": float(np.mean(np.abs(y - p))),
        "mae_target_mean_oracle": float(np.mean(np.abs(y - y.mean()))),
        "r2": float(1 - np.sum((y - p) ** 2) / np.sum((y - y.mean()) ** 2)),
        "spearman": float(spearmanr(y, p).statistic),
        "within_person_spearman_median": float(np.median(within)) if within else None,
        "fraction_out_of_distribution": float(
            np.mean([bool(rs.out_of_distribution(prior, r)) for r in rows])
        ),
        "mean_prediction": float(p.mean()),
        "mean_observed": float(y.mean()),
    }


def main():
    t0 = time.time()
    prior = json.loads(PRIOR.read_text())
    events, ok = load()
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset": cs.LICENSES["hall"],
        "target": "iauc-v1-premeal15min-positive-linear-maxgap15",
        "characterisation": characterise(events, ok),
        "reproducibility": reproducibility(ok),
        "reproducibility_by_meal": per_meal_type_reproducibility(ok),
        "personal_ranking": ranking(ok),
        "second_replicate_prediction": predictions(ok, prior),
        "commercial_prior_external_validation": external_validation(ok, prior),
    }
    report["seconds"] = round(time.time() - t0, 1)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "standardized-meals.json"
    path.write_text(
        json.dumps(
            report,
            indent=2,
            default=lambda o: None if isinstance(o, float) and math.isnan(o) else float(o),
        )
    )
    print("wrote", path, report["seconds"], "s")


if __name__ == "__main__":
    main()
