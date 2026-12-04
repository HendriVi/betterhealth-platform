"""Positive/negative controls for personalization using journeys-v1 (synthetic only).

Scenarios:
  heterogeneous  - real between-person differences in carbohydrate sensitivity and offset
  homogeneous    - no between-person differences (slope_sd=0, offset_sd=0)
Design: population fitted on 70% of profiles (CGM weeks 1, 2, 12); remaining profiles are
calibrated on their weeks 1-2 measured meals and evaluated prospectively on week 12.
A sound method should help in the heterogeneous scenario and not in the homogeneous one.

Usage: PYTHONPATH=backend:. uv run python scripts/weizmann_synthetic_validation.py [--n 100]
"""

from __future__ import annotations

import argparse
import json
import math
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from scipy.stats import pearsonr, spearmanr

from ml.adaptive import random_slopes as rs
from ml.research.journeys import VERSION, Scenario, generate, measured_meal_table

OUT = Path(__file__).resolve().parents[1] / "research" / "weizmann" / "reports"


def rows_of(table):
    return [
        {
            "carbohydrate": r["carbohydrate"],
            "fiber": r["fiber"],
            "fat": r["fat"],
            "protein": r["protein"],
            "hour_sin": math.sin(2 * math.pi * r["hour"] / 24),
            "hour_cos": math.cos(2 * math.pi * r["hour"] / 24),
            "baseline_glucose": r["baseline_glucose"]
            if r["baseline_glucose"] is not None
            else math.nan,
        }
        for r in table
    ]


def week(r):
    return (
        datetime.fromisoformat(r["measured_at"]) - datetime(2026, 1, 5, tzinfo=UTC)
    ).days // 7 + 1


def run(n, seed, scenario, label):
    t0 = time.time()
    journeys = generate(n, seed, scenario)
    full = measured_meal_table(journeys)
    table = [r for r in full if r["status"] == "ok"]
    gen_seconds = time.time() - t0
    true = np.array([r["true_iauc"] for r in table])
    meas = np.array([r["measured_iauc"] for r in table])
    ids = sorted({r["subject_id"] for r in table})
    rng = np.random.default_rng(seed)
    test_ids = set(rng.choice(ids, int(0.3 * len(ids)), replace=False))
    train = [r for r in table if r["subject_id"] not in test_ids]
    state = rs.fit_population(
        rows_of(train), [r["measured_iauc"] for r in train], [r["subject_id"] for r in train]
    )
    out_rows = []
    for sid in sorted(test_ids):
        mine = [r for r in table if r["subject_id"] == sid]
        hist = [r for r in mine if week(r) <= 2]
        fut = [r for r in mine if week(r) == 12]
        if len(hist) < 5 or not fut:
            continue
        post = rs.individual_posterior(state, rows_of(hist), [r["measured_iauc"] for r in hist])
        slopes = [p.get("estimate") for p in rs.individual_predict(state, post, rows_of(fut))]
        pop = rs.population_predict(state, rows_of(fut))
        hist_resid = np.array([r["measured_iauc"] for r in hist]) - rs.population_predict(
            state, rows_of(hist)
        )
        shrink = state["tau"]["intercept"] / (
            state["tau"]["intercept"] + state["sigma2"] / len(hist)
        )
        for r, s, p in zip(fut, slopes, pop):
            out_rows.append(
                {
                    "sid": sid,
                    "measured": r["measured_iauc"],
                    "true": r["true_iauc"],
                    "population": max(0.0, p),
                    "random_slopes": s if s is not None else math.nan,
                    "offset": max(0.0, p + shrink * hist_resid.mean()),
                    "individual_mean": float(np.mean([h["measured_iauc"] for h in hist])),
                }
            )
    res: dict = {}
    for m in ["population", "offset", "random_slopes", "individual_mean"]:
        pred = np.array([o[m] for o in out_rows])
        ok = np.isfinite(pred)
        for ref in ["measured", "true"]:
            y = np.array([o[ref] for o in out_rows])[ok]
            res.setdefault(m, {})[f"mae_vs_{ref}"] = float(np.mean(np.abs(y - pred[ok])))
        res[m]["n_abstained"] = int((~ok).sum())
    sids = np.array([o["sid"] for o in out_rows])
    diff = np.array(
        [abs(o["true"] - o["random_slopes"]) - abs(o["true"] - o["population"]) for o in out_rows]
    )
    reps = []
    uniq = np.unique(sids)
    for _ in range(500):
        take = np.concatenate([np.nonzero(sids == s)[0] for s in rng.choice(uniq, len(uniq))])
        reps.append(np.nanmean(diff[take]))
    challenge = {}
    for j in journeys:
        vals = [
            r["measured_iauc"]
            for r in table
            if r["subject_id"] == j["profile_id"] and r["challenge"]
        ]
        if len(vals) >= 2:
            challenge[j["profile_id"]] = vals
    phq_change = [j["phq9_week12"] - j["phq9_baseline"] for j in journeys]
    adherence = [j["adherence"] for j in journeys]
    nc = pearsonr(adherence, phq_change)
    return {
        "scenario": label,
        "parameters": scenario.__dict__,
        "n_profiles": n,
        "generation_seconds": round(gen_seconds, 1),
        "measurement": {
            "n_scored_meals": len(table),
            "n_logged_cgm_meals": sum(1 for r in full if r["status"] != "no_cgm"),
            "true_vs_measured_spearman": float(spearmanr(true, meas).statistic),
            "measured_minus_true_median": float(np.median(meas - true)),
        },
        "prospective_week12": {
            "n_test_profiles": len(uniq),
            "n_test_meals": len(out_rows),
            "methods": res,
            "random_slopes_minus_population_mae_vs_true": {
                "mean": float(np.nanmean(diff)),
                "ci95": [float(np.percentile(reps, 2.5)), float(np.percentile(reps, 97.5))],
            },
        },
        "challenge_repeats": {"n_profiles": len(challenge)},
        "negative_control_phq9": {
            "pearson_adherence_vs_phq9_change": float(nc.statistic),
            "p_value": float(nc.pvalue),
            "construction": "independent by design; p < 0.05 here would be a false positive",
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", type=Path, default=OUT / "synthetic-journeys-validation.json")
    args = ap.parse_args()
    results = [
        run(args.n, args.seed, Scenario(), "heterogeneous"),
        run(args.n, args.seed, Scenario(individual_variation=False), "homogeneous"),
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(UTC).isoformat(),
                "generator": VERSION,
                "synthetic_only": True,
                "seed": args.seed,
                "results": results,
                "interpretation": "Synthetic controls test whether methods detect heterogeneity that exists by "
                "construction; they are not evidence about real people.",
            },
            indent=1,
        )
    )
    print(
        json.dumps(
            [{k: r[k] for k in ["scenario", "measurement", "prospective_week12"]} for r in results],
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
