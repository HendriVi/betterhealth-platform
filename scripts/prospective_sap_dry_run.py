"""Dry run of the pre-specified Primary-2 analysis (ml/individual/prospective_analysis.py).

  1. Synthetic operating characteristics (clearly synthetic; no real people):
     - null scenario: responses do not depend on the meal (person level + noise) -> the share of
       simulated trials in which the sign test rejects estimates the false-positive rate;
     - effect scenario: person-specific carbohydrate sensitivity of the size seen in BUT -> power.
     Each trial: n participants, a 14-day-like history (structured contrasts + habitual meals) and
     6 test meals.
  2. Retrospective replay on BUT (CC BY 4.0): history = scorable meals in the first 7 days, test =
     later scorable meals; the exact analysis code is run end to end. This checks the pipeline on
     real data; it is not a prospective result.

Usage: PYTHONPATH=backend:. uv run python scripts/prospective_sap_dry_run.py [--trials 200]
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.individual import prospective_analysis as pa
from ml.research import cohort_series as cs
from scripts.individual_learning_evaluate import records

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research" / "metabolic-intelligence" / "reports"
SEED = 2026
STRUCTURED = [50.0, 50.0, 15.0, 45.0, 75.0, 45.0]


def synthetic_participant(rng, slope_mean: float, n_hist: int, n_test: int = 6):
    level = rng.normal(70, 30)
    slope = rng.normal(slope_mean, 25) if slope_mean else 0.0
    rows = []
    carbs = STRUCTURED + list(rng.uniform(10, 90, n_hist + n_test - len(STRUCTURED)))
    for c in carbs:
        fat = float(rng.uniform(0, 30))
        y = max(0.0, level + slope * (c - 50) / 50 + rng.normal(0, 55))
        rows.append(
            {
                "y": y,
                "carbohydrate": float(c),
                "fat": fat,
                "protein": float(rng.uniform(5, 35)),
                "fiber": float(rng.uniform(0, 10)),
                "baseline_glucose": float(rng.normal(5.4, 0.4)),
                "key": None,
            }
        )
    return rows[:n_hist], rows[n_hist:]


def simulate(
    scenario: str, n: int, trials: int, rng, slope_mean: float = 30.0, n_test: int = 6
) -> dict[str, Any]:
    slope_mean = 0.0 if scenario == "null" else slope_mean
    rejections, props, dmeans = 0, [], []
    for _ in range(trials):
        parts = []
        for _ in range(n):
            hist, test = synthetic_participant(rng, slope_mean, int(rng.integers(12, 26)), n_test)
            parts.append(pa.evaluate_participant(hist, test))
        res = pa.primary2(parts, reps=200)
        rejections += res["decision_rule_1"]["primary_met"]
        props.append(res["proportion_benefit"])
        dmeans.append(res["mean_difference"])
    return {
        "scenario": scenario,
        "carbohydrate_slope_mean_per_50g": slope_mean,
        "participants_per_trial": n,
        "test_meals_per_participant": n_test,
        "trials": trials,
        "rejection_rate": rejections / trials,
        "proportion_benefit_median": float(np.median(props)),
        "mean_difference_median": float(np.median(dmeans)),
    }


def replay_but() -> dict[str, Any]:
    """Also reports test meals per participant, which drives per-participant sign stability."""
    subjects = cs.but_subjects(ROOT / "research" / "raw" / "but")
    ev = cs.meal_events(subjects, quality=False)
    ok = ev[ev.status == "ok"].copy()
    start: dict[Any, Any] = {s.subject_id: pd.Timestamp(s.rows[0][0]) for s in subjects if s.rows}
    parts = []
    for sid, g in ok.groupby("subject_id"):
        g = g.sort_values("at")
        day = (g["at"] - start[sid]).dt.total_seconds() / 86400  # type: ignore[operator]
        hist, test = g[day < 7], g[day >= 7]
        if len(test) == 0:
            continue
        parts.append(pa.evaluate_participant(records(hist), records(test)))
    n_test = [p["n_paired"] for p in parts if p["evaluable"]]
    return {
        "design": "history = scorable meals in days 0-6; test = scorable meals from day 7 on",
        "paired_test_meals_per_participant": {
            "median": float(np.median(n_test)),
            "iqr": [float(np.percentile(n_test, 25)), float(np.percentile(n_test, 75))],
        },
        **pa.primary2(parts),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=200)
    args = ap.parse_args()
    t0 = time.time()
    rng = np.random.default_rng(SEED)
    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "analysis_version": pa.VERSION,
        "power_table_exact": pa.power_table(),
        "synthetic_operating_characteristics": [
            simulate(s, n, args.trials, rng) for s in ("null", "effect") for n in (30, 45)
        ],
        "synthetic_sensitivity_n30": [
            simulate("effect", 30, max(50, args.trials // 2), rng, slope, n_test)
            for slope in (30.0, 60.0, 90.0)
            for n_test in (6, 12)
        ],
        "synthetic_note": "Synthetic participants only; level ~ N(70, 30), slope per 50 g "
        "~ N(mean, 25), residual SD 55, 12-25 history meals, 6 test meals.",
        "retrospective_replay_but": replay_but(),
    }
    report["seconds"] = round(time.time() - t0, 1)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "prospective-sap-dry-run.json"
    path.write_text(json.dumps(report, indent=2, default=float))
    print("wrote", path, report["seconds"], "s")


if __name__ == "__main__":
    main()
