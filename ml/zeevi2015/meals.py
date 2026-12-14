"""Zeevi 2015 meal preprocessing, applied consecutively exactly as listed in the supplement.

[SUPP] "(i) We merged meals logged less than 30 minutes apart, as long as the earliest meal
contained more than 50 Calories. The merged meal was assigned the summed values of all of its
components and the time of the earliest component. (ii) We removed meals logged within 90 minutes
from other meals containing more than 50 Calories. (iii) We removed meals with components weighing
more than 1kg unless they contained less than 20 Calories. (iv) We removed meals with incomplete
logging. (v) We removed meals with less than 70 Calories and less than 15 grams of total weight.
(vi) We removed meals consumed in the first and last 12 hours of the CGM connection period."

Input frame columns: ``subject_id``, ``t_min`` (minutes on the subject's CGM axis), nutrient
columns, optional ``weight_g`` (total) and ``max_component_g``. Connection bounds come from
``connection`` = {subject_id: (first_cgm_min, last_cgm_min)}.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SUMMABLE = [
    "energy",
    "carbohydrate",
    "protein",
    "fat",
    "fiber",
    "sugars",
    "sodium",
    "alcohol",
    "caffeine",
    "water",
    "weight_g",
]
REQUIRED = ["energy", "carbohydrate", "protein", "fat"]


@dataclass
class MealFilterConfig:
    merge_window_min: float = 30.0
    merge_min_kcal: float = 50.0
    isolation_min: float = 90.0
    isolation_neighbor_kcal: float = 50.0
    big_component_g: float = 1000.0
    big_component_exempt_kcal: float = 20.0
    small_kcal: float = 70.0
    small_g: float = 15.0
    edge_hours: float = 12.0
    # [INFERRED] when total weight is unknown, filter (v) falls back to the energy criterion.
    small_meal_without_weight: str = "energy_only"  # or "keep"
    counts: dict = field(default_factory=dict)


def _merge(sub: pd.DataFrame, cfg: MealFilterConfig) -> pd.DataFrame:
    """Filter (i). [INFERRED] a meal joins the open group if it is < 30 min after the group's
    earliest component and that earliest component had > 50 kcal."""
    sub = sub.sort_values("t_min").reset_index(drop=True)
    groups, current = [], None
    for row in sub.to_dict("records"):
        if (
            current is not None
            and row["t_min"] - current["t_min"] < cfg.merge_window_min
            and (current["_first_kcal"] or 0) > cfg.merge_min_kcal
        ):
            for c in SUMMABLE:
                if c in row:
                    a, b = current.get(c), row.get(c)
                    current[c] = np.nan if pd.isna(a) and pd.isna(b) else np.nansum([a, b])
            # Incompleteness of any component makes the merged meal incomplete (filter iv).
            for c in REQUIRED:
                if pd.isna(row.get(c)):
                    current[f"_missing_{c}"] = True
            weights = [
                w
                for w in (current.get("max_component_g"), row.get("max_component_g"))
                if w is not None and not pd.isna(w)
            ]
            current["max_component_g"] = max(weights) if weights else np.nan
            current["n_components"] += 1
            continue
        if current is not None:
            groups.append(current)
        current = dict(row)
        current["_first_kcal"] = row.get("energy")
        current["n_components"] = 1
    if current is not None:
        groups.append(current)
    out = pd.DataFrame(groups)
    for c in REQUIRED:
        flag = f"_missing_{c}"
        if flag in out:
            out.loc[out[flag].eq(True), c] = np.nan
            out = out.drop(columns=flag)
    return out.drop(columns="_first_kcal")


def preprocess_meals(
    meals: pd.DataFrame, connection: dict, cfg: MealFilterConfig | None = None
) -> tuple[pd.DataFrame, dict]:
    cfg = cfg or MealFilterConfig()
    counts: dict[str, int] = {"logged": int(len(meals))}
    if "max_component_g" not in meals:
        meals = meals.assign(max_component_g=np.nan)
    merged = pd.concat(
        [_merge(s, cfg) for _, s in meals.groupby("subject_id", sort=True)], ignore_index=True
    )
    counts["after_i_merge"] = int(len(merged))

    # (ii) isolation from other (post-merge) meals with > 50 kcal, before or after.
    keep = np.ones(len(merged), bool)
    for _, idx in merged.groupby("subject_id").groups.items():
        sub = merged.loc[idx]
        t = sub["t_min"].to_numpy(float)
        big = (sub["energy"].fillna(0).to_numpy(float)) > cfg.isolation_neighbor_kcal
        for j, i in enumerate(idx):
            others = np.abs(t - t[j]) < cfg.isolation_min
            others[j] = False
            if np.any(others & big):
                keep[merged.index.get_loc(i)] = False
    merged = merged[keep]
    counts["after_ii_isolation"] = int(len(merged))

    # (iii) components > 1 kg unless < 20 kcal (only if component weights exist).
    big_comp = (merged["max_component_g"] > cfg.big_component_g) & ~(
        merged["energy"] < cfg.big_component_exempt_kcal
    )
    merged = merged[~big_comp.fillna(False)]
    counts["after_iii_component_weight"] = int(len(merged))
    counts["iii_applicable"] = int(meals["max_component_g"].notna().any())

    # (iv) incomplete logging.
    merged = merged.dropna(subset=REQUIRED)
    counts["after_iv_complete"] = int(len(merged))

    # (v) very small meals.
    small_e = merged["energy"] < cfg.small_kcal
    if "weight_g" in merged and merged["weight_g"].notna().any():
        small = small_e & (merged["weight_g"] < cfg.small_g)
    elif cfg.small_meal_without_weight == "energy_only":
        small = small_e
    else:
        small = pd.Series(False, index=merged.index)
    merged = merged[~small]
    counts["after_v_small"] = int(len(merged))

    # (vi) first and last 12 h of the connection period.
    lo = merged["subject_id"].map(lambda s: connection[s][0] + 60 * cfg.edge_hours)
    hi = merged["subject_id"].map(lambda s: connection[s][1] - 60 * cfg.edge_hours)
    merged = merged[(merged["t_min"] >= lo) & (merged["t_min"] <= hi)]
    counts["after_vi_edges"] = int(len(merged))
    cfg.counts = counts
    return merged.reset_index(drop=True), counts
