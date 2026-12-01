"""Prespecified phenotype analyses, survey-design sandwich and untouched cycle validation."""

import numpy as np
import pandas as pd
from scipy.stats import t as student_t
from statsmodels.stats.multitest import multipletests

from ml.research.baselines import CONVENTIONAL, METABOLIC, regression_pipeline, weighted_metrics
from ml.research.harmonize import harmonize_nhanes, read_xport

PSYCHIATRIC_DRUGS = {
    "FLUOXETINE",
    "SERTRALINE",
    "ESCITALOPRAM",
    "CITALOPRAM",
    "PAROXETINE",
    "FLUVOXAMINE",
    "VENLAFAXINE",
    "DULOXETINE",
    "DESVENLAFAXINE",
    "BUPROPION",
    "MIRTAZAPINE",
    "TRAZODONE",
    "AMITRIPTYLINE",
    "NORTRIPTYLINE",
    "CLOMIPRAMINE",
    "IMIPRAMINE",
    "RISPERIDONE",
    "QUETIAPINE",
    "OLANZAPINE",
    "ARIPIPRAZOLE",
    "ZIPRASIDONE",
    "CLOZAPINE",
    "HALOPERIDOL",
    "PALIPERIDONE",
    "LURASIDONE",
    "ASENAPINE",
}


def enrich(root, year, suffix):
    frame = harmonize_nhanes(root, year, suffix)
    rx = read_xport(f"{root}/RXQ_RX_{suffix}.xpt")

    def drug_flag(group):
        use = group.RXDUSE
        if (use == 2).any():
            return 0.0
        if not (use == 1).any():
            return np.nan
        names = [
            v.decode(errors="replace") if isinstance(v, bytes) else str(v) for v in group.RXDDRUG
        ]
        if any(v in {"nan", "99999", "77777"} for v in names):
            return np.nan
        return float(
            any(
                any(drug in name.upper().split(";") for drug in PSYCHIATRIC_DRUGS) for name in names
            )
        )

    flags = rx.groupby("SEQN").apply(drug_flag, include_groups=False)
    mapping = {f"nhanes:{year}:{int(k)}": v for k, v in flags.items()}
    frame["psychiatric_medication_proxy"] = frame.subject_id.map(mapping)
    try:
        crp = read_xport(f"{root}/HSCRP_{suffix}.xpt")
        mapping = {f"nhanes:{year}:{int(r.SEQN)}": r.LBXHSCRP for r in crp.itertuples()}
        frame["hscrp_mg_l"] = frame.subject_id.map(mapping)
    except FileNotFoundError:
        frame["hscrp_mg_l"] = np.nan
    frame["obese"] = (frame.bmi >= 30).astype(float).where(frame.bmi.notna())
    criteria = pd.DataFrame(
        {
            "waist": (frame.waist_cm >= np.where(frame.sex_code == 1, 102, 88)).where(
                frame.waist_cm.notna()
            ),
            "triglycerides": (frame.triglycerides_mg_dl >= 150).where(
                frame.triglycerides_mg_dl.notna()
            ),
            "hdl": (frame.hdl_mg_dl < np.where(frame.sex_code == 1, 40, 50)).where(
                frame.hdl_mg_dl.notna()
            ),
            "pressure": ((frame.systolic_mmhg >= 130) | (frame.diastolic_mmhg >= 85)).where(
                frame.systolic_mmhg.notna() & frame.diastolic_mmhg.notna()
            ),
            "glucose": (frame.fasting_glucose_mmol_l >= 5.6).where(
                frame.fasting_glucose_mmol_l.notna()
            ),
        }
    )
    low = criteria.fillna(False).astype(int).sum(axis=1)
    high = low + criteria.isna().sum(axis=1)
    frame["measured_metabolic_proxy"] = np.where(low >= 3, 1.0, np.where(high < 3, 0.0, np.nan))
    return frame


