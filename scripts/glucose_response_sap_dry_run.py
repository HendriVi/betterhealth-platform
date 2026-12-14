"""Dry run of the 14-day glucose-response validation analysis (ml/validation/glucose_response_sap).

Part A - retrospective replay on public data (Duke BIG IDEAs + BUT CGM; commercial-candidate
sources). Population predictions are person-grouped out-of-fold (the model never saw the person).
Per person: calibration = first 10 scored meals, evaluation = later meals starting >= 2 h after
the last calibration meal. Public data have no identical-meal keys, so ``personal_history`` is the
person's calibration mean (it cannot rank meals: every pair is a tie, concordance 0.5). This checks
the analysis on real responses; it is retrospective, not a prospective result.

Part B - SYNTHETIC 14-day study: 40 generated participants (Libre and Dexcom exports, meal logs,
labs) go through the real import pipeline; the frozen Duke+BUT bundle predicts each meal with the
product code (pooled range, abstention). Calibration = days 1-10, evaluation = days 11-14. The
toy simulator is not physiology: Part B shows that the pipeline runs, never how well it works.

Usage: PYTHONPATH=backend:. uv run python scripts/glucose_response_sap_dry_run.py
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd

from ml.validation import glucose_response_sap as sap
from ml.zeevi2015.betterhealth import load_betterhealth
from ml.zeevi2015.datasets import load_but, load_duke
from ml.zeevi2015.features import build_table
from ml.zeevi2015.personalization import variance_components
from ml.zeevi2015.prototype import (
    PROTOTYPE_FEATURES,
    PrototypePredictor,
    grouped_oof,
    pooled_range,
)
from ml.zeevi2015.synthetic import write_synthetic_export

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw"
OUT = ROOT / "research" / "zeevi2015" / "reports" / "validation-sap-dry-run.json"


def _round(o):
    if isinstance(o, dict):
        return {k: _round(v) for k, v in o.items()}
    if isinstance(o, list | tuple):
        return [_round(v) for v in o]
    if isinstance(o, float | np.floating):
        return None if not np.isfinite(o) else round(float(o), 4)
    if isinstance(o, np.integer | np.bool_):
        return o.item()
    return o


def split(table: pd.DataFrame, rule: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    cal, ev = [], []
    for _, sub in table.sort_values("t_min").groupby("subject_id"):
        if rule == "first10":
            c = sub.iloc[: sap.MIN_CALIBRATION]
        else:  # days 1-10 of the person's CGM axis
            c = sub[sub.t_min < 10 * 1440]
        e = sub[sub.t_min >= (c.t_min.max() if len(c) else -np.inf) + sap.GUARD_MIN]
        cal.append(c)
        ev.append(e)
    return pd.concat(cal), pd.concat(ev)


def to_meals(frame: pd.DataFrame, pop_col: str, ranges=None, abstained=None) -> list[sap.Meal]:
    out = []
    for i, r in enumerate(frame.itertuples(index=False)):
        r = cast(Any, r)
        lo, hi = ranges[i] if ranges is not None else (None, None)
        out.append(
            sap.Meal(
                participant=str(r.subject_id),
                meal_id=f"{r.subject_id}@{r.t_min}",
                t_min=float(r.t_min),
                y=float(r.iauc),
                carbohydrate=float(r.carbohydrate),
                population=float(getattr(r, pop_col)),
                range_low=lo,
                range_high=hi,
                abstained=bool(abstained[i]) if abstained is not None else False,
            )
        )
    return out


def run(cal_meals, ev_meals, tau2, sw2, manifest, study_start) -> dict:
    people = sorted({m.participant for m in cal_meals} | {m.participant for m in ev_meals})
    leak = sap.check_leakage(cal_meals, ev_meals, manifest, study_start, people)
    raw, per = {}, {}
    for p in people:
        raw[p] = sap.predict(p, cal_meals, ev_meals, tau2, sw2)
        per[p] = sap.participant_metrics(raw[p])
    return {"leakage_check": leak, **sap.analyse(per, raw)}


def part_a(iterations: int | None) -> dict:
    tables = [build_table(load_duke(RAW / "duke"))[0], build_table(load_but(RAW / "but"))[0]]
    table = pd.concat(tables, ignore_index=True)
    for c in PROTOTYPE_FEATURES:
        if c not in table:
            table[c] = np.nan
    oof, fold = grouped_oof(table, 5, 0, iterations)
    table["pop"] = oof
    resid = table.iauc.to_numpy() - oof
    out: dict[str, Any] = {}
    cal, ev = split(table, "first10")
    ranges = []
    for r in cast(Any, ev.itertuples(index=False)):
        other = fold != fold[table.index[(table.subject_id == r.subject_id)][0]]
        q10, q90 = np.nanquantile(resid[other], [0.1, 0.9])
        ranges.append(pooled_range(r.pop, {"residual_q10": q10, "residual_q90": q90}))
    tau2, sw2 = variance_components(resid, table.subject_id.to_numpy())
    manifest = {"created_at": "2000-01-01", "contains_customer_data": False}
    out["all"] = run(to_meals(cal, "pop"), to_meals(ev, "pop", ranges), tau2, sw2, manifest, "2001")
    for src in ["duke", "but"]:
        c_src = cal[cal.dataset.str.startswith(src)]
        e_src = ev[ev.dataset.str.startswith(src)]
        rr = [ranges[i] for i, d in enumerate(ev.dataset) if d.startswith(src)]
        out[src] = run(
            to_meals(c_src, "pop"), to_meals(e_src, "pop", rr), tau2, sw2, manifest, "2001"
        )
    out["note"] = (
        "Retrospective replay; variance components from all out-of-fold residuals (a mild "
        "optimism for the offset). personal_history has no identical meals here."
    )
    return out


def part_b(bundle_dir: Path, people: int) -> dict:
    pred = PrototypePredictor(bundle_dir)
    with tempfile.TemporaryDirectory() as d:
        write_synthetic_export(Path(d), people=people, days=14, seed=2026)
        cohort, report = load_betterhealth(Path(d))
    table, _ = build_table(cohort)
    for c in PROTOTYPE_FEATURES:
        if c not in table:
            table[c] = np.nan
    table["pop"] = pred.predict_frame(table)
    rows = table.to_dict("records")
    results = [
        pred._prediction(i, float(r["pop"]), _no_cal(), "measured", r) for i, r in enumerate(rows)
    ]
    table["abstained"] = [p["status"] == "abstained" for p in results]
    table["range"] = [p.get("pooled_residual_range_80", (None, None)) for p in results]
    cal, ev = split(table, "days")
    cal_cfg = pred.bundle["calibration"]
    out = run(
        to_meals(cal, "pop"),
        to_meals(ev, "pop", list(ev["range"]), list(ev["abstained"])),
        cal_cfg["tau2"],
        cal_cfg["sigma_w2"],
        pred.manifest,
        "2099-01-01",
    )
    out["SYNTHETIC"] = "Toy simulator; pipeline check only. Not evidence about glucose responses."
    out["import_report_participants"] = report["participants"]
    return out


def _no_cal():
    from ml.zeevi2015.prototype import Calibration

    return Calibration(0, False, 0.0, 0.0, sap.MIN_CALIBRATION)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--iterations", type=int)
    ap.add_argument("--people", type=int, default=40)
    ap.add_argument("--bundle", type=Path)
    a = ap.parse_args()
    if a.bundle is None:
        from app.core.config import get_settings

        a.bundle = Path(get_settings().model_artifact_root) / "precision" / "zeevi-prototype"
    started = time.time()
    report = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "sap_version": sap.VERSION,
        "part_a_retrospective_public_replay": part_a(a.iterations),
        "part_b_synthetic_14_day_study": part_b(a.bundle, a.people),
        "runtime_s": time.time() - started,
    }
    OUT.write_text(json.dumps(_round(report), indent=2))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
