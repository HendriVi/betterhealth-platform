"""Weizmann-extension scientific evaluation (research only; aggregate outputs only).

Datasets (each analysed within its own participants; nobody is linked across datasets):
  CGMacros 1.0.0 (CC BY-NC-SA 4.0, research only), Duke BIG IDEAs 1.1.3, BUT CGM 1.0.0.
Target: iauc-v1-premeal15min-positive-linear-maxgap15 (positive iAUC, mmol/L*min, 2 h).
All hyperparameters are fixed in advance; no tuning on any evaluation split.

Usage: PYTHONPATH=backend:. uv run python scripts/weizmann_evaluate.py [--quick]
Writes research/weizmann/reports/*.json. No row-level data or model artifacts are written.
"""

from __future__ import annotations

import argparse
import json
import math
import time
import warnings
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import kendalltau, pearsonr, spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNet, LinearRegression, LogisticRegression, Ridge
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold, StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw"
OUT = ROOT / "research" / "weizmann" / "reports"
SEED = 7
TARGET = "iauc-v1-premeal15min-positive-linear-maxgap15"

NUTRITION = ["energy", "carbohydrate", "protein", "fat", "fiber"]
TIME = ["hour_sin", "hour_cos"]
GLUCOSE_STATE = ["baseline_glucose", "glucose_trend_30min"]
PREVIOUS = ["minutes_since_previous_meal", "carb_prior_3h", "carb_prior_6h"]
ACTIVITY = ["hr_pre30_mean", "mets_pre2h_mean"]
DEMOGRAPHIC = ["age", "sex_female", "bmi"]
BLOODWORK = ["hba1c", "fasting_glucose", "fasting_insulin", "triglycerides", "hdl"]
PERSONAL = ["prior_response_mean", "prior_response_count"]
CORE = NUTRITION + TIME + ["baseline_glucose"]


# --- data ------------------------------------------------------------------------------------


def add_time(df):
    df = df.copy()
    df["hour_sin"] = np.sin(2 * np.pi * df["hour"] / 24)
    df["hour_cos"] = np.cos(2 * np.pi * df["hour"] / 24)
    df["at"] = pd.to_datetime(df["measured_at"], utc=True)
    df = df.sort_values(["subject_id", "at"]).reset_index(drop=True)
    # Strictly-earlier personal response history (no leakage of the current/future meals).
    df["prior_response_count"] = df.groupby("subject_id").cumcount().astype(float)
    df["prior_response_mean"] = df.groupby("subject_id")["y"].transform(
        lambda s: s.shift(1).expanding().mean()
    )
    return df


def load_cgmacros(sensor="dexcom"):
    from ml.research.cgmacros import meal_table

    t = meal_table(RAW / "cgmacros" / "data" / "CGMacros", sensor)
    microbiome = ["microbiome_richness"] + [c for c in t.columns if c.startswith("gut_")]
    t["baseline_glucose"] = t["baseline_v1"]
    ok = t[t["status_v1"] == "ok"].copy()
    ok["y"] = ok["iauc_v1"].astype(float)
    return add_time(ok), t, microbiome


def load_duke():
    from ml.research.cgm_cohorts import duke_meal_table

    df, quality = duke_meal_table(RAW / "duke")
    df["y"] = df["iauc"].astype(float)
    df["glucose_trend_30min"] = np.nan
    return add_time(df), quality


def load_but():
    from ml.research.cgm_cohorts import but_meal_table

    df, quality = but_meal_table(RAW / "but")
    df["y"] = df["iauc"].astype(float)
    df["glucose_trend_30min"] = np.nan
    return add_time(df), quality


# --- metrics ---------------------------------------------------------------------------------


def within_spearman(y, p, g, min_n=5):
    vals = []
    for s in np.unique(g):
        m = g == s
        if m.sum() >= min_n and np.std(p[m]) > 0 and np.std(y[m]) > 0:
            vals.append(spearmanr(y[m], p[m]).statistic)
    return (float(np.mean(vals)) if vals else None), len(vals)


