import numpy as np
import pandas as pd
import statsmodels.api as sm


def n_of_1_analysis(observations, protocol, periods):
    required = {
        "outcome_code",
        "unit",
        "anticipated_direction",
        "hypotheses",
        "confounder_codes",
        "adherence",
        "intervention",
        "review_reference",
    }
    if not required <= set(protocol):
        raise ValueError("Prespecified protocol incomplete")
    records = [
        r
        for r in observations
        if r["code"] == protocol["outcome_code"] and r["unit"] == protocol["unit"]
    ]
    if not records:
        return {"status": "insufficient_data", "causal_effect": None}
    d = pd.DataFrame(records)
    d["day"] = pd.to_datetime(d.measured_at, utc=True).dt.floor("D")
    daily = d.groupby("day").value.mean().sort_index()
    dates = daily.index
    b0, b1, i0, i1 = [pd.Timestamp(t) for t in periods]
    mask = (dates >= b0) & (dates < b1)
    after = (dates >= i0) & (dates < i1)
    before = daily[mask]
    post = daily[after]
    if min(len(before), len(post)) < 7:
        return {
            "status": "insufficient_data",
            "n_baseline": len(before),
            "n_intervention": len(post),
            "causal_effect": None,
        }
    selected = daily[mask | after]
    stage = (selected.index >= i0).astype(float)
    trend = (selected.index - selected.index.min()).days.to_numpy(dtype=float)
    design = pd.DataFrame({"intervention_period": stage, "time": trend}, index=selected.index)
    for code in protocol["confounder_codes"]:
        conf = pd.DataFrame([r for r in observations if r["code"] == code])
        if conf.empty:
            return {"status": "missing_confounder", "code": code, "causal_effect": None}
        if "unit" in conf and conf.unit.nunique() > 1:
            return {"status": "incompatible_confounder_units", "code": code, "causal_effect": None}
        conf["day"] = pd.to_datetime(conf.measured_at, utc=True).dt.floor("D")
        design[code] = conf.groupby("day").value.mean().reindex(selected.index)
    aligned = design.join(selected.rename("outcome")).dropna()
    if (
        len(aligned) < 14
        or (aligned.intervention_period == 0).sum() < 7
        or (aligned.intervention_period == 1).sum() < 7
    ):
        return {"status": "insufficient_adjusted_data", "causal_effect": None}
    fit = sm.OLS(aligned.outcome, sm.add_constant(aligned.drop(columns="outcome"))).fit(
        cov_type="HAC", cov_kwds={"maxlags": 2}
    )
    effect = float(fit.params["intervention_period"])
    ci = fit.conf_int().loc["intervention_period"].tolist()
    return {
        "status": "exploratory_period_association",
        "mean_before": float(before.mean()),
        "mean_after": float(post.mean()),
        "adjusted_period_difference": effect,
        "interval95": ci,
        "n_days": len(aligned),
        "causal_effect": None,
        "hypothesis_review": "requires_clinician_review",
        "adherence": protocol["adherence"],
        "limitations": "Unblinded pre/post periods are vulnerable to trends, autocorrelation, concurrent changes and regression to the mean; no causal treatment effect identified",
    }


def value_of_information(prior_variance, candidates):
    if not np.isfinite(prior_variance) or prior_variance <= 0:
        raise ValueError("Positive parameter variance required")
    out = []
    for c in candidates:
        if (
            c["cost"] < 0
            or c["burden"] < 0
            or not 0 <= c["reliability"] <= 1
            or not 0 <= c["relevance"] <= 1
            or c["noise_variance"] <= 0
        ):
            raise ValueError("Invalid measurement utility assumptions")
        precision = c["reliability"] * c["sensitivity"] ** 2 / c["noise_variance"]
        posterior = 1 / (1 / prior_variance + precision)
        gain = 0.5 * np.log(prior_variance / posterior)
        utility = float(
            gain * c["relevance"] - c["cost_weight"] * c["cost"] - c["burden_weight"] * c["burden"]
        )
        out.append(
            {
                "measurement": c["name"],
                "expected_information_nats": float(gain),
                "expected_variance": float(posterior),
                "utility": utility,
            }
        )
    return {
        "status": "research_decision_support",
        "ranked": sorted(out, key=lambda r: r["utility"], reverse=True),
        "preferred": max(out, key=lambda r: r["utility"])["measurement"]
        if out and max(r["utility"] for r in out) > 0
        else None,
        "notice": "Assumption-dependent information value, not a diagnostic order. Costs, reliability and clinical relevance require clinician input.",
    }
