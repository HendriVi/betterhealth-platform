"""Compare quality-v1 and quality-v2 timestamp confidence (settings fixed before running).

Development set: Hall 2018 standardized meals (meal starts set by the study). v2 was motivated by
the v1 failure there, so its improvement on Hall is in-sample by construction.

Test sets (free-living; the true meal time is unknown): Duke, BUT (commercially usable) and
CGMacros (research-only). A timing flag that carries information should mark repeated meals
whose responses disagree. For each person x repeated-meal group, every pair of scorable responses
is compared by its relative disagreement |a - b| / mean(a, b); pairs where either meal is rated
"low" are "flagged". Reported per version: share of meals rated low, mean relative disagreement
of flagged and unflagged pairs and their ratio (participant-bootstrap 95% CI), and the
reproducibility left after excluding low-rated meals. Relative disagreement is inflated for
flat (small) responses, so the absolute difference |a - b| is reported as a second metric.

Usage: PYTHONPATH=backend:. uv run python scripts/quality_v2_evaluate.py
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from app.glucose.quality import QUALITY_V2, QUALITY_VERSION

from ml.research import cohort_series as cs
from scripts.individual_learning_evaluate import reproducibility

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw"
OUT = ROOT / "research" / "metabolic-intelligence" / "reports"
SEED = 17
LOADERS = {
    "hall": lambda: cs.hall_subjects(RAW / "hall2018"),
    "duke": lambda: cs.duke_subjects(RAW / "duke"),
    "but": lambda: cs.but_subjects(RAW / "but"),
    "cgmacros": lambda: cs.cgmacros_subjects(RAW / "cgmacros" / "data" / "CGMacros"),
}


def pairs(ok: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (sid, _), g in ok.groupby(["subject_id", "key"]):
        if len(g) < 2:
            continue
        for (_, a), (_, b) in combinations(g.iterrows(), 2):
            m = (a.y + b.y) / 2
            if m <= 0:
                continue
            rows.append(
                {
                    "subject_id": sid,
                    "disagreement": abs(a.y - b.y) / m,
                    "absolute_difference": abs(a.y - b.y),
                    "flagged": a.ts_confidence == "low" or b.ts_confidence == "low",
                }
            )
    return pd.DataFrame(rows)


def discrimination(
    p: pd.DataFrame, reps: int = 1000, column: str = "disagreement"
) -> dict[str, Any]:
    if p.empty or p.flagged.all() or not p.flagged.any():
        return {"n_pairs": len(p), "evaluable": False}
    rng = np.random.default_rng(SEED)
    subjects = p.subject_id.unique()
    idx = {s: np.nonzero(p.subject_id.to_numpy() == s)[0] for s in subjects}

    def ratio(d):
        f, u = d[d.flagged][column], d[~d.flagged][column]
        return f.mean() / u.mean() if len(f) and len(u) and u.mean() > 0 else np.nan

    boots = []
    for _ in range(reps):
        take = np.concatenate([idx[s] for s in rng.choice(subjects, len(subjects))])
        boots.append(ratio(p.iloc[take]))
    boots = [b for b in boots if np.isfinite(b)]
    return {
        "evaluable": True,
        "n_pairs": len(p),
        "n_flagged_pairs": int(p.flagged.sum()),
        "metric": column,
        "flagged": float(p[p.flagged][column].mean()),
        "unflagged": float(p[~p.flagged][column].mean()),
        "ratio_flagged_over_unflagged": float(ratio(p)),
        "ratio_ci95": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))],
    }


def main():
    t0 = time.time()
    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "versions": [QUALITY_VERSION, QUALITY_V2],
        "target": "iauc-v1-premeal15min-positive-linear-maxgap15",
        "datasets": {},
    }
    for name, loader in LOADERS.items():
        subjects = loader()
        entry: dict[str, Any] = {
            "license": cs.LICENSES[name]["license"],
            "role": "development (standardized, timed meals)" if name == "hall" else "test",
        }
        for version in (QUALITY_VERSION, QUALITY_V2):
            ev = cs.meal_events(subjects, quality_version=version)
            ok = ev[ev.status == "ok"]
            entry[version] = {
                "confidence_distribution_all_meals": ev.ts_confidence.value_counts(normalize=True)
                .round(3)
                .to_dict(),
                "fraction_low_scorable_meals": float((ok.ts_confidence == "low").mean()),
                "repeated_meal_discrimination": discrimination(pairs(ok)),
                "repeated_meal_discrimination_absolute": discrimination(
                    pairs(ok), column="absolute_difference"
                ),
                "reproducibility": reproducibility(ok),
            }
        report["datasets"][name] = entry
        print(name, round(time.time() - t0, 1), "s")
    report["seconds"] = round(time.time() - t0, 1)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "quality-v2.json"
    path.write_text(json.dumps(report, indent=2, default=float))
    print("wrote", path)


if __name__ == "__main__":
    main()