def survey_interaction(frame, group, outcome="phq9"):
    categorical = [
        "sex_code",
        "race_code",
        "education_code",
        "ever_smoked_100",
        "vigorous_activity_code",
    ]
    columns = [
        "age",
        "bmi",
        "sleep_hours",
        "income_ratio",
        "homa_ir",
        group,
        outcome,
        "fasting_weight",
        "survey_psu",
        "survey_stratum",
        "cohort",
        "sedentary_minutes",
        "psychiatric_medication_proxy",
        *categorical,
    ]
    data = frame[list(dict.fromkeys(columns))].dropna()
    if len(data) < 100:
        return {"status": "insufficient_data", "n": len(data)}
    x = data[["age", "bmi", "sleep_hours", "income_ratio", "homa_ir", "sedentary_minutes"]].astype(
        float
    )
    x = (x - x.mean()) / x.std()
    for column in categorical:
        for key, values in pd.get_dummies(
            data[column].astype(str), prefix=column, drop_first=True, dtype=float
        ).items():
            x[key] = values
    if group != "psychiatric_medication_proxy":
        x["medication"] = data.psychiatric_medication_proxy
    x["group"] = data[group]
    x["interaction"] = x.homa_ir * data[group]
    x.insert(0, "intercept", 1.0)
    # Cohort fixed effect prevents pooled-cycle intercept shifts being attributed to biomarkers.
    if data.cohort.nunique() > 1:
        x["cycle"] = pd.Categorical(data.cohort).codes
    X = x.to_numpy()
    y = data[outcome].to_numpy()
    w = data.fasting_weight.to_numpy()
    w = w / w.mean()
    bread = np.linalg.pinv(X.T @ (w[:, None] * X))
    beta = bread @ (X.T @ (w * y))
    residual = y - X @ beta
    scores = pd.DataFrame(X * (w * residual)[:, None])
    scores["stratum"] = data.cohort.to_numpy() + ":" + data.survey_stratum.astype(str).to_numpy()
    scores["psu"] = data.survey_psu.to_numpy()
    meat = np.zeros_like(bread)
    psus = 0
    strata = 0
    for _, sub in scores.groupby("stratum"):
        totals = sub.groupby("psu")[list(range(X.shape[1]))].sum().to_numpy()
        m = len(totals)
        if m < 2:
            return {"status": "lonely_psu_requires_review", "n": len(data)}
        totals -= totals.mean(0)
        meat += m / (m - 1) * totals.T @ totals
        psus += m
        strata += 1
    covariance = bread @ meat @ bread
    idx = x.columns.get_loc("interaction")
    se = float(np.sqrt(max(covariance[idx, idx], 0)))
    df = psus - strata
    if se <= 0:
        return {"status": "singular", "n": len(data)}
    effect = float(beta[idx])
    critical = float(student_t.ppf(0.975, df))
    return {
        "status": "exploratory_survey_association",
        "n": len(data),
        "interaction": effect,
        "se": se,
        "interval95": [effect - critical * se, effect + critical * se],
        "p_value": float(2 * student_t.sf(abs(effect / se), df)),
        "design_df": df,
        "n_psus": psus,
        "n_strata": strata,
        "method": "Fasting-weight WLS with stratum-centered PSU score sandwich and design degrees of freedom",
        "adjustment": list(x.columns),
        "selection_limit": "Complete-case covariate analysis; missing-not-at-random selection remains possible",
        "causal_effect": None,
    }


def added_value(frame, baseline, expanded, mask=None):
    """PSU-within-stratum resampling; positive is lower weighted absolute error."""
    difference = np.abs(frame.phq9.to_numpy() - baseline) - np.abs(frame.phq9.to_numpy() - expanded)
    weights = frame.fasting_weight.to_numpy()
    mask = np.ones(len(frame), dtype=bool) if mask is None else np.asarray(mask)
    rng = np.random.default_rng(42)
    clusters = [
        [
            np.flatnonzero((frame.survey_stratum == s) & (frame.survey_psu == p))
            for p in frame.loc[frame.survey_stratum == s, "survey_psu"].unique()
        ]
        for s in frame.survey_stratum.unique()
    ]
    draws = []
    for _ in range(300):
        selected = np.concatenate(
            [
                members[i]
                for members in clusters
                for i in rng.integers(len(members), size=len(members))
            ]
        )
        selected = selected[mask[selected]]
        if len(selected):
            draws.append(np.average(difference[selected], weights=weights[selected]))
    return {
        "mae_reduction": float(np.average(difference[mask], weights=weights[mask])),
        "psu_bootstrap_ci95": np.quantile(draws, [0.025, 0.975]).tolist(),
        "replicates": len(draws),
        "clinical_use": False,
    }


