"""Raw loaders for public datasets into one neutral shape (research use; nothing redistributed).

Each loader returns a ``Cohort``: per-subject glucose series in mg/dl on native sensor timestamps
(minutes from that subject's first reading), a meal log on the same axis, an optional per-subject
table and optional activity (METs) series. Subjects are namespaced by dataset; nobody is linked
across datasets.

Licences: CGMacros 1.0.0 CC BY-NC-SA 4.0 (non-commercial research only); Duke BIG IDEAs 1.1.3
ODC-By 1.0; BUT CGM 1.0.0 CC BY 4.0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

MGDL_PER_MMOL = 18.0182


@dataclass
class Cohort:
    name: str
    licence: str
    sensor: str
    interval_min: float
    glucose: dict[str, tuple[np.ndarray, np.ndarray]]
    meals: pd.DataFrame
    subjects: pd.DataFrame = field(default_factory=pd.DataFrame)
    mets: dict[str, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)
    origin: dict[str, pd.Timestamp] = field(default_factory=dict)
    # [INFERRED] largest tolerated gap inside the iAUC window; 15 min for 5-min sensors.
    max_gap_min: float = 15.0
    # Per-person sampling interval when a cohort mixes sensors (e.g. Libre 15 min, Dexcom 5 min).
    intervals: dict[str, float] = field(default_factory=dict)

    def interval_for(self, sid: str) -> float:
        return self.intervals.get(sid, self.interval_min)

    def max_gap_for(self, sid: str) -> float:
        # [INFERRED] one and a half sampling intervals, never below the 15-min public default.
        return max(self.max_gap_min, 1.5 * self.interval_for(sid))

    def connection(self) -> dict[str, tuple[float, float]]:
        return {s: (float(t[0]), float(t[-1])) for s, (t, _) in self.glucose.items()}


def _minutes(ts: pd.Series, origin: pd.Timestamp) -> np.ndarray:
    return ((ts - origin).dt.total_seconds() / 60.0).to_numpy(float)


def _native_grid(at: pd.Series, values: pd.Series, step: int) -> tuple[pd.Series, pd.Series]:
    """CGMacros interpolates sensors to 1 min; keep only native-interval samples per run."""
    ok = values.notna() & at.notna()
    at, values = at[ok], values[ok]
    minutes = ((at - at.iloc[0]).dt.total_seconds() // 60).astype(int).to_numpy()
    run = np.concatenate([[0], np.cumsum(np.diff(minutes) > 1)])
    keep = np.zeros(len(at), bool)
    for r in np.unique(run):
        idx = np.nonzero(run == r)[0]
        keep[idx[(minutes[idx] - minutes[idx[0]]) % step == 0]] = True
    return at[keep], values[keep]


def load_cgmacros(root: Path) -> Cohort:
    root = Path(root)
    glucose, mets, meals, origin = {}, {}, [], {}
    for path in sorted(root.glob("CGMacros-*/CGMacros-*.csv")):
        sid = f"cgmacros:{path.stem.split('-')[1]}"
        d = pd.read_csv(path)
        d.columns = [c.strip() for c in d.columns]
        d["at"] = pd.to_datetime(d["Timestamp"], errors="coerce")
        d = d.dropna(subset=["at"]).sort_values("at")
        at, v = _native_grid(d["at"], pd.to_numeric(d["Dexcom GL"], errors="coerce"), 5)
        v = v[(v >= 30) & (v <= 600)]
        at = at.loc[v.index]
        if len(v) < 50:
            continue
        o = at.iloc[0]
        origin[sid] = o
        glucose[sid] = (_minutes(at, o), v.to_numpy(float))
        if "METs" in d:
            m = pd.to_numeric(d["METs"], errors="coerce")
            ok = m.notna()
            # Values are METs x10 in this release ("10" = 1.0 MET at rest).
            mets[sid] = (_minutes(d["at"][ok], o), m[ok].to_numpy(float) / 10.0)
        ml = d[d["Meal Type"].notna()]
        for _, r in ml.iterrows():
            meals.append(
                {
                    "subject_id": sid,
                    "t_min": float((r["at"] - o).total_seconds() / 60),
                    "meal_type": str(r["Meal Type"]).strip().lower(),
                    "energy": pd.to_numeric(r["Calories"], errors="coerce"),
                    "carbohydrate": pd.to_numeric(r["Carbs"], errors="coerce"),
                    "protein": pd.to_numeric(r["Protein"], errors="coerce"),
                    "fat": pd.to_numeric(r["Fat"], errors="coerce"),
                    "fiber": pd.to_numeric(r["Fiber"], errors="coerce"),
                    "hour": r["at"].hour + r["at"].minute / 60,
                }
            )
    bio = pd.read_csv(root / "bio.csv")
    bio.columns = [c.strip() for c in bio.columns]

    def num(c: str) -> pd.Series:
        return pd.to_numeric(pd.Series(bio[c]), errors="coerce")

    subjects = pd.DataFrame(
        {
            "subject_id": bio["subject"].map(lambda s: f"cgmacros:{int(s):03d}"),
            "age": num("Age"),
            "sex_female": (bio["Gender"].astype(str).str.strip() == "F").astype(float),
            "bmi": num("BMI"),
            "hba1c": num("A1c PDL (Lab)"),
            "fasting_glucose": num("Fasting GLU - PDL (Lab)"),
            "fasting_insulin": num("Insulin"),
            "triglycerides": num("Triglycerides"),
            "total_cholesterol": num("Cholesterol"),
            "hdl": num("HDL"),
            "ldl": num("LDL (Cal)"),
        }
    )
    micro = root / "microbes.csv"
    if micro.exists():
        mb = pd.read_csv(micro, encoding="utf-8-sig")
        mb.columns = [c.strip() for c in mb.columns]
        taxa = [c for c in mb.columns if c != "subject"]
        pres = mb[taxa].apply(pd.to_numeric, errors="coerce")
        pres.columns = ["mb:" + c for c in taxa]
        pres["subject_id"] = mb["subject"].map(lambda s: f"cgmacros:{int(s):03d}")
        pres["mb_richness"] = mb[taxa].apply(pd.to_numeric, errors="coerce").sum(1)
        subjects = subjects.merge(pres, on="subject_id", how="left")
    return Cohort(
        "cgmacros-1.0.0",
        "CC-BY-NC-SA-4.0",
        "Dexcom G6 (native 5-min grid)",
        5.0,
        glucose,
        pd.DataFrame(meals),
        subjects,
        mets,
        origin,
    )


def load_duke(root: Path) -> Cohort:
    root = Path(root)
    glucose, meals, origin = {}, [], {}
    for path in sorted(root.glob("*/Dexcom_*.csv")):
        sub = path.parent.name
        food = path.parent / f"Food_Log_{sub}.csv"
        d = pd.read_csv(path)
        d = d[d["Event Type"] == "EGV"].copy()
        d["at"] = pd.to_datetime(d["Timestamp (YYYY-MM-DDThh:mm:ss)"], errors="coerce")
        d["v"] = pd.to_numeric(d["Glucose Value (mg/dL)"], errors="coerce")
        d = d.dropna(subset=["at", "v"]).drop_duplicates("at").sort_values("at")
        if len(d) < 50 or not food.exists():
            continue
        f = pd.read_csv(food)
        if "time_begin" not in f:  # undocumented header: do not guess a mapping
            continue
        sid = f"duke:{sub}"
        o = d["at"].iloc[0]
        origin[sid] = o
        glucose[sid] = (_minutes(d["at"], o), d["v"].to_numpy(float))
        f["at"] = pd.to_datetime(f["time_begin"], errors="coerce")
        cols = {
            "calorie": "energy",
            "total_carb": "carbohydrate",
            "protein": "protein",
            "total_fat": "fat",
            "dietary_fiber": "fiber",
            "sugar": "sugars",
        }
        for c in cols:
            f[c] = pd.to_numeric(f[c], errors="coerce")
        f = f.dropna(subset=["at"])
        # Each logged food item is a component; filter (i) merges items < 30 min apart.
        for _, r in f.iterrows():
            meals.append(
                {
                    "subject_id": sid,
                    "t_min": float((r["at"] - o).total_seconds() / 60),
                    "hour": r["at"].hour + r["at"].minute / 60,
                    **{new: r[old] for old, new in cols.items()},
                }
            )
    return Cohort(
        "duke-bigideas-1.1.3",
        "ODC-By-1.0",
        "Dexcom G6",
        5.0,
        glucose,
        pd.DataFrame(meals),
        origin=origin,
    )


def load_but(root: Path) -> Cohort:
    root = Path(root)
    glucose, meals, origin = {}, [], {}
    for path in sorted(root.glob("*/*_meals.csv")):
        cgm = path.parent / (path.parent.name + "_CGM.csv")
        if not cgm.exists():
            continue
        d = pd.read_csv(cgm, sep=";", encoding="utf-8-sig")
        at = pd.to_datetime(d.iloc[:, 0], errors="coerce")
        v = pd.to_numeric(d.iloc[:, 1], errors="coerce") * MGDL_PER_MMOL
        ok = at.notna() & v.between(30, 600)
        g = pd.DataFrame({"at": at[ok], "v": v[ok]}).drop_duplicates("at").sort_values("at")
        if len(g) < 50:
            continue
        sid = f"but:{path.parent.name}"
        o = g["at"].iloc[0]
        origin[sid] = o
        glucose[sid] = (_minutes(g["at"], o), g["v"].to_numpy(float))
        m = pd.read_csv(path, sep=";", encoding="utf-8-sig")
        m["at"] = pd.to_datetime(m["Time"], errors="coerce")
        for _, r in m.dropna(subset=["at"]).iterrows():
            meals.append(
                {
                    "subject_id": sid,
                    "t_min": float((r["at"] - o).total_seconds() / 60),
                    "hour": r["at"].hour + r["at"].minute / 60,
                    "energy": pd.to_numeric(r["Calories"], errors="coerce"),
                    "carbohydrate": pd.to_numeric(r["Carbs"], errors="coerce"),
                    "protein": pd.to_numeric(r["Protein"], errors="coerce"),
                    "fat": pd.to_numeric(r["Fats"], errors="coerce"),
                    "sugars": pd.to_numeric(r["Sugar"], errors="coerce"),
                }
            )
    return Cohort(
        "but-cgm-1.0.0",
        "CC-BY-4.0",
        "CGM (5-min)",
        5.0,
        glucose,
        pd.DataFrame(meals),
        origin=origin,
    )
