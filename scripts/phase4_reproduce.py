"""Re-execute five notebooks in an isolated tree; never overwrite earlier results."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="betterhealth-phase4-reproduction-") as name:
    work = Path(name)
    for folder in ["backend", "ml", "scripts", "research"]:
        shutil.copytree(
            root / folder, work / folder, ignore=shutil.ignore_patterns("__pycache__", "phase4")
        )
    shutil.copy(root / "pyproject.toml", work / "pyproject.toml")
    shutil.copy(
        root / "research/phase3/notebooks/05_adaptive_research.ipynb",
        work / "research/notebooks/05_adaptive_research.ipynb",
    )
    env = {
        **os.environ,
        "PYTHONPATH": "backend:.",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
    }
    subprocess.run(
        [sys.executable, "scripts/phase3_execute_notebooks.py"], cwd=work, env=env, check=True
    )
    source = work / "research/phase3"
    executed = json.loads((source / "reports/notebook-execution.json").read_text())
    if len(executed) != 5 or any(r["status"] != "executed" for r in executed):
        raise RuntimeError("Five successful kernel executions required")
    target = root / "research/phase4/reproduction"
    shutil.copytree(source / "notebooks", target / "notebooks", dirs_exist_ok=True)
    (target / "reports").mkdir(parents=True, exist_ok=True)
    for file in [
        "notebook-execution",
        "nhanes-phenotypes",
        "interval-calibration",
        "duke-personalization",
        "but-personalization",
    ]:
        shutil.copy(source / "reports" / f"{file}.json", target / "reports" / f"{file}.json")
    print("Five notebooks reproduced in isolation; prior artifacts preserved")