def score(y, p, g, boot=200, seed=SEED):
    y, p, g = np.asarray(y, float), np.asarray(p, float), np.asarray(g)
    ok = np.isfinite(p)
    y, p, g = y[ok], p[ok], g[ok]
    out: dict[str, Any] = {
        "n_meals": int(len(y)),
        "n_subjects": int(len(np.unique(g))),
        "mae": float(np.mean(np.abs(y - p))),
        "rmse": float(np.sqrt(np.mean((y - p) ** 2))),
        "r2": float(1 - np.sum((y - p) ** 2) / np.sum((y - y.mean()) ** 2)),
        "pearson_r": float(pearsonr(y, p).statistic) if np.std(p) > 0 else None,
        "spearman": float(spearmanr(y, p).statistic) if np.std(p) > 0 else None,
    }
    ws, n = within_spearman(y, p, g)
    out["within_person_spearman"] = ws
    out["within_person_subjects"] = n
    if np.std(p) > 0:
        slope = np.polyfit(p, y, 1)[0]
        out["calibration_slope"] = float(slope)
    rng = np.random.default_rng(seed)
    subjects = np.unique(g)
    idx = {s: np.nonzero(g == s)[0] for s in subjects}
    maes, rs = [], []
    for _ in range(boot):
        take = np.concatenate([idx[s] for s in rng.choice(subjects, len(subjects))])
        maes.append(np.mean(np.abs(y[take] - p[take])))
        if np.std(p[take]) > 0:
            rs.append(pearsonr(y[take], p[take]).statistic)
    out["mae_ci95_subject_bootstrap"] = [
        float(np.percentile(maes, 2.5)),
        float(np.percentile(maes, 97.5)),
    ]
    if rs:
        out["pearson_ci95_subject_bootstrap"] = [
            float(np.percentile(rs, 2.5)),
            float(np.percentile(rs, 97.5)),
        ]
    return out


def paired_difference(y, a, b, g, boot=500, seed=SEED):
    """MAE(b) - MAE(a) with subject bootstrap; negative means b is better."""
    y, a, b, g = map(np.asarray, (y, a, b, g))
    ok = np.isfinite(a) & np.isfinite(b)
    y, a, b, g = y[ok], a[ok], b[ok], g[ok]
    d = np.abs(y - b) - np.abs(y - a)
    rng = np.random.default_rng(seed)
    subjects = np.unique(g)
    idx = {s: np.nonzero(g == s)[0] for s in subjects}
    reps = [
        d[np.concatenate([idx[s] for s in rng.choice(subjects, len(subjects))])].mean()
        for _ in range(boot)
    ]
    return {
        "n_meals": int(len(y)),
        "n_subjects": int(len(subjects)),
        "mae_difference": float(d.mean()),
        "ci95": [float(np.percentile(reps, 2.5)), float(np.percentile(reps, 97.5))],
    }


# --- models ----------------------------------------------------------------------------------


def models(quick=False):
    imp = lambda: SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)  # noqa: E731
    out = {
        "linear": lambda: make_pipeline(imp(), StandardScaler(), LinearRegression()),
        "ridge": lambda: make_pipeline(imp(), StandardScaler(), Ridge(alpha=10.0)),
        "elastic_net": lambda: make_pipeline(
            imp(), StandardScaler(), ElasticNet(alpha=1.0, l1_ratio=0.5, max_iter=5000)
        ),
        "random_forest": lambda: make_pipeline(
            imp(),
            RandomForestRegressor(
                300 if not quick else 80, min_samples_leaf=5, random_state=SEED, n_jobs=4
            ),
        ),
        "gradient_boosting": lambda: HistGradientBoostingRegressor(
            max_iter=300,
            learning_rate=0.04,
            max_leaf_nodes=15,
            min_samples_leaf=20,
            l2_regularization=1.0,
            random_state=SEED,
        ),
    }
    try:
        from catboost import CatBoostRegressor

        out["catboost"] = lambda: CatBoostRegressor(
            iterations=500 if not quick else 150,
            depth=4,
            learning_rate=0.04,
            l2_leaf_reg=5,
            random_seed=SEED,
            verbose=False,
            thread_count=4,
        )
    except ImportError:
        pass
    try:
        from xgboost import XGBRegressor

        out["xgboost"] = lambda: XGBRegressor(
            n_estimators=400 if not quick else 120,
            max_depth=3,
            learning_rate=0.04,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_weight=5,
            reg_lambda=5,
            random_state=SEED,
            n_jobs=4,
        )
    except ImportError:
        pass
    return out


def fit_predict(make, train, test, features):
    m = make()
    m.fit(train[features].to_numpy(float), train["y"].to_numpy(float))
    return np.asarray(m.predict(test[features].to_numpy(float)), float)


