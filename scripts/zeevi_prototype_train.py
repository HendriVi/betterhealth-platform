"""Train (or retrain) the pooled CatBoost glucose-response prototype and report honest accuracy.

    uv run python scripts/zeevi_prototype_train.py                       # Duke + BUT (default)
    uv run python scripts/zeevi_prototype_train.py --betterhealth-dir D  # + customer data
    uv run python scripts/zeevi_prototype_train.py --sources cgmacros,duke,but \
        --non-commercial-research                                      # research-only bundle

Default sources are Duke BIG IDEAs (ODC-By) and BUT CGM (CC BY): the initial commercially
eligible *research* candidate, subject to dataset-rights verification. CGMacros (CC BY-NC-SA)
is used only with ``--non-commercial-research``; such bundles are written to a separate
directory (``zeevi-prototype-research-nc``) that the application never loads.

Accuracy is reported only on people the scoring model never saw:
* person-grouped K-fold over the pooled data (overall, per source, BetterHealth people alone);
* leave-one-source-out (train on the other sources, test on a whole unseen source/sensor);
* calibration check: people with >= 15 scored meals, first 10 as history, remaining meals scored
  with and without the empirical-Bayes offset (variance components from other people only).
Then the final model is fitted on everything and saved with its manifest.

Outputs (git-ignored, never commit: they contain CGMacros-derived weights and possibly customer
data): ``<model_artifact_root>/precision/zeevi-prototype/{model.cbm,bundle.json,report.json}``.
When no customer or synthetic data is used, the aggregate report is also written to
``research/zeevi2015/reports/prototype-<sources>.json``.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from ml.zeevi2015.betterhealth import load_betterhealth
from ml.zeevi2015.datasets import load_but, load_cgmacros, load_duke
from ml.zeevi2015.evaluation import point_metrics
from ml.zeevi2015.features import build_table
from ml.zeevi2015.personalization import eb_offset, variance_components
from ml.zeevi2015.prototype import (
    CALIBRATION_MIN_MEALS,
    PROTOTYPE_FEATURES,
    SOURCE_LICENCES,
    fit_bundle,
    grouped_oof,
    make_model,
    source_of,
)

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw"
PUBLIC = {
    "cgmacros": (load_cgmacros, RAW / "cgmacros" / "data" / "CGMacros"),
    "duke": (load_duke, RAW / "duke"),
    "but": (load_but, RAW / "but"),
}


def _round(o):
    if isinstance(o, dict):
        return {k: _round(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_round(v) for v in o]
    if isinstance(o, float | np.floating):
        return None if not np.isfinite(o) else round(float(o), 4)
    if isinstance(o, np.integer):
        return int(o)
    return o


def load_tables(sources: list[str], bh_dir: Path | None) -> tuple[pd.DataFrame, dict]:
    tables, prep = [], {}
    for name in sources:
        loader, path = PUBLIC[name]
        if not path.exists():
            raise SystemExit(f"{name}: raw data missing at {path} (see research_download_cgm.py)")
        t, counts = build_table(loader(path))
        tables.append(t)
        prep[name] = {"scored_meals": counts["scored_ok"], "people": int(t.subject_id.nunique())}
    if bh_dir is not None:
        cohort, report = load_betterhealth(bh_dir)
        t, counts = build_table(cohort)
        tables.append(t)
        prep["betterhealth"] = {
            "dataset": cohort.name,
            "scored_meals": counts["scored_ok"],
            "people": int(t.subject_id.nunique()) if len(t) else 0,
            "meal_filter_counts": counts,
            "import_report": report,
        }
    table = pd.concat(tables, ignore_index=True)
    for c in PROTOTYPE_FEATURES:
        if c not in table:
            table[c] = np.nan
    keep = ["dataset", "subject_id", "t_min", "iauc", "peak_delta", *PROTOTYPE_FEATURES]
    return table[keep].reset_index(drop=True), prep


def carb_only_oof(table: pd.DataFrame, fold_of: np.ndarray) -> np.ndarray:
    """Same person-grouped folds; prediction = least-squares line on carbohydrate."""
    out = np.full(len(table), np.nan)
    x, y = table["carbohydrate"].to_numpy(float), table["iauc"].to_numpy(float)
    for k in np.unique(fold_of):
        tr, te = (fold_of != k) & np.isfinite(x), fold_of == k
        b, a = np.polyfit(x[tr], y[tr], 1)
        out[te] = a + b * np.nan_to_num(x[te], nan=float(np.nanmedian(x[tr])))
    return out


def by_source(table, preds: dict[str, np.ndarray]) -> dict:
    src = table["dataset"].map(source_of).to_numpy()
    out = {}
    for s in ["all", *sorted(set(src))]:
        m = np.ones(len(table), bool) if s == "all" else src == s
        y, g = table["iauc"].to_numpy(float)[m], table["subject_id"].to_numpy()[m]
        out[s] = {name: point_metrics(y, p[m], g) for name, p in preds.items()}
    return out


def leave_one_source_out(table, iterations, seed) -> dict:
    src = table["dataset"].map(source_of).to_numpy()
    X, y = table[PROTOTYPE_FEATURES].to_numpy(float), table["iauc"].to_numpy(float)
    g = table["subject_id"].to_numpy()
    out = {}
    for s in sorted(set(src)):
        te = src == s
        if te.all():
            continue
        model = make_model(seed, iterations).fit(X[~te], y[~te])
        p = model.predict(X[te])
        out[s] = point_metrics(y[te], p, g[te]) | {
            "mean_observed": float(y[te].mean()),
            "mean_predicted": float(np.mean(p)),
        }
    return out


def calibration_check(table, oof, min_meals=CALIBRATION_MIN_MEALS, min_test=5) -> dict:
    y, g = table["iauc"].to_numpy(float), table["subject_id"].to_numpy()
    src = table["dataset"].map(source_of).to_numpy()
    resid = y - oof
    rows = []
    for s in np.unique(g):
        idx = np.nonzero(g == s)[0]
        idx = idx[np.argsort(table["t_min"].to_numpy()[idx])]
        if len(idx) < min_meals + min_test:
            continue
        hist, test = idx[:min_meals], idx[min_meals:]
        others = g != s
        tau2, sw2 = variance_components(resid[others], g[others])
        cal, shrink = eb_offset(oof[hist], y[hist], oof[test], tau2, sw2)
        rows.append(
            {
                "source": src[idx[0]],
                "n_test": len(test),
                "mae_population": float(np.mean(np.abs(y[test] - oof[test]))),
                "mae_calibrated": float(np.mean(np.abs(y[test] - cal))),
                "shrinkage": float(shrink),
            }
        )
    if not rows:
        return {"people": 0}
    frame = pd.DataFrame(rows)

    def summary(f):
        w = f["n_test"].to_numpy(float)
        pop = float(np.average(f["mae_population"], weights=w))
        cal = float(np.average(f["mae_calibrated"], weights=w))
        return {
            "people": len(f),
            "test_meals": int(w.sum()),
            "mae_population_only": pop,
            "mae_with_calibration": cal,
            "relative_change": cal / pop - 1,
            "people_improved": int((f.mae_calibrated < f.mae_population).sum()),
            "median_shrinkage": float(f["shrinkage"].median()),
        }

    out = {"all": summary(frame)}
    for s, sub in frame.groupby("source"):
        out[str(s)] = summary(sub)
    out["note"] = (
        "History = first 10 scored meals, test = later meals; population predictions are "
        "out-of-fold; the offset shifts the level and cannot change the order of one person's "
        "meals."
    )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sources", default="duke,but")
    ap.add_argument(
        "--non-commercial-research",
        action="store_true",
        help="required to train on CGMacros (CC BY-NC-SA); output is research-only",
    )
    ap.add_argument("--betterhealth-dir", type=Path)
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--iterations", type=int, help="override 4000 (tests/smoke runs only)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--skip-loso", action="store_true")
    ap.add_argument("--out", type=Path, help="bundle directory (default: artifact root)")
    a = ap.parse_args()
    started = time.time()
    sources = [s for s in a.sources.split(",") if s]
    non_commercial = [s for s in sources if not SOURCE_LICENCES.get(s, ("", False))[1]]
    if non_commercial and not a.non_commercial_research:
        raise SystemExit(
            f"{non_commercial} permit non-commercial use only; pass --non-commercial-research "
            "to build a research-only bundle"
        )
    if a.out is None:
        from app.core.config import get_settings

        name = "zeevi-prototype-research-nc" if non_commercial else "zeevi-prototype"
        a.out = Path(get_settings().model_artifact_root) / "precision" / name
    table, prep = load_tables(sources, a.betterhealth_dir)
    oof, fold_of = grouped_oof(table, a.folds, a.seed, a.iterations)
    preds = {"prototype": oof, "carbohydrate_only_line": carb_only_oof(table, fold_of)}
    evaluation = {
        "unseen_people_grouped_cv": by_source(table, preds),
        "leave_one_source_out": {}
        if a.skip_loso
        else leave_one_source_out(table, a.iterations, a.seed),
        "calibration_after_10_meals": calibration_check(table, oof),
    }
    synthetic = bool(prep.get("betterhealth", {}).get("dataset", "").endswith("synthetic"))
    bundle = fit_bundle(
        table,
        a.out,
        oof=oof,
        seed=a.seed,
        iterations=a.iterations,
        synthetic_sources=("betterhealth",) if synthetic else (),
        evaluation=_round(
            {k: v for k, v in evaluation.items() if k != "unseen_people_grouped_cv"}
            | {"unseen_people_all": evaluation["unseen_people_grouped_cv"]["all"]}
        ),
    )
    report = _round(
        {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "status": "internal prototype; not validated for clinical or commercial use",
            "synthetic_data_included": bundle["manifest"]["synthetic_data_included"],
            "manifest": bundle["manifest"],
            "calibration_parameters": bundle["calibration"],
            "preprocessing": prep,
            "folds": a.folds,
            "evaluation": evaluation,
            "runtime_s": time.time() - started,
        }
    )
    (Path(a.out) / "report.json").write_text(json.dumps(report, indent=2))
    if a.betterhealth_dir is None and a.iterations is None:
        out = ROOT / "research" / "zeevi2015" / "reports" / f"prototype-{'-'.join(sources)}.json"
        public = {k: v for k, v in report.items() if k != "manifest"}
        public["manifest"] = {
            k: v
            for k, v in bundle["manifest"].items()
            if k not in {"artifact_sha256", "person_ids_sha256", "created_at"}
        }
        out.write_text(json.dumps(public, indent=2))
    m = report["evaluation"]["unseen_people_grouped_cv"]["all"]["prototype"]
    print(f"saved {a.out}; unseen-people R={m['pearson_r']} MAE={m['mae']} n={m['n_meals']}")


if __name__ == "__main__":
    main()
