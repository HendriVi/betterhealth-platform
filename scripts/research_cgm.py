import json
from pathlib import Path

from ml.research.baselines import meal_models
from ml.research.cgm_cohorts import cgm_summaries, duke_meal_table

if __name__ == "__main__":
    table, quality = duke_meal_table("research/raw/duke")
    table.to_csv("research/processed/duke-meals.csv.gz", index=False)
    report = meal_models(table, "research/artifacts")
    report["quality"] = quality
    Path("research/reports/duke-meal-models.json").write_text(json.dumps(report, indent=2))
    summaries = cgm_summaries("research/raw")
    Path("research/reports/cgm-cohort-summary.json").write_text(
        json.dumps(
            {
                "datasets": {
                    key: sum(r["dataset"] == key for r in summaries)
                    for key in ["but-cgm", "shanghai"]
                },
                "unique_subjects": {
                    key: len({r["subject_id"] for r in summaries if r["dataset"] == key})
                    for key in ["but-cgm", "shanghai"]
                },
                "subjects": summaries,
            },
            indent=2,
        )
    )
    print(json.dumps(report, indent=2))
    print("Other descriptive CGM subjects:", len(summaries))
