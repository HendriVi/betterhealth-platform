"""Training-table construction: one row per qualifying meal (features + 2-h iAUC target).

Feature groups follow the supplement's list ("Predictor features", items i-vii). Which of the
137 original features each public dataset can supply is recorded in
``documentation/zeevi2015/feature-dictionary.csv``.

Leakage rules:
* every feature uses information available at or before the meal start, except the target;
* [EXTENSION] Zeevi also used "time to next exercise and sleep", which is future information and
  unavailable when a meal is being planned, so it is not built here;
* prior-intake windows use the full raw log (not the filtered meals), as a real-time log would;
  a window reaching before the start of logging is NaN, not 0.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.zeevi2015.datasets import Cohort
from ml.zeevi2015.iauc import iauc_zeevi, premeal_features
from ml.zeevi2015.meals import MealFilterConfig, preprocess_meals

MEAL = ["energy", "carbohydrate", "protein", "fat", "fiber", "sugars", "carb_fat_ratio"]
LOG = [
    "hour",
    "carb_prior_3h",
    "carb_prior_6h",
    "carb_prior_12h",
    "energy_prior_2h",
    "energy_prior_3h",
    "energy_prior_6h",
    "energy_prior_12h",
    "fiber_prior_12h",
    "fiber_prior_24h",
    "minutes_since_exercise",
]
CGM = [
    "cgm_iauc_prior_1h",
    "cgm_iauc_prior_2h",
    "cgm_iauc_prior_4h",
    "cgm_trend_prior_1h",
    "cgm_trend_prior_2h",
    "cgm_trend_prior_4h",
]
CGM_EXT = ["glucose_premeal_median"]
CLINICAL = [
    "hba1c",
    "fasting_glucose",
    "fasting_insulin",
    "triglycerides",
    "total_cholesterol",
    "hdl",
    "ldl",
]
PERSONAL = ["age", "sex_female", "bmi"]
GROUPS = {
    "meal": MEAL,
    "log": LOG,
    "cgm": CGM,
    "cgm_baseline_ext": CGM_EXT,
    "clinical": CLINICAL,
    "personal": PERSONAL,
}
EXERCISE_METS = 3.0  # [INFERRED] moderate activity threshold (>= 3 METs sustained 10 min)


def _prior_sum(log_t, log_v, t, hours, start):
    if t - 60 * hours < start:
        return np.nan
    m = (log_t < t) & (log_t >= t - 60 * hours)
    vals = log_v[m]
    if np.isnan(vals).any():
        return np.nan
    return float(vals.sum())


def _minutes_since_exercise(mets, t, start):
    if mets is None:
        return np.nan
    mt, mv = mets
    m = mt < t
    mt, mv = mt[m], mv[m]
    if len(mt) == 0:
        return np.nan
    active = mv >= EXERCISE_METS
    # sustained: >= 10 consecutive minutes
    run = np.convolve(active.astype(int), np.ones(10, int), "valid") >= 10
    if not run.any():
        return float(t - start)  # none since logging start (right-censored)
    last = mt[np.nonzero(run)[0][-1] + 9]
    return float(t - last)


def meal_features(
    cohort: Cohort, sid: str, raw_log: pd.DataFrame, meal: dict, start: float
) -> dict:
    """All pre-meal features of one meal (everything except the target).

    ``raw_log`` is the person's full meal log (all components, unfiltered) on the cohort's minute
    axis; ``meal`` needs ``t_min``, ``hour`` and nutrient keys; ``start`` is the first CGM minute.
    Used both to build training rows and to featurise a proposed (not yet eaten) meal.
    """
    t, g = cohort.glucose[sid]
    lt = raw_log["t_min"].to_numpy(float)
    at = meal["t_min"]
    fat = meal.get("fat", np.nan)
    row = {c: meal.get(c, np.nan) for c in MEAL if c != "carb_fat_ratio"}
    row["hour"] = meal["hour"]
    row["carb_fat_ratio"] = meal.get("carbohydrate", np.nan) / (fat + 1.0)  # [INFERRED] +1 g
    for h in (3, 6, 12):
        row[f"carb_prior_{h}h"] = _prior_sum(lt, _col(raw_log, "carbohydrate"), at, h, start)
    for h in (2, 3, 6, 12):
        row[f"energy_prior_{h}h"] = _prior_sum(lt, _col(raw_log, "energy"), at, h, start)
    for h in (12, 24):
        row[f"fiber_prior_{h}h"] = _prior_sum(lt, _col(raw_log, "fiber"), at, h, start)
    row["minutes_since_exercise"] = _minutes_since_exercise(cohort.mets.get(sid), at, start)
    row.update(premeal_features(t, g, at, cohort.interval_for(sid)))
    return row


def _col(frame: pd.DataFrame, name: str) -> np.ndarray:
    return frame[name].to_numpy(float) if name in frame else np.full(len(frame), np.nan)


def build_table(cohort: Cohort, cfg: MealFilterConfig | None = None) -> tuple[pd.DataFrame, dict]:
    meals = cohort.meals.copy()
    for c in ["fiber", "sugars"]:
        if c not in meals:
            meals[c] = np.nan
    conn = {s: v for s, v in cohort.connection().items() if s in set(meals.subject_id)}
    meals = meals[meals.subject_id.isin(conn)]
    kept, counts = preprocess_meals(meals, conn, cfg)
    rows: list[dict] = []
    status: dict[str, int] = {}
    for sid_key, sub in kept.groupby("subject_id"):
        sid = str(sid_key)
        t, g = cohort.glucose[sid]
        raw = meals[meals.subject_id == sid]
        start = conn[sid][0]
        for r in sub.to_dict("records"):
            res = iauc_zeevi(t, g, r["t_min"], cohort.interval_for(sid), cohort.max_gap_for(sid))
            status[res.status] = status.get(res.status, 0) + 1
            if res.status != "ok":
                continue
            row = {
                "dataset": cohort.name,
                "subject_id": sid,
                "t_min": r["t_min"],
                "iauc": res.iauc,
                "peak_delta": res.peak_delta,
                **meal_features(cohort, sid, raw, r, start),
            }
            rows.append(row)
    counts["scored_ok"] = len(rows)
    counts["iauc_status"] = status
    table = pd.DataFrame(rows)
    if not cohort.subjects.empty and len(table):
        table = table.merge(cohort.subjects, on="subject_id", how="left")
    for c in CLINICAL + PERSONAL:
        if c not in table:
            table[c] = np.nan
    return table.sort_values(["subject_id", "t_min"]).reset_index(drop=True), counts
