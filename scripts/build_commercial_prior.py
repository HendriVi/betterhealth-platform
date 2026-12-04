"""Build the commercially licensable experimental population prior (Duke + BUT only).

Sources: Duke BIG IDEAs 1.1.3 (ODC-By 1.0) and BUT CGM 1.0.0 (CC BY 4.0); both permit commercial
use and derived models with attribution. CGMacros (CC BY-NC-SA 4.0) is excluded by construction.
The two datasets are pooled for fitting; participants are never linked across datasets.

The artifact is EXPERIMENTAL and research-only (allowed_uses: research). Commercial licensing of
the training data does not make the model clinically valid: its leave-one-dataset-out validation
is written into the manifest and is weak (see documentation/metabolic-intelligence-results.md).

Usage:
  PYTHONPATH=backend:. uv run python scripts/build_commercial_prior.py            # build only
  PYTHONPATH=backend:. uv run python scripts/build_commercial_prior.py --install  # also copy to
      <MODEL_ARTIFACT_ROOT>/precision/population-state.json (refuses to overwrite without --force)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from app.glucose.processing import CONVENTION
from scipy.stats import spearmanr

from ml.adaptive import random_slopes as rs
from ml.research import cohort_series as cs

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw"
OUT = ROOT / "research" / "metabolic-intelligence" / "artifacts"
NAME = "population-prior-duke-but-v1"


def table(subjects):
    ev = cs.meal_events(subjects, CONVENTION, quality=False)
    ok = ev[ev.status == "ok"].copy()
    ok["hour_sin"] = np.sin(2 * np.pi * ok.hour / 24)
    ok["hour_cos"] = np.cos(2 * np.pi * ok.hour / 24)
    return ok.reset_index(drop=True)


def rows(df):
    return [
        {f: (float(r[f]) if pd.notna(r[f]) else math.nan) for f in rs.FIXED_FEATURES}
        for r in df.to_dict("records")
    ]


def external(train, test):
    state = rs.fit_population(rows(train), train.y.tolist(), train.subject_id.tolist())
    p = np.maximum(rs.population_predict(state, rows(test)), 0)
    y = test.y.to_numpy(float)
    within = []
    for _, sub in test.assign(p=p).groupby("subject_id"):
        if len(sub) >= 5 and sub.p.std() > 0:
            within.append(spearmanr(sub.y, sub.p).statistic)
    ood = sum(1 for r in rows(test) if rs.out_of_distribution(state, r))
    return {
        "n_meals": len(test),
        "n_subjects": int(test.subject_id.nunique()),
        "mae": float(np.mean(np.abs(y - p))),
        "mae_target_mean_oracle": float(np.mean(np.abs(y - y.mean()))),
        "r2": float(1 - np.sum((y - p) ** 2) / np.sum((y - y.mean()) ** 2)),
        "within_person_spearman_median": float(np.median(within)) if within else None,
        "fraction_out_of_distribution": ood / len(test),
    }


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--install", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    duke, but = table(cs.duke_subjects(RAW / "duke")), table(cs.but_subjects(RAW / "but"))
    pooled = pd.concat([duke, but], ignore_index=True)
    state = rs.fit_population(rows(pooled), pooled.y.tolist(), pooled.subject_id.tolist())
    n_patients = len(state.pop("training_patients"))
    personalization = None
    report = ROOT / "research" / "metabolic-intelligence" / "reports" / "individual-learning.json"
    if report.exists():
        r = json.loads(report.read_text())
        personalization = {
            "but_with_duke_only_prior": {
                k: (v.get("methods") or {}).get("external-prior-random-slopes")
                for k, v in r["datasets"]["but"]["design_a_fixed_test"].items()
                if v.get("methods")
            },
            "note": "Personalised random-slopes posterior with a prior from the OTHER commercial "
            "dataset, compared against individual-only learners (individual-learning.json).",
        }
    manifest: dict = {
        "artifact": NAME,
        "model": rs.VERSION,
        "created_at": datetime.now(UTC).isoformat(),
        "target_convention": CONVENTION,
        "feature_version": "precision-row-v1",
        "source_datasets": [
            {
                "key": k,
                **{
                    f: cs.LICENSES[k][f]
                    for f in ["dataset", "license", "commercial_use", "attribution"]
                },
                "checksums_file_sha256": file_sha(RAW / k / "SHA256SUMS.txt"),
            }
            for k in ("duke", "but")
        ],
        "excluded_datasets": [
            {"key": "cgmacros", "reason": "CC BY-NC-SA 4.0: non-commercial; never used here"},
            {"key": "shanghai", "reason": "No licence stated in the current figshare record"},
        ],
        "dataset_license": "ODC-By-1.0 AND CC-BY-4.0",
        "commercial_use_permitted": True,
        "commercial_use_conditions": "Attribution notices for both sources must accompany any "
        "product or report using this artifact; indicate that responses were derived.",
        "allowed_uses": ["research"],
        "clinical_use": False,
        "training": {
            "n_meals": len(pooled),
            "n_patients": n_patients,
            "datasets_pooled_not_linked": True,
        },
        "validation": {
            "leave_one_dataset_out": {
                "duke->but": external(duke, but),
                "but->duke": external(but, duke),
            },
            "personalization": personalization,
            "verdict": "Weak: population predictions transfer between the two datasets only at "
            "about the level of a constant target mean; use as an experimental prior only.",
        },
        "limitations": [
            "Healthy, mostly young adults; no diabetes, no medication data.",
            "Free-living app logs with substantial timestamp uncertainty.",
            "BUT has no fiber; median-imputed.",
            "Not a DayTwo or Weizmann algorithm and not validated for clinical use.",
        ],
    }
    state["manifest"] = manifest
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{NAME}.json"
    text = json.dumps(state, indent=2, sort_keys=True, default=float)
    path.write_text(text)
    (OUT / f"{NAME}.json.sha256").write_text(hashlib.sha256(text.encode()).hexdigest() + "\n")
    print("wrote", path)
    print(json.dumps(state["manifest"]["validation"]["leave_one_dataset_out"], indent=2))
    if args.install:
        from app.core.config import get_settings

        target = Path(get_settings().model_artifact_root) / "precision" / "population-state.json"
        if target.exists() and not args.force:
            raise SystemExit(f"{target} exists; pass --force to replace it")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        print("installed", target)


if __name__ == "__main__":
    main()
