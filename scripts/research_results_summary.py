import json
from pathlib import Path

root = Path("research/reports")


def load(name):
    return json.loads((root / (name + ".json")).read_text())


b = load("nhanes-baselines")
m = load("duke-meal-models")
h = load("nhanes-bayesian")
mh = load("duke-bayesian")
e = load("duke-to-but-external")
s = load("synthetic-validation")
text = f"""# Phase 2 executed results — 2026-12-01

Experimental research only. No clinical or treatment-selection validation, restricted records, proprietary weights or external AI service were used.

## Data

29 NHANES XPORT files: 65,165,600 bytes. CGM retrieval manifest: 169 downloaded items, 11,319,162 bytes, including data, licenses/checksums and the Shanghai archive. Extraction duplicates are not new participants. PhysioNet verified: 132 BUT and 34 Duke files, zero unlisted files. Shanghai archive MD5 matched Figshare metadata. All source SHA256s are retained.

NHANES adult source counts: 6,113 (2013–14), 5,992 (2015–16). Eligible PHQ9/positive-fasting-weight counts: {b["n_train"] + b["n_calibration"]}, {b["n_temporal_holdout"]}. Train/calibration split: {b["n_train"]}/{b["n_calibration"]}; temporal test: {b["n_temporal_holdout"]} different individuals. Early parser QA results were discarded after fixing IBM-XPORT zero handling and release-specific fasting mapping. No holdout-based hyperparameter search was performed.

Duke: {m["n_meals"]} clean meals, {m["n_subjects"]} individuals from a 16-person source. BUT: 63 CGM recordings / 58 individuals; published cohort count is 60. Shanghai: 125 recordings / 112 individuals, two files quarantined for absent explicit units. Repeat recordings are not independent patients.

## NHANES symptom prediction

| Model | Temporal-test weighted MAE | RMSE | R² | Nominal 90% coverage |
|---|---:|---:|---:|---:|
"""
for name in ["conventional", "plus_metabolic"]:
    r = b["models"][name]
    text += f"| {name} | {r['mae']:.4f} | {r['rmse']:.4f} | {r['r2']:.4f} | {r['interval90_coverage']:.4f} |\n"
text += f"""
Added metabolic value (positive = lower MAE): {b["added_value_mae_reduction"]:.5f} PHQ9 points; cluster bootstrap 95% CI {b["added_value_cluster_bootstrap_ci95"]}. This baseline did **not** show clear improvement. This is not a test of every metabolic hypothesis. Missingness sensitivity degrades accuracy substantially; see full JSON. Sleep/behavior variables overlap some PHQ9 symptom constructs; this is not prospective individual forecasting or complete design-based population inference.

Hierarchical PyMC Model B: {h["n_train"]} training people, {h["n_temporal_holdout"]} temporal holdout; unweighted MAE {h["mae"]:.4f}, 95% interval coverage {h["interval95_coverage"]:.4f}. Four chains × 1000 retained draws, reported max R-hat {h["diagnostics"]["max_rhat"]}, minimum bulk ESS {h["diagnostics"]["min_ess_bulk"]}, divergences {h["diagnostics"]["divergences"]}. Sampling diagnostics pass; 91% coverage shows imperfect calibration. The unweighted/subset Bayesian result is not directly comparable to weighted full-cohort Ridge. Sleep definition/distribution differs across cycles. Transfer remains unvalidated.

## Acute iAUC prediction

Units: mmol/L·min. Five-fold patient-separated Duke comparisons:

| Model | MAE | RMSE | R² |
|---|---:|---:|---:|
"""
for name, r in m["models"].items():
    text += f"| {name} | {r['mae']:.3f} | {r['rmse']:.3f} | {r['r2']:.4f} |\n"
text += f"\nIndependent Duke→BUT test: {e['n_meals']} clean meals from {e['n_subjects']} people.\n\n| Model | MAE | RMSE | R² |\n|---|---:|---:|---:|\n"
for name, r in e["models"].items():
    text += f"| {name} | {r['mae']:.3f} | {r['rmse']:.3f} | {r['r2']:.4f} |\n"
text += f"""
External performance is weak: R² near zero/negative; clinical release is unjustified. BUT lacks fiber, handled by the Duke training-only imputer; absence is not observed zero. No matched microbiome features exist, so a real microbiome ablation was unavailable. No multiweek HOMA/lipid/ketone intervention model was trained without suitable data.

Hierarchical Model A: {mh["n_train_meals"]} training and {mh["n_test_meals"]} test meals across {mh["n_test_subjects"]} unseen people; MAE {mh["mae"]:.3f}; 95% coverage {mh["interval95_coverage"]:.4f}. It performed poorly despite converged sampling and is an unsuccessful predictive candidate. Its single split differs from pooled five-fold comparison. Convergence is not predictive usefulness.

## Evidence and causal limits

14 dataset/access records and 12 primary-study evidence records are persisted. Case reports, uncontrolled pilots, RCTs, cross-sectional findings and mechanistic associations remain distinct. 2026 RCT results are included; randomized periods are not conflated with uncontrolled extensions. Unreported CIs remain null. Priors are not auto-approved; shared cohort families prevent double-counting Edinburgh reports.

No controlled individual-level randomized psychiatric trial data were obtained; no real Model C treatment-effect model was fitted. Simulated causal tests are not human effects. Peripheral biomarkers are not direct neuronal bioenergetic measurements. The real connected API abstains because acute iAUC and chronic HOMA/PHQ are incompatible links without validation. Posterior propagation math was tested separately; no validated end-to-end nutrition→psychiatric intervention model exists.

## Empirical synthesis

1000 synthetic profiles fitted to {s["manifest"]["source_n"]} fasting-weight-positive 2013–14 adults. Mean absolute correlation discrepancy {s["fidelity"]["correlation_mae"]:.4f}; maximum univariate KS discrepancy {max(s["fidelity"]["ks_by_variable"].values()):.4f}; exact complete-row matches {s["fidelity"]["exact_complete_row_matches"]}; minimum standardized nearest-neighbor distance {s["fidelity"]["minimum_scaled_nearest_neighbor_distance"]:.4f}. Female fractions: source {s["fidelity"]["representation"]["real_female_fraction"]:.4f}, synthetic {s["fidelity"]["representation"]["synthetic_female_fraction"]:.4f}; age≥60 fractions: source {s["fidelity"]["representation"]["real_age60plus_fraction"]:.4f}, synthetic {s["fidelity"]["representation"]["synthetic_age60plus_fraction"]:.4f}.

These are fidelity/privacy diagnostics, not DP or membership/attribute attack guarantees. Bipolar/medication scenario labels explicitly lack learned disease-specific effects. Synthetic data is not independent clinical validation.

## Verification

Baseline before modifications: 58 passed, 1 PostgreSQL-only skip. Combined Phase 2 suite: 71 passed on PostgreSQL; SQLite: 70 passed, 1 PostgreSQL-only skip. Migration upgrade/downgrade/no-drift, tenant/patient/research consent isolation and research API workflows were exercised. Phase 2 pytest statement coverage was 56% (research routes 73%). Real-data acquisition/training scripts were executed outside pytest; their execution is not represented by that coverage. Final checks and any later test counts are in IMPLEMENTATION.md.

Notebooks are generated/validated but not kernel-executed. No paid/controlled access, external deployment or clinical promotion occurred. Existing Phase 1 full Compose build limitations remain; PostgreSQL testing uses a disposable local container.
"""
Path("documentation/phase2-results.md").write_text(text)
print("Numerical report generated from executed result files")
