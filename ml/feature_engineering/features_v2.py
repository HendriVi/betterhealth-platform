"""features-v2: extended prediction-time feature contract (features-v1 is unchanged).

Rules enforced here, not by callers:
- Only information strictly before the meal (or, for prior responses, whose 2 h window closed
  before the meal) is used. Later records passed in are ignored and counted in `leakage_guard`.
- Unavailable is NaN with an explicit `<feature>__available = 0` indicator. Zero is emitted only
  when it is documented: cumulative intake is zero only inside a declared logging period.
- Every feature belongs to one named group so nested ablations remove whole domains.
- No microbiome value is synthesized; microbiome features require a sample collected earlier.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

VERSION = "features-v2"
MEDICATION_CATEGORIES = [
    "metformin",
    "insulin",
    "sulfonylurea",
    "glp1_agonist",
    "sglt2_inhibitor",
    "antipsychotic",
    "corticosteroid",
    "beta_blocker",
    "antidepressant",
    "lithium",
    "valproate",
]
LAB_CODES = ["hba1c", "fasting_glucose", "fasting_insulin", "triglycerides", "hdl", "homa_ir"]
PREPARATION_TERMS = {
    "raw": ("raw", "fresh", "uncooked"),
    "boiled": ("boiled", "steamed", "poached"),
    "fried": ("fried", "sauteed", "sautéed", "pan"),
    "baked": ("baked", "roasted", "grilled", "toasted"),
    "blended": ("blended", "pureed", "puréed", "smoothie", "juice"),
}

GROUPS: dict[str, list[str]] = {
    "nutrition": [
        "energy",
        "carbohydrate",
        "protein",
        "fat",
        "fiber",
        "sugar",
        "grams",
        "n_items",
        "carb_fat_ratio",
        "fiber_per_carb",
        "protein_per_carb",
        "sugar_fraction_of_carb",
        "carb_x_fat",
        "carb_x_protein",
        "carb_x_fiber",
    ],
    "preparation": [f"prep_{k}" for k in PREPARATION_TERMS],
    "temporal": ["local_hour_sin", "local_hour_cos", "local_hour", "weekend"],
    "previous_meals": [
        "minutes_since_previous_meal",
        "carb_prior_3h",
        "carb_prior_6h",
        "carb_prior_12h",
        "energy_prior_3h",
        "energy_prior_6h",
        "energy_prior_12h",
        "fiber_prior_12h",
        "fiber_prior_24h",
        "overnight_fast_hours",
    ],
    "cgm_history": [
        "baseline_glucose",
        "glucose_trend_1h",
        "glucose_trend_2h",
        "glucose_trend_4h",
        "glucose_sd_2h",
        "glucose_mean_24h",
    ],
    "prior_responses": ["prior_response_mean", "prior_response_count"],
    "sleep": ["sleep_hours_prior", "sleep_regularity_sd_7d"],
    "activity": ["activity_minutes_prior_24h", "steps_prior_24h", "minutes_since_exercise"],
    "demographics": ["age", "sex_female"],
    "anthropometrics": ["bmi", "waist_cm"],
    "bloodwork": [*LAB_CODES, "lab_age_days"],
    "medications": [f"med_{c}" for c in MEDICATION_CATEGORIES],
    "microbiome": ["microbiome_shannon", "microbiome_richness", "microbiome_sample_age_days"],
}
FEATURES = [name for names in GROUPS.values() for name in names]


@dataclass
class FeatureVector:
    values: dict[str, float]
    available: dict[str, bool]
    provenance: dict[str, object] = field(default_factory=dict)
    version: str = VERSION

    def row(self, names=None, indicators=True):
        names = names or FEATURES
        out = {n: self.values.get(n, math.nan) for n in names}
        if indicators:
            out.update({n + "__available": float(self.available.get(n, False)) for n in names})
        return out


def _slope(points, at, hours):
    sel = [(t, v) for t, v in points if at - timedelta(hours=hours) <= t < at]
    if len(sel) < 3:
        return math.nan
    x = np.array([(t - at).total_seconds() / 3600 for t, _ in sel])
    if x.max() - x.min() < hours / 4:
        return math.nan
    return float(np.polyfit(x, [v for _, v in sel], 1)[0])


def _ratio(a, b):
    if a is None or b is None or not math.isfinite(a) or not math.isfinite(b) or b <= 0:
        return math.nan
    return a / b


def build_features_v2(
    meal_at: datetime,
    timezone: str,
    nutrients: dict,
    items: list[dict],
    preparation: str = "",
    glucose: list[tuple[datetime, float]] = (),  # type: ignore[assignment]
    prior_meals: list[dict] = (),  # type: ignore[assignment]
    prior_responses: list[dict] = (),  # type: ignore[assignment]
    observations: list[dict] = (),  # type: ignore[assignment]
    profile: dict | None = None,
    medications: list[dict] = (),  # type: ignore[assignment]
    microbiome: dict | None = None,
    logging_started_at: datetime | None = None,
) -> FeatureVector:
    profile = profile or {}
    v: dict[str, float] = {}
    leaked = 0

    def num(code):
        entry = nutrients.get(code)
        if isinstance(entry, dict):
            value = entry.get("value")
        else:
            value = entry
        return float(value) if value is not None and math.isfinite(float(value)) else math.nan

    carb, fat, protein, fiber, sugar = (
        num(c) for c in ["carbohydrate", "fat", "protein", "fiber", "sugar"]
    )
    v.update(
        energy=num("energy"), carbohydrate=carb, protein=protein, fat=fat, fiber=fiber, sugar=sugar
    )
    v["grams"] = float(sum(i["grams"] for i in items)) if items else math.nan
    v["n_items"] = float(len(items)) if items else math.nan
    v["carb_fat_ratio"] = _ratio(carb, fat)
    v["fiber_per_carb"] = _ratio(fiber, carb)
    v["protein_per_carb"] = _ratio(protein, carb)
    v["sugar_fraction_of_carb"] = _ratio(sugar, carb)
    v["carb_x_fat"] = carb * fat / 100
    v["carb_x_protein"] = carb * protein / 100
    v["carb_x_fiber"] = carb * fiber / 100
    text = (preparation or "").casefold()
    for key, terms in PREPARATION_TERMS.items():
        v["prep_" + key] = float(any(term in text for term in terms)) if text.strip() else math.nan

    local = meal_at.astimezone(ZoneInfo(timezone))
    hour = local.hour + local.minute / 60
    v.update(
        local_hour=hour,
        local_hour_sin=math.sin(2 * math.pi * hour / 24),
        local_hour_cos=math.cos(2 * math.pi * hour / 24),
        weekend=float(local.weekday() >= 5),
    )

    # Previous meals: only those strictly before; cumulative zero only within logging period.
    earlier = sorted(
        (m for m in prior_meals if m["consumed_at"] < meal_at), key=lambda m: m["consumed_at"]
    )
    leaked += sum(1 for m in prior_meals if m["consumed_at"] >= meal_at)
    v["minutes_since_previous_meal"] = (
        (meal_at - earlier[-1]["consumed_at"]).total_seconds() / 60 if earlier else math.nan
    )
    for code, label in [("carbohydrate", "carb"), ("energy", "energy"), ("fiber", "fiber")]:
        for hours in (3, 6, 12, 24):
            name = f"{label}_prior_{hours}h"
            if name not in GROUPS["previous_meals"]:
                continue
            start = meal_at - timedelta(hours=hours)
            covered = logging_started_at is not None and logging_started_at <= start
            window = [m for m in earlier if m["consumed_at"] >= start]
            values = [m["nutrients"].get(code) for m in window]
            # A partial window gives only a lower bound, so it stays unavailable.
            if not covered or any(x is None for x in values):
                v[name] = math.nan
            else:
                v[name] = float(sum(values))
    if earlier and logging_started_at is not None and local.hour < 12:
        # Overnight fast only when the previous meal is documented and logging covered the night.
        gap = (meal_at - earlier[-1]["consumed_at"]).total_seconds() / 3600
        same_day = earlier[-1]["consumed_at"].astimezone(ZoneInfo(timezone)).date() == local.date()
        v["overnight_fast_hours"] = (
            gap if not same_day and logging_started_at <= earlier[-1]["consumed_at"] else math.nan
        )
    else:
        v["overnight_fast_hours"] = math.nan

    # CGM history strictly before the meal.
    glucose_sorted = sorted(glucose)
    cut = bisect_left([t for t, _ in glucose_sorted], meal_at)
    leaked += len(glucose_sorted) - cut
    history = glucose_sorted[:cut]
    pre15 = [val for t, val in history if t >= meal_at - timedelta(minutes=15)]
    v["baseline_glucose"] = float(np.median(pre15)) if len(pre15) >= 2 else math.nan
    for hours in (1, 2, 4):
        v[f"glucose_trend_{hours}h"] = _slope(history, meal_at, hours)
    recent = [val for t, val in history if t >= meal_at - timedelta(hours=2)]
    v["glucose_sd_2h"] = float(np.std(recent, ddof=1)) if len(recent) >= 3 else math.nan
    day = [val for t, val in history if t >= meal_at - timedelta(hours=24)]
    v["glucose_mean_24h"] = float(np.mean(day)) if len(day) >= 48 else math.nan

    closed = [r for r in prior_responses if r["window_end"] <= meal_at]
    leaked += len(prior_responses) - len(closed)
    v["prior_response_count"] = float(len(closed))
    v["prior_response_mean"] = (
        float(np.mean([r["iauc"] for r in closed[-5:]])) if closed else math.nan
    )

    obs = [o for o in observations if o["measured_at"] < meal_at]
    leaked += len(observations) - len(obs)

    def latest(code, within):
        sel = [o for o in obs if o["code"] == code and o["measured_at"] >= meal_at - within]
        return max(sel, key=lambda o: o["measured_at"]) if sel else None

    sleep = latest("sleep_hours", timedelta(hours=36))
    v["sleep_hours_prior"] = float(sleep["value"]) if sleep else math.nan
    week = [
        o["value"]
        for o in obs
        if o["code"] == "sleep_hours" and o["measured_at"] >= meal_at - timedelta(days=7)
    ]
    v["sleep_regularity_sd_7d"] = float(np.std(week, ddof=1)) if len(week) >= 4 else math.nan
    for code, name in [
        ("activity_minutes", "activity_minutes_prior_24h"),
        ("steps", "steps_prior_24h"),
    ]:
        sel = [
            o["value"]
            for o in obs
            if o["code"] == code and o["measured_at"] >= meal_at - timedelta(hours=24)
        ]
        v[name] = float(sum(sel)) if sel else math.nan
    exercise = [o for o in obs if o["code"] == "activity_minutes" and o["value"] > 0]
    v["minutes_since_exercise"] = (
        (meal_at - max(o["measured_at"] for o in exercise)).total_seconds() / 60
        if exercise
        else math.nan
    )

    v["age"] = float(profile["age"]) if profile.get("age") is not None else math.nan
    sex = profile.get("sex")
    v["sex_female"] = 1.0 if sex == "female" else 0.0 if sex == "male" else math.nan
    for code in ["bmi", "waist_cm"]:
        if profile.get(code) is not None:
            v[code] = float(profile[code])
        else:
            found = latest(code, timedelta(days=365))
            v[code] = float(found["value"]) if found else math.nan
    lab_ages = []
    for code in LAB_CODES:
        found = latest(code, timedelta(days=365))
        v[code] = float(found["value"]) if found else math.nan
        if found:
            lab_ages.append((meal_at - found["measured_at"]).total_seconds() / 86400)
    v["lab_age_days"] = float(max(lab_ages)) if lab_ages else math.nan

    for category in MEDICATION_CATEGORIES:
        active = [
            m
            for m in medications
            if m["category"] == category
            and m["started_at"] < meal_at
            and (m.get("ended_at") is None or m["ended_at"] > meal_at)
        ]
        # Medication lists are clinician-documented: absence in a reviewed list is a true 0.
        v["med_" + category] = (
            float(bool(active)) if profile.get("medications_reviewed") else math.nan
        )

    if microbiome and microbiome["collected_at"] < meal_at:
        abundances = np.asarray([a for a in microbiome["features"].values() if a > 0], float)
        if len(abundances):
            p = abundances / abundances.sum()
            v["microbiome_shannon"] = float(-(p * np.log(p)).sum())
            v["microbiome_richness"] = float(len(abundances))
        else:
            v["microbiome_shannon"] = v["microbiome_richness"] = math.nan
        v["microbiome_sample_age_days"] = (
            meal_at - microbiome["collected_at"]
        ).total_seconds() / 86400
    else:
        v["microbiome_shannon"] = v["microbiome_richness"] = v["microbiome_sample_age_days"] = (
            math.nan
        )

    available = {k: bool(np.isfinite(val)) for k, val in v.items()}
    provenance = {
        "leakage_guard": {"future_records_ignored": leaked},
        "microbiome": {
            k: microbiome.get(k)
            for k in ("methodology", "batch", "database_version", "collected_at")
        }
        if microbiome
        else None,
        "logging_started_at": logging_started_at.isoformat() if logging_started_at else None,
    }
    return FeatureVector(values=v, available=available, provenance=dict(provenance))


def clr_features(features: dict[str, float], taxa: list[str], pseudocount=1e-6):
    """Centred log-ratio for a fixed, training-selected taxa list; absent taxon = below detection.

    Below-detection is replaced by the pseudocount after closure, which is an explicit
    compositional assumption (documented in scientific-methods), not an observed abundance.
    """
    x = np.array([max(float(features.get(t, 0.0)), 0.0) for t in taxa])
    total = sum(max(float(a), 0.0) for a in features.values())
    if total <= 0:
        return {f"clr_{t}": math.nan for t in taxa}
    logs = np.log(np.maximum(x / total, pseudocount))
    allfeatures = np.log(
        np.maximum(np.array([max(float(a), 0) for a in features.values()]) / total, pseudocount)
    )
    return {f"clr_{t}": float(val) for t, val in zip(taxa, logs - allfeatures.mean())}
