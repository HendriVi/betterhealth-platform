import joblib
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold, train_test_split
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from ml.glucose_prediction.training import evaluate

CONVENTIONAL = [
    "age",
    "sex_code",
    "race_code",
    "education_code",
    "income_ratio",
    "ever_smoked_100",
    "vigorous_activity_code",
    "sedentary_minutes",
    "sleep_hours",
    "bmi",
    "systolic_mmhg",
]
METABOLIC = [
    "fasting_glucose_mmol_l",
    "fasting_insulin_uiu_ml",
    "homa_ir",
    "hba1c_percent",
    "triglycerides_mg_dl",
    "hdl_mg_dl",
    "waist_cm",
]
CATEGORICAL = {
    "sex_code",
    "race_code",
    "education_code",
    "ever_smoked_100",
    "vigorous_activity_code",
}


def regression_pipeline(features):
    cat = [f for f in features if f in CATEGORICAL]
    num = [f for f in features if f not in CATEGORICAL]
    prep = ColumnTransformer(
        [
            ("numeric", make_pipeline(SimpleImputer(add_indicator=True), StandardScaler()), num),
            (
                "categorical",
                make_pipeline(
                    SimpleImputer(strategy="most_frequent"),
                    OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                ),
                cat,
            ),
        ]
    )
    return Pipeline([("preprocess", prep), ("ridge", Ridge(alpha=10))])


def weighted_metrics(y, pred, w):
    return {
        "mae": float(mean_absolute_error(y, pred, sample_weight=w)),
        "rmse": float(np.sqrt(mean_squared_error(y, pred, sample_weight=w))),
        "r2": float(r2_score(y, pred, sample_weight=w)),
    }


def nhanes_baselines(train_cohort, test_cohort, artifact_root):
    from pathlib import Path

    root = Path(artifact_root)
    root.mkdir(parents=True, exist_ok=True)

    def eligible(d):
        return d.loc[d.phq9.notna() & (d.fasting_weight > 0)].copy()

    dev = eligible(train_cohort)
    test = eligible(test_cohort)
    if set(dev.subject_id) & set(test.subject_id):
        raise ValueError("Subject leakage")
    fit_idx, cal_idx = train_test_split(np.arange(len(dev)), test_size=0.25, random_state=42)
    fit = dev.iloc[fit_idx]
    cal = dev.iloc[cal_idx]
    result: dict = {
        "status": "experimental_observational",
        "target": "PHQ9 symptom score, not diagnosis",
        "train_cycle": str(dev.cohort.iloc[0]),
        "test_cycle": str(test.cohort.iloc[0]),
        "n_train": len(fit),
        "n_calibration": len(cal),
        "n_temporal_holdout": len(test),
        "models": {},
        "subgroups": {},
        "limitations": [
            "Repeated cross-sectional survey, no individual trajectories",
            "Prediction weights use fasting subsample weights; not full survey-design population inference",
            "Unmeasured medication, psychiatric and socioeconomic confounding",
            "Temporal NHANES cohort validation is not independent-study validation",
            "No neuronal mitochondrial measurements or bipolar/schizophrenia outcome labels",
        ],
    }
    predictions = {}
    for name, features in [
        ("conventional", CONVENTIONAL),
        ("plus_metabolic", CONVENTIONAL + METABOLIC),
    ]:
        model = regression_pipeline(features)
        w = fit.fasting_weight.to_numpy()
        model.fit(fit[features], fit.phq9, ridge__sample_weight=w / w.mean())
        pred = model.predict(test[features])
        cp = model.predict(cal[features])
        radius = float(np.quantile(np.abs(cal.phq9 - cp), 0.9, method="higher"))
        predictions[name] = pred
        result["models"][name] = {
            **weighted_metrics(test.phq9, pred, test.fasting_weight),
            "interval90_radius": radius,
            "interval90_coverage": float(
                np.average(np.abs(test.phq9 - pred) <= radius, weights=test.fasting_weight)
            ),
            "features": features,
            "missing_fraction_train": float(fit[features].isna().mean().mean()),
            "interval_limitation": "Unweighted split conformal reference; survey/temporal shift breaks nominal coverage guarantees",
        }
        joblib.dump(
            {"model": model, "features": features, "radius": radius, "research_only": True},
            root / f"nhanes-{name}.joblib",
        )
        for group, mask in [
            ("female", test.sex_code == 2),
            ("male", test.sex_code == 1),
            ("age_60plus", test.age >= 60),
        ]:
            if mask.sum() >= 30:
                result["subgroups"].setdefault(name, {})[group] = {
                    "n": int(mask.sum()),
                    **weighted_metrics(test.phq9[mask], pred[mask], test.fasting_weight[mask]),
                }
        missing = test[features].copy()
        rng = np.random.default_rng(42)
        for column in features:
            missing.loc[rng.random(len(missing)) < 0.2, column] = np.nan
        result["models"][name]["missing20percent"] = weighted_metrics(
            test.phq9, model.predict(missing), test.fasting_weight
        )
    a = np.abs(test.phq9.to_numpy() - predictions["conventional"])
    b = np.abs(test.phq9.to_numpy() - predictions["plus_metabolic"])
    result["added_value_mae_reduction"] = float(np.average(a - b, weights=test.fasting_weight))
    # Cluster bootstrap resamples PSUs within strata, preserving the complex design's clustering.
    rng = np.random.default_rng(43)
    bootstrap = []
    for _ in range(300):
        indexes: list[int] = []
        for _, frame in test.groupby("survey_stratum"):
            psus = frame.survey_psu.unique()
            for psu in rng.choice(psus, len(psus), replace=True):
                indexes.extend(
                    np.flatnonzero(test.index.isin(frame.loc[frame.survey_psu == psu].index))
                )
        bootstrap.append(
            np.average((a - b)[indexes], weights=test.fasting_weight.to_numpy()[indexes])
        )
    result["added_value_cluster_bootstrap_ci95"] = np.quantile(bootstrap, [0.025, 0.975]).tolist()
    matrix = make_pipeline(SimpleImputer(), StandardScaler()).fit_transform(dev[METABOLIC])
    phenotypes = KMeans(n_clusters=3, n_init=10, random_state=42).fit_predict(matrix)
    result["phenotypes"] = {
        "method": "exploratory k-means on standardized metabolic features, not validated disease subtypes",
        "counts": pd.Series(phenotypes).value_counts().sort_index().to_dict(),
    }
    return result


