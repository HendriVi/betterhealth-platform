import json
from pathlib import Path

import joblib

from ml.glucose_prediction.training import evaluate
from ml.research.cgm_cohorts import but_meal_table

if __name__ == "__main__":
    table, quality = but_meal_table("research/raw/but")
    table.to_csv("research/processed/but-meals.csv.gz", index=False)
    report = {
        "source": "Duke BIG IDEAs 1.1.3",
        "external_cohort": "BUT CGM 1.0.0",
        "n_meals": len(table),
        "n_subjects": table.subject_id.nunique(),
        "quality": quality,
        "models": {},
        "clinical_use": False,
        "limitations": [
            "Independent observational cohort, not intervention validation",
            "Dietary logging and absent fiber differ from training source",
            "Population/time-shift/domain effects remain",
            "No psychiatric effect or chronic metabolic prediction is validated",
        ],
    }
    for name in ["carbohydrate", "ridge", "xgboost", "catboost"]:
        artifact = joblib.load("research/artifacts/duke-" + name + ".joblib")
        pred = artifact["model"].predict(table[artifact["features"]].to_numpy())
        report["models"][name] = evaluate(table.iauc.to_numpy(), pred)
    Path("research/reports/duke-to-but-external.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
