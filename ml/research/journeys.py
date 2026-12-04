"""Synthetic 12-week precision-nutrition journeys with known ground truth (journeys-v1).

Every value is generated from explicit, documented parameters; nothing is fitted to or copied
from a real person. Use: workflow testing, positive/negative controls for personalization
methods, and missing-data stress tests. Never as evidence of efficacy.

Ground truth per profile:
  response(meal) = offset + carb_slope*carb*(1 - fiber_damp*fiber/carb_ratio)
                   - fat_damp*fat + circadian*cos(2pi(hour-8)/24) + sleep_effect*(7 - sleep) + e
CGM traces are simulated (5-min) only in CGM-wear weeks (1-2 calibration, 12 reassessment) by
adding a smooth response curve whose 2 h positive iAUC equals the true response, plus sensor
noise and gaps. Measured responses therefore differ from truth by measurement error.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np

VERSION = "journeys-v1"
START = datetime(2026, 1, 5, tzinfo=UTC)
FOODS = {
    # name: per-serving carbohydrate, fiber, protein, fat, energy
    "white_bread_meal": (50, 2, 8, 3, 270),
    "oat_porridge": (45, 7, 10, 6, 280),
    "rice_bowl": (70, 2, 12, 10, 430),
    "lentil_stew": (40, 14, 18, 8, 330),
    "pasta": (80, 4, 15, 12, 500),
    "salad_chicken": (12, 6, 35, 18, 350),
    "yogurt_fruit": (30, 3, 12, 5, 210),
    "pizza": (75, 4, 25, 28, 650),
    "omelette": (4, 1, 20, 22, 290),
    "potato_fish": (55, 6, 30, 12, 470),
}
CHALLENGE = "white_bread_meal"
CGM_WEEKS = {1, 2, 12}


@dataclass
class Scenario:
    slope_sd: float = 0.35  # between-person SD of carbohydrate sensitivity (relative)
    offset_sd: float = 25.0
    noise_sd: float = 30.0
    logging_omission: float = 0.10
    sensor_gap_rate: float = 0.02
    microbiome_available: float = 0.6
    adherence_mean: float = 0.7
    individual_variation: bool = True  # False: every response parameter identical (null control)


def _curve(true_iauc, minutes):
    """Gamma-like curve with 2 h positive area == true_iauc (trapezoid on 5-min grid)."""
    shape = np.where(minutes >= 0, (minutes / 45.0) ** 2 * np.exp(-2 * (minutes / 45.0 - 1)), 0.0)
    grid = np.arange(0, 121, 5)
    base = (grid / 45.0) ** 2 * np.exp(-2 * (grid / 45.0 - 1))
    area = float(np.sum((base[1:] + base[:-1]) / 2 * 5))
    return shape * (true_iauc / area if area > 0 else 0.0)


def profile_parameters(rng, i, scenario):
    sex = "female" if rng.random() < 0.5 else "male"
    age = int(rng.integers(22, 75))
    bmi = float(np.clip(rng.normal(27, 4.5), 18, 45))
    insulin_resistance = float(np.clip(rng.normal(0, 1) + 0.08 * (bmi - 27), -2.5, 3.5))
    meds = []
    if insulin_resistance > 2.0 and rng.random() < 0.5:
        meds.append({"name": "Metformin", "review_class": None})
    if rng.random() < 0.05:
        meds.append({"name": "Quetiapine", "review_class": "antipsychotic"})
    if rng.random() < 0.04:
        meds.append({"name": "Lithium carbonate", "review_class": "lithium"})
    truth = {
        "offset": float(rng.normal(40, scenario.offset_sd)),
        "carb_slope": float(
            2.4 * math.exp(rng.normal(0.25 * insulin_resistance, scenario.slope_sd))
        ),
        "fiber_damp": float(np.clip(rng.normal(0.25, 0.1), 0, 0.6)),
        "fat_damp": float(np.clip(rng.normal(0.6, 0.4), -0.5, 2.0)),
        "circadian": float(rng.normal(15, 10)),
        "sleep_effect": float(rng.normal(8, 6)),
        "noise_sd": scenario.noise_sd,
        "insulin_resistance_latent": insulin_resistance,
    }
    if not scenario.individual_variation:
        truth.update(
            offset=40.0,
            carb_slope=2.4,
            fiber_damp=0.25,
            fat_damp=0.6,
            circadian=15.0,
            sleep_effect=8.0,
        )
    labs = {
        "hba1c": round(5.3 + 0.25 * insulin_resistance + rng.normal(0, 0.2), 1),
        "fasting_glucose": round(5.0 + 0.35 * insulin_resistance + rng.normal(0, 0.3), 1),
        "fasting_insulin": round(
            float(np.exp(2.1 + 0.35 * insulin_resistance + rng.normal(0, 0.25))), 1
        ),
        "triglycerides": round(
            float(np.exp(4.7 + 0.2 * insulin_resistance + rng.normal(0, 0.3))), 0
        ),
        "hdl": round(float(55 - 5 * insulin_resistance + rng.normal(0, 8)), 0),
    }
    return {
        "profile_id": f"SYN-{i:05d}",
        "synthetic": True,
        "sex": sex,
        "age": age,
        "bmi": round(bmi, 1),
        "allergies": ["peanut"] if rng.random() < 0.06 else [],
        "medications": meds,
        "labs_baseline": labs,
        "phq9_baseline": int(np.clip(rng.normal(7, 5), 0, 27)),
        "truth": truth,
    }


def true_response(truth, food, hour, sleep, rng):
    carb, fiber, _, fat, _ = FOODS[food]
    eff = truth["carb_slope"] * carb * max(0.2, 1 - truth["fiber_damp"] * fiber / max(carb, 1) * 3)
    value = (
        truth["offset"]
        + eff
        - truth["fat_damp"] * fat
        + truth["circadian"] * math.cos(2 * math.pi * (hour - 8) / 24)
        + truth["sleep_effect"] * (7 - sleep)
        + rng.normal(0, truth["noise_sd"])
    )
    return max(0.0, value)


def journey(i, seed=2026, scenario: Scenario | None = None, weeks=12):
    scenario = scenario or Scenario()
    rng = np.random.default_rng([seed, i])
    p = profile_parameters(rng, i, scenario)
    truth = p["truth"]
    meals, sleep_log, activity_log, ema = [], [], [], []
    adherence = float(np.clip(rng.normal(scenario.adherence_mean, 0.15), 0.1, 1.0))
    microbiome = None
    if rng.random() < scenario.microbiome_available:
        microbiome = {
            "collected_at": (START + timedelta(days=3)).isoformat(),
            "shannon": round(
                float(rng.normal(3.4, 0.5) - 0.1 * truth["insulin_resistance_latent"]), 2
            ),
            "note": "synthetic summary only; not used to generate responses",
        }
    challenge_days = {2, 6, 10} if rng.random() > 0.1 else {2}
    foods = list(FOODS)
    for day in range(weeks * 7):
        week = day // 7 + 1
        date = START + timedelta(days=day)
        sleep = float(np.clip(rng.normal(7, 1.0), 3.5, 10))
        sleep_log.append({"date": date.date().isoformat(), "sleep_hours": round(sleep, 2)})
        activity_log.append(
            {"date": date.date().isoformat(), "activity_minutes": int(max(0, rng.normal(30, 20)))}
        )
        if day % 7 == 6:
            ema.append(
                {
                    "date": date.date().isoformat(),
                    "mood_0_10": int(np.clip(rng.normal(6, 1.5), 0, 10)),
                }
            )
        planned_phase = week >= 4
        for slot, hour in [("breakfast", 8), ("lunch", 12.5), ("dinner", 19)]:
            if day in challenge_days and slot == "breakfast" and week <= 2:
                food = CHALLENGE
            elif planned_phase and rng.random() < adherence:
                # Plan favours lower-glycaemic options; adherence imperfect.
                food = rng.choice(
                    ["oat_porridge", "lentil_stew", "salad_chicken", "omelette", "potato_fish"]
                )
            else:
                food = rng.choice(foods)
            at = date + timedelta(hours=hour + rng.normal(0, 0.5))
            response = true_response(truth, food, at.hour + at.minute / 60, sleep, rng)
            meals.append(
                {
                    "consumed_at": at.isoformat(),
                    "slot": slot,
                    "food": food,
                    "nutrients": dict(
                        zip(["carbohydrate", "fiber", "protein", "fat", "energy"], FOODS[food])
                    ),
                    "challenge": food == CHALLENGE
                    and day in challenge_days
                    and slot == "breakfast"
                    and week <= 2,
                    "logged": bool(rng.random() > scenario.logging_omission),
                    "true_iauc": response,
                    "cgm_week": week in CGM_WEEKS,
                }
            )
    cgm = []
    for week in sorted(CGM_WEEKS):
        if week > weeks:
            continue
        t0 = START + timedelta(days=7 * (week - 1))
        n = 7 * 288
        minutes = np.arange(n) * 5
        shift = 0.2 * truth["insulin_resistance_latent"] if scenario.individual_variation else 0.0
        level = 4.9 + shift + np.zeros(n)
        for m in meals:
            at = datetime.fromisoformat(m["consumed_at"])
            if t0 <= at < t0 + timedelta(days=7):
                rel = minutes - (at - t0).total_seconds() / 60
                level += _curve(m["true_iauc"], rel)
        level += rng.normal(0, 0.12, n)
        keep = rng.random(n) > scenario.sensor_gap_rate
        if rng.random() < 0.3:  # one multi-hour dropout
            s = int(rng.integers(0, n - 60))
            keep[s : s + int(rng.integers(12, 60))] = False
        cgm += [
            ((t0 + timedelta(minutes=int(mm))).isoformat(), round(float(v), 2))
            for mm, v, k in zip(minutes, level, keep)
            if k
        ]
    labs_end = {k: v for k, v in p["labs_baseline"].items()}
    labs_end["hba1c"] = round(labs_end["hba1c"] - 0.1 * adherence + rng.normal(0, 0.1), 1)
    return {
        **p,
        "version": VERSION,
        "seed": [seed, i],
        "adherence": adherence,
        "microbiome": microbiome,
        "meals": meals,
        "cgm": cgm,
        "sleep": sleep_log,
        "activity": activity_log,
        "ema": ema,
        "labs_week12": labs_end,
        "phq9_week12": int(np.clip(p["phq9_baseline"] + rng.normal(0, 3), 0, 27)),
        "outcome_note": "PHQ-9 change is pure noise by construction: any detected 'effect' is a false positive.",
    }


def generate(n=100, seed=2026, scenario: Scenario | None = None, weeks=12):
    return [journey(i, seed, scenario, weeks) for i in range(n)]


def measured_meal_table(journeys):
    """Score logged CGM-week meals through the production responses-v2 pipeline."""
    from app.glucose.processing import response_profile

    rows = []
    for j in journeys:
        cgm = [(datetime.fromisoformat(t), v) for t, v in j["cgm"]]
        logged = [m for m in j["meals"] if m["logged"]]
        all_times = [datetime.fromisoformat(m["consumed_at"]) for m in j["meals"]]
        for m in logged:
            at = datetime.fromisoformat(m["consumed_at"])
            row = {
                "subject_id": j["profile_id"],
                "measured_at": m["consumed_at"],
                "food": m["food"],
                "challenge": m["challenge"],
                "true_iauc": m["true_iauc"],
                "hour": at.hour + at.minute / 60,
                **m["nutrients"],
            }
            if m["cgm_week"]:
                # Unlogged meals still disturb the glucose trace (realistic contamination).
                p = response_profile(cgm, at, [t for t in all_times if t != at])
                row.update(
                    status=p["status"],
                    measured_iauc=p.get("iauc_positive"),
                    baseline_glucose=p.get("baseline"),
                )
            else:
                row.update(status="no_cgm", measured_iauc=None, baseline_glucose=None)
            rows.append(row)
    return rows