def meal_models(table, artifact_root):
    from pathlib import Path

    from catboost import CatBoostRegressor
    from sklearn.linear_model import LinearRegression
    from xgboost import XGBRegressor

    features = ["carbohydrate", "protein", "fat", "fiber", "energy", "hour", "baseline_glucose"]
    X = table[features].to_numpy()
    y = table.iauc.to_numpy()
    groups = table.subject_id.to_numpy()
    if len(set(groups)) < 3:
        raise ValueError("Insufficient independent patients")
    specs = {
        "carbohydrate": ([0], LinearRegression()),
        "ridge": (list(range(len(features))), Ridge(alpha=10)),
        "xgboost": (
            list(range(len(features))),
            XGBRegressor(n_estimators=80, max_depth=2, n_jobs=1, random_state=42),
        ),
        "catboost": (
            list(range(len(features))),
            CatBoostRegressor(
                iterations=80,
                depth=3,
                random_seed=42,
                verbose=False,
                allow_writing_files=False,
                thread_count=1,
            ),
        ),
    }
    result: dict = {
        "n_meals": len(table),
        "n_subjects": len(set(groups)),
        "models": {},
        "target": "acute two-hour iAUC; not weeks/months metabolic change",
        "microbiome_ablation": "unavailable: these meal observations have no harmonized microbiome features",
    }
    for name, (cols, estimator) in specs.items():
        pred = np.zeros(len(y))
        for train, test in GroupKFold(min(5, len(set(groups)))).split(X, y, groups):
            pipe = make_pipeline(SimpleImputer(add_indicator=True), StandardScaler(), estimator)
            pipe.fit(X[train][:, cols], y[train])
            pred[test] = pipe.predict(X[test][:, cols])
        result["models"][name] = evaluate(y, pred)
        pipe = make_pipeline(SimpleImputer(add_indicator=True), StandardScaler(), estimator).fit(
            X[:, cols], y
        )
        Path(artifact_root).mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {"model": pipe, "features": [features[i] for i in cols], "research_only": True},
            Path(artifact_root) / f"duke-{name}.joblib",
        )
    return result


def disease_specific_fit(frame, diagnosis, features, outcome):
    """Distinct disease contracts; a symptom screener is never relabeled a clinical diagnosis."""
    if diagnosis not in {"major_depressive_disorder", "bipolar_disorder", "schizophrenia"}:
        raise ValueError("Explicit supported clinical diagnosis required")
    if not {"clinical_diagnosis", "diagnosis_verified"} <= set(frame):
        return {
            "status": "unavailable",
            "reason": "Verified disorder-specific labels unavailable; PHQ9 is not a bipolar/schizophrenia diagnosis",
        }
    subset = frame.loc[
        (frame.clinical_diagnosis == diagnosis) & frame.diagnosis_verified & frame[outcome].notna()
    ]
    if len(subset) < 100:
        return {"status": "insufficient_data", "n": len(subset)}
    return regression_pipeline(features).fit(subset[features], subset[outcome])