def folds(df, k=5):
    return list(GroupKFold(n_splits=k).split(df, groups=df["subject_id"]))


def oof(df, make, features, k=5):
    pred = np.full(len(df), np.nan)
    for tr, te in folds(df, k):
        pred[te] = fit_predict(make, df.iloc[tr], df.iloc[te], features)
    return pred


def rs_rows(df):
    from ml.adaptive.random_slopes import FIXED_FEATURES

    return [
        {f: (float(r[f]) if f in r and pd.notna(r[f]) else math.nan) for f in FIXED_FEATURES}
        for r in df.to_dict("records")
    ]


# --- analyses --------------------------------------------------------------------------------


def population_comparison(df, features, label, quick):
    """Unseen individuals: 5-fold subject-grouped CV."""
    from ml.adaptive import random_slopes as rs

    y, g = df["y"].to_numpy(), df["subject_id"].to_numpy()
    results: dict[str, Any] = {}
    preds: dict[str, Any] = {}
    pm = np.full(len(df), np.nan)
    carb = np.full(len(df), np.nan)
    energy = np.full(len(df), np.nan)
    hier = np.full(len(df), np.nan)
    for tr, te in folds(df):
        train, test = df.iloc[tr], df.iloc[te]
        pm[te] = train["y"].mean()
        carb[te] = fit_predict(
            lambda: make_pipeline(SimpleImputer(), LinearRegression()),
            train,
            test,
            ["carbohydrate"],
        )
        energy[te] = fit_predict(
            lambda: make_pipeline(SimpleImputer(), LinearRegression()), train, test, ["energy"]
        )
        state = rs.fit_population(rs_rows(train), train["y"].tolist(), train["subject_id"].tolist())
        hier[te] = rs.population_predict(state, rs_rows(test))
    preds.update(
        population_mean=pm,
        carbohydrate_only=carb,
        energy_only=energy,
        hierarchical_fixed_effects=hier,
    )
    for name, make in models(quick).items():
        t0 = time.time()
        preds[name] = oof(df, make, features)
        results.setdefault("_seconds", {})[name] = round(time.time() - t0, 1)
    seconds = results.pop("_seconds")
    for name, p in preds.items():
        results[name] = score(y, p, g)
    best = min(
        (k for k in results if k not in {"population_mean"}), key=lambda k: results[k]["mae"]
    )
    return {
        "dataset": label,
        "design": "unseen individuals: 5-fold GroupKFold by participant",
        "features": features,
        "models": results,
        "fit_seconds": seconds,
        "lowest_mae_model": best,
        "best_vs_population_mean": paired_difference(y, pm, preds[best], g),
        "best_vs_carbohydrate_only": paired_difference(y, carb, preds[best], g),
        "individual_mean": "not estimable for unseen individuals (no personal history)",
    }, preds


