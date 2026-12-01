import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error

from ml.research.bayesian import fit_hierarchical, posterior_predict
from ml.research.causal import transport_check
from ml.research.synthetic import assess_generator, fit_generator, generate_population

if __name__ == "__main__":
    dev = pd.read_csv("research/processed/nhanes-2013.csv.gz")
    test = pd.read_csv("research/processed/nhanes-2015.csv.gz")
    cols = ["homa_ir", "hba1c_percent", "bmi", "sleep_hours", "age"]
    eligible = dev.loc[dev.phq9.notna() & (dev.fasting_weight > 0)].sample(n=600, random_state=42)
    target = test.loc[test.phq9.notna() & (test.fasting_weight > 0)]
    prep = SimpleImputer()
    X = prep.fit_transform(eligible[cols])
    Xt = prep.transform(target[cols])
    fit = fit_hierarchical(
        X, eligible.phq9.to_numpy(), eligible.survey_stratum.tolist(), draws=1000, tune=1000
    )
    fit.posterior.to_netcdf("research/artifacts/nhanes-hierarchical.nc")
    draws = posterior_predict(fit, Xt, target.survey_stratum.tolist())
    report = {
        "research_only": True,
        "n_train": len(eligible),
        "n_temporal_holdout": len(target),
        "features": cols,
        "mae": float(mean_absolute_error(target.phq9, draws.mean(1))),
        "interval95_coverage": float(
            np.mean(
                (target.phq9.to_numpy() >= np.quantile(draws, 0.025, axis=1))
                & (target.phq9.to_numpy() <= np.quantile(draws, 0.975, axis=1))
            )
        ),
        "diagnostics": fit.diagnostics,
        "transport": transport_check(eligible, target, cols),
        "limitations": [
            "600-person training subset; unweighted exploratory Student-t regression, not NHANES population inference",
            "Outcome is depression symptom burden only; do not transfer to bipolar/schizophrenia",
            "Normal/Student-t continuous score model; not validated diagnostic probability",
        ],
    }
    Path("research/reports/nhanes-bayesian.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2), flush=True)
    columns = [
        "age",
        "sex_code",
        "bmi",
        "fasting_glucose_mmol_l",
        "fasting_insulin_uiu_ml",
        "hba1c_percent",
        "triglycerides_mg_dl",
        "hdl_mg_dl",
        "sleep_hours",
        "phq9",
    ]
    source = dev.loc[dev.fasting_weight > 0, columns]
    state = fit_generator(source, columns)
    synth, manifest = generate_population(state, 1000, 42)
    synth.to_csv("research/processed/empirical-synthetic.csv.gz", index=False)
    Path("research/artifacts/generator.json").write_text(json.dumps(state))
    Path("research/reports/synthetic-validation.json").write_text(
        json.dumps(
            {"manifest": manifest, "fidelity": assess_generator(source, synth, columns)}, indent=2
        )
    )
