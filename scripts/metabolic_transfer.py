"""Why do meal-response models fail across datasets? (aggregate research outputs only)

Datasets analysed separately; nobody linked across datasets. CGMacros (CC BY-NC-SA 4.0) results
are research-only. All settings fixed in advance; external validation subjects never contribute
to any fitted parameter except where a design states "few-shot calibration subjects", which are
disjoint from the evaluated subjects.

Usage: PYTHONPATH=backend:. uv run python scripts/metabolic_transfer.py [--quick]
"""

from __future__ import annotations

import argparse
import json
import time
import warnings
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from app.glucose.processing import CONVENTION, HARMONIZED_CONVENTION
from scipy.stats import kendalltau, spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.research import cohort_series as cs

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw"
OUT = ROOT / "research" / "metabolic-intelligence" / "reports"
SEED = 13
FEATURES = ["carbohydrate", "protein", "fat", "fiber", "hour_sin", "hour_cos", "baseline_glucose"]
SHIFTS = (-20, -10, -5, 0, 5, 10, 20)


def subjects(quick):
    s = {
        "duke": cs.duke_subjects(RAW / "duke"),
        "but": cs.but_subjects(RAW / "but"),
        "cgmacros": cs.cgmacros_subjects(RAW / "cgmacros" / "data" / "CGMacros"),
        "cgmacros-libre": cs.cgmacros_subjects(RAW / "cgmacros" / "data" / "CGMacros", "libre"),
    }
    if quick:
        s = {k: v[:12] for k, v in s.items()}
    return s


def prepare(events):
    ok = events[events.status == "ok"].copy()
    ok["hour_sin"] = np.sin(2 * np.pi * ok.hour / 24)
    ok["hour_cos"] = np.cos(2 * np.pi * ok.hour / 24)
    return ok.reset_index(drop=True)


def within_spearman(y, p, g, min_n=5):
    vals = []
    for s in np.unique(g):
        m = g == s
        if m.sum() >= min_n and np.std(p[m]) > 0 and np.std(y[m]) > 0:
            vals.append(spearmanr(y[m], p[m]).statistic)
    return float(np.median(vals)) if vals else None


def metrics(y, p, g):
    y, p, g = np.asarray(y, float), np.maximum(np.asarray(p, float), 0), np.asarray(g)
    return {
        "mae": float(np.mean(np.abs(y - p))),
        "r2": float(1 - np.sum((y - p) ** 2) / np.sum((y - y.mean()) ** 2)),
        "spearman": float(spearmanr(y, p).statistic) if np.std(p) > 0 else None,
        "within_person_spearman_median": within_spearman(y, p, g),
    }


# --- characterization ---------------------------------------------------------------------------