def personalization(df, features, label, ks=(5, 10, 20, 40)):
    """Known individuals after calibration. Fixed per-subject test = last 30% of meals;
    history = first k earlier meals. Population components never see test subjects."""
    from ml.adaptive import random_slopes as rs

    rows = []
    for tr, te in folds(df):
        train, test = df.iloc[tr], df.iloc[te]
        gb = HistGradientBoostingRegressor(
            max_iter=300,
            learning_rate=0.04,
            max_leaf_nodes=15,
            min_samples_leaf=20,
            l2_regularization=1.0,
            random_state=SEED,
        ).fit(train[features].to_numpy(float), train["y"].to_numpy(float))
        state = rs.fit_population(rs_rows(train), train["y"].tolist(), train["subject_id"].tolist())
        tau0, sigma2 = state["tau"]["intercept"], state["sigma2"]
        for s, sub in test.groupby("subject_id"):
            sub = sub.sort_values("at")
            n_test = max(3, int(round(0.3 * len(sub))))
            future, past = sub.iloc[-n_test:], sub.iloc[:-n_test]
            gb_future = gb.predict(future[features].to_numpy(float))
            gb_past = gb.predict(past[features].to_numpy(float))
            for k in ks:
                if len(past) < k:
                    continue
                hist = past.iloc[:k]
                resid = hist["y"].to_numpy() - gb_past[:k]
                shrink = tau0 / (tau0 + sigma2 / k)
                post = rs.individual_posterior(state, rs_rows(hist), hist["y"].tolist())
                slopes = [
                    p.get("estimate", math.nan) or math.nan
                    for p in rs.individual_predict(state, post, rs_rows(future))
                ]
                ridge = rs.ridge_predict(
                    state,
                    rs.ridge_to_population(state, rs_rows(hist), hist["y"].tolist()),
                    rs_rows(future),
                )
                for i, (_, r) in enumerate(future.iterrows()):
                    rows.append(
                        {
                            "k": k,
                            "subject": s,
                            "y": r["y"],
                            "population_gb": gb_future[i],
                            "individual_mean": hist["y"].mean(),
                            "gb_plus_shrunken_offset": max(
                                0.0, gb_future[i] + shrink * resid.mean()
                            ),
                            "gb_plus_unshrunk_offset": max(0.0, gb_future[i] + resid.mean()),
                            "random_slopes": slopes[i],
                            "ridge_to_population": ridge[i],
                        }
                    )
    res = pd.DataFrame(rows)
    methods = [
        "population_gb",
        "individual_mean",
        "gb_plus_shrunken_offset",
        "gb_plus_unshrunk_offset",
        "random_slopes",
        "ridge_to_population",
    ]
    curve: dict[int, Any] = {}
    for k, part in res.groupby("k"):
        y, g = part["y"].to_numpy(), part["subject"].to_numpy()
        curve[int(str(k))] = {
            "n_subjects": int(part["subject"].nunique()),
            "n_test_meals": int(len(part)),
            "methods": {m: score(y, part[m].to_numpy(), g, boot=200) for m in methods},
            "vs_population_gb": {
                m: paired_difference(y, part["population_gb"].to_numpy(), part[m].to_numpy(), g)
                for m in methods
                if m != "population_gb"
            },
        }
    verdict: dict = {}
    for k in ks:
        c = curve.get(int(k))
        if c is None or c["n_subjects"] < 5:
            verdict[k] = (
                f"not evaluable: {0 if c is None else c['n_subjects']} participants had >= {k} history meals plus a test set"
            )
            continue
        gains = sorted(m for m, d in c["vs_population_gb"].items() if d["ci95"][1] < 0)
        verdict[k] = gains or "no method showed an improvement whose 95% CI excluded 0"
    return {
        "dataset": label,
        "design": "known individuals; per-subject chronological last-30% test; first k earlier meals as calibration history; subject-grouped 5-fold for population components",
        "features": features,
        "learning_curve": curve,
        "significant_improvements_over_population": verdict,
        "retain_simpler_model_rule": "Individual calibration is adopted only where its CI shows improvement at that k.",
        "multiplicity": f"{5 * len(ks)} method-by-k comparisons without adjustment; isolated CI exclusions may be chance.",
    }


def prospective(df, features, personal, label, quick):
    """Chronological split: every subject's last 30% held out; training uses all earlier meals
    of all subjects (split-by-time, like the HPP 5-day design)."""
    df = df.sort_values(["subject_id", "at"])
    test_mask = np.zeros(len(df), bool)
    for _, idx in df.groupby("subject_id").indices.items():
        n = max(3, int(round(0.3 * len(idx))))
        test_mask[np.asarray(idx)[-n:]] = True
    train, test = df[~test_mask], df[test_mask]
    y, g = test["y"].to_numpy(), test["subject_id"].to_numpy()
    out = {
        "dataset": label,
        "design": "prospective time split (last 30% per participant)",
        "models": {},
    }
    person_mean = test["subject_id"].map(train.groupby("subject_id")["y"].mean()).to_numpy()
    out["models"]["individual_mean_of_earlier_meals"] = score(y, person_mean, g)
    preds = {}
    for name, make in [
        (n, m) for n, m in models(quick).items() if n in {"ridge", "gradient_boosting", "catboost"}
    ]:
        preds[name] = fit_predict(make, train, test, features)
        preds[name + "+personal_history"] = fit_predict(make, train, test, features + personal)
        out["models"][name] = score(y, preds[name], g)
        out["models"][name + "+personal_history"] = score(y, preds[name + "+personal_history"], g)
    out["personal_history_effect"] = {
        n: paired_difference(y, preds[n], preds[n + "+personal_history"], g)
        for n in ["ridge", "gradient_boosting", "catboost"]
        if n in preds
    }
    return out