def phenotype_study(root):
    h = enrich(root, 2013, "H")
    i = enrich(root, 2015, "I")
    j = enrich(root, 2017, "J")
    # Sensitivity bridge to C311 scale; originals remain untouched. Insulin H/I method is unchanged.
    bridged = h.copy()
    bridged["fasting_glucose_mmol_l"] = (1.023 * h.fasting_glucose_mg_dl - 0.5108) / 18.0182
    bridged["homa_ir"] = (
        bridged.fasting_glucose_mmol_l * bridged.fasting_insulin_uiu_ml / 22.5
    ).where(h.homa_ir.notna())
    train = pd.concat([bridged, i], ignore_index=True)
    test = j.loc[j.phq9.notna() & (j.fasting_weight > 0)].copy()
    train = train.loc[train.phq9.notna() & (train.fasting_weight > 0)].copy()
    threshold = float(train.homa_ir.quantile(0.75))
    train["high_homa"] = (train.homa_ir >= threshold).astype(float).where(train.homa_ir.notna())
    test["high_homa"] = (test.homa_ir >= threshold).astype(float).where(test.homa_ir.notna())
    variants = {}
    predictions = {}
    common = CONVENTIONAL + ["psychiatric_medication_proxy"]
    for name, features, source in [
        ("conventional", common, train),
        ("metabolic", common + METABOLIC, train),
        (
            "inflammation_reference_2015",
            common + METABOLIC,
            i.loc[i.phq9.notna() & (i.fasting_weight > 0)],
        ),
        (
            "inflammation_2015",
            common + METABOLIC + ["hscrp_mg_l"],
            i.loc[i.phq9.notna() & (i.fasting_weight > 0)],
        ),
    ]:
        model = regression_pipeline(features)
        w = source.fasting_weight
        model.fit(source[features], source.phq9, ridge__sample_weight=w / w.mean())
        pred = model.predict(test[features])
        predictions[name] = pred
        variants[name] = weighted_metrics(test.phq9, pred, test.fasting_weight)
    subgroups: dict = {}
    for group in ["obese", "high_homa", "measured_metabolic_proxy", "psychiatric_medication_proxy"]:
        subgroups[group] = {}
        for value in [0.0, 1.0]:
            mask = test[group] == value
            n = int(mask.sum())
            subgroups[group][str(value)] = {
                "n": n,
                "status": "insufficient_predefined_subgroup" if n < 50 else "eligible",
            }
            if n >= 50:
                subgroups[group][str(value)].update(
                    {
                        name: weighted_metrics(
                            test.phq9[mask], pred[mask], test.fasting_weight[mask]
                        )
                        for name, pred in predictions.items()
                        if not name.startswith("inflammation_")
                    }
                )
                subgroups[group][str(value)]["added_value"] = added_value(
                    test, predictions["conventional"], predictions["metabolic"], mask
                )
    interactions = {
        group: survey_interaction(train, group)
        for group in [
            "obese",
            "high_homa",
            "measured_metabolic_proxy",
            "psychiatric_medication_proxy",
        ]
    }
    inflammation = i.loc[i.phq9.notna() & (i.fasting_weight > 0)].copy()
    inflammation["high_inflammation"] = (
        (inflammation.hscrp_mg_l >= 3).astype(float).where(inflammation.hscrp_mg_l.notna())
    )
    interactions["high_inflammation"] = survey_interaction(inflammation, "high_inflammation")
    valid = [k for k, v in interactions.items() if "p_value" in v]
    if valid:
        adjusted = multipletests([interactions[k]["p_value"] for k in valid], method="fdr_bh")[1]
        for k, q in zip(valid, adjusted):
            interactions[k]["bh_q_value"] = float(q)
    replication = test.copy()
    replication["high_inflammation"] = (
        (replication.hscrp_mg_l >= 3).astype(float).where(replication.hscrp_mg_l.notna())
    )
    validation_interactions = {
        group: survey_interaction(replication, group) for group in interactions
    }
    eligible_replications = [k for k, v in validation_interactions.items() if "p_value" in v]
    if eligible_replications:
        for key, q in zip(
            eligible_replications,
            multipletests(
                [validation_interactions[k]["p_value"] for k in eligible_replications],
                method="fdr_bh",
            )[1],
        ):
            validation_interactions[key]["bh_q_value"] = float(q)
    return {
        "status": "experimental_not_clinically_validated",
        "n_development": len(train),
        "n_untouched_2017_test": len(test),
        "test_cycle": "2017-2018",
        "models": variants,
        "subgroups": subgroups,
        "interactions": interactions,
        "independent_cycle_interactions": validation_interactions,
        "added_metabolic_value": added_value(
            test, predictions["conventional"], predictions["metabolic"]
        ),
        "added_crp_value_same_training_cycle": added_value(
            test, predictions["inflammation_reference_2015"], predictions["inflammation_2015"]
        ),
        "homa_cutpoint": threshold,
        "methodological_notes": [
            "2013 glucose forward bridge sensitivity uses CDC C501→C311 equation",
            "2015→2017 inflammation comparison excludes unavailable 2013 hsCRP rather than zero-imputing it",
            "Formal interactions adjust age, BMI, sleep, income, HOMA, sedentary time, categorical sex/race/education/smoking/activity and medication proxy, with cycle fixed effect",
            "Five development interaction tests and five 2017 replication tests each form a separate BH family; no test-cycle feature selection",
            "Metabolic-syndrome and medication flags are incomplete analytic proxies, not diagnoses or complete medication histories",
            "Association and temporal predictive validation do not establish intervention efficacy",
            "2017 labels were not used for cutpoints, feature selection or hyperparameter tuning",
        ],
    }
