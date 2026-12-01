import json
from pathlib import Path

from ml.adaptive.phenotypes import phenotype_study

if __name__ == "__main__":
    report = phenotype_study("research/raw/nhanes")
    Path("research/phase3/reports/nhanes-phenotypes.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report["models"], indent=2))
