import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.mixture import GaussianMixture
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.research.baselines import METABOLIC

if __name__ == "__main__":
    frame = pd.read_csv("research/processed/nhanes-2013.csv.gz")
    frame = frame.loc[frame.phq9.notna() & (frame.fasting_weight > 0)]
    prep = make_pipeline(SimpleImputer(), StandardScaler())
    X = prep.fit_transform(frame[METABOLIC])
    models = [
        GaussianMixture(
            n_components=k, covariance_type="full", reg_covar=0.01, n_init=3, random_state=42
        ).fit(X)
        for k in [2, 3, 4]
    ]
    selected = min(models, key=lambda m: m.bic(X))
    probabilities = selected.predict_proba(X)
    latent = {
        "method": "Gaussian mixture latent metabolic phenotypes; unweighted exploratory, not diagnoses",
        "n": len(frame),
        "n_components": selected.n_components,
        "bic_by_components": {str(m.n_components): float(m.bic(X)) for m in models},
        "component_weights": selected.weights_.tolist(),
        "mean_membership_entropy": float(
            -(probabilities * np.log(np.maximum(probabilities, 1e-12))).sum(axis=1).mean()
        ),
        "counts": pd.Series(selected.predict(X)).value_counts().sort_index().to_dict(),
        "limitations": "BIC-selected statistical groups require stability, subgroup and external validation; no psychiatric etiology or treatment response is inferred",
    }
    path = Path("research/reports/nhanes-baselines.json")
    report = json.loads(path.read_text())
    report["phenotypes"]["latent_mixture"] = latent
    path.write_text(json.dumps(report, indent=2))
    joblib.dump(
        {"preprocess": prep, "mixture": selected, "features": METABOLIC, "research_only": True},
        "research/artifacts/nhanes-phenotypes.joblib",
    )
    print(
        "Latent metabolic mixture fitted:",
        latent["n_components"],
        "components; no clinical phenotype claim",
    )
