"""Explicit cohort boundaries and measurements. NHANES is repeated cross-sectional."""

from pathlib import Path

import numpy as np
import pandas as pd

SCHEMA_VERSION = "harmonized-v1"
MAPPINGS = {
    "DEMO": {
        "RIDAGEYR": "age",
        "RIAGENDR": "sex_code",
        "RIDRETH3": "race_code",
        "DMDEDUC2": "education_code",
        "INDFMPIR": "income_ratio",
        "SDMVPSU": "survey_psu",
        "SDMVSTRA": "survey_stratum",
        "WTMEC2YR": "mec_weight",
    },
    "GLU": {
        "LBXGLU": "fasting_glucose_mg_dl",
        "WTSAF2YR": "fasting_weight",
        "PHAFSTHR": "fasting_hours",
    },
    "INS": {"LBXIN": "fasting_insulin_uiu_ml"},
    "FASTQX": {"PHAFSTHR": "fasting_hours"},
    "GHB": {"LBXGH": "hba1c_percent"},
    "TCHOL": {"LBXTC": "total_cholesterol_mg_dl"},
    "HDL": {"LBDHDD": "hdl_mg_dl"},
    "TRIGLY": {"LBXTR": "triglycerides_mg_dl", "LBDLDL": "ldl_mg_dl"},
    "BMX": {"BMXBMI": "bmi", "BMXWAIST": "waist_cm"},
    "BPX": {"BPXSY1": "systolic_mmhg", "BPXDI1": "diastolic_mmhg"},
    "SMQ": {"SMQ020": "ever_smoked_100", "SMQ040": "smoking_status"},
    "PAQ": {"PAQ650": "vigorous_activity_code", "PAD680": "sedentary_minutes"},
    "SLQ": {"SLD010H": "sleep_hours", "SLD012": "weekday_sleep_hours"},
    "DR1TOT": {
        "DR1DRSTZ": "diet_recall_status",
        "DR1TKCAL": "energy_kcal",
        "DR1TCARB": "carbohydrate_g",
        "DR1TPROT": "protein_g",
        "DR1TTFAT": "fat_g",
        "DR1TFIBE": "fiber_g",
        "DR1TSUGR": "sugar_g",
    },
}
UNITS = {
    "fasting_glucose_mmol_l": "mmol/L",
    "fasting_insulin_uiu_ml": "uIU/mL",
    "homa_ir": "dimensionless",
    "hba1c_percent": "%",
    "bmi": "kg/m2",
    "waist_cm": "cm",
    "phq9": "score/27",
    "energy_kcal": "kcal/day",
    "carbohydrate_g": "g/day",
    "sleep_hours": "h",
    "triglycerides_mg_dl": "mg/dL",
    "hdl_mg_dl": "mg/dL",
    "ldl_mg_dl": "mg/dL",
    "systolic_mmhg": "mmHg",
    "diastolic_mmhg": "mmHg",
}


def read_xport(path):
    data = pd.read_sas(path, format="xport")
    # Pandas XPORT IBM floating-point zero decodes as ~5.3976e-79 in this runtime.
    # Survey/lab values have no meaningful magnitudes this small. Preserve raw files.
    numeric = data.select_dtypes(include="number").columns
    data[numeric] = data[numeric].mask(data[numeric].abs() < 1e-60, 0.0)
    return data


def harmonize_nhanes(root, year, suffix):
    root = Path(root)
    base = None
    for component, mapping in MAPPINGS.items():
        if component == "FASTQX" and not (root / f"{component}_{suffix}.xpt").exists():
            continue
        data = read_xport(root / f"{component}_{suffix}.xpt")
        columns = ["SEQN", *[c for c in mapping if c in data]]
        part = data[columns].rename(columns=mapping)
        if part.SEQN.duplicated().any():
            raise ValueError("Subject duplication requires explicit aggregation")
        base = (
            part if base is None else base.merge(part, on="SEQN", how="left", validate="one_to_one")
        )
    assert base is not None
    dpq = read_xport(root / f"DPQ_{suffix}.xpt")
    items = [f"DPQ{i:03}" for i in range(10, 100, 10)]
    values = dpq[items].where(dpq[items].isin([0, 1, 2, 3]))
    dpq["phq9"] = values.sum(axis=1, min_count=9)
    base = base.merge(dpq[["SEQN", "phq9"]], on="SEQN", how="left", validate="one_to_one")
    base = base.loc[base.age >= 18].copy()
    for col, codes in {
        "education_code": [7, 9],
        "ever_smoked_100": [7, 9],
        "smoking_status": [7, 9],
        "vigorous_activity_code": [7, 9],
        "sedentary_minutes": [7777, 9999],
        "sleep_hours": [77, 99],
        "weekday_sleep_hours": [77, 99],
    }.items():
        if col in base:
            base[col] = base[col].replace(codes, np.nan)
    if "weekday_sleep_hours" in base:
        base["sleep_hours"] = (
            base["sleep_hours"].fillna(base["weekday_sleep_hours"])
            if "sleep_hours" in base
            else base["weekday_sleep_hours"]
        )
    base.loc[
        base.diet_recall_status != 1,
        ["energy_kcal", "carbohydrate_g", "protein_g", "fat_g", "fiber_g", "sugar_g"],
    ] = np.nan
    base["fasting_glucose_mmol_l"] = base.fasting_glucose_mg_dl / 18.0182
    if "fasting_hours" not in base:
        base["fasting_hours"] = np.nan
    valid = (
        (base.fasting_hours >= 8) & (base.fasting_hours <= 24) & (base.fasting_insulin_uiu_ml > 0)
    )
    base["homa_ir"] = (base.fasting_glucose_mmol_l * base.fasting_insulin_uiu_ml / 22.5).where(
        valid
    )
    base["dataset"] = "nhanes"
    base["cohort"] = f"{year}-{year + 1}"
    base["subject_id"] = [f"nhanes:{year}:{int(n)}" for n in base.SEQN]
    # No fabricated examination dates, medications, bipolar/schizophrenia diagnoses or ketones.
    base["time_resolution"] = "survey_cycle_only"
    base["schema_version"] = SCHEMA_VERSION
    return base.drop(columns=["SEQN"])


def align_daily(observations, timezone="UTC"):
    data = pd.DataFrame(observations)
    if data.empty:
        return data
    required = {"dataset", "cohort", "subject_id", "measured_at", "code", "value", "unit"}
    if not required <= set(data):
        raise ValueError("Harmonized provenance fields required")
    data["day"] = pd.to_datetime(data.measured_at, utc=True).dt.tz_convert(timezone).dt.floor("D")
    # Never average incompatible units or merge people from different cohorts.
    return (
        data.groupby(["dataset", "cohort", "subject_id", "day", "code", "unit"], dropna=False)
        .value.mean()
        .reset_index()
    )


def join_components(left, right):
    keys = ["dataset", "cohort", "subject_id"]
    if not set(keys) <= set(left) or not set(keys) <= set(right):
        raise ValueError("Boundary keys required")
    return left.merge(right, on=keys, validate="one_to_one")