def ablation(df, groups, label, quick, personal=False):
    """Cumulative feature groups with subject-grouped CV (or time split when personal=True)."""
    from catboost import CatBoostRegressor

    make = lambda: CatBoostRegressor(  # noqa: E731
        iterations=400 if not quick else 120,
        depth=4,
        learning_rate=0.05,
        l2_leaf_reg=5,
        random_seed=SEED,
        verbose=False,
        thread_count=4,
    )
    y, g = df["y"].to_numpy(), df["subject_id"].to_numpy()
    if personal:
        df = df.sort_values(["subject_id", "at"]).reset_index(drop=True)
        y, g = df["y"].to_numpy(), df["subject_id"].to_numpy()
        test_mask = np.zeros(len(df), bool)
        for _, idx in df.groupby("subject_id").indices.items():
            n = max(3, int(round(0.3 * len(idx))))
            test_mask[np.asarray(idx)[-n:]] = True

    def run(features):
        if personal:
            p = np.full(len(df), np.nan)
            p[test_mask] = fit_predict(make, df[~test_mask], df[test_mask], features)
            return p
        return oof(df, make, features)

    steps: list[dict] = []
    features: list[str] = []
    previous: Any = None
    for name, cols in groups:
        features = features + [c for c in cols if c in df.columns]
        p = run(features)
        sel = np.isfinite(p)
        entry = {
            "added": name,
            "n_features": len(features),
            **score(y[sel], p[sel], g[sel], boot=200),
        }
        if previous is not None:
            entry["vs_previous_step"] = paired_difference(y[sel], previous[sel], p[sel], g[sel])
        steps.append(entry)
        previous = p
    full = features
    drop = {}
    full_pred = previous
    for name, cols in groups[1:]:
        reduced = [c for c in full if c not in cols]
        p = run(reduced)
        sel = np.isfinite(p)
        drop[name] = paired_difference(y[sel], full_pred[sel], p[sel], g[sel])
    return {
        "dataset": label,
        "design": "prospective time split"
        if personal
        else "unseen individuals (5-fold GroupKFold)",
        "model": "CatBoost (fixed hyperparameters)",
        "cumulative": steps,
        "leave_one_group_out_from_full": drop,
        "interpretation": "vs_previous_step.mae_difference < 0 means the added group lowered error; "
        "a CI that includes 0 means no demonstrated value.",
    }


def distribution_shift(tables):
    out: dict[str, Any] = {}
    names = list(tables)
    feats = ["energy", "carbohydrate", "protein", "fat", "hour", "baseline_glucose", "y"]
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = tables[names[i]], tables[names[j]]
            smd = {}
            for f in feats:
                if f in a and f in b and a[f].notna().any() and b[f].notna().any():
                    pooled = math.sqrt((a[f].var() + b[f].var()) / 2) or 1.0
                    smd[f] = float((a[f].mean() - b[f].mean()) / pooled)
            X = pd.concat(
                [
                    a[["energy", "carbohydrate", "protein", "fat", "hour", "baseline_glucose"]],
                    b[["energy", "carbohydrate", "protein", "fat", "hour", "baseline_glucose"]],
                ]
            )
            X = X.fillna(X.median())
            lab = np.r_[np.zeros(len(a)), np.ones(len(b))]
            p = np.zeros(len(lab))
            for tr, te in StratifiedKFold(5, shuffle=True, random_state=SEED).split(X, lab):
                m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)).fit(
                    X.iloc[tr], lab[tr]
                )
                p[te] = m.predict_proba(X.iloc[te])[:, 1]
            out[f"{names[i]}__vs__{names[j]}"] = {
                "standardized_mean_difference": smd,
                "domain_classifier_auc": float(roc_auc_score(lab, p)),
                "target_mean": [float(a["y"].mean()), float(b["y"].mean())],
            }
    return out


def external(tables, quick):
    feats = [
        "energy",
        "carbohydrate",
        "protein",
        "fat",
        "fiber",
        "hour_sin",
        "hour_cos",
        "baseline_glucose",
    ]
    out: dict[str, Any] = {}
    pairs = [("cgmacros", "duke"), ("duke", "cgmacros"), ("cgmacros", "but"), ("duke", "but")]
    for src, dst in pairs:
        a, b = tables[src], tables[dst]
        res = {
            "population_mean_of_source": score(
                b["y"], np.full(len(b), a["y"].mean()), b["subject_id"]
            )
        }
        for name, make in models(quick).items():
            if name in {"ridge", "gradient_boosting", "catboost"}:
                res[name] = score(b["y"], fit_predict(make, a, b, feats), b["subject_id"])
        out[f"{src}->{dst}"] = res
    out["notes"] = [
        "BUT has no fiber: source-median imputation (training only).",
        "Different sensors, logging protocols and populations; no participant overlap or linkage.",
    ]
    return out


