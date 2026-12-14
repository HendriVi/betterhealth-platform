"""Postprandial glycemic response (PPGR) as the 2-hour incremental AUC.

[SUPP] "the median of all glucose values from the 30-minute period prior to the meal was taken as
the initial glucose level, above which the incremental area was calculated. We filtered out meals
that had incomplete glucose measurements in the time window of 30 minutes before and 2 hours after
the logged meal time." iAUC is computed "as previously described (Wolever and Jenkins, 1986)".
[PAPER] units are mg/dl*h (Figures 2-3).

Wolever & Jenkins (1986) iAUC: trapezoidal area above the baseline, ignoring area below it; a
segment that crosses the baseline contributes only its triangle above the baseline.

[INFERRED] "incomplete" is operationalised as: at least one reading in the 30 min before the meal,
first reading no later than ``t-30+interval``, last reading no earlier than ``t+120-interval`` and
no gap between consecutive readings wider than ``max_gap_min``. The original iPro2 sampled every
5 min; the original gap tolerance is not stated.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

PRE_MIN = 30.0
POST_MIN = 120.0


@dataclass(frozen=True)
class IaucResult:
    status: str  # "ok" or a reason for exclusion
    iauc: float = float("nan")  # mg/dl*h
    baseline: float = float("nan")  # mg/dl
    peak_delta: float = float("nan")  # mg/dl above baseline


def positive_incremental_area(t_min: np.ndarray, delta: np.ndarray) -> float:
    """Area above zero of a piecewise-linear curve (Wolever-Jenkins); x in minutes."""
    area = 0.0
    for i in range(len(t_min) - 1):
        x0, x1, y0, y1 = t_min[i], t_min[i + 1], delta[i], delta[i + 1]
        dx = x1 - x0
        if dx <= 0:
            continue
        if y0 >= 0 and y1 >= 0:
            area += dx * (y0 + y1) / 2
        elif y0 > 0 > y1:
            area += y0 * (dx * y0 / (y0 - y1)) / 2
        elif y1 > 0 > y0:
            area += y1 * (dx * y1 / (y1 - y0)) / 2
    return float(area)


def iauc_zeevi(
    t_min: np.ndarray,
    glucose_mgdl: np.ndarray,
    meal_min: float,
    interval_min: float = 5.0,
    max_gap_min: float = 15.0,
) -> IaucResult:
    """Zeevi-convention 2-h iAUC. ``t_min`` are reading times in minutes on any common axis."""
    t = np.asarray(t_min, float)
    g = np.asarray(glucose_mgdl, float)
    ok = np.isfinite(t) & np.isfinite(g)
    t, g = t[ok], g[ok]
    lo, hi = meal_min - PRE_MIN, meal_min + POST_MIN
    # Include one reading on each side so the window edges can be interpolated.
    i0 = max(int(np.searchsorted(t, lo, "left")) - 1, 0)
    i1 = min(int(np.searchsorted(t, hi, "right")) + 1, len(t))
    tw, gw = t[i0:i1], g[i0:i1]
    inside = (tw >= lo) & (tw <= hi)
    if inside.sum() < 2:
        return IaucResult("incomplete:no_readings")
    ti = tw[inside]
    if ti[0] > lo + interval_min or ti[-1] < hi - interval_min:
        return IaucResult("incomplete:window_not_covered")
    if np.max(np.diff(ti)) > max_gap_min:
        return IaucResult("incomplete:gap")
    pre = gw[(tw >= lo) & (tw < meal_min)]
    if len(pre) == 0:
        return IaucResult("incomplete:no_premeal")
    baseline = float(np.median(pre))
    # Post-meal curve from t=meal to t=meal+120, edges linearly interpolated.
    grid = np.concatenate([[meal_min], tw[(tw > meal_min) & (tw < hi)], [hi]])
    curve = np.interp(grid, tw, gw)
    delta = curve - baseline
    area_mg_min = positive_incremental_area(grid, delta)
    return IaucResult("ok", area_mg_min / 60.0, baseline, float(np.max(delta)))


def premeal_features(
    t_min: np.ndarray, glucose_mgdl: np.ndarray, meal_min: float, interval_min: float = 5.0
) -> dict:
    """[SUPP] "CGM-derived features - iAUC and glucose trend of 1, 2, and 4 hours prior to the meal".

    [INFERRED] window iAUC = positive area above the first reading of that window (mg/dl*h);
    trend = least-squares slope (mg/dl per h). Missing (NaN) unless >=80% of the readings expected at
    the sensor's sampling interval (5 min Dexcom/iPro2, 15 min Libre history).
    [EXTENSION] ``glucose_premeal_median`` (the iAUC baseline) is reported separately so its
    contribution can be ablated; Zeevi did not list it as a feature.
    """
    t = np.asarray(t_min, float)
    g = np.asarray(glucose_mgdl, float)
    out: dict[str, float] = {}
    pre30 = g[(t >= meal_min - 30) & (t < meal_min)]
    out["glucose_premeal_median"] = float(np.median(pre30)) if len(pre30) else np.nan
    for hours in (1, 2, 4):
        m = (t >= meal_min - 60 * hours) & (t < meal_min)
        tw, gw = t[m], g[m]
        if len(tw) < 0.8 * 60 * hours / interval_min:
            out[f"cgm_iauc_prior_{hours}h"] = np.nan
            out[f"cgm_trend_prior_{hours}h"] = np.nan
            continue
        out[f"cgm_iauc_prior_{hours}h"] = positive_incremental_area(tw, gw - gw[0]) / 60.0
        out[f"cgm_trend_prior_{hours}h"] = float(np.polyfit((tw - meal_min) / 60.0, gw, 1)[0])
    return out
