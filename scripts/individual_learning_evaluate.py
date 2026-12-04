"""Evaluate individual-only learners (ml/individual) on real data (aggregate outputs only).

Datasets, each analysed within its own participants (nobody linked across datasets):
  Duke BIG IDEAs 1.1.3 (ODC-By), BUT CGM 1.0.0 (CC BY 4.0)  -> commercially usable evidence
  CGMacros 1.0.0 (CC BY-NC-SA 4.0)                          -> research-only, reported separately
Target: iauc-v1-premeal15min-positive-linear-maxgap15. All settings fixed in advance.

Designs
  A  fixed test: per person the chronologically last 30% (>= 3) meals are the test set; the first
     k earlier meals are the history (k = 5, 10, 20, 40, 60); evaluated where >= 5 people qualify.
  B  prequential: every meal predicted from all of that person's strictly earlier meals;
     learning curves by history size; minimum data and failure conditions.
Comparators: the person's own mean (primary reference), a within-dataset population model
(context only: it needs other people's data) and, in design A, an external commercially usable
prior (random-slopes-eb-v1 fitted on the other commercial dataset).

Usage: PYTHONPATH=backend:. uv run python scripts/individual_learning_evaluate.py [--quick]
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
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold

from ml.individual import learners as L
from ml.research import cohort_series as cs

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw"
OUT = ROOT / "research" / "metabolic-intelligence" / "reports"
SEED = 11
KS = (5, 10, 20, 40, 60)
BINS = [(3, 4), (5, 9), (10, 19), (20, 39), (40, 59), (60, 10_000)]
POP_FEATURES = [
    "energy",
    "carbohydrate",
    "protein",
    "fat",
    "fiber",
    "hour_sin",
    "hour_cos",
    "baseline_glucose",
]
METHODS = list(L.ALL)


def records(df):
    cols = [
        "y",
        "carbohydrate",
        "fat",
        "protein",
        "fiber",
        "energy",
        "baseline_glucose",
        "key",
        "hour",
    ]
    return [
        {c: (None if (isinstance(v, float) and math.isnan(v)) else v) for c, v in zip(cols, r)}
        for r in df[cols].itertuples(index=False, name=None)
    ]


def load(dataset):
    loader = {
        "duke": lambda: cs.duke_subjects(RAW / "duke"),
        "but": lambda: cs.but_subjects(RAW / "but"),
        "cgmacros": lambda: cs.cgmacros_subjects(RAW / "cgmacros" / "data" / "CGMacros"),
    }[dataset]
    events = cs.meal_events(loader())
    ok = events[events.status == "ok"].copy()
    ok["hour_sin"] = np.sin(2 * np.pi * ok.hour / 24)
    ok["hour_cos"] = np.cos(2 * np.pi * ok.hour / 24)
    ok["usable"] = (ok.ts_confidence != "low") & ~ok.contamination_flags.str.contains(
        "compression|signal_gap", regex=True
    )
    return ok.sort_values(["subject_id", "at"]).reset_index(drop=True)


def boot_diff(d, g, reps=500, seed=SEED):
    d, g = np.asarray(d, float), np.asarray(g)
    subjects = np.unique(g)
    idx = {s: np.nonzero(g == s)[0] for s in subjects}
    rng = np.random.default_rng(seed)
    vals = [
        d[np.concatenate([idx[s] for s in rng.choice(subjects, len(subjects))])].mean()
        for _ in range(reps)
    ]
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def summarize(part: pd.DataFrame, methods, reference="individual-mean-v1"):
    out: dict[str, Any] = {}
    for m in methods:
        est = part[f"{m}__est"]
        answered = est.notna()
        sub = part[answered]
        entry: dict[str, Any] = {
            "answered_fraction": float(answered.mean()) if len(part) else None,
            "n_answered": int(answered.sum()),
            "n_subjects_answered": int(sub.subject_id.nunique()),
        }
        if len(sub) >= 10:
            err = (sub.y - sub[f"{m}__est"]).abs()
            entry["mae"] = float(err.mean())
            entry["coverage90"] = float(
                ((sub.y >= sub[f"{m}__lo"]) & (sub.y <= sub[f"{m}__hi"])).mean()
            )
            entry["median_interval_width"] = float((sub[f"{m}__hi"] - sub[f"{m}__lo"]).median())
            if m != reference:
                both = part[answered & part[f"{reference}__est"].notna()]
                if len(both) >= 10 and both.subject_id.nunique() >= 3:
                    d = (both.y - both[f"{m}__est"]).abs() - (
                        both.y - both[f"{reference}__est"]
                    ).abs()
                    entry["vs_individual_mean"] = {
                        "n_meals": int(len(both)),
                        "n_subjects": int(both.subject_id.nunique()),
                        "mae_difference": float(d.mean()),
                        "ci95_subject_bootstrap": boot_diff(d, both.subject_id),
                    }
            if "population__est" in part:
                both = sub[sub["population__est"].notna()]
                if len(both) >= 10 and both.subject_id.nunique() >= 3:
                    d = (both.y - both[f"{m}__est"]).abs() - (
                        both.y - both["population__est"]
                    ).abs()
                    entry["vs_within_dataset_population_model"] = {
                        "mae_difference": float(d.mean()),
                        "ci95_subject_bootstrap": boot_diff(d, both.subject_id),
                    }
        out[m] = entry
    return out


def population_oof(df):
    """Within-dataset population model (context only): subject-grouped 5-fold."""
    pred = np.full(len(df), np.nan)
    feats = [f for f in POP_FEATURES if df[f].notna().any()]
    X, y = df[feats].to_numpy(float), df.y.to_numpy(float)
    for tr, te in GroupKFold(5).split(X, y, df.subject_id):
        model = HistGradientBoostingRegressor(
            max_iter=300,
            learning_rate=0.04,
            max_leaf_nodes=15,
            min_samples_leaf=20,
            l2_regularization=1.0,
            random_state=SEED,
        ).fit(X[tr], y[tr])
        pred[te] = model.predict(X[te])
    return np.maximum(pred, 0)


def put(row, name, result):
    if result["status"] == "estimated":
        row[f"{name}__est"] = result["estimate"]
        row[f"{name}__lo"], row[f"{name}__hi"] = result["interval90"]
    else:
        row[f"{name}__est"] = row[f"{name}__lo"] = row[f"{name}__hi"] = np.nan
        row[f"{name}__why"] = result["reason"]


# --- design A ---------------------------------------------------------------------------------


def rs_rows(df):
    from ml.adaptive.random_slopes import FIXED_FEATURES

    return [
        {f: (float(r[f]) if pd.notna(r[f]) else math.nan) for f in FIXED_FEATURES}
        for r in df.to_dict("records")
    ]


def external_prior(train_tables):
    from ml.adaptive import random_slopes as rs

    t = pd.concat(train_tables)
    return rs.fit_population(rs_rows(t), t.y.tolist(), t.subject_id.tolist())


def design_a(df, prior=None, methods=METHODS):
    from ml.adaptive import random_slopes as rs

    rows = []
    for sid, sub in df.groupby("subject_id"):
        sub = sub.sort_values("at")
        n_test = max(3, int(round(0.3 * len(sub))))
        past, test = sub.iloc[:-n_test], sub.iloc[-n_test:]
        test_rec = records(test)
        for k in KS:
            if len(past) < k:
                continue
            hist = records(past.iloc[:k])
            post = (
                rs.individual_posterior(prior, rs_rows(past.iloc[:k]), past.y.iloc[:k].tolist())
                if prior
                else None
            )
            ext = rs.individual_predict(prior, post, rs_rows(test)) if prior else None
            for i, q in enumerate(test_rec):
                row = {
                    "k": k,
                    "subject_id": sid,
                    "y": q["y"],
                    "population__est": test.population.iloc[i],
                }
                for m in methods:
                    put(row, m, L.ALL[m](hist, q))
                if ext is not None:
                    e = ext[i]
                    if e["status"] == "estimated" and e.get("interval"):
                        lo, hi = e["interval"]
                        # 95% interval -> 90% via normal approximation for comparability
                        half = (hi - lo) / 2 * (1.6449 / 1.96)
                        put(
                            row,
                            "external-prior-random-slopes",
                            {
                                "status": "estimated",
                                "estimate": max(0, e["estimate"]),
                                "interval90": [
                                    max(0, e["estimate"] - half),
                                    max(0, e["estimate"] + half),
                                ],
                            },
                        )
                    else:
                        put(
                            row,
                            "external-prior-random-slopes",
                            {"status": "abstained", "reason": e.get("reason", "abstained")},
                        )
                rows.append(row)
    res = pd.DataFrame(rows)
    names = methods + (["external-prior-random-slopes"] if prior else [])
    curve = {}
    for k in KS:
        part = res[res.k == k] if len(res) else res
        n = int(part.subject_id.nunique()) if len(part) else 0
        if n < 5:
            curve[str(k)] = {
                "status": "not evaluable",
                "n_subjects": n,
                "reason": f"{n} participants had >= {k} history meals plus a test set (minimum 5)",
            }
            continue
        curve[str(k)] = {
            "n_subjects": n,
            "n_test_meals": int(len(part)),
            "methods": summarize(part, names),
        }
    return curve


# --- design B ---------------------------------------------------------------------------------


def design_b(df, methods=METHODS, quality_filtered=False):
    rows = []
    for sid, sub in df.groupby("subject_id"):
        rec = records(sub)
        usable = sub.usable.tolist()
        for i in range(1, len(rec)):
            hist = [r for r, u in zip(rec[:i], usable[:i]) if u] if quality_filtered else rec[:i]
            row = {
                "subject_id": sid,
                "i": i,
                "history": len(hist),
                "y": rec[i]["y"],
                "population__est": sub.population.iloc[i],
                "usable": usable[i],
                "ts_confidence": sub.ts_confidence.iloc[i],
            }
            for m in methods:
                put(row, m, L.ALL[m](hist, rec[i]))
            rows.append(row)
    return pd.DataFrame(rows)


def curves(res, methods):
    out = {}
    for lo, hi in BINS:
        part = res[(res.history >= lo) & (res.history <= hi)]
        label = f"{lo}-{hi}" if hi < 10_000 else f"{lo}+"
        n = int(part.subject_id.nunique())
        if n < 5:
            out[label] = {"status": "not evaluable", "n_subjects": n}
            continue
        out[label] = {
            "n_subjects": n,
            "n_meals": int(len(part)),
            "methods": summarize(part, methods),
        }
    return out


def minimum_data(curve, methods):
    out = {}
    for m in methods:
        better, calibrated = None, None
        for label, c in curve.items():
            e = (c.get("methods") or {}).get(m)
            if not e:
                continue
            v = e.get("vs_individual_mean")
            if better is None and v and v["ci95_subject_bootstrap"][1] < 0:
                better = label
            if (
                calibrated is None
                and e.get("coverage90") is not None
                and 0.85 <= e["coverage90"] <= 0.95
                and e.get("answered_fraction", 0) >= 0.5
            ):
                calibrated = label
        out[m] = {
            "first_history_bin_better_than_own_mean": better or "not reached in available data",
            "first_history_bin_with_calibrated_intervals_and_50pct_answered": calibrated
            or "not reached",
        }
    return out


def per_subject_curves(res, methods, min_meals=15):
    out = []
    for sid, sub in res.groupby("subject_id"):
        if len(sub) < min_meals:
            continue
        curves_by_method: dict[str, list] = {}
        entry = {"n_meals": int(len(sub)), "curves": curves_by_method}
        for m in methods:
            pts = []
            for lo, hi in BINS:
                part = sub[(sub.history >= lo) & (sub.history <= hi) & sub[f"{m}__est"].notna()]
                if len(part) >= 3:
                    pts.append(
                        {
                            "bin": f"{lo}-{hi}",
                            "mae": float((part.y - part[f"{m}__est"]).abs().mean()),
                            "n": int(len(part)),
                        }
                    )
            curves_by_method[m] = pts
        out.append(entry)  # anonymous: no subject identifiers in reports
    return out


def failure_conditions(res, df, method="individual-bayes-v1", reference="individual-mean-v1"):
    per = []
    for sid, sub in res[res.history >= 10].groupby("subject_id"):
        both = sub[sub[f"{method}__est"].notna() & sub[f"{reference}__est"].notna()]
        if len(both) < 5:
            continue
        person = df[df.subject_id == sid]
        rep = person.groupby("key").size()
        per.append(
            {
                "gain": float(
                    (
                        (both.y - both[f"{method}__est"]).abs()
                        - (both.y - both[f"{reference}__est"]).abs()
                    ).mean()
                ),
                "n_meals": len(person),
                "carb_sd": float(person.carbohydrate.std()),
                "response_sd": float(person.y.std()),
                "response_mean": float(person.y.mean()),
                "carb_response_spearman": float(
                    spearmanr(person.carbohydrate, person.y, nan_policy="omit").statistic
                ),
                "fraction_low_timestamp_confidence": float((person.ts_confidence == "low").mean()),
                "fraction_meals_repeated": float(rep[rep >= 2].sum() / len(person)),
            }
        )
    p = pd.DataFrame(per)
    if len(p) < 6:
        return {"status": "not evaluable", "n_subjects": len(p)}
    assoc = {
        c: {"spearman_with_gain": float(spearmanr(p[c], p.gain, nan_policy="omit").statistic)}
        for c in p.columns
        if c != "gain"
    }
    return {
        "method": method,
        "reference": reference,
        "definition": "per-person mean (|error method| - |error own mean|) over predictions with >= 10 history meals; negative = method helps",
        "n_subjects": len(p),
        "fraction_subjects_helped": float((p.gain < 0).mean()),
        "median_gain": float(p.gain.median()),
        "associations": assoc,
        "note": "Exploratory, small n, no multiplicity adjustment.",
    }


def error_by_quality(
    res, methods=("individual-mean-v1", "individual-bayes-v1", "repeated-meal-v1")
):
    out = {}
    for conf, part in res[res.history >= 5].groupby("ts_confidence"):
        out[conf] = {
            m: {
                "n": int(part[f"{m}__est"].notna().sum()),
                "mae": float((part.y - part[f"{m}__est"]).abs().mean())
                if part[f"{m}__est"].notna().sum() >= 10
                else None,
            }
            for m in methods
        }
    return out


def prior_sensitivity(df):
    out = {}
    for scale in (0.5, 1.0, 2.0):
        errs, cover = [], []
        for _, sub in df.groupby("subject_id"):
            rec = records(sub)
            for i in range(5, len(rec)):
                r = L.individual_bayes(rec[:i], rec[i], prior_scale=scale)
                if r["status"] == "estimated":
                    errs.append(abs(rec[i]["y"] - r["estimate"]))
                    cover.append(r["interval90"][0] <= rec[i]["y"] <= r["interval90"][1])
        out[f"prior_sd_x{scale}"] = {
            "n": len(errs),
            "mae": float(np.mean(errs)),
            "coverage90": float(np.mean(cover)),
        }
    return out


def reproducibility(df):
    from app.glucose.quality import reproducibility_assessment

    out = {}
    for label, part in [
        ("all_meals", df),
        ("excluding_low_timestamp_confidence", df[df.ts_confidence != "low"]),
    ]:
        groups = {
            f"{s}|{k}": g.y.tolist()
            for (s, k), g in part.groupby(["subject_id", "key"])
            if len(g) >= 2
        }
        r = reproducibility_assessment(groups)
        vals = [v for v in r["groups"].values() if v.get("cv_percent") is not None]
        # one-way ICC across repeat groups
        from app.glucose.processing import reproducibility as icc_fn

        icc = icc_fn(groups).get("icc1") if len(groups) >= 3 else None
        out[label] = {
            "n_groups": len(groups),
            "n_meals": int(sum(len(v) for v in groups.values())),
            "icc1": icc,
            "median_cv_percent": float(np.median([v["cv_percent"] for v in vals]))
            if vals
            else None,
            "fraction_reproducible": float(np.mean([v["status"] == "reproducible" for v in vals]))
            if vals
            else None,
            "pooled_within_sd": r["pooled_within_sd"],
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    started = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    tables = {d: load(d) for d in ("duke", "but", "cgmacros")}
    if args.quick:
        tables = {d: t[t.subject_id.isin(t.subject_id.unique()[:12])] for d, t in tables.items()}
    for t in tables.values():
        t["population"] = population_oof(t)
    priors = {
        "duke": ("but", external_prior([tables["but"]])),
        "but": ("duke", external_prior([tables["duke"]])),
        "cgmacros": ("duke+but", external_prior([tables["duke"], tables["but"]])),
    }
    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "version": L.VERSION,
        "target": "iauc-v1-premeal15min-positive-linear-maxgap15 (mmol/L*min)",
        "priors": L.PRIORS,
        "feature_scales": L.SCALES,
        "interval_level": L.LEVEL,
        "datasets": {},
    }
    for name, df in tables.items():
        t0 = time.time()
        prior_name, prior = priors[name]
        res_b = design_b(df)
        res_q = design_b(
            df,
            ["individual-mean-v1", "individual-bayes-v1", "repeated-meal-v1", "individual-auto-v1"],
            quality_filtered=True,
        )
        curve_b = curves(res_b, METHODS)
        report["datasets"][name] = {
            "license": cs.LICENSES[name]["license"],
            "commercially_usable_evidence": cs.LICENSES[name]["commercial_use"],
            "n_subjects": int(df.subject_id.nunique()),
            "n_meals": int(len(df)),
            "meals_per_subject": df.groupby("subject_id")
            .size()
            .describe()[["min", "50%", "max"]]
            .tolist(),
            "design_a_fixed_test": design_a(df, prior),
            "design_a_external_prior": f"random-slopes-eb-v1 fitted on {prior_name} (commercially usable sources only)",
            "design_b_prequential": curve_b,
            "minimum_data": minimum_data(curve_b, METHODS),
            "per_subject_learning_curves": per_subject_curves(
                res_b, ["individual-mean-v1", "individual-bayes-v1", "individual-auto-v1"]
            ),
            "failure_conditions": failure_conditions(res_b, df),
            "error_by_timestamp_confidence": error_by_quality(res_b),
            "quality_filtered_history": {
                "policy": "history excludes low timestamp-confidence, compression-artefact and signal-gap meals; evaluated on all later meals",
                "curve": curves(
                    res_q,
                    [
                        "individual-mean-v1",
                        "individual-bayes-v1",
                        "repeated-meal-v1",
                        "individual-auto-v1",
                    ],
                ),
            },
            "abstention_reasons": {
                m: res_b[f"{m}__why"].value_counts().head(5).to_dict()
                for m in METHODS
                if f"{m}__why" in res_b
            },
            "prior_sensitivity": prior_sensitivity(df)
            if name != "cgmacros" or not args.quick
            else None,
            "repeated_meal_reproducibility": reproducibility(df),
            "seconds": round(time.time() - t0, 1),
        }
        print(name, "done", round(time.time() - t0, 1), "s", flush=True)
    report["seconds"] = round(time.time() - started, 1)
    path = OUT / ("individual-learning-quick.json" if args.quick else "individual-learning.json")
    path.write_text(json.dumps(report, indent=2, default=float))
    print("wrote", path)


if __name__ == "__main__":
    main()
