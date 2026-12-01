import json
from pathlib import Path

import pandas as pd

from ml.adaptive.personalization import evaluate_dataset

if __name__ == "__main__":
    for dataset in ["duke", "but"]:
        frame = pd.read_csv(f"research/processed/{dataset}-meals.csv.gz")
        report = evaluate_dataset(frame)
        Path(f"research/phase3/reports/{dataset}-personalization.json").write_text(
            json.dumps(report, indent=2)
        )
        print(dataset, json.dumps(report["all_available"], indent=2), flush=True)