def characterize(name, subs, events):
    ok = events[events.status == "ok"]
    days = sum(
        max(
            1.0,
            (max(m["at"] for m in s.meals) - min(m["at"] for m in s.meals)).total_seconds() / 86400,
        )
        for s in subs
        if s.meals
    )
    info = pd.DataFrame([s.info for s in subs])
    slopes = []
    for _, sub in ok.groupby("subject_id"):
        sub = sub.dropna(subset=["carbohydrate"])
        if len(sub) >= 8 and sub.carbohydrate.std() > 5:
            slopes.append(float(np.polyfit(sub.carbohydrate / 10, sub.y, 1)[0]))
    carbs = events.carbohydrate.dropna()
    return {
        "license": cs.LICENSES[name.split("-")[0]]["license"],
        "sensor": subs[0].sensor if subs else None,
        "sampling_interval_minutes": cs.sampling_interval(subs),
        "n_subjects": len(subs),
        "n_logged_meals": int(len(events)),
        "logged_meals_per_day": float(len(events) / days),
        "fraction_scorable_v1": float((events.status == "ok").mean()),
        "status_counts": events.status.value_counts().to_dict(),
        "carbohydrate_g": {
            "median": float(carbs.median()),
            "iqr": [float(carbs.quantile(0.25)), float(carbs.quantile(0.75))],
        },
        "energy_kcal_median": float(events.energy.median()),
        "fiber_recorded_fraction": float(events.fiber.notna().mean()),
        "carbohydrate_integer_fraction": float((carbs.round(0) == carbs).mean()),
        "meal_hour_median": float(events.hour.median()),
        "baseline_glucose_median": float(ok.baseline_glucose.median()),
        "iauc_v1": {
            "median": float(ok.y.median()),
            "iqr": [float(ok.y.quantile(0.25)), float(ok.y.quantile(0.75))],
        },
        "per_person_iauc_per_10g_carb": {
            "n_persons": len(slopes),
            "median": float(np.median(slopes)) if slopes else None,
            "iqr": [float(np.percentile(slopes, 25)), float(np.percentile(slopes, 75))]
            if slopes
            else None,
        },
        "onset_minutes_after_logged_time": {
            "median": float(ok.onset_minutes.median()),
            "iqr": [float(ok.onset_minutes.quantile(0.25)), float(ok.onset_minutes.quantile(0.75))],
        },
        "timestamp_confidence": ok.ts_confidence.value_counts(normalize=True).round(3).to_dict(),
        "participants": {
            c: {
                "median": float(pd.to_numeric(info[c], errors="coerce").median()),
                "n": int(pd.to_numeric(info[c], errors="coerce").notna().sum()),
            }
            for c in ["age", "bmi", "hba1c"]
            if c in info
        },
        "timestamp_basis": {
            "duke": "food-log time_begin (start of eating), arbitrary UTC axis",
            "but": "app entry recorded immediately after consumption (end of eating); dates shifted per participant",
            "cgmacros": "meal photograph time (start of eating)",
            "cgmacros-libre": "meal photograph time (start of eating)",
        }[name],
        "nutrition_recording": {
            "duke": "MyFitnessPal-style itemised log with fiber",
            "but": "Czech nutrition app (Kalorické tabulky); no fiber; items within 10 min aggregated by source",
            "cgmacros": "macros from photographs/labels with fiber",
            "cgmacros-libre": "macros from photographs/labels with fiber",
        }[name],
    }


def timestamp_shift_profile(subs):
    out = {}
    for shift in SHIFTS:
        ev = prepare(cs.meal_events(subs, CONVENTION, shift_minutes=shift, quality=False))
        rhos = []
        for _, sub in ev.groupby("subject_id"):
            sub = sub.dropna(subset=["carbohydrate"])
            if len(sub) >= 6 and sub.carbohydrate.std() > 0:
                rhos.append(spearmanr(sub.carbohydrate, sub.y).statistic)
        out[str(shift)] = {
            "n_scorable": int(len(ev)),
            "iauc_median": float(ev.y.median()),
            "within_person_carb_spearman_median": float(np.nanmedian(rhos)) if rhos else None,
        }
    best = max(out, key=lambda k: out[k]["within_person_carb_spearman_median"] or -1)
    return {
        "by_shift_minutes": out,
        "shift_maximising_carb_response_coupling": int(best),
        "note": "Descriptive. Positive shift = meal assumed later than logged.",
    }


# --- transfer ---------------------------------------------------------------------------------


def model(kind):
    imp = SimpleImputer(strategy="median", keep_empty_features=True)
    if kind == "ridge":
        return make_pipeline(imp, StandardScaler(), Ridge(alpha=10.0))
    return make_pipeline(
        imp,
        HistGradientBoostingRegressor(
            max_iter=300,
            learning_rate=0.04,
            max_leaf_nodes=15,
            min_samples_leaf=20,
            l2_regularization=1.0,
            random_state=SEED,
        ),
    )


def domain_weights(a, b):
    X = pd.concat([a[FEATURES], b[FEATURES]]).fillna(pd.concat([a[FEATURES], b[FEATURES]]).median())
    X = X.fillna(0)
    lab = np.r_[np.zeros(len(a)), np.ones(len(b))]
    p = np.zeros(len(lab))
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=SEED).split(X, lab):
        clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)).fit(
            X.iloc[tr], lab[tr]
        )
        p[te] = clf.predict_proba(X.iloc[te])[:, 1]
    pa = np.clip(p[: len(a)], 0.01, 0.99)
    w = np.clip(pa / (1 - pa), 0.1, 10)
    return w / w.mean(), float(roc_auc_score(lab, p))


