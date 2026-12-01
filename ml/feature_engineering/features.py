from datetime import timedelta

import numpy as np

VERSION = "features-v1"
FEATURES = [
    "energy",
    "carbohydrate",
    "protein",
    "fat",
    "fiber",
    "sugar",
    "grams",
    "hour",
    "baseline_glucose",
    "recent_glucose_sd",
    "sleep_hours",
    "activity_minutes",
    "age",
    "bmi",
]


def build_features(meal_at, nutrients, grams, history, profile):
    """Strictly predecision observations; post-meal values are forbidden even if supplied."""
    prior = [r for r in history if r["measured_at"] < meal_at]
    recent = [
        r["value"]
        for r in prior
        if r["code"] == "glucose" and r["measured_at"] >= meal_at - timedelta(hours=2)
    ]

    def latest(code):
        vals = sorted(
            (
                r
                for r in prior
                if r["code"] == code
                and r["measured_at"]
                >= meal_at - timedelta(minutes=15 if code == "glucose" else 48 * 60)
            ),
            key=lambda r: r["measured_at"],
        )
        return vals[-1]["value"] if vals else np.nan

    out = {k: nutrients.get(k, {}).get("value", np.nan) for k in FEATURES[:6]}
    out.update(
        grams=grams,
        hour=meal_at.hour + meal_at.minute / 60,
        baseline_glucose=latest("glucose"),
        recent_glucose_sd=float(np.std(recent)) if len(recent) > 1 else np.nan,
        sleep_hours=latest("sleep_hours"),
        activity_minutes=latest("activity_minutes"),
        age=profile.get("age", np.nan),
        bmi=profile.get("bmi", np.nan),
    )
    return [out[k] if out[k] is not None else np.nan for k in FEATURES]