def conventions(raw, label):
    both = raw[(raw.status_v1 == "ok") & (raw.status_zeevi == "ok")]
    return {
        "dataset": label,
        "v1": TARGET,
        "zeevi": "iauc-zeevi2015op-premeal30min-positive-linear-maxgap20",
        "status_counts_v1": raw["status_v1"].value_counts().to_dict(),
        "status_counts_zeevi": raw["status_zeevi"].value_counts().to_dict(),
        "n_scored_both": int(len(both)),
        "spearman_v1_vs_zeevi": float(spearmanr(both.iauc_v1, both.iauc_zeevi).statistic),
        "median_ratio_zeevi_over_v1": float(
            np.nanmedian((both.iauc_zeevi / both.iauc_v1.replace(0, np.nan)).to_numpy(float))
        ),
        "note": "Zeevi operational convention reconstructed from the 2015 methods (30-min median baseline, 90-min prior-meal exclusion); not the original code.",
    }


def sensors(dex_raw, lib_raw):
    """Dexcom (5-min) vs Libre (15-min) on the same meals. The v1 convention needs dense
    pre-meal sampling and rejects most 15-min Libre windows, so agreement uses the Zeevi
    convention (30-min baseline, 20-min gap tolerance) for both sensors."""
    key = ["subject_id", "measured_at"]
    v1_lib_ok = float((lib_raw["status_v1"] == "ok").mean())
    v1_dex_ok = float((dex_raw["status_v1"] == "ok").mean())
    cols = key + ["status_zeevi", "iauc_zeevi"]
    m = dex_raw[cols].merge(lib_raw[cols], on=key, suffixes=("_dex", "_lib"))
    m = m[(m.status_zeevi_dex == "ok") & (m.status_zeevi_lib == "ok")]
    taus = []
    for _, s in m.groupby("subject_id"):
        if len(s) >= 5:
            taus.append(kendalltau(s.iauc_zeevi_dex, s.iauc_zeevi_lib).statistic)
    return {
        "convention_used": "iauc-zeevi2015op-premeal30min-positive-linear-maxgap20",
        "fraction_scorable_under_v1": {"dexcom": v1_dex_ok, "libre": v1_lib_ok},
        "n_meals_both_sensors_scored": int(len(m)),
        "n_subjects": int(m.subject_id.nunique()),
        "spearman_across_meals": float(spearmanr(m.iauc_zeevi_dex, m.iauc_zeevi_lib).statistic),
        "within_person_kendall_tau_median": float(np.median(taus)) if taus else None,
        "within_person_kendall_tau_iqr": [
            float(np.percentile(taus, 25)),
            float(np.percentile(taus, 75)),
        ]
        if taus
        else None,
        "n_subjects_tau": len(taus),
        "reference": "Howard et al. 2020: Dexcom vs Libre meal ranking Kendall tau 0.43 (abstract-level)",
        "note": "Libre reduced to native 15-min samples; Dexcom to 5-min. Same meals, same people.",
    }


