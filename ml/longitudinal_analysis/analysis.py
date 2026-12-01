import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import spearmanr
from statsmodels.stats.multitest import multipletests


def analyze(records, x_code, y_code, lag_days=0, adjustment_codes=()):
    if not records:
        return {"status": "insufficient_data", "n": 0}
    data = pd.DataFrame(records)
    data["day"] = pd.to_datetime(data["measured_at"], utc=True).dt.floor("D")
    table = data.pivot_table(index="day", columns="code", values="value", aggfunc="mean")
    if x_code not in table or y_code not in table:
        return {"status": "insufficient_data", "n": 0}
    # Reindex a daily calendar before lagging, so a missing day never becomes "one day".
    table = table.reindex(pd.date_range(table.index.min(), table.index.max(), freq="D"))
    cols = [x_code, *[c for c in adjustment_codes if c != x_code and c != y_code]]
    if any(c not in table for c in cols):
        return {"status": "missing_adjustment_variable", "n": 0}
    frame = table[cols].copy()
    frame["target"] = table[y_code].shift(-lag_days)
    frame = frame.dropna()
    if len(frame) < 14 or frame[x_code].std() == 0 or frame.target.std() == 0:
        return {"status": "insufficient_data", "n": len(frame)}
    model = sm.OLS(frame.target, sm.add_constant(frame[cols])).fit(
        cov_type="HAC", cov_kwds={"maxlags": min(3, len(frame) // 4)}
    )
    ci = model.conf_int().loc[x_code].tolist()
    return {
        "status": "exploratory",
        "version": "longitudinal-v1",
        "n": len(frame),
        "start": frame.index.min().isoformat(),
        "end": frame.index.max().isoformat(),
        "effect": float(model.params[x_code]),
        "ci95": ci,
        "p_value": float(model.pvalues[x_code]),
        "spearman": float(spearmanr(frame[x_code], frame.target).statistic),
        "adjustments": cols[1:],
        "lag_days": lag_days,
        "autocorrelation": "HAC maxlag<=3",
        "interpretation": f"{x_code} and subsequent {y_code} show an exploratory association; sleep, activity, medication and unmeasured confounding may influence it. This is not a causal or validated clinical finding.",
        "rolling_7d": table[x_code].rolling(7, min_periods=5).mean().dropna().tolist(),
    }


def mixed_effects(frame, x, y, patient="patient_id"):
    import statsmodels.formula.api as smf

    data = frame.copy()
    data["between"] = data.groupby(patient)[x].transform("mean")
    data["within"] = data[x] - data.between
    if data[patient].nunique() < 5:
        raise ValueError("At least five patient groups required")
    fit = smf.mixedlm(f"{y} ~ within + between", data, groups=data[patient]).fit()
    return {
        "estimates": fit.params.to_dict(),
        "ci95": fit.conf_int().to_dict(),
        "n": len(data),
        "status": "exploratory",
    }


def adjust_multiple(p_values):
    return multipletests(p_values, method="fdr_bh")[1].tolist()


def change_points(values, window=7):
    x = np.asarray(values, dtype=float)
    if len(x) < window * 3:
        return []
    # Exploratory standardized adjacent-window shift, not a clinical detection threshold.
    scale = float(x.std())
    return [
        i
        for i in range(window, len(x) - window)
        if scale > 0 and abs(x[i - window : i].mean() - x[i : i + window].mean()) > scale
    ]
