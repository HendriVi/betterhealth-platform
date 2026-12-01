# Phase 2 executed results — 2026-12-01

Experimental research only. No clinical or treatment-selection validation, restricted records, proprietary weights or external AI service were used.

## Data

29 NHANES XPORT files: 65,165,600 bytes. CGM retrieval manifest: 169 downloaded items, 11,319,162 bytes, including data, licenses/checksums and the Shanghai archive. Extraction duplicates are not new participants. PhysioNet verified: 132 BUT and 34 Duke files, zero unlisted files. Shanghai archive MD5 matched Figshare metadata. All source SHA256s are retained.

NHANES adult source counts: 6,113 (2013–14), 5,992 (2015–16). Eligible PHQ9/positive-fasting-weight counts: 2335, 2170. Train/calibration split: 1751/584; temporal test: 2170 different individuals. Early parser QA results were discarded after fixing IBM-XPORT zero handling and release-specific fasting mapping. No holdout-based hyperparameter search was performed.

Duke: 268 clean meals, 14 individuals from a 16-person source. BUT: 63 CGM recordings / 58 individuals; published cohort count is 60. Shanghai: 125 recordings / 112 individuals, two files quarantined for absent explicit units. Repeat recordings are not independent patients.

## NHANES symptom prediction

| Model | Temporal-test weighted MAE | RMSE | R² | Nominal 90% coverage |
|---|---:|---:|---:|---:|
| conventional | 2.7006 | 3.8839 | 0.0923 | 0.9109 |
| plus_metabolic | 2.7025 | 3.8945 | 0.0873 | 0.9101 |

Added metabolic value (positive = lower MAE): -0.00189 PHQ9 points; cluster bootstrap 95% CI [-0.015371060260328234, 0.009891398246274972]. This baseline did **not** show clear improvement. This is not a test of every metabolic hypothesis. Missingness sensitivity degrades accuracy substantially; see full JSON. Sleep/behavior variables overlap some PHQ9 symptom constructs; this is not prospective individual forecasting or complete design-based population inference.

Hierarchical PyMC Model B: 600 training people, 2170 temporal holdout; unweighted MAE 2.8106, 95% interval coverage 0.9101. Four chains × 1000 retained draws, reported max R-hat 1.0, minimum bulk ESS 1016.0, divergences 0. Sampling diagnostics pass; 91% coverage shows imperfect calibration. The unweighted/subset Bayesian result is not directly comparable to weighted full-cohort Ridge. Sleep definition/distribution differs across cycles. Transfer remains unvalidated.

## Acute iAUC prediction

Units: mmol/L·min. Five-fold patient-separated Duke comparisons:

| Model | MAE | RMSE | R² |
|---|---:|---:|---:|
| carbohydrate | 83.329 | 114.448 | -0.0225 |
| ridge | 80.035 | 113.526 | -0.0060 |
| xgboost | 80.323 | 113.542 | -0.0063 |
| catboost | 76.988 | 110.959 | 0.0389 |

Independent Duke→BUT test: 1116 clean meals from 58 people.

| Model | MAE | RMSE | R² |
|---|---:|---:|---:|
| carbohydrate | 62.376 | 78.715 | 0.0257 |
| ridge | 56.287 | 80.731 | -0.0249 |
| xgboost | 60.672 | 83.914 | -0.1073 |
| catboost | 57.186 | 79.855 | -0.0027 |

External performance is weak: R² near zero/negative; clinical release is unjustified. BUT lacks fiber, handled by the Duke training-only imputer; absence is not observed zero. No matched microbiome features exist, so a real microbiome ablation was unavailable. No multiweek HOMA/lipid/ketone intervention model was trained without suitable data.

Hierarchical Model A: 214 training and 54 test meals across 3 unseen people; MAE 356.460; 95% coverage 0.9074. It performed poorly despite converged sampling and is an unsuccessful predictive candidate. Its single split differs from pooled five-fold comparison. Convergence is not predictive usefulness.

## Evidence and causal limits

14 dataset/access records and 12 primary-study evidence records are persisted. Case reports, uncontrolled pilots, RCTs, cross-sectional findings and mechanistic associations remain distinct. 2026 RCT results are included; randomized periods are not conflated with uncontrolled extensions. Unreported CIs remain null. Priors are not auto-approved; shared cohort families prevent double-counting Edinburgh reports.

No controlled individual-level randomized psychiatric trial data were obtained; no real Model C treatment-effect model was fitted. Simulated causal tests are not human effects. Peripheral biomarkers are not direct neuronal bioenergetic measurements. The real connected API abstains because acute iAUC and chronic HOMA/PHQ are incompatible links without validation. Posterior propagation math was tested separately; no validated end-to-end nutrition→psychiatric intervention model exists.

## Empirical synthesis

1000 synthetic profiles fitted to 2525 fasting-weight-positive 2013–14 adults. Mean absolute correlation discrepancy 0.0481; maximum univariate KS discrepancy 0.0377; exact complete-row matches 0; minimum standardized nearest-neighbor distance 0.2926. Female fractions: source 0.5251, synthetic 0.5090; age≥60 fractions: source 0.3053, synthetic 0.2910.

These are fidelity/privacy diagnostics, not DP or membership/attribute attack guarantees. Bipolar/medication scenario labels explicitly lack learned disease-specific effects. Synthetic data is not independent clinical validation.

## Verification

Baseline before modifications: 58 passed, 1 PostgreSQL-only skip. Combined Phase 2 suite: 71 passed on PostgreSQL; SQLite: 70 passed, 1 PostgreSQL-only skip. Migration upgrade/downgrade/no-drift, tenant/patient/research consent isolation and research API workflows were exercised. Phase 2 pytest statement coverage was 56% (research routes 73%). Real-data acquisition/training scripts were executed outside pytest; their execution is not represented by that coverage. Final checks and any later test counts are in IMPLEMENTATION.md.

Notebooks are generated/validated but not kernel-executed. No paid/controlled access, external deployment or clinical promotion occurred. Existing Phase 1 full Compose build limitations remain; PostgreSQL testing uses a disposable local container.