def standardize_within(df):
    out = df.copy()
    for f in ["carbohydrate", "protein", "fat", "fiber", "baseline_glucose"]:
        s = out[f].std()
        out[f] = (out[f] - out[f].mean()) / s if s and s > 0 else out[f] * 0
    return out


def fit_predict(kind, train, test, target="y", weights=None, transform=None):
    X, y = train[FEATURES].to_numpy(float), train[target].to_numpy(float)
    yt = np.log1p(y) if transform == "log" else y
    m = model(kind)
    if weights is not None:
        m.fit(X, yt, **{m.steps[-1][0] + "__sample_weight": weights})
    else:
        m.fit(X, yt)
    p = m.predict(test[FEATURES].to_numpy(float))
    return np.expm1(p) if transform == "log" else p


def few_shot(test, pred, m, reps=30):
    """Affine recalibration on m target calibration persons; evaluated on the other persons."""
    subs = test.subject_id.unique()
    if len(subs) < m + 5:
        return None
    rng = np.random.default_rng(SEED)
    res, base = [], []
    for _ in range(reps):
        cal = set(rng.choice(subs, m, replace=False))
        c = test.subject_id.isin(cal).to_numpy()
        a, b = (
            np.polyfit(pred[c], test.y.to_numpy()[c], 1)
            if np.std(pred[c]) > 0
            else (0.0, test.y[c].mean())
        )
        adj = a * pred[~c] + b
        e = test[~c]
        res.append(metrics(e.y, adj, e.subject_id))
        base.append(np.mean(np.abs(e.y - test.y.to_numpy()[c].mean())))
    agg = {k: float(np.nanmean([r[k] for r in res if r[k] is not None])) for k in res[0]}
    agg["mae_constant_from_calibration_persons"] = float(np.mean(base))
    agg["calibration_persons"] = m
    return agg


def transfer(tables, pairs, kinds=("ridge", "gbm")):
    out: dict[str, Any] = {}
    for src, dst in pairs:
        a, b = tables[src], tables[dst]
        res: dict[str, Any] = {
            "n_source": len(a),
            "n_target": len(b),
            "target_mean_oracle_mae": float(np.mean(np.abs(b.y - b.y.mean()))),
            "source_mean_mae": float(np.mean(np.abs(b.y - a.y.mean()))),
        }
        w, auc = domain_weights(a, b)
        res["domain_classifier_auc"] = auc
        for kind in kinds:
            raw = fit_predict(kind, a, b)
            res[f"{kind}:raw"] = metrics(b.y, raw, b.subject_id)
            res[f"{kind}:log_target"] = metrics(
                b.y, fit_predict(kind, a, b, transform="log"), b.subject_id
            )
            res[f"{kind}:importance_weighted"] = metrics(
                b.y, fit_predict(kind, a, b, weights=w), b.subject_id
            )
            sa, sb = standardize_within(a), standardize_within(b)
            res[f"{kind}:per_dataset_standardized_inputs"] = metrics(
                b.y, fit_predict(kind, sa, sb), b.subject_id
            )
            for m in (3, 5, 10):
                fs = few_shot(b, raw, m)
                if fs:
                    res[f"{kind}:raw+few_shot_affine_{m}_persons"] = fs
        out[f"{src}->{dst}"] = res
    return out


def carb_sensitivity(tables):
    out = {}
    for name, t in tables.items():
        d = t.dropna(subset=["carbohydrate"])
        rng = np.random.default_rng(SEED)
        subs = d.subject_id.unique()
        idx = {s: np.nonzero(d.subject_id.to_numpy() == s)[0] for s in subs}
        slopes = []
        for _ in range(300):
            take = np.concatenate([idx[s] for s in rng.choice(subs, len(subs))])
            slopes.append(
                np.polyfit(d.carbohydrate.to_numpy()[take] / 10, d.y.to_numpy()[take], 1)[0]
            )
        slope, intercept = np.polyfit(d.carbohydrate / 10, d.y, 1)
        out[name] = {
            "iauc_per_10g_carb": float(slope),
            "ci95": [float(np.percentile(slopes, 2.5)), float(np.percentile(slopes, 97.5))],
            "intercept": float(intercept),
        }
    return out


