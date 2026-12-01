from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from app.glucose.processing import meal_response, metrics


def complete_sum(values: pd.Series):
    return values.sum(min_count=len(values))


def duke_meal_table(root):
    root = Path(root)
    features = []
    counts: dict[str, Any] = {
        "unconfirmed_timezones": "Source timestamps interpreted on an arbitrary UTC analysis axis, not confirmed UTC",
        "excluded_windows": {},
        "files": 0,
    }
    for path in sorted(root.glob("*/Dexcom_*.csv")):
        subject = path.parent.name
        foodpath = path.parent / f"Food_Log_{subject}.csv"
        d = pd.read_csv(path)
        d = d[d["Event Type"] == "EGV"].copy()
        d["at"] = pd.to_datetime(d["Timestamp (YYYY-MM-DDThh:mm:ss)"], errors="coerce", utc=True)
        d["v"] = pd.to_numeric(d["Glucose Value (mg/dL)"], errors="coerce") / 18.0182
        d = d.dropna(subset=["at", "v"])
        d = d[d["v"].between(1.5, 35)].drop_duplicates("at").sort_values("at")
        rows = list(zip(d["at"].array.to_pydatetime(), d["v"]))
        foods = pd.read_csv(foodpath)
        if "time_begin" not in foods:
            counts.setdefault("rejected_files", []).append(
                {
                    "subject": subject,
                    "reason": "Food log lacks documented header; no guessed column mapping",
                }
            )
            continue
        foods["at"] = pd.to_datetime(foods.time_begin, errors="coerce", utc=True)
        cols = {
            "total_carb": "carbohydrate",
            "protein": "protein",
            "total_fat": "fat",
            "dietary_fiber": "fiber",
            "calorie": "energy",
        }
        for col in cols:
            foods[col] = pd.to_numeric(foods[col], errors="coerce")
        # Sum ingredient rows; all-missing ingredients remain missing, not zero.
        grouped: Any = foods.groupby("at")[list(cols)].agg(complete_sum)
        times = grouped.index.to_pydatetime().tolist()
        counts["files"] += 1
        for at_raw, food in grouped.iterrows():
            at = pd.Timestamp(at_raw)
            target = meal_response(
                rows, at.to_pydatetime(), [t for t in times if t != at.to_pydatetime()]
            )
            if target["status"] != "ok":
                k = target["status"]
                counts["excluded_windows"][k] = counts["excluded_windows"].get(k, 0) + 1
                continue
            # Previous 2h intake may influence response; exclude a preceding meal <2h as contamination too.
            if any(at - pd.Timedelta(hours=2) < t < at for t in times):
                counts["excluded_windows"]["preceding_meal_under2h"] = (
                    counts["excluded_windows"].get("preceding_meal_under2h", 0) + 1
                )
                continue
            features.append(
                {
                    "dataset": "duke-big-ideas",
                    "cohort": "1.1.3",
                    "subject_id": "duke:" + subject,
                    "measured_at": at.isoformat(),
                    "iauc": target["iauc"],
                    "baseline_glucose": target["baseline"],
                    "hour": at.hour + at.minute / 60,
                    **{new: food[old] for old, new in cols.items()},
                }
            )
    return pd.DataFrame(features), counts


def cgm_summaries(root):
    root = Path(root)
    out = []
    for path in sorted((root / "but").glob("*/*CGM.csv")):
        d = pd.read_csv(path, sep=";")
        time = pd.to_datetime(d.iloc[:, 0], errors="coerce", utc=True)
        value = pd.to_numeric(d.iloc[:, 1], errors="coerce")
        mask = time.notna() & value.between(1.5, 35)
        rows = sorted(dict(zip(time[mask].array.to_pydatetime(), value[mask])).items())
        out.append(
            {
                "dataset": "but-cgm",
                "subject_id": "but:" + path.parent.name[:3],
                "recording_id": path.parent.name,
                "time_basis": "deidentified shifted naive time assigned UTC analysis axis",
                "metrics": metrics(rows),
            }
        )
    for path in sorted([*(root / "shanghai").rglob("*.xlsx"), *(root / "shanghai").rglob("*.xls")]):
        if "Summary" in path.name or path.name.startswith("._"):
            continue
        d = pd.read_excel(path)
        glucosecols = [c for c in d if str(c).strip() == "CGM (mg / dl)"]
        datecols = [c for c in d if str(c).strip() == "Date"]
        if not glucosecols or not datecols:
            out.append(
                {
                    "dataset": "shanghai",
                    "subject_id": "shanghai:" + path.stem.split("_")[0],
                    "recording_id": path.stem,
                    "metrics": {"status": "quarantined_missing_explicit_unit"},
                }
            )
            continue
        time = pd.to_datetime(d[datecols[0]], errors="coerce", utc=True)
        val = pd.to_numeric(d[glucosecols[0]], errors="coerce") / 18.0182
        mask = time.notna() & val.between(1.5, 35)
        rows = sorted(dict(zip(time[mask].array.to_pydatetime(), val[mask])).items())
        out.append(
            {
                "dataset": "shanghai",
                "subject_id": "shanghai:" + path.stem.split("_")[0],
                "recording_id": path.stem,
                "time_basis": "source local naive time assigned UTC analysis axis",
                "metrics": metrics(rows, expected_minutes=15),
            }
        )
    return out


def but_meal_table(root):
    root = Path(root)
    features = []
    excluded = 0
    for path in sorted(root.glob("*/*_meals.csv")):
        cgm = path.parent / (path.parent.name + "_CGM.csv")
        if not cgm.exists():
            continue
        d = pd.read_csv(cgm, sep=";")
        time = pd.to_datetime(d.iloc[:, 0], errors="coerce", utc=True)
        value = pd.to_numeric(d.iloc[:, 1], errors="coerce")
        valid = time.notna() & value.between(1.5, 35)
        rows = sorted(dict(zip(time[valid].array.to_pydatetime(), value[valid])).items())
        meals = pd.read_csv(path, sep=";")
        meals["at"] = pd.to_datetime(meals.Time, errors="coerce", utc=True)
        mapping = {
            "Calories": "energy",
            "Protein": "protein",
            "Carbs": "carbohydrate",
            "Fats": "fat",
        }
        for column in mapping:
            meals[column] = pd.to_numeric(meals[column], errors="coerce")
        grouped: Any = meals.groupby("at")[list(mapping)].agg(complete_sum)
        times = grouped.index.to_pydatetime().tolist()
        for timestamp, meal in grouped.iterrows():
            at = pd.Timestamp(timestamp)
            if any(at - pd.Timedelta(hours=2) < t < at for t in times):
                excluded += 1
                continue
            response = meal_response(
                rows, at.to_pydatetime(), [t for t in times if t != at.to_pydatetime()]
            )
            if response["status"] != "ok":
                excluded += 1
                continue
            features.append(
                {
                    "dataset": "but-cgm",
                    "cohort": "1.0.0",
                    "subject_id": "but:" + path.parent.name[:3],
                    "measured_at": at.isoformat(),
                    "iauc": response["iauc"],
                    "baseline_glucose": response["baseline"],
                    "hour": at.hour + at.minute / 60,
                    "fiber": np.nan,
                    **{new: meal[old] for old, new in mapping.items()},
                }
            )
    return pd.DataFrame(features), {
        "excluded_windows": excluded,
        "fiber": "unavailable; training-only imputer used",
        "time_basis": "Source deidentified shifted local wall time on arbitrary UTC analysis axis",
    }
