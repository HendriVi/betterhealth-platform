"""Pre-specified comparative analysis of authorized prospective data, never treatment selection."""

import numpy as np
from scipy.stats import t


def compare_followup(frame, outcome="function", randomized=False):
    required = {"cohort_id", "patient_id", "arm", "week", outcome, "revision"}
    if outcome not in {"function", "fatigue"}:
        raise ValueError("A prespecified anchored outcome is required")
    if not required <= set(frame):
        raise ValueError("Patient, arm, time, revision and outcome required")
    if frame.cohort_id.nunique() != 1:
        raise ValueError(
            "Preserve cohort boundaries; do not join unrelated individuals across datasets"
        )
    observed = frame[outcome].dropna().to_numpy(dtype=float)
    if not np.isfinite(observed).all() or ((observed < 0) | (observed > 10)).any():
        raise ValueError("Finite prespecified 0–10 outcomes required")
    if randomized:
        raise ValueError(
            "Randomization and causal identification require a separately reviewed implementation"
        )
    if frame.groupby("patient_id")["arm"].nunique().max() > 1:
        raise ValueError("Changing guidance arms require a separately specified crossover analysis")
    data = frame.sort_values("revision").drop_duplicates(["patient_id", "week"], keep="last")
    baseline = data[data.week == 0].set_index("patient_id")
    final = data[data.week == 12].set_index("patient_id")
    paired = (
        baseline[[outcome, "arm"]]
        .join(final[[outcome]], how="inner", lsuffix="_baseline", rsuffix="_final")
        .dropna()
    )
    paired["change"] = paired[outcome + "_final"] - paired[outcome + "_baseline"]
    arms = {}
    for name in ["conventional", "measured_personalized"]:
        values = paired.loc[paired.arm == name, "change"].to_numpy(dtype=float)
        n = len(values)
        mean = float(np.mean(values)) if n else None
        ci = None
        if n >= 2:
            assert mean is not None
            se = float(np.std(values, ddof=1) / np.sqrt(n))
            margin = float(t.ppf(0.975, n - 1)) * se
            ci = [mean - margin, mean + margin]
        arms[name] = {"paired_patients": n, "mean_change": mean, "ci95": ci}
    return {
        "outcome": outcome,
        "baseline_patients": len(baseline),
        "paired_patients": len(paired),
        "missing_final_or_outcome": len(baseline) - len(paired),
        "arms": arms,
        "between_arm_causal_effect": None,
        "evidence_type": "observational_descriptive_change",
        "limitations": [
            "Uncontrolled changes and nonrandom guidance groups cannot establish efficacy",
            "Report medication/cointerventions, adherence, missingness and adverse events",
            "Repeated assessment or subgroup analyses require predefined multiplicity handling",
        ],
        "ablation_status": "Not inferred from clinical change. Locked patient-separated/temporal prediction validation and matched features are required.",
    }
