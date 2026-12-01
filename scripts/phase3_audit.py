import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ml.adaptive.phenotypes import enrich
from ml.research.baselines import CONVENTIONAL, METABOLIC

root = Path("research/phase3")


def numeric_summary(frame, features):
    return {
        c: {
            "n_observed": int(frame[c].notna().sum()),
            "missing_fraction": float(frame[c].isna().mean()),
            "mean": float(frame[c].mean()) if frame[c].notna().any() else None,
            "sd": float(frame[c].std()) if frame[c].notna().any() else None,
        }
        for c in features
    }


report: dict = {
    "research_only": True,
    "nhanes": {},
    "acute_meals": {},
    "instrument_bridge": {
        "source": "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2015/DataFiles/GLU_I.htm",
        "2013_C501_to_2015_C311_mg_dl": "Y=1.023X-0.5108",
        "scope": "Analytic sensitivity bridge, not a patient lab correction or explanation of all model error",
    },
    "temporal_alignment": {
        "NHANES": "Same-cycle cross-sectional measures, dietary recall past 24h vs PHQ past 2wk vs laboratory visit; no individual prospective psychiatric outcome",
        "CGM": "Isolated 2h post-meal windows, >=2 premeal and >=9 postmeal samples, <=15min gaps, <=5min endpoint extension; positive-only trapezoids with exact zero crossings",
        "timezones": "Source shifted/local-naive CGM dates use an analysis axis only; not verified universal clock/meal scheduling",
    },
    "known_feature_limits": [
        "Acute phase2 population models do not use microbiome, medication, previous meals, sleep or activity despite framework support",
        "BUT fiber entirely absent and training-imputed; carbohydrate calculation/source definitions and self-report differ",
        "Phase2 Bayesian PHQ continuous Student-t has negative bounds and zero-heavy bounded outcome; convergence is not calibration",
        "NHANES fasting subsample selection and complete-case interaction analyses may select participants",
        "BMI/blood pressure/sleep already in conventional baseline; glucose, insulin and HOMA are highly dependent; no biomarker causal interpretation",
    ],
}
for year, suffix in [(2013, "H"), (2015, "I"), (2017, "J")]:
    d = enrich("research/raw/nhanes", year, suffix)
    e = d[d.phq9.notna() & (d.fasting_weight > 0)]
    summary = {
        "n_adults": len(d),
        "n_eligible": len(e),
        "eligible_fraction": len(e) / len(d),
        "phq_zero_fraction": float((e.phq9 == 0).mean()),
        "features": numeric_summary(
            e, CONVENTIONAL + METABOLIC + ["psychiatric_medication_proxy", "hscrp_mg_l"]
        ),
        "homa_glucose_insulin_correlations": e[
            ["homa_ir", "fasting_glucose_mmol_l", "fasting_insulin_uiu_ml"]
        ]
        .corr()
        .to_dict(),
    }
    report["nhanes"][str(year)] = summary
frames = {s: pd.read_csv(f"research/processed/{s}-meals.csv.gz") for s in ["duke", "but"]}
features = ["iauc", "carbohydrate", "protein", "fat", "fiber", "energy", "hour", "baseline_glucose"]
for s, d in frames.items():
    report["acute_meals"][s] = {
        "n": len(d),
        "n_people": d.subject_id.nunique(),
        "duplicate_subject_time": int(d[["subject_id", "measured_at"]].duplicated().sum()),
        "features": numeric_summary(d, features),
        "eligible_patients_by_history": {
            str(n): int((d.groupby("subject_id").size() >= n + 5).sum()) for n in [5, 10, 20, 40]
        },
    }
a, b = frames.values()
report["acute_meals"]["standardized_mean_difference_but_minus_duke"] = {
    f: float((b[f].mean() - a[f].mean()) / np.sqrt((b[f].var() + a[f].var()) / 2))
    if a[f].notna().any() and b[f].notna().any()
    else None
    for f in features
}
report["source_inventory"] = {
    str(p.relative_to(Path("."))): {
        "bytes": p.stat().st_size,
        "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
    }
    for base in ["backend/app", "backend/migrations", "ml", "scripts"]
    for p in Path(base).rglob("*.py")
}
(root / "reports/scientific-audit.json").write_text(json.dumps(report, indent=2, allow_nan=False))
print("Source and numerical scientific audit saved")
