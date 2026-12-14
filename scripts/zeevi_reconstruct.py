"""Zeevi 2015 reconstruction: preprocessing, LOPO validation, ablation, external validation and
individual adaptation on public data. Research only; writes aggregate JSON, never row-level data.

Usage (from platform/):
  PYTHONPATH=backend:. uv run python scripts/zeevi_reconstruct.py [--quick] [--only SECTION ...]

Sections: preprocessing population ablation external personalization seeds
Outputs: research/zeevi2015/reports/<section>.json
CGMacros-derived outputs are CC BY-NC-SA 4.0 research results; no model artifact is written.
"""

from __future__ import annotations

import argparse
import json
import platform
import time
import warnings
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from ml.zeevi2015 import CONVENTION
from ml.zeevi2015 import models as M
from ml.zeevi2015.datasets import load_but, load_cgmacros, load_duke
from ml.zeevi2015.evaluation import bootstrap, lopo_conformal, lopo_predict, point_metrics
from ml.zeevi2015.features import GROUPS, build_table
from ml.zeevi2015.personalization import (
    eb_carb_slope,
    eb_offset,
    slope_prior,
    variance_components,
)

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw"
OUT = ROOT / "research" / "zeevi2015" / "reports"
SEED = 0
REPS = 1000

ZEEVI_AVAILABLE = (
    GROUPS["meal"] + GROUPS["log"] + GROUPS["cgm"] + GROUPS["clinical"] + GROUPS["personal"]
)
NON_PERSONAL = GROUPS["meal"] + GROUPS["log"]
SHARED_EXTERNAL = [
    "energy",
    "carbohydrate",
    "protein",
    "fat",
    "carb_fat_ratio",
    "hour",
    "carb_prior_3h",
    "carb_prior_6h",
    "carb_prior_12h",
    "energy_prior_2h",
    "energy_prior_3h",
    "energy_prior_6h",
    "energy_prior_12h",
] + GROUPS["cgm"]


def versions():
    import catboost
    import lightgbm
    import sklearn
    import xgboost

    return {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scikit-learn": sklearn.__version__,
        "xgboost": xgboost.__version__,
        "lightgbm": lightgbm.__version__,
        "catboost": catboost.__version__,
    }


def header(section, extra=None):
    return {
        "section": section,
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "target": CONVENTION,
        "target_definition": "2-h positive incremental AUC (Wolever-Jenkins) above the median of "
        "the 30 min before the meal, mg/dl*h; meals preprocessed with the six Zeevi filters",
        "validation": "leave-one-person-out unless stated",
        "seed": SEED,
        "versions": versions(),
        "licences": {
            "cgmacros-1.0.0": "CC-BY-NC-SA-4.0 (non-commercial research only)",
            "duke-bigideas-1.1.3": "ODC-By-1.0",
            "but-cgm-1.0.0": "CC-BY-4.0",
        },
        "row_level_data": False,
        **(extra or {}),
    }


def tables():
    cohorts = {
        "cgmacros": load_cgmacros(RAW / "cgmacros" / "data" / "CGMacros"),
        "duke": load_duke(RAW / "duke"),
        "but": load_but(RAW / "but"),
    }
    out, counts = {}, {}
    for k, c in cohorts.items():
        t, n = build_table(c)
        t["available_carbohydrate"] = t["carbohydrate"] - t["fiber"].fillna(0)
        out[k] = t
        counts[k] = {
            **n,
            "people_scored": int(t.subject_id.nunique()),
            "meals_per_person_median": float(t.groupby("subject_id").size().median()),
            "iauc_median": float(t.iauc.median()),
            "iauc_mean": float(t.iauc.mean()),
            "iauc_p90": float(t.iauc.quantile(0.9)),
            "sensor": c.sensor,
            "licence": c.licence,
            "people_in_release": len(c.glucose),
        }
    return out, counts


def report(df, preds, ref):
    y, g = df.iauc.to_numpy(), df.subject_id.to_numpy()
    point = {k: point_metrics(y, p, g) for k, p in preds.items()}
    ci, diff = bootstrap(y, preds, g, REPS, SEED, ref)
    return {
        k: {**point[k], "ci95": ci[k], **({f"diff_vs_{ref}_ci95": diff[k]} if k in diff else {})}
        for k in preds
    }


