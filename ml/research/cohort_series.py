"""Per-participant glucose series and logged meals for Duke, BUT, Hall 2018 and CGMacros.

Each dataset is read on its own; subject identifiers carry a dataset prefix and nobody is linked
across datasets. CGMacros is CC BY-NC-SA 4.0: callers must keep its outputs research-only and
out of commercially deployable artifacts (`LICENSES` makes the rights explicit per dataset).

`meal_events` scores every logged meal under one response convention, optionally after shifting
meal times (sensitivity analyses only) and records quality-v1 descriptors alongside the target.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from app.glucose.processing import CONVENTION, response_profile
from app.glucose.quality import QUALITY_VERSION, contamination, timestamp_confidence_versioned

MGDL = 18.0182
LICENSES = {
    "duke": {
        "dataset": "BIG IDEAs Lab Glycemic Variability and Wearable Device Data 1.1.3 (PhysioNet)",
        "license": "ODC-By-1.0",
        "commercial_use": True,
        "derived_models": "Permitted; Produced Works must carry the ODC-By attribution notice",
        "attribution": "Bent B, Dunn J et al. BIG IDEAs Lab Glycemic Variability and Wearable "
        "Device Data (version 1.1.3), PhysioNet. Database licensed under ODC-By 1.0.",
    },
    "but": {
        "dataset": "BUT CGM 1.0.0 (PhysioNet)",
        "license": "CC-BY-4.0",
        "commercial_use": True,
        "derived_models": "Permitted with attribution and indication of changes (CC BY 4.0 s.3)",
        "attribution": "Brno University of Technology Continuous Glycaemia, ECG, Activity and "
        "Food Intake Database (BUT CGM) 1.0.0, PhysioNet. CC BY 4.0. Changes: meal-level "
        "responses derived; no raw data redistributed.",
    },
    "hall": {
        "dataset": "Hall et al. 2018 Glucotypes, PLoS Biol 16(7):e2005143, supporting information",
        "license": "CC-BY-4.0",
        "commercial_use": True,
        "derived_models": "Permitted with attribution and indication of changes (CC BY 4.0 s.3)",
        "attribution": "Hall H, Perelman D, Breschi A, et al. Glucotypes reveal new patterns of "
        "glucose dysregulation. PLoS Biol 2018;16(7):e2005143. CC BY 4.0. Changes: meal-level "
        "responses derived; no raw data redistributed.",
    },
    "cgmacros": {
        "dataset": "CGMacros 1.0.0 (PhysioNet)",
        "license": "CC-BY-NC-SA-4.0",
        "commercial_use": False,
        "derived_models": "Non-commercial only; share-alike. Research artifacts only.",
        "attribution": "Gutierrez-Osuna R et al. CGMacros 1.0.0, PhysioNet. CC BY-NC-SA 4.0.",
    },
}
SENSOR = {
    "duke": "dexcom_g6",
    "but": "dexcom_g7",
    "hall": "dexcom_g4",
    "cgmacros": "dexcom_g6",
    "cgmacros-libre": "libre_pro",
}


@dataclass
class Subject:
    dataset: str
    subject_id: str
    sensor: str
    rows: list
    meals: list = field(default_factory=list)
    info: dict = field(default_factory=dict)


def _key(names) -> str:
    items = sorted({re.sub(r"\s+", " ", str(n)).strip().lower() for n in names if str(n).strip()})
    return "|".join(items)


def _complete_sum(values):
    return values.sum(min_count=len(values))


def duke_subjects(root) -> list[Subject]:
    root = Path(root)
    demo_table = pd.read_csv(root / "Demographics.csv", encoding="utf-8-sig")
    demo: dict[int, dict] = {
        int(str(r.ID)): {"sex": str(r.Gender).lower(), "hba1c": float(str(r.HbA1c))}
        for r in demo_table.itertuples()
    }
    out: list[Subject] = []
    for path in sorted(root.glob("*/Dexcom_*.csv")):
        subject = path.parent.name
        foods = pd.read_csv(path.parent / f"Food_Log_{subject}.csv")
        if "time_begin" not in foods:
            continue  # undocumented header; no guessed mapping (as in cgm_cohorts)
        d = pd.read_csv(path)
        d = d[d["Event Type"] == "EGV"].copy()
        d["at"] = pd.to_datetime(d["Timestamp (YYYY-MM-DDThh:mm:ss)"], errors="coerce", utc=True)
        d["v"] = pd.to_numeric(d["Glucose Value (mg/dL)"], errors="coerce") / MGDL
        d = d.dropna(subset=["at", "v"])
        d = d[d["v"].between(1.5, 35)].drop_duplicates("at").sort_values("at")
        rows = list(zip(d["at"].array.to_pydatetime(), d["v"].astype(float)))
        foods["at"] = pd.to_datetime(foods.time_begin, errors="coerce", utc=True)
        cols = {
            "total_carb": "carbohydrate",
            "protein": "protein",
            "total_fat": "fat",
            "dietary_fiber": "fiber",
            "calorie": "energy",
        }
        for c in cols:
            foods[c] = pd.to_numeric(foods[c], errors="coerce")
        meals = []
        for at, g in foods.dropna(subset=["at"]).groupby("at"):
            meals.append(
                {
                    "at": pd.Timestamp(str(at)).to_pydatetime(),
                    **{
                        new: float(_complete_sum(g[old])) if g[old].notna().all() else math.nan
                        for old, new in cols.items()
                    },
                    "key": _key(g["logged_food"]),
                }
            )
        out.append(
            Subject(
                "duke", "duke:" + subject, SENSOR["duke"], rows, meals, demo.get(int(subject), {})
            )
        )
    return out


def but_subjects(root) -> list[Subject]:
    root = Path(root)
    info_table = pd.read_csv(root / "subject-info.csv", sep=";", encoding="utf-8-sig")
    info: dict[str, dict] = {
        str(r.ID)[:3]: {"age": r.age, "sex": str(r.sex).lower(), "bmi": r.BMI}
        for r in info_table.itertuples()
    }
    out: list[Subject] = []
    for path in sorted(root.glob("*/*_meals.csv")):
        cgm = path.parent / (path.parent.name + "_CGM.csv")
        if not cgm.exists():
            continue
        d = pd.read_csv(cgm, sep=";", encoding="utf-8-sig")
        time = pd.to_datetime(d.iloc[:, 0], errors="coerce", utc=True)
        value = pd.to_numeric(d.iloc[:, 1], errors="coerce")
        ok = time.notna() & value.between(1.5, 35)
        rows = sorted(dict(zip(time[ok].array.to_pydatetime(), value[ok].astype(float))).items())
        m = pd.read_csv(path, sep=";", encoding="utf-8-sig")
        m["at"] = pd.to_datetime(m.Time, errors="coerce", utc=True)
        mapping = {
            "Calories": "energy",
            "Protein": "protein",
            "Carbs": "carbohydrate",
            "Fats": "fat",
        }
        for c in mapping:
            m[c] = pd.to_numeric(m[c], errors="coerce")
        meals = []
        for at, g in m.dropna(subset=["at"]).groupby("at"):
            meals.append(
                {
                    "at": pd.Timestamp(str(at)).to_pydatetime(),
                    **{
                        new: float(_complete_sum(g[old])) if g[old].notna().all() else math.nan
                        for old, new in mapping.items()
                    },
                    "fiber": math.nan,
                    "key": _key(g["Meal"]),
                }
            )
        sid = path.parent.name[:3]
        # A participant may have several recordings; they stay one person, never merged across datasets.
        existing = next((s for s in out if s.subject_id == "but:" + sid), None)
        if existing:
            existing.rows = sorted(existing.rows + rows)
            existing.meals += meals
        else:
            out.append(Subject("but", "but:" + sid, SENSOR["but"], rows, meals, info.get(sid, {})))
    return out


# Hall 2018 S5 Table (image), transcribed: whole-meal values. Each meal was eaten twice after an
# overnight fast; S6 Data holds glucose from 30 min before to 150 min after the start of the meal.
HALL_MEALS = {
    "PB": {"energy": 430.0, "fat": 20.0, "carbohydrate": 51.0, "fiber": 12.0, "protein": 18.0},
    "Bar": {"energy": 370.0, "fat": 18.0, "carbohydrate": 48.0, "fiber": 6.0, "protein": 9.0},
    "CF": {"energy": 280.0, "fat": 2.5, "carbohydrate": 54.0, "fiber": 3.3, "protein": 11.0},
}
HALL_PREMEAL_MINUTES = 30


def hall_subjects(root) -> list[Subject]:
    """Standardized-meal responses (CC BY 4.0). Meal start = first sample + 30 min, per S6 Data.

    Only the per-meal windows are distributed, so contamination by other meals cannot be checked
    from the data; the protocol (fasted, standardized breakfast) makes it unlikely.
    """
    root = Path(root)
    d = pd.read_csv(root / "pbio.2005143.s015.tsv", sep="\t")
    d["at"] = pd.to_datetime(d["time"], errors="coerce", utc=True)
    d["v"] = pd.to_numeric(d["GlucoseValue"], errors="coerce") / MGDL
    d = d.dropna(subset=["at", "v"])
    d = d[d["v"].between(1.5, 35)]
    info: dict[str, dict] = {}
    db = root / "pbio.2005143.s014.db"
    if db.exists():
        import sqlite3

        with sqlite3.connect(db) as con:
            clinical = pd.read_sql_query(
                "select userID, Age, BMI, A1C, diagnosis from clinical", con
            )
        info = {
            str(r.userID): {"age": r.Age, "bmi": r.BMI, "hba1c": r.A1C, "diagnosis": r.diagnosis}
            for r in clinical.itertuples()
        }
    out: list[Subject] = []
    for user, g in d.groupby("userID"):
        g = g.drop_duplicates("at").sort_values("at")
        rows = list(zip(g["at"].array.to_pydatetime(), g["v"].astype(float)))
        meals = []
        for label, w in g.groupby("Meal"):
            kind = str(label).split()[0]
            if kind not in HALL_MEALS:
                continue
            start = w["at"].min() + pd.Timedelta(minutes=HALL_PREMEAL_MINUTES)
            meals.append(
                {
                    "at": start.to_pydatetime(),
                    **HALL_MEALS[kind],
                    "key": "standardized:" + kind,
                    "replicate": str(label),
                }
            )
        out.append(
            Subject("hall", f"hall:{user}", SENSOR["hall"], rows, meals, info.get(str(user), {}))
        )
    return out


def cgmacros_subjects(root, sensor="dexcom") -> list[Subject]:
    """Research only (CC BY-NC-SA 4.0)."""
    from ml.research.cgmacros import SENSORS, native_series, subject_table

    root = Path(root)
    column, step = SENSORS[sensor]
    bio = subject_table(root).set_index("subject")
    out = []
    for path in sorted(root.glob("CGMacros-*/CGMacros-*.csv")):
        subject = int(path.stem.split("-")[1])
        d = pd.read_csv(path)
        d.columns = [c.strip() for c in d.columns]
        d["at"] = pd.to_datetime(d["Timestamp"], errors="coerce", utc=True)
        d = d.dropna(subset=["at"]).sort_values("at")
        rows = native_series(d, column, step)
        if len(rows) < 50:
            continue
        meals = []
        for _, r in d[d["Meal Type"].notna()].iterrows():
            nutrients = {
                k: pd.to_numeric(pd.Series([r.get(c)]), errors="coerce").iloc[0]
                for k, c in [
                    ("energy", "Calories"),
                    ("carbohydrate", "Carbs"),
                    ("protein", "Protein"),
                    ("fat", "Fat"),
                    ("fiber", "Fiber"),
                ]
            }
            # No food names are distributed: identical logged macros stand in for "same meal".
            key = "macros:" + "|".join(f"{float(v):.1f}" for v in nutrients.values())
            meals.append(
                {
                    "at": r["at"].to_pydatetime(),
                    **{k: float(v) for k, v in nutrients.items()},
                    "key": key,
                }
            )
        info = dict(bio.loc[subject].to_dict()) if subject in bio.index else {}
        name = "cgmacros" if sensor == "dexcom" else "cgmacros-libre"
        out.append(Subject("cgmacros", f"cgmacros:{subject:03d}", SENSOR[name], rows, meals, info))
    return out


def meal_events(
    subjects: list[Subject],
    convention: str = CONVENTION,
    shift_minutes: float = 0.0,
    quality: bool = True,
    quality_version: str = QUALITY_VERSION,
) -> pd.DataFrame:
    """One row per logged meal: target under `convention`, nutrients, quality descriptors."""
    records: list[dict[str, Any]] = []
    for s in subjects:
        times = sorted(m["at"] for m in s.meals)
        for m in sorted(s.meals, key=lambda x: x["at"]):
            at: datetime = m["at"] + timedelta(minutes=shift_minutes)
            others = [t + timedelta(minutes=shift_minutes) for t in times if t != m["at"]]
            p = response_profile(s.rows, at, others, convention)
            row = {
                "dataset": s.dataset,
                "subject_id": s.subject_id,
                "sensor": s.sensor,
                "measured_at": at.isoformat(),
                "at": pd.Timestamp(at),
                "hour": at.hour + at.minute / 60,
                "key": m["key"],
                **{
                    k: m.get(k, math.nan)
                    for k in ["energy", "carbohydrate", "protein", "fat", "fiber"]
                },
                "status": p["status"],
                "y": p.get("iauc_positive"),
                "baseline_glucose": p.get("baseline"),
                "peak": p.get("max_excursion_mmol_l"),
                "time_to_peak": p.get("time_to_peak_minutes"),
                "premeal_trend": p.get("premeal_trend_mmol_l_per_h"),
            }
            if quality:
                ts = timestamp_confidence_versioned(
                    s.rows, at, m.get("carbohydrate"), quality_version
                )
                ct = contamination(s.rows, at, others)
                row.update(
                    ts_confidence=ts["confidence"],
                    onset_minutes=ts.get("onset_minutes"),
                    contamination_flags="|".join(ct["flags"]),
                )
            records.append(row)
    df = pd.DataFrame(records)
    if not df.empty:
        df = df.sort_values(["subject_id", "at"]).reset_index(drop=True)
    return df


def sampling_interval(subjects: list[Subject]) -> dict:
    steps = []
    for s in subjects:
        t = np.array([a.timestamp() for a, _ in s.rows])
        if len(t) > 2:
            steps.append(float(np.median(np.diff(t)) / 60))
    return {
        "median_of_subject_medians": float(np.median(steps)) if steps else None,
        "range": [float(min(steps)), float(max(steps))] if steps else None,
    }
