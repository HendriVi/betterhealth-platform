"""Empirical copula simulation. No differential privacy or causal validity is claimed."""

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp, norm, rankdata
from sklearn.neighbors import NearestNeighbors

RANGES = {
    "age": (18, 85),
    "sex_code": (1, 2),
    "bmi": (12, 65),
    "fasting_glucose_mmol_l": (2, 30),
    "fasting_insulin_uiu_ml": (0.1, 150),
    "hba1c_percent": (3, 18),
    "triglycerides_mg_dl": (10, 2000),
    "hdl_mg_dl": (5, 150),
    "sleep_hours": (2, 14),
    "phq9": (0, 27),
}


def fit_generator(frame, columns):
    if len(frame) < 100 or not set(columns) <= set(frame):
        raise ValueError("At least 100 empirical records and supported columns required")
    x = frame[columns].copy()
    missing = x.isna().mean().to_dict()
    x = x.fillna(x.median())
    if x.isna().any().any():
        raise ValueError("Empty empirical marginal")
    latent = np.column_stack([norm.ppf((rankdata(x[c]) - 0.5) / len(x)) for c in columns])
    covariance = np.corrcoef(latent, rowvar=False) * 0.9 + np.eye(len(columns)) * 0.1
    quantiles = {c: np.quantile(x[c], np.linspace(0.01, 0.99, 101)).tolist() for c in columns}
    return {
        "version": "empirical-copula-v1",
        "columns": columns,
        "covariance": covariance.tolist(),
        "quantiles": quantiles,
        "missing_fractions": missing,
        "n_fit": len(frame),
        "limitations": "Median-imputed empirical rank correlations; not causal; not differentially private; tail truncation 1–99%",
    }


def generate_population(state, n=100, seed=42, scenario="empirical", missing=False):
    if not 1 <= n <= 10000:
        raise ValueError("Population count must be 1–10000")
    rng = np.random.default_rng(seed)
    cols = state["columns"]
    z = rng.multivariate_normal(np.zeros(len(cols)), state["covariance"], size=n)
    u = norm.cdf(z)
    out = pd.DataFrame(
        {
            c: np.interp(u[:, i], np.linspace(0, 1, 101), state["quantiles"][c])
            for i, c in enumerate(cols)
        }
    )
    for c in out:
        if c in RANGES:
            out[c] = out[c].clip(*RANGES[c])
    if "sex_code" in out:
        out["sex_code"] = out.sex_code.round()
    if "phq9" in out:
        out["phq9"] = out.phq9.round()
    assumptions = []
    if scenario == "insulin_resistance":
        out["fasting_insulin_uiu_ml"] = (out.fasting_insulin_uiu_ml * 1.5).clip(0.1, 150)
        assumptions.append(
            "Insulin multiplier 1.5 is a robustness scenario, not an estimated intervention effect"
        )
    elif scenario in {
        "bipolar",
        "psychiatric_medication",
        "differing_nutrition_response",
        "metabolic_syndrome",
    }:
        assumptions.append(
            "Scenario label only: the source has no validated causal/disorder-specific generator for this condition; no psychiatric outcome shift imposed"
        )
    elif scenario != "empirical":
        raise ValueError("Unsupported scenario")
    if {"fasting_glucose_mmol_l", "fasting_insulin_uiu_ml"} <= set(cols):
        out["homa_ir"] = out.fasting_glucose_mmol_l * out.fasting_insulin_uiu_ml / 22.5
    if missing:
        for c in cols:
            out.loc[rng.random(n) < state["missing_fractions"][c], c] = np.nan
    out["synthetic"] = True
    out["scenario"] = scenario
    out["synthetic_id"] = [f"SYNTHETIC-{seed}-{i:05}" for i in range(n)]
    return out, {
        "synthetic": True,
        "not_clinical_validation": True,
        "assumptions": assumptions,
        "source_n": state["n_fit"],
    }


def assess_generator(real, synthetic, columns):
    a = real[columns].fillna(real[columns].median())
    b = synthetic[columns].fillna(real[columns].median())
    scale = np.maximum(a.std().to_numpy(), 1e-6)
    distances = (
        NearestNeighbors(n_neighbors=1)
        .fit(a.to_numpy() / scale)
        .kneighbors(b.to_numpy() / scale)[0][:, 0]
    )
    return {
        "ks_by_variable": {c: float(ks_2samp(a[c], b[c]).statistic) for c in columns},
        "correlation_mae": float(np.nanmean(np.abs(a.corr().to_numpy() - b.corr().to_numpy()))),
        "minimum_scaled_nearest_neighbor_distance": float(distances.min()),
        "exact_complete_row_matches": int((distances < 1e-10).sum()),
        "representation": {
            "real_female_fraction": float((a.sex_code == 2).mean()) if "sex_code" in a else None,
            "synthetic_female_fraction": float((b.sex_code == 2).mean())
            if "sex_code" in b
            else None,
            "real_age60plus_fraction": float((a.age >= 60).mean()) if "age" in a else None,
            "synthetic_age60plus_fraction": float((b.age >= 60).mean()) if "age" in b else None,
        },
        "privacy_limitation": "Nearest-neighbor checks are diagnostics, not a privacy guarantee. No DP; membership/attribute attacks and disclosure review remain required.",
    }