# --- sections --------------------------------------------------------------------------------


def population(T, quick):
    df = T["cgmacros"]
    preds = {"population_mean": lopo_predict(df.assign(c=1.0), M.linear, ["c"])}
    preds["energy_only_linear"] = lopo_predict(df, M.linear, ["energy"])
    preds["carbohydrate_only_linear"] = lopo_predict(df, M.linear, ["carbohydrate"])
    preds["available_carbohydrate_linear"] = lopo_predict(df, M.linear, ["available_carbohydrate"])
    for name, make in [("linear", M.linear), ("ridge", M.ridge), ("elastic_net", M.elastic_net)]:
        preds[f"{name}_zeevi_available"] = lopo_predict(df, make, ZEEVI_AVAILABLE)
    preds["gb_non_personalized_meal_log"] = lopo_predict(
        df, M.lightgbm_zeevi, NON_PERSONAL, seed=SEED
    )
    family = ["lightgbm_zeevi", "xgboost_zeevi"] if quick else list(M.ZEEVI_FAMILY)
    timing = {}
    for name in family:
        t0 = time.time()
        jobs = 4 if name in ("zeevi_sgb", "sklearn_gbr_stock") else 1
        preds[name] = lopo_predict(
            df, M.ZEEVI_FAMILY[name], ZEEVI_AVAILABLE, seed=SEED, n_jobs=jobs
        )
        timing[name] = round(time.time() - t0, 1)
    ref = "zeevi_sgb" if "zeevi_sgb" in preds else "lightgbm_zeevi"
    res = report(df, preds, "carbohydrate_only_linear")
    _, vs_ref = bootstrap(df.iauc.to_numpy(), preds, df.subject_id.to_numpy(), REPS, SEED, ref)
    for k in res:
        if k in vs_ref:
            res[k][f"diff_vs_{ref}_ci95"] = vs_ref[k]
    conformal = lopo_conformal(df.iauc, preds[ref], df.subject_id)
    # Same models under the other cohorts' own LOPO (shared feature set; no person features).
    others = {}
    for k in ("duke", "but"):
        d = T[k]
        others[k] = report(
            d,
            {
                "population_mean": lopo_predict(d.assign(c=1.0), M.linear, ["c"]),
                "carbohydrate_only_linear": lopo_predict(d, M.linear, ["carbohydrate"]),
                "lightgbm_zeevi_shared_features": lopo_predict(
                    d, M.lightgbm_zeevi, SHARED_EXTERNAL
                ),
            },
            "carbohydrate_only_linear",
        )
    return header(
        "population",
        {
            "dataset": "cgmacros-1.0.0",
            "features_zeevi_available": ZEEVI_AVAILABLE,
            "features_non_personalized": NON_PERSONAL,
            "library_notes": M.LIBRARY_NOTES,
            "hyperparameters": M.ZEEVI,
            "fit_seconds_lopo": timing,
            "results": res,
            "uncertainty_lopo_conformal_80": {"model": ref, **conformal},
            "glycemic_load": "not computable: no dataset provides food-level glycemic index; "
            "available carbohydrate (carbohydrate - fibre) is reported instead",
            "other_cohorts_lopo": others,
        },
    )


def microbiome_selector(base, k=20):
    def select(train):
        people = train.drop_duplicates("subject_id")
        taxa = [c for c in train.columns if c.startswith("mb:")]
        prev = people[taxa].mean()
        cand = list(prev[(prev >= 0.2) & (prev <= 0.8)].index)
        m = M.lightgbm_zeevi(SEED).fit(train[base + cand].to_numpy(float), train.iauc)
        imp = pd.Series(m.booster_.feature_importance("split")[len(base) :], index=cand)
        return base + ["mb_richness"] + list(imp.sort_values(ascending=False).index[:k])

    return select


