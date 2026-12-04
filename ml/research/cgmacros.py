"""CGMacros (PhysioNet 1.0.0, CC BY-NC-SA 4.0) meal table — research use only.

The distributed CSVs interpolate both sensors to a 1-minute grid. Interpolated values are not
measurements, so each sensor is reduced to its native grid before scoring: Dexcom G6 to 5 min,
Abbott Libre Pro to 15 min, by keeping the first reading of each contiguous run and every
native-interval step after it. Within-participant relationships are preserved; no participant is
linked to any other dataset. Nothing here may feed a commercially deployed artifact.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
from app.glucose.processing import CONVENTION, ZEEVI_CONVENTION, premeal_trend, response_profile

MGDL = 18.0182
LICENSE = "CC-BY-NC-SA-4.0"
SENSORS = {"dexcom": ("Dexcom GL", 5), "libre": ("Libre GL", 15)}


def native_series(frame: pd.DataFrame, column: str, step_minutes: int):
    """Undo 1-min interpolation: keep native-interval samples within each contiguous run."""
    d = frame[["at", column]].dropna()
    if d.empty:
        return []
    minutes = ((d["at"] - d["at"].iloc[0]).dt.total_seconds() // 60).astype(int).to_numpy()
    run = np.concatenate([[0], np.cumsum(np.diff(minutes) > 1)])
    keep = np.zeros(len(d), bool)
    for r in np.unique(run):
        idx = np.nonzero(run == r)[0]
        keep[idx[(minutes[idx] - minutes[idx[0]]) % step_minutes == 0]] = True
    d = d[keep]
    values = d[column].to_numpy(float) / MGDL
    ok = (values >= 1.5) & (values <= 35)
    return list(zip([t.to_pydatetime() for t in d["at"][ok]], values[ok]))


def subject_table(root):
    root = Path(root)
    bio = pd.read_csv(root / "bio.csv")
    bio.columns = [c.strip() for c in bio.columns]
    out = pd.DataFrame(
        {
            "subject": bio["subject"].astype(int),
            "age": pd.to_numeric(bio["Age"], errors="coerce"),
            "sex_female": (bio["Gender"].str.strip() == "F").astype(float),
            "bmi": pd.to_numeric(bio["BMI"], errors="coerce"),
            "hba1c": pd.to_numeric(bio["A1c PDL (Lab)"], errors="coerce"),
            "fasting_glucose": pd.to_numeric(bio["Fasting GLU - PDL (Lab)"], errors="coerce")
            / MGDL,
            "fasting_insulin": pd.to_numeric(bio["Insulin"], errors="coerce"),
            "triglycerides": pd.to_numeric(bio["Triglycerides"], errors="coerce"),
            "hdl": pd.to_numeric(bio["HDL"], errors="coerce"),
        }
    )
    micro_path = root / "microbes.csv"
    if micro_path.exists():
        micro = pd.read_csv(micro_path, encoding="utf-8-sig")
        micro.columns = [c.strip() for c in micro.columns]
        taxa = [c for c in micro.columns if c != "subject"]
        presence = micro[taxa].apply(pd.to_numeric, errors="coerce")
        out = out.merge(
            pd.DataFrame(
                {"subject": micro["subject"].astype(int), "microbiome_richness": presence.sum(1)}
            ),
            on="subject",
            how="left",
        )
    gut_path = root / "gut_health_test.csv"
    if gut_path.exists():
        gut = pd.read_csv(gut_path, encoding="utf-8-sig")
        gut.columns = [c.strip() for c in gut.columns]
        numeric = [c for c in gut.columns if c != "subject"]
        scores = gut[numeric].apply(pd.to_numeric, errors="coerce")
        scores.columns = ["gut_" + c.lower().replace(" ", "_") for c in numeric]
        scores["subject"] = gut["subject"].astype(int)
        out = out.merge(scores, on="subject", how="left")
    return out


def meal_table(root, sensor="dexcom", conventions=(CONVENTION, ZEEVI_CONVENTION)):
    """One row per logged meal with responses under each convention (status kept)."""
    root = Path(root)
    column, step = SENSORS[sensor]
    rows = []
    for path in sorted(root.glob("CGMacros-*/CGMacros-*.csv")):
        subject = int(path.stem.split("-")[1])
        d = pd.read_csv(path)
        d.columns = [c.strip() for c in d.columns]
        if "METs" not in d:
            d["METs"] = np.nan  # some files report "Intensity" on another scale; not merged
        d["at"] = pd.to_datetime(d["Timestamp"], errors="coerce", utc=True)
        d = d.dropna(subset=["at"]).sort_values("at")
        glucose = native_series(d, column, step)
        if len(glucose) < 50:
            continue
        start = d["at"].iloc[0]
        meals = d[d["Meal Type"].notna()].copy()
        for c in ["Calories", "Carbs", "Protein", "Fat", "Fiber"]:
            meals[c] = pd.to_numeric(meals[c], errors="coerce")
        times = [t.to_pydatetime() for t in meals["at"]]
        hr = d.set_index("at")["HR"]
        mets = d.set_index("at")["METs"]
        for (_, m), at in zip(meals.iterrows(), times):
            ts = pd.Timestamp(at)
            prior = meals[(meals["at"] < ts) & (meals["at"] >= ts - pd.Timedelta(hours=6))]
            covered6 = ts - pd.Timedelta(hours=6) >= start
            covered3 = ts - pd.Timedelta(hours=3) >= start
            pre_hr = hr[ts - pd.Timedelta(minutes=30) : ts - pd.Timedelta(minutes=1)].dropna()
            pre_mets = mets[ts - pd.Timedelta(hours=2) : ts - pd.Timedelta(minutes=1)].dropna()
            post_mets = mets[ts : ts + pd.Timedelta(hours=2)].dropna()
            recent3 = prior[prior["at"] >= ts - pd.Timedelta(hours=3)]
            row = {
                "dataset": "cgmacros",
                "sensor": sensor,
                "subject_id": f"cgmacros:{subject:03d}",
                "subject": subject,
                "measured_at": ts.isoformat(),
                "meal_type": str(m["Meal Type"]).strip().lower(),
                "energy": m["Calories"],
                "carbohydrate": m["Carbs"],
                "protein": m["Protein"],
                "fat": m["Fat"],
                "fiber": m["Fiber"],
                "amount_consumed_percent": pd.to_numeric(
                    pd.Series([m.get("Amount Consumed")]), errors="coerce"
                ).iloc[0],
                "hour": ts.hour + ts.minute / 60,
                "minutes_since_previous_meal": (ts - prior["at"].max()).total_seconds() / 60
                if len(prior)
                else (math.nan if not covered6 else 360.0),
                "carb_prior_3h": recent3["Carbs"].sum(min_count=len(recent3))
                if len(recent3)
                else (0.0 if covered3 else math.nan),
                "carb_prior_6h": prior["Carbs"].sum(min_count=len(prior))
                if len(prior)
                else (0.0 if covered6 else math.nan),
                "glucose_trend_30min": premeal_trend(glucose, at, 30),
                "hr_pre30_mean": float(pre_hr.mean()) if len(pre_hr) >= 15 else math.nan,
                "mets_pre2h_mean": float(pre_mets.mean()) if len(pre_mets) >= 60 else math.nan,
                # Post-meal activity is context only: not known before the meal.
                "mets_post2h_mean": float(post_mets.mean()) if len(post_mets) >= 60 else math.nan,
            }
            others = [t for t in times if t != at]
            for conv in conventions:
                key = "v1" if conv == CONVENTION else "zeevi"
                p = response_profile(glucose, at, others, conv)
                row[f"status_{key}"] = p["status"]
                row[f"iauc_{key}"] = p.get("iauc_positive")
                row[f"baseline_{key}"] = p.get("baseline")
                row[f"peak_{key}"] = p.get("max_excursion_mmol_l")
            rows.append(row)
    table = pd.DataFrame(rows)
    if table.empty:
        return table
    return table.merge(subject_table(root), on="subject", how="left")