def sensor_calibration(dex, lib):
    """Research-only (CGMacros): same meals, Dexcom 5-min vs Libre 15-min, harmonized target."""
    key = ["subject_id", "measured_at"]
    m = dex[key + ["y"]].merge(lib[key + ["y"]], on=key, suffixes=("_dex", "_lib")).dropna()
    subs = np.array(sorted(m.subject_id.unique()))
    rng = np.random.default_rng(SEED)
    before, after, ratio = [], [], []
    for _ in range(30):
        cal = set(rng.choice(subs, len(subs) // 2, replace=False))
        c = m.subject_id.isin(cal)
        b, a = np.polyfit(np.log1p(m.y_lib[c]), np.log1p(m.y_dex[c]), 1)
        test = m[~c]
        mapped = np.expm1(b * np.log1p(test.y_lib) + a)
        before.append(np.mean(np.abs(test.y_dex - test.y_lib)))
        after.append(np.mean(np.abs(test.y_dex - mapped)))
        ratio.append(np.nanmedian((test.y_lib / test.y_dex.replace(0, np.nan)).to_numpy(float)))
    taus = [
        kendalltau(s.y_dex, s.y_lib).statistic for _, s in m.groupby("subject_id") if len(s) >= 5
    ]
    return {
        "convention": HARMONIZED_CONVENTION,
        "n_meals_both": int(len(m)),
        "n_subjects": int(m.subject_id.nunique()),
        "spearman_across_meals": float(spearmanr(m.y_dex, m.y_lib).statistic),
        "within_person_kendall_tau_median": float(np.nanmedian(taus)) if taus else None,
        "median_ratio_libre_over_dexcom": float(np.nanmedian(ratio)),
        "mae_dexcom_vs_libre_uncalibrated": float(np.mean(before)),
        "mae_dexcom_vs_libre_after_log_linear_calibration": float(np.mean(after)),
        "design": "log-linear map fitted on half of persons, evaluated on the other half, 30 splits",
        "note": "A monotone map cannot repair within-person ranking disagreement; it only removes scale bias.",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    subs = subjects(args.quick)
    native = {n: cs.meal_events(s, CONVENTION) for n, s in subs.items() if n != "cgmacros-libre"}
    harmonized = {
        n: prepare(cs.meal_events(s, HARMONIZED_CONVENTION, quality=False)) for n, s in subs.items()
    }
    tables = {n: prepare(e) for n, e in native.items()}
    print("loaded", round(time.time() - t0), "s", flush=True)
    commercial = [("duke", "but"), ("but", "duke")]
    research = [
        ("cgmacros", "duke"),
        ("cgmacros", "but"),
        ("duke", "cgmacros"),
        ("but", "cgmacros"),
    ]
    h = {k: v for k, v in harmonized.items() if k != "cgmacros-libre"}
    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "characterization": {n: characterize(n, subs[n], native[n]) for n in native},
        "carbohydrate_sensitivity_by_dataset": carb_sensitivity(tables),
        "timestamp_shift_profiles": {n: timestamp_shift_profile(subs[n]) for n in native},
        "transfer_v1_target": {
            "commercial_only": transfer(tables, commercial),
            "research_with_cgmacros": transfer(tables, research),
        },
        "transfer_harmonized_target": {
            "convention": HARMONIZED_CONVENTION,
            "commercial_only": transfer(h, commercial),
            "research_with_cgmacros": transfer(h, research),
        },
        "sensor_calibration_cgmacros": sensor_calibration(
            harmonized["cgmacros"], harmonized["cgmacros-libre"]
        ),
        "harmonized_scorable_fraction": {
            n: float(len(v) / max(1, sum(len(s.meals) for s in subs[n])))
            for n, v in harmonized.items()
        },
    }
    report["seconds"] = round(time.time() - t0, 1)
    path = OUT / ("transfer-quick.json" if args.quick else "transfer.json")
    path.write_text(json.dumps(report, indent=2, default=float))
    print("wrote", path, report["seconds"], "s")


if __name__ == "__main__":
    main()