def ablation(T, quick):
    df = T["cgmacros"]
    make = M.lightgbm_zeevi
    y, g = df.iauc.to_numpy(), df.subject_id.to_numpy()
    order = ["meal", "log", "cgm", "clinical", "personal"]
    preds: dict[str, np.ndarray] = {}
    feats: list[str] = []
    cumulative = []
    for grp in order:
        feats = feats + GROUPS[grp]
        preds[f"+{grp}"] = lopo_predict(df, make, list(feats))
        cumulative.append(f"+{grp}")
    preds["+cgm_baseline_ext"] = lopo_predict(
        df, make, ZEEVI_AVAILABLE + GROUPS["cgm_baseline_ext"]
    )
    preds["+microbiome_infold_top20"] = lopo_predict(df, make, microbiome_selector(ZEEVI_AVAILABLE))
    loo = {}
    for grp in order:
        f = [c for c in ZEEVI_AVAILABLE if c not in GROUPS[grp]]
        loo[f"-{grp}"] = lopo_predict(df, make, f)
    full = preds["+personal"]
    steps = {}
    for i, name in enumerate(cumulative):
        prev = cumulative[i - 1] if i else None
        m = point_metrics(y, preds[name], g)
        entry = {"metrics": m}
        if prev:
            _, d = bootstrap(y, {prev: preds[prev], name: preds[name]}, g, REPS, SEED, prev)
            entry["diff_vs_previous_ci95"] = d[name]
            entry["mae_change"] = m["mae"] - point_metrics(y, preds[prev], g)["mae"]
        steps[name] = entry
    extensions, removals = {}, {}
    for name in ["+cgm_baseline_ext", "+microbiome_infold_top20"]:
        _, d = bootstrap(y, {"full": full, name: preds[name]}, g, REPS, SEED, "full")
        extensions[name] = {
            "metrics": point_metrics(y, preds[name], g),
            "diff_vs_full_ci95": d[name],
        }
    for name, p in loo.items():
        _, d = bootstrap(y, {"full": full, name: p}, g, REPS, SEED, "full")
        removals[name] = {"metrics": point_metrics(y, p, g), "diff_vs_full_ci95": d[name]}
    return header(
        "ablation",
        {
            "dataset": "cgmacros-1.0.0",
            "model": "lightgbm_zeevi (equivalence to zeevi_sgb shown in population.json)",
            "groups": {k: GROUPS[k] for k in order + ["cgm_baseline_ext"]},
            "microbiome_note": "CGMacros microbiome = binary presence of 1,982 taxa (not relative "
            "abundance, no KEGG, no PTR). Inside each training fold: taxa with 20-80% prevalence "
            "among training people, ranked by split count in a training-only model (mirrors "
            "Zeevi's selection by estimator usage); top 20 + richness.",
            "cumulative": steps,
            "extensions": extensions,
            "leave_one_group_out": removals,
            "full_metrics": point_metrics(y, full, g),
        },
    )


def external(T, quick):
    res = {}
    for src in T:
        for dst in T:
            if src == dst:
                continue
            a, b = T[src], T[dst]
            m = M.lightgbm_zeevi(SEED).fit(a[SHARED_EXTERNAL].to_numpy(float), a.iauc)
            p = m.predict(b[SHARED_EXTERNAL].to_numpy(float))
            carb = (
                M.linear()
                .fit(a[["carbohydrate"]].to_numpy(float), a.iauc)
                .predict(b[["carbohydrate"]].to_numpy(float))
            )
            r = report(
                b,
                {
                    "source_mean": np.full(len(b), a.iauc.mean()),
                    "carb_only": carb,
                    "lightgbm_zeevi": p,
                },
                "carb_only",
            )
            res[f"{src}->{dst}"] = r
    shift = {
        k: {
            "iauc_mean": float(t.iauc.mean()),
            "carbohydrate_mean": float(t.carbohydrate.mean()),
            "energy_mean": float(t.energy.mean()),
            "premeal_glucose_mean": float(t.glucose_premeal_median.mean()),
        }
        for k, t in T.items()
    }
    return header("external", {"features": SHARED_EXTERNAL, "results": res, "cohort_means": shift})


