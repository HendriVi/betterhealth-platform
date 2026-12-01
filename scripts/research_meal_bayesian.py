import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error

from ml.research.bayesian import fit_hierarchical, posterior_predict

if __name__ == "__main__":
    table = pd.read_csv("research/processed/duke-meals.csv.gz")
    groups = table.subject_id.unique()
    rng = np.random.default_rng(42)
    holdout = set(rng.choice(groups, max(3, len(groups) // 4), replace=False))
    train = table[~table.subject_id.isin(holdout)]
    test = table[table.subject_id.isin(holdout)]
    cols = ["carbohydrate", "protein", "fat", "fiber", "energy", "hour", "baseline_glucose"]
    prep = SimpleImputer()
    X = prep.fit_transform(train[cols])
    Xt = prep.transform(test[cols])
    fit = fit_hierarchical(
        X, np.log1p(train.iauc), train.subject_id.tolist(), draws=1000, tune=1000
    )
    fit.posterior.to_netcdf("research/artifacts/duke-hierarchical.nc")
    latent = posterior_predict(fit, Xt, test.subject_id.tolist())
    # Student-t tails in log space can be extreme. Quantiles/medians avoid undefined exp-tail means.
    median = np.maximum(0, np.expm1(np.median(latent, axis=1)))
    lower = np.maximum(0, np.expm1(np.quantile(latent, 0.025, axis=1)))
    upper = np.maximum(0, np.expm1(np.quantile(latent, 0.975, axis=1)))
    result = {
        "research_only": True,
        "n_train_meals": len(train),
        "n_test_meals": len(test),
        "n_test_subjects": len(holdout),
        "mae": float(mean_absolute_error(test.iauc, median)),
        "interval95_coverage": float(np.mean((test.iauc >= lower) & (test.iauc <= upper))),
        "diagnostics": fit.diagnostics,
        "comparison_limitation": "Single held-out-patient split, not directly comparable to baseline pooled 5-fold scores; no tuning on holdout",
        "target": "positive-only acute iAUC, log1p Student-t reference",
        "limitations": [
            "Small 16-person source cohort with selected clean meal windows",
            "No microbiome measurements",
            "No psychiatric or chronic intervention outcome bridge",
            "Continuous approximation and prior/likelihood sensitivity require further study",
        ],
    }
    Path("research/reports/duke-bayesian.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
