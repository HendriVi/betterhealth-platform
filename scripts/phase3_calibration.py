"""Fixed 2013 fit/calibration split; 2015 and new 2017 cycles never fit calibration."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer

from ml.adaptive.calibration import calibrate, calibrated_interval, posterior_summary
from ml.research.bayesian import fit_hierarchical, posterior_predict
from ml.research.harmonize import harmonize_nhanes


def evaluate(fit, prep, frame, features, state):
    target = frame.loc[frame.phq9.notna() & (frame.fasting_weight > 0)].copy()
    # Prefix survey strata by cycle: a similarly numbered stratum in another cycle
    # is not the same latent population group.
    groups = (target.cohort.astype(str) + ":" + target.survey_stratum.astype(str)).tolist()
    draws = posterior_predict(fit, prep.transform(target[features]), groups)
    center, lo, hi = posterior_summary(draws)
    clo, chi = calibrated_interval(draws, state)
    y = target.phq9.to_numpy()
    return {
        "n": len(y),
        "mae": float(np.mean(np.abs(y - center))),
        "raw_coverage95": float(np.mean((lo <= y) & (y <= hi))),
        "calibrated_coverage95": float(np.mean((clo <= y) & (y <= chi))),
        "raw_mean_interval_width": float(np.mean(hi - lo)),
        "calibrated_mean_interval_width": float(np.mean(chi - clo)),
        "negative_raw_lower_bound_fraction": float(np.mean(lo < 0)),
        "phq9_zero_fraction": float(np.mean(y == 0)),
        "metrics_weighting": "unweighted; not survey-population inference",
    }


if __name__ == "__main__":
    root = Path("research/phase3")
    (root / "artifacts").mkdir(exist_ok=True)
    dev = pd.read_csv("research/processed/nhanes-2013.csv.gz")
    eligible = dev.loc[dev.phq9.notna() & (dev.fasting_weight > 0)].sample(n=600, random_state=42)
    fit_frame, cal = eligible.iloc[:450].copy(), eligible.iloc[450:].copy()
    assert not set(fit_frame.subject_id) & set(cal.subject_id)
    features = ["homa_ir", "hba1c_percent", "bmi", "sleep_hours", "age"]
    prep = SimpleImputer()
    X = prep.fit_transform(fit_frame[features])
    groups = (fit_frame.cohort.astype(str) + ":" + fit_frame.survey_stratum.astype(str)).tolist()
    fit = fit_hierarchical(X, fit_frame.phq9.to_numpy(), groups, draws=1000, tune=1000)
    fit.posterior.to_netcdf(root / "artifacts/nhanes-calibration-posterior.nc")
    calibration_draws = posterior_predict(
        fit,
        prep.transform(cal[features]),
        (cal.cohort.astype(str) + ":" + cal.survey_stratum.astype(str)).tolist(),
        seed=43,
    )
    state = calibrate(calibration_draws, cal.phq9.to_numpy())
    report = {
        "research_only": True,
        "n_fit": len(fit_frame),
        "calibration": state,
        "diagnostics": fit.diagnostics,
        "tests": {},
        "limitations": [
            "Conformal marginal guarantees require exchangeability, not established across NHANES cycles",
            "Unweighted exploratory model; fit 450 rather than Phase 2 600, so not an isolated calibration ablation",
            "Continuous Student-t does not respect bounded zero-heavy PHQ9 scores; negative lower bounds retained for audit",
            "No clinical calibration, diagnosis probability, disease-specific or treatment efficacy claim",
        ],
    }
    for year, suffix in [(2015, "I"), (2017, "J")]:
        target = harmonize_nhanes("research/raw/nhanes", year, suffix)
        report["tests"][str(year)] = evaluate(fit, prep, target, features, state)
    (root / "reports/interval-calibration.json").write_text(json.dumps(report, indent=2))
    (root / "artifacts/nhanes-calibration-preprocessing.json").write_text(
        json.dumps(
            {
                "features": features,
                "imputer_statistics": prep.statistics_.tolist(),
                "x_mean": fit.x_mean.tolist(),
                "x_scale": fit.x_scale.tolist(),
                "y_mean": fit.y_mean,
                "y_scale": fit.y_scale,
                "groups": fit.groups,
                "fit_subject_ids": fit_frame.subject_id.tolist(),
                "calibration_subject_ids": cal.subject_id.tolist(),
                "calibration": state,
                "research_only": True,
            },
            indent=2,
        )
    )
    print(json.dumps(report, indent=2), flush=True)