def personalization(T, quick):
    df = T["cgmacros"].copy()
    ks = [0, 2, 5, 10, 15, 20]
    retrain_ks = [5, 10, 20] if not quick else [10]
    pop = lopo_predict(df, M.lightgbm_zeevi, ZEEVI_AVAILABLE)
    df["pop"] = pop
    df["resid"] = df.iauc - pop
    rows = []
    for sid, sub in df.groupby("subject_id"):
        sub = sub.sort_values("t_min")
        n = len(sub)
        n_test = int(np.ceil(0.3 * n))
        hist_pool, test = sub.iloc[: n - n_test], sub.iloc[n - n_test :]
        others = df[df.subject_id != sid]
        tau2, sw2 = variance_components(others.resid.to_numpy(), others.subject_id.to_numpy())
        pv = slope_prior(
            others.resid.to_numpy(), others.carbohydrate.to_numpy(), others.subject_id.to_numpy()
        )
        for k in ks:
            if len(hist_pool) < k or len(test) < 3:
                continue
            h = hist_pool.iloc[:k]
            off, shrink = eb_offset(
                h["pop"].to_numpy(), h.iauc.to_numpy(), test["pop"].to_numpy(), tau2, sw2
            )
            sl = eb_carb_slope(
                h["pop"].to_numpy(),
                h.iauc.to_numpy(),
                h.carbohydrate.to_numpy(),
                test["pop"].to_numpy(),
                test.carbohydrate.to_numpy(),
                pv,
                sw2,
            )
            out = {
                "population": test["pop"].to_numpy(),
                "eb_offset": off,
                "eb_carb_slope": sl,
                "individual_mean": np.full(len(test), h.iauc.mean() if k else np.nan),
            }
            if k in retrain_ks:
                tr = pd.concat([others, h])
                m = M.lightgbm_zeevi(SEED).fit(tr[ZEEVI_AVAILABLE].to_numpy(float), tr.iauc)
                out["retrain_with_history"] = m.predict(test[ZEEVI_AVAILABLE].to_numpy(float))
            for i in range(len(test)):
                rows.append(
                    {
                        "k": k,
                        "subject_id": sid,
                        "y": test.iauc.iloc[i],
                        "shrink": shrink,
                        **{m_: v[i] for m_, v in out.items()},
                    }
                )
    R = pd.DataFrame(rows)
    res: dict = {}
    for k_key, sub in R.groupby("k"):
        methods = [
            c
            for c in [
                "population",
                "eb_offset",
                "eb_carb_slope",
                "individual_mean",
                "retrain_with_history",
            ]
            if c in sub and sub[c].notna().all()
        ]
        preds = {m_: sub[m_].to_numpy(float) for m_ in methods}
        res[str(k_key)] = {
            "people": int(sub.subject_id.nunique()),
            "test_meals": int(len(sub)),
            "mean_shrinkage": float(sub.shrink.mean()),
            "results": report(sub.rename(columns={"y": "iauc"}), preds, "population"),
        }
    return header(
        "personalization",
        {
            "dataset": "cgmacros-1.0.0",
            "design": "Known individuals. Per person, the chronologically last 30% of meals are "
            "the test set; history = the first k meals. Population model = LOPO lightgbm_zeevi "
            "(never saw the person). Variance components and priors from other people only.",
            "by_k": res,
        },
    )


def seeds(T, quick):
    df = T["cgmacros"]
    out = {}
    for s in range(3 if not quick else 2):
        p = lopo_predict(df, M.lightgbm_zeevi, ZEEVI_AVAILABLE, seed=s)
        out[s] = point_metrics(df.iauc, p, df.subject_id)
    return header("seeds", {"model": "lightgbm_zeevi", "by_seed": out})


SECTIONS = {
    "population": population,
    "ablation": ablation,
    "external": external,
    "personalization": personalization,
    "seeds": seeds,
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", nargs="*", default=None)
    a = ap.parse_args()
    global REPS
    if a.quick:
        REPS = 100
    OUT.mkdir(parents=True, exist_ok=True)
    T, counts = tables()
    (OUT / "preprocessing.json").write_text(
        json.dumps(header("preprocessing", {"counts": counts}), indent=1, default=float)
    )
    for name, fn in SECTIONS.items():
        if a.only and name not in a.only:
            continue
        t0 = time.time()
        res = fn(T, a.quick)
        res["runtime_seconds"] = round(time.time() - t0, 1)
        (OUT / f"{name}.json").write_text(json.dumps(res, indent=1, default=float))
        print(name, res["runtime_seconds"], "s", flush=True)


if __name__ == "__main__":
    main()
