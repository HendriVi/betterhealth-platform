import json
from pathlib import Path

from ml.research.baselines import nhanes_baselines
from ml.research.harmonize import harmonize_nhanes

if __name__ == "__main__":
    cohorts = []
    for year, suffix in [(2013, "H"), (2015, "I")]:
        table = harmonize_nhanes("research/raw/nhanes", year, suffix)
        table.to_csv(f"research/processed/nhanes-{year}.csv.gz", index=False)
        cohorts.append(table)
    result = nhanes_baselines(cohorts[0], cohorts[1], "research/artifacts")
    Path("research/reports/nhanes-baselines.json").write_text(json.dumps(result, indent=2))
    print(
        json.dumps(
            {k: v for k, v in result.items() if k not in {"limitations", "subgroups"}}, indent=2
        )
    )