def sensitivity_study(n=120):
    from app.glucose.processing import CONVENTION, sensitivity

    from ml.research.cgmacros import native_series

    root = RAW / "cgmacros" / "data" / "CGMacros"
    rng = np.random.default_rng(SEED)
    results = []
    files = sorted(root.glob("CGMacros-*/CGMacros-*.csv"))
    for pick in rng.choice(len(files), min(len(files), 30), replace=False):
        path = files[int(pick)]
        d = pd.read_csv(path)
        d.columns = [c.strip() for c in d.columns]
        d["at"] = pd.to_datetime(d["Timestamp"], errors="coerce", utc=True)
        d = d.dropna(subset=["at"]).sort_values("at")
        glucose = native_series(d, "Dexcom GL", 5)
        meals = [t.to_pydatetime() for t in d.loc[d["Meal Type"].notna(), "at"]]
        for at in rng.choice(len(meals), min(len(meals), max(1, n // 30)), replace=False):
            s = sensitivity(glucose, meals[at], [t for t in meals if t != meals[at]], CONVENTION)
            if s["status"] == "ok":
                results.append(s)
    agg: dict = {"n_meals": len(results)}
    for key in ["meal_time_shift_minutes"]:
        shifts: dict[str, list] = {}
        for r in results:
            for k, v in r[key].items():
                if v.get("relative_change") is not None:
                    shifts.setdefault(k, []).append(abs(v["relative_change"]))
        agg[key] = {
            k: {"median_abs_relative_change": float(np.median(v)), "n": len(v)}
            for k, v in shifts.items()
        }
    for key in ["sensor_noise_sd_mmol_l"]:
        noise: dict[str, list] = {}
        for r in results:
            for k, v in r[key].items():
                if v.get("relative_sd") is not None:
                    noise.setdefault(k, []).append(v["relative_sd"])
        agg[key] = {
            k: {"median_relative_sd": float(np.median(v)), "n": len(v)} for k, v in noise.items()
        }
    for key in ["halved_sampling", "random_20pct_missing"]:
        entries = [r[key] for r in results if isinstance(r.get(key), dict)]
        changes = [e["relative_change"] for e in entries if e.get("relative_change") is not None]
        agg[key] = {
            "median_abs_relative_change": float(np.median(np.abs(changes))) if changes else None,
            "n_scored": len(changes),
            "n_no_longer_scorable": sum(1 for e in entries if e.get("status") != "ok"),
        }
    alt: dict[str, list] = {}
    for r in results:
        for name, e in (r.get("alternative_conventions") or {}).items():
            if e.get("relative_change") is not None:
                alt.setdefault(name, []).append(e["relative_change"])
    agg["alternative_conventions"] = {
        k: {"median_relative_change": float(np.median(v)), "n": len(v)} for k, v in alt.items()
    }
    return agg


def repeated_meals(df):
    from app.glucose.processing import reproducibility

    keys = (
        df[["subject_id", "energy", "carbohydrate", "protein", "fat", "fiber"]]
        .round(1)
        .astype(str)
        .agg("|".join, axis=1)
    )
    groups = {k: v.tolist() for k, v in df.groupby(keys)["y"] if len(v) >= 2}
    r = reproducibility(groups)
    return {
        "definition": "Same participant, identical logged energy/macronutrients (rounded 0.1); not verified identical foods",
        "n_groups": len(groups),
        "n_meals": int(sum(len(v) for v in groups.values())),
        "icc1": r.get("icc1"),
        "within_sd": r.get("within_sd"),
        "median_cv_percent": float(
            np.median(
                [s["cv_percent"] for s in r["groups"].values() if s["cv_percent"] is not None]
            )
        )
        if r["groups"]
        else None,
        "reference": "Zeevi 2015 standardized-meal replicate correlations R=0.71-0.77",
    }


def knn_memory(df, pop_pred, k=3):
    """Within-person memory: predict a meal from the k most similar strictly-earlier meals."""
    scale = {"carbohydrate": 30.0, "protein": 20.0, "fat": 20.0, "fiber": 5.0}
    rows = []
    df = df.assign(pop=pop_pred)
    for s, sub in df.sort_values("at").groupby("subject_id"):
        sub = sub.reset_index(drop=True)
        for i in range(3, len(sub)):
            past = sub.iloc[:i]
            dist = sum(((past[c] - sub.loc[i, c]) / v) ** 2 for c, v in scale.items()) ** 0.5
            near = past.loc[dist.nsmallest(k).index]
            rows.append(
                {
                    "subject": s,
                    "y": sub.loc[i, "y"],
                    "population": sub.loc[i, "pop"],
                    "individual_mean": past["y"].mean(),
                    "knn_memory": near["y"].mean(),
                    "nearest_distance": float(dist.min()),
                    "comparable": bool(dist.min() <= 1.0),
                }
            )
    r = pd.DataFrame(rows)
    out: dict[str, Any] = {}
    for name, part in [("all", r), ("comparable_only(distance<=1)", r[r.comparable])]:
        if len(part) < 20:
            continue
        y, g = part["y"].to_numpy(), part["subject"].to_numpy()
        out[name] = {
            "methods": {
                m: score(y, part[m].to_numpy(), g, boot=200)
                for m in ["population", "individual_mean", "knn_memory"]
            },
            "knn_vs_population": paired_difference(
                y, part["population"].to_numpy(), part["knn_memory"].to_numpy(), g
            ),
            "knn_vs_individual_mean": paired_difference(
                y, part["individual_mean"].to_numpy(), part["knn_memory"].to_numpy(), g
            ),
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    started = datetime.now(UTC).isoformat()
    meta = {
        "generated_at": started,
        "target": TARGET,
        "research_only": True,
        "licenses": {
            "cgmacros": "CC-BY-NC-SA-4.0 (non-commercial research only)",
            "duke": "PhysioNet ODC-By 1.0",
            "but": "PhysioNet CC BY 4.0",
        },
        "hyperparameters": "fixed in advance; no tuning on evaluation splits",
        "quick_mode": args.quick,
    }

    def write(name, payload):
        (OUT / name).write_text(json.dumps({**meta, **payload}, indent=1, default=float))
        print("wrote", name, flush=True)

    cg, cg_raw, microbiome = load_cgmacros("dexcom")
    _, lib_raw, _ = load_cgmacros("libre")
    duke, duke_q = load_duke()
    but, but_q = load_but()
    tables = {"cgmacros": cg, "duke": duke, "but": but}
    print({k: (len(v), v.subject_id.nunique()) for k, v in tables.items()}, flush=True)

    cg_feats = NUTRITION + TIME + GLUCOSE_STATE + PREVIOUS + ACTIVITY + DEMOGRAPHIC + BLOODWORK
    pop_cg, pop_preds = population_comparison(cg, cg_feats, "cgmacros", args.quick)
    pop_cg_core, _ = population_comparison(cg, CORE, "cgmacros (core features)", args.quick)
    pop_duke, _ = population_comparison(duke, CORE, "duke", args.quick)
    write(
        "population-models.json",
        {
            "results": [pop_cg, pop_cg_core, pop_duke],
            "cohort_quality": {"duke": duke_q, "but": but_q},
        },
    )

    pers = [personalization(cg, CORE, "cgmacros"), personalization(duke, CORE, "duke")]
    write(
        "personalization.json",
        {
            "results": pers,
            "prior_negative_findings_preserved": {
                "phase4": "No individual calibration gain at 5/10/20/40 meals (Duke/BUT); only two BUT participants reached 40 meals",
            },
        },
    )

    prosp = [
        prospective(cg, cg_feats, PERSONAL, "cgmacros", args.quick),
        prospective(duke, CORE, PERSONAL, "duke", args.quick),
    ]
    groups = [
        ("nutrition", NUTRITION),
        ("time_of_day", TIME),
        ("glucose_state", GLUCOSE_STATE),
        ("previous_meals", PREVIOUS),
        ("activity_heart_rate", ACTIVITY),
        ("demographics_anthropometrics", DEMOGRAPHIC),
        ("bloodwork", BLOODWORK),
        ("microbiome", microbiome),
    ]
    abl_unseen = ablation(cg, groups, "cgmacros", args.quick)
    abl_time = ablation(
        cg,
        groups + [("personal_response_history", PERSONAL)],
        "cgmacros",
        args.quick,
        personal=True,
    )
    write(
        "ablation.json",
        {
            "unseen_individuals": abl_unseen,
            "prospective_with_history": abl_time,
            "prospective_models": prosp,
        },
    )
    write(
        "diagnostic-value.json",
        {
            "basis": "leave-one-group-out MAE change from the full CatBoost model (positive = removing the group hurts)",
            "unseen_individuals": abl_unseen["leave_one_group_out_from_full"],
            "prospective_with_history": abl_time["leave_one_group_out_from_full"],
            "minimum_dataset_rule": "A group is retained only if its removal raises MAE with a CI excluding 0 in the relevant design.",
            "microbiome_note": "CGMacros microbiome is binary presence (1,979 taxa, summarized as richness) plus vendor functional scores; sampling time relative to meals unknown.",
        },
    )
    write(
        "external-validation.json",
        {
            "external": external(tables, args.quick),
            "distribution_shift": distribution_shift(tables),
        },
    )
    write(
        "response-sensitivity.json",
        {
            "conventions": conventions(cg_raw, "cgmacros"),
            "sensor_agreement": sensors(cg_raw, lib_raw),
            "perturbation_sensitivity": sensitivity_study(),
            "repeated_meals": repeated_meals(cg),
        },
    )
    write(
        "food-memory.json",
        {
            "cgmacros": knn_memory(cg, pop_preds["gradient_boosting"]),
            "design": "within-person, strictly earlier meals; population = subject-grouped OOF gradient boosting",
        },
    )


if __name__ == "__main__":
    main()
