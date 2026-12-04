"""Configurable 14-day individual calibration protocol (calibration-protocol-v1).

Purpose: collect the most useful individual meal-response information for individual-only learning
(ml.individual.learners) at the lowest patient burden. The designer produces a day-by-day schedule
and the *expected* information under the documented individual-bayes-v1 priors: the expected
posterior SD of the person's baseline response and carbohydrate sensitivity, the expected number
of scorable responses and of repeat pairs. These are design-time expectations, not results.

Real-data inputs (research/metabolic-intelligence/reports/transfer.json, individual-learning.json):
  * free-living logged meals are scorable under the v1 convention only 26-38% of the time
    (Duke 38%, BUT 26%) mainly because another eating occasion falls within 2 h; CGMacros, where
    meals were spaced, reached 72%. Spacing instructions are therefore the main lever.
  * individual-bayes-v1 needed about 5-10 scorable meals before it beat the person's own mean;
    persons with a wider spread of carbohydrate per meal benefited more (exploratory).
  * repeated identical meals were only moderately reproducible (ICC 0.34-0.76; median CV 32-43%),
    so a reference meal should be repeated at least twice.
Added after the Hall 2018 standardized-meal evaluation and the calibration-window evaluation
(reports standardized-meals.json, calibration-window.json); see ASSUMPTION_BASIS:
  * structured, fasted breakfasts were scorable 85% of the time (Hall 2018), matching the 0.85
    assumption;
  * even standardized meals had a within-person median CV of 44%; only a low-fat, high-sugar meal
    separated people reliably (ICC 0.84 vs 0.33-0.35), so the reference meal should be low in fat
    and fibre;
  * with free-living logging, 7 days of history gave a Bayes gain over the own mean on BUT, 5 days
    a smaller one and 3 days none, so the habitual-logging days are not a formality.
Defaults below are a priori choices; they must be reviewed by the clinical team and an ethics
board before use. No meal content is prescribed here: actual challenge foods come from
clinician-configured challenge protocols, and allergen/medication review stays a precondition.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ml.individual.learners import PRIORS, SCALES

VERSION = "calibration-protocol-v1"

DEFAULTS: dict[str, Any] = {
    "days": 14,
    "warmup_days": 1,
    "reference_challenge_carb_g": 50.0,
    "reference_repeats": 2,
    "contrast_carb_g": [15.0, 45.0, 75.0],
    "include_mixed_macronutrient_contrast": True,
    "habitual_logging": True,
    "habitual_meals_per_day": 3,
    "habitual_logging_days": None,  # None = every day after warm-up
    "spacing_instruction": True,
    "supervised_reference_repeats": 1,
    "max_structured_meals_per_day": 1,
    "expected_scorable_fraction": {
        "structured_after_overnight_fast": 0.85,
        "habitual_with_spacing_instruction": 0.45,
        "habitual_without_spacing_instruction": 0.30,
    },
    "residual_sd_assumed": 70.0,
}


# Which design inputs are measured in commercially usable data and which remain assumptions.
ASSUMPTION_BASIS: dict[str, dict] = {
    "structured_after_overnight_fast": {
        "status": "measured",
        "value": 0.85,
        "evidence": "Hall 2018 (CC BY 4.0): 150/176 standardized breakfasts scorable under v1",
    },
    "habitual_without_spacing_instruction": {
        "status": "measured (range)",
        "value": 0.30,
        "evidence": "Per-person median scorable fraction of free-living logs: BUT 0.30, Duke 0.51 "
        "(CGMacros 0.76, research-only); the default uses the conservative end",
    },
    "habitual_with_spacing_instruction": {
        "status": "assumed",
        "value": 0.45,
        "evidence": "No dataset tested a spacing instruction; replace with pilot data",
    },
    "habitual_meals_per_day": {
        "status": "instruction-dependent",
        "value": 3,
        "evidence": "Study participants logged 5.0 (Duke) and 6.5 (BUT) eating occasions per day; "
        "the protocol asks for main meals only, so fewer are expected",
    },
}


def _structured(config) -> list[dict]:
    meals = [
        {
            "kind": "reference_challenge",
            "carbohydrate": config["reference_challenge_carb_g"],
            "repeat": i + 1,
        }
        for i in range(config["reference_repeats"])
    ]
    meals += [
        {"kind": "carbohydrate_contrast", "carbohydrate": c} for c in config["contrast_carb_g"]
    ]
    if config["include_mixed_macronutrient_contrast"]:
        meals.append(
            {
                "kind": "mixed_macronutrient_contrast",
                "carbohydrate": config["contrast_carb_g"][len(config["contrast_carb_g"]) // 2],
                "fat": 25.0,
                "protein": 25.0,
            }
        )
    return meals


def schedule(config: dict | None = None) -> dict:
    """Day-by-day plan: structured breakfasts spread across the wear period, references apart."""
    c: dict[str, Any] = {**DEFAULTS, **(config or {})}
    if c["days"] < 7 or c["days"] > 28:
        raise ValueError("Protocol length must be 7-28 days")
    structured = _structured(c)
    usable_days = list(range(c["warmup_days"] + 1, c["days"]))  # last day: sensor removal
    capacity = len(usable_days) * c["max_structured_meals_per_day"]
    if len(structured) > capacity:
        raise ValueError("More structured meals than the burden limit allows")
    # Reference repeats early and late (drift and reproducibility); contrasts interleaved.
    order = sorted(
        structured, key=lambda m: (m["kind"] != "reference_challenge", m.get("repeat", 0))
    )
    refs = [m for m in order if m["kind"] == "reference_challenge"]
    rest = [m for m in order if m["kind"] != "reference_challenge"]
    slots: list[dict] = []
    # Reference repeats spread over the whole period (first and last usable day for 2 repeats).
    ref_days = [
        usable_days[int(i)]
        for i in np.linspace(0, len(usable_days) - 1, len(refs)).round().astype(int)
    ]
    free_days = [d for d in usable_days if d not in ref_days]
    rest_days = (
        [
            free_days[int(i)]
            for i in np.linspace(0, len(free_days) - 1, len(rest)).round().astype(int)
        ]
        if rest
        else []
    )
    for d, m in zip(ref_days, refs):
        slots.append({"day": int(d), **m})
    for d, m in zip(rest_days, rest):
        slots.append({"day": int(d), **m})
    plan = []
    for day in range(1, c["days"] + 1):
        entry: dict[str, Any] = {"day": day, "structured": [s for s in slots if s["day"] == day]}
        if day <= c["warmup_days"]:
            entry["note"] = (
                "Sensor insertion/warm-up: log meals, no structured tests (first-day readings flagged)"
            )
        elif day == c["days"]:
            entry["note"] = "Sensor removal; data upload and review"
        for s in entry["structured"]:
            s["timing"] = "breakfast after >= 8 h overnight fast"
            if s["kind"] == "reference_challenge":
                s["composition"] = "low fat (< 5 g) and low fibre (< 3 g); same food each repeat"
                s["timestamp_capture"] = (
                    "supervised start (in clinic or video call) plus app confirmation"
                    if s.get("repeat", 0) <= c["supervised_reference_repeats"]
                    else "app start-of-meal confirmation plus photo (independent of the meal log)"
                )
            else:
                s["timestamp_capture"] = (
                    "app start-of-meal confirmation plus photo (independent of the meal log)"
                )
            s["conditions"] = [
                "confirm the time of the first bite in the app at that moment",
                "finish within 15 min",
                "no other food or caloric drink for 2 h",
                "no planned exercise from 30 min before to 2 h after",
                "skip and reschedule if unwell, hypoglycaemic or after unusual night",
            ]
        last_habitual_day = (
            c["days"]
            if c["habitual_logging_days"] is None
            else c["warmup_days"] + c["habitual_logging_days"]
        )
        if c["habitual_logging"] and day <= last_habitual_day:
            entry["habitual"] = {
                "log": "photo + time of first bite + portion",
                "spacing": "where comfortable, leave >= 2 h between eating occasions"
                if c["spacing_instruction"]
                else None,
            }
        plan.append(entry)
    return {"version": VERSION, "config": c, "days": plan, "structured_meals": len(slots)}


def expected_information(config: dict | None = None, draws: int = 400, seed: int = 5) -> dict:
    """Expected posterior SD of intercept and carbohydrate slope (individual-bayes-v1 priors)."""
    c: dict[str, Any] = {**DEFAULTS, **(config or {})}
    rng = np.random.default_rng(seed)
    f = c["expected_scorable_fraction"]
    structured = _structured(c)
    hab_frac = (
        f["habitual_with_spacing_instruction"]
        if c["spacing_instruction"]
        else f["habitual_without_spacing_instruction"]
    )
    n_hab_days = (
        max(0, c["days"] - 1)
        if c["habitual_logging_days"] is None
        else min(c["habitual_logging_days"], max(0, c["days"] - 1))
    )
    s0sq = PRIORS["sigma2_b0"] / (PRIORS["sigma2_a0"] - 1)
    V0 = np.diag([PRIORS["intercept"][1] ** 2, PRIORS["carbohydrate"][1] ** 2]) / s0sq
    sd_slope, sd_int, n_scored, pairs = [], [], [], []
    for _ in range(draws):
        kept = [m for m in structured if rng.random() < f["structured_after_overnight_fast"]]
        carbs = [m["carbohydrate"] for m in kept]
        ref_ok = sum(1 for m in kept if m["kind"] == "reference_challenge")
        if c["habitual_logging"]:
            k = rng.binomial(n_hab_days * c["habitual_meals_per_day"], hab_frac)
            # Habitual carbohydrate per meal: lognormal around 30 g (Duke/BUT medians 31-32 g).
            carbs += list(np.exp(rng.normal(math.log(30), 0.7, k)))
        X = (
            np.column_stack([np.ones(len(carbs)), np.array(carbs) / SCALES["carbohydrate"]])
            if carbs
            else np.zeros((0, 2))
        )
        cov = c["residual_sd_assumed"] ** 2 * np.linalg.inv(np.linalg.inv(V0) + X.T @ X)
        sd_int.append(math.sqrt(cov[0, 0]))
        sd_slope.append(math.sqrt(cov[1, 1]))
        n_scored.append(len(carbs))
        pairs.append(max(0, ref_ok - 1))
    burden = {
        "structured_breakfasts": len(structured),
        "restricted_hours": round(len(structured) * 2.5, 1),
        "habitual_logging_days": n_hab_days if c["habitual_logging"] else 0,
    }
    return {
        "version": VERSION,
        "expected_scorable_responses": {
            "median": float(np.median(n_scored)),
            "p10": float(np.percentile(n_scored, 10)),
        },
        "expected_posterior_sd": {
            "intercept_mmol_l_min": float(np.median(sd_int)),
            "carbohydrate_per_50g_mmol_l_min": float(np.median(sd_slope)),
            "prior_sd": {
                "intercept": PRIORS["intercept"][1],
                "carbohydrate_per_50g": PRIORS["carbohydrate"][1],
            },
        },
        "reference_repeat_pairs": int(np.median(pairs)),
        "burden": burden,
        "assumptions": {
            "scorable_fractions": f,
            "residual_sd_assumed": c["residual_sd_assumed"],
            "basis": ASSUMPTION_BASIS,
            "note": "Expectations under documented priors and assumed scorable fractions; not outcomes.",
        },
    }


CANDIDATES = {
    "habitual_logging_only": {
        "reference_repeats": 0,
        "contrast_carb_g": [],
        "include_mixed_macronutrient_contrast": False,
        "spacing_instruction": False,
    },
    "habitual_with_spacing": {
        "reference_repeats": 0,
        "contrast_carb_g": [],
        "include_mixed_macronutrient_contrast": False,
        "spacing_instruction": True,
    },
    "default": {},
    "intensive": {"reference_repeats": 3, "contrast_carb_g": [15.0, 30.0, 45.0, 60.0, 75.0, 90.0]},
}

# Recommended practical design (inspired by the Weizmann approach of repeated standardized
# breakfasts plus free-living logging; adapted to the evidence in
# documentation/metabolic-intelligence-results.md sections 10-12):
#  * 3 repeats of a low-fat, low-fibre 50 g reference (only such a meal was reproducible, Hall 2018),
#    one of them with a supervised start: independent timestamps for protocol validation;
#  * 2 carbohydrate contrasts and 1 mixed meal: 6 structured breakfasts in total, as in the default;
#  * habitual logging of main meals for the first 7 days after warm-up only (7 days of free-living
#    history gave the individual learner its gain on BUT), structured mornings only afterwards.
RECOMMENDED: dict[str, Any] = {
    "reference_repeats": 3,
    "contrast_carb_g": [25.0, 75.0],
    "include_mixed_macronutrient_contrast": True,
    "habitual_logging_days": 7,
    "supervised_reference_repeats": 1,
}
CANDIDATES["recommended"] = RECOMMENDED
PRESETS = {"default": {}, "recommended": RECOMMENDED}


def compare(config: dict | None = None) -> dict:
    out = {}
    for name, overrides in CANDIDATES.items():
        cfg = {**(config or {}), **overrides}
        info = expected_information(cfg)
        info["schedule_feasible"] = True
        try:
            schedule(cfg)
        except ValueError as e:
            info["schedule_feasible"] = False
            info["reason"] = str(e)
        out[name] = info
    return {
        "version": VERSION,
        "designs": out,
        "selection_rule": "Prefer the least burdensome design whose expected carbohydrate-slope SD is "
        "<= 50% of the prior SD and that yields >= 10 scorable responses and >= 1 reference repeat pair.",
    }
