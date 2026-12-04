"""How much does a short free-living calibration window give? (empirical input to the protocol)

Public recordings last one sensor session (about 7-10 days), so a 14-day window cannot be observed
directly. Two analyses, settings fixed in advance:

  1. Yield: logged and scorable (v1) meals per recorded day for each person, the share of meals
     usable without any spacing instruction, and a 14-day projection (rate x 14; an
     extrapolation, reported as such).
  2. Calibration length: history = scorable meals in the first L days (L = 3, 5, 7) after the
     first CGM reading; test = the same fixed set of later meals (from day 7 on) for every L,
     predicted from that history only (no updating). Individual-only learners versus the
     person's own mean and versus the dataset mean of other people (a conventional,
     population-level constant).

Commercially usable evidence: Duke (ODC-By), BUT (CC BY 4.0). CGMacros (CC BY-NC-SA 4.0) is
reported separately as research-only.

Usage: PYTHONPATH=backend:. uv run python scripts/calibration_window_evaluate.py
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from ml.individual import learners as L
from ml.research import cohort_series as cs
from scripts.individual_learning_evaluate import boot_diff, records

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw"
OUT = ROOT / "research" / "metabolic-intelligence" / "reports"
WINDOWS = (3, 5, 7)
TEST_FROM_DAY = 7
MIN_TEST = 3
METHODS = [
    "individual-mean-v1",
    "repeated-meal-v1",
    "similar-meal-v1",
    "individual-bayes-v1",
    "sequential-kalman-v1",
    "individual-auto-v1",
]
LOADERS = {
    "duke": lambda: cs.duke_subjects(RAW / "duke"),
    "but": lambda: cs.but_subjects(RAW / "but"),
    "cgmacros": lambda: cs.cgmacros_subjects(RAW / "cgmacros" / "data" / "CGMacros"),
}


def yield_per_person(subjects, events: pd.DataFrame) -> dict[str, Any]:
    rows = []
    for s in subjects:
        if not s.rows:
            continue
        days = (s.rows[-1][0] - s.rows[0][0]).total_seconds() / 86400
        ev = events[events.subject_id == s.subject_id]
        if days < 1 or ev.empty:
            continue
        first_week = ev[ev["at"] < pd.Timestamp(s.rows[0][0] + timedelta(days=7))]
        rows.append(
            {
                "days": days,
                "logged_per_day": len(ev) / days,
                "scorable_per_day": float((ev.status == "ok").sum()) / days,
                "scorable_fraction": float((ev.status == "ok").mean()),
                "scorable_first_7_days": int((first_week.status == "ok").sum()),
            }
        )
    d = pd.DataFrame(rows)
    proj = d.scorable_per_day * 14

    def q(x):
        return {
            "median": float(x.median()),
            "iqr": [float(x.quantile(0.25)), float(x.quantile(0.75))],
        }

    return {
        "n_subjects": len(d),
        "recorded_days": q(d.days),
        "logged_meals_per_day": q(d.logged_per_day),
        "scorable_meals_per_day": q(d.scorable_per_day),
        "scorable_fraction_without_spacing_instruction": q(d.scorable_fraction),
        "scorable_in_first_7_days_observed": q(d.scorable_first_7_days),
        "projected_scorable_in_14_days": {
            **q(proj),
            "fraction_reaching_10": float((proj >= 10).mean()),
            "fraction_reaching_20": float((proj >= 20).mean()),
            "note": "Extrapolation: per-day rate x 14 days; recordings last about 7-10 days.",
        },
    }


def calibration_length(subjects, ok: pd.DataFrame) -> dict[str, Any]:
    start = {s.subject_id: pd.Timestamp(s.rows[0][0]) for s in subjects if s.rows}
    out_rows = []
    for sid, g in ok.groupby("subject_id"):
        g = g.sort_values("at").reset_index(drop=True)
        day = (g["at"] - start[sid]).dt.total_seconds() / 86400
        test = g[day >= TEST_FROM_DAY]
        if len(test) < MIN_TEST:
            continue
        others = ok[ok.subject_id != sid].y.mean()
        test_rec = records(test)
        for w in WINDOWS:
            hist = g[day < w]
            hist_rec = records(hist)
            for q_rec, y in zip(test_rec, test.y):
                row = {"subject_id": sid, "window": w, "n_history": len(hist), "y": y}
                row["population-dataset-mean__est"] = float(others)
                for name, pred in L.predict_all(hist_rec, q_rec, METHODS).items():
                    est = pred["estimate"] if pred["status"] == "estimated" else None
                    row[f"{name}__est"] = est
                    row[f"{name}__cov"] = (
                        None
                        if est is None
                        else bool(pred["interval90"][0] <= y <= pred["interval90"][1])
                    )
                out_rows.append(row)
    d = pd.DataFrame(out_rows)
    res: dict[str, Any] = {
        "test_definition": f"scorable meals from day {TEST_FROM_DAY} on; >= {MIN_TEST} per person",
        "windows": {},
    }
    if d.empty:
        return res
    for window, part in d.groupby("window"):
        hist_n = part.groupby("subject_id").n_history.first()
        entry: dict[str, Any] = {
            "n_subjects": int(part.subject_id.nunique()),
            "n_test_meals": len(part),
            "history_meals_per_person": {
                "median": float(hist_n.median()),
                "fraction_ge_5": float((hist_n >= 5).mean()),
                "fraction_ge_10": float((hist_n >= 10).mean()),
            },
            "methods": {},
        }
        for m in [*METHODS, "population-dataset-mean"]:
            est = part[f"{m}__est"]
            x = part[est.notna()]
            e: dict[str, Any] = {"answered_fraction": float(est.notna().mean())}
            if len(x) >= 10:
                e["mae"] = float((x.y - x[f"{m}__est"].astype(float)).abs().mean())
                if f"{m}__cov" in x:
                    cov = x[f"{m}__cov"].dropna()
                    e["coverage90"] = float(cov.astype(float).mean()) if len(cov) else None
                ref = "individual-mean-v1"
                if m != ref:
                    both = x[x[f"{ref}__est"].notna()]
                    if len(both) >= 10:
                        diff = (both.y - both[f"{m}__est"].astype(float)).abs() - (
                            both.y - both[f"{ref}__est"].astype(float)
                        ).abs()
                        e["vs_individual_mean"] = {
                            "mae_difference": float(diff.mean()),
                            "ci95_subject_bootstrap": boot_diff(diff, both.subject_id),
                        }
            entry["methods"][m] = e
        res["windows"][str(window)] = entry
    return res


def main():
    t0 = time.time()
    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "target": "iauc-v1-premeal15min-positive-linear-maxgap15",
        "datasets": {},
    }
    for name, loader in LOADERS.items():
        subjects = loader()
        events = cs.meal_events(subjects, quality=False)
        ok = events[events.status == "ok"].copy()
        report["datasets"][name] = {
            "license": cs.LICENSES[name]["license"],
            "commercially_usable_evidence": cs.LICENSES[name]["commercial_use"],
            "yield": yield_per_person(subjects, events),
            "calibration_length": calibration_length(subjects, ok),
        }
        print(name, round(time.time() - t0, 1), "s")
    report["seconds"] = round(time.time() - t0, 1)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "calibration-window.json"
    path.write_text(json.dumps(report, indent=2, default=float))
    print("wrote", path)


if __name__ == "__main__":
    main()
