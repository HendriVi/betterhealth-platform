# Zeevi 2015 reconstruction — results on public data (research only)

Generated 2026-12-10 from `research/zeevi2015/reports/*.json` (`scripts/zeevi_reconstruct.py`, seed 0,
1,000 participant-bootstrap resamples, 95% CIs). **None of this is clinical evidence.** CGMacros
results are CC BY-NC-SA 4.0 research results; no model was saved.

Target `iauc-zeevi2015-recon-v1`: 2-h positive iAUC (Wolever-Jenkins) above the median of the 30 min
before the meal, mg/dl·h, after the six Zeevi meal filters. Validation is leave-one-person-out
(LOPO) unless stated.

## 0. Audit of the prior BetterHealth work

| Check | Result |
|---|---|
| Re-ran `scripts/weizmann_evaluate.py` on freshly downloaded, checksum-verified data | **2,390 of 2,390 numeric fields identical** to the committed reports (only timestamps differ) |
| Was the Zeevi model itself implemented before? | **No.** Prior models used other hyperparameters (e.g. CatBoost depth 4, 500 trees), 5-fold person-grouped CV, a 15-min baseline target and none of the six Zeevi meal filters. The "Zeevi convention" there was a target variant only |
| Prior negative findings (no cross-cohort transfer; weak Duke; microbiome no demonstrated value; calibration gains modest) | Reproduced exactly, and confirmed independently below with different code, target and CV |

## 1. Preprocessing (Zeevi's six filters)

| | CGMacros | Duke | BUT | Zeevi main cohort |
|---|---|---|---|---|
| Logged meals (items for Duke/BUT) | 1,706 | 1,363 | 4,218 | 46,898 |
| (i) merge < 30 min | 1,620 | 730 | 3,672 | — |
| (ii) isolation ± 90 min | 1,427 | 460 | 2,094 | — |
| (iii) component > 1 kg | n/a (no weights) | n/a | n/a | — |
| (iv) complete logging | 1,427 | 412 | 2,094 | — |
| (v) < 70 kcal (weight unknown) | 1,363 | 367 | 1,954 | — |
| (vi) first/last 12 h | 1,231 | 285 | 1,750 | — |
| Complete CGM window → **training rows** | **1,221 (45 people)** | **278 (13)** | **1,648 (63)** | **15,918 (800)** |
| Median meals/person | 28 | 22 | 27 | 20 |
| Median / mean iAUC (mg/dl·h) | 38.7 / 53.8 | 29.3 / 36.4 | 23.1 / 28.7 | bread mean 44 ± 31 |

CGMacros (15 healthy, 16 prediabetes, 14 T2D) has higher responses than Duke or BUT. Its median
response is close to Zeevi's white-bread mean, which is a plausibility check on the target.

## 2. Population model, unseen people (CGMacros, LOPO, 1,221 meals, 45 people)

Features: 34 columns (`features_zeevi_available` in `population.json`; meal 7, log 11, CGM 6,
blood 7, personal 3), of which 33 hold data in CGMacros (sugars is absent). They are 28 of Zeevi's
137 features (exercise only approximated from METs) plus 5 CGMacros extras that Zeevi did not list:
fasting glucose, fasting insulin, triglycerides, LDL and BMI.

| Model | Pearson R (95% CI) | R² | MAE mg/dl·h (95% CI) | RMSE | Calib. slope | Within-person Spearman (median) | Within-person pair concordance |
|---|---|---|---|---|---|---|---|
| Population mean | n/a¹ | −0.01 | 41.2 (36.9–46.4) | 54.4 | n/a | — | — |
| Energy only (linear) | 0.08 (0.04–0.13) | 0.01 | 40.7 | 54.0 | 0.65 | 0.19 | 0.555 |
| Carbohydrate only (linear) | 0.15 (0.10–0.24) | 0.02 | 40.0 (35.4–45.2) | 53.6 | 0.70 | 0.31 | 0.592 |
| Available carbohydrate (carb − fibre) | 0.08 | 0.00 | 41.0 | 54.2 | 0.49 | 0.38 | 0.604 |
| Linear regression, all features | fails² | −61.7 | 99.8 | 428.6 | — | 0.54 | 0.690 |
| Ridge, all features | 0.34 (0.18–0.50) | −0.10 | 39.4 | 56.8 | 0.43 | 0.54 | 0.689 |
| Elastic net, all features | 0.47 (0.39–0.54) | 0.22 | 35.5 | 47.8 | 1.10 | 0.52 | 0.684 |
| GB, Zeevi settings, meal + log only (non-personalised) | 0.41 (0.35–0.47) | 0.16 | 36.5 | 49.8 | 0.81 | 0.48 | 0.675 |
| **Zeevi SGB (literal: per-tree 80% rows / 40% features)** | **0.57 (0.48–0.67)** | **0.33** | **32.3 (28.4–36.7)** | 44.4 | 0.93 | 0.63 | 0.728 |
| scikit-learn GBR, Zeevi values (per-split features) | 0.58 (0.49–0.67) | 0.33 | 32.1 | 44.4 | 0.90 | 0.63 | 0.728 |
| XGBoost, Zeevi values | 0.58 (0.49–0.68) | 0.34 | 32.1 | 44.2 | 0.94 | 0.63 | 0.730 |
| LightGBM, Zeevi values | 0.58 (0.49–0.67) | 0.33 | 32.3 | 44.4 | 0.93 | 0.63 | 0.728 |
| CatBoost, closest Zeevi values | 0.63 (0.54–0.71) | 0.39 | 30.9 (27.5–34.8) | 42.2 | 0.99 | 0.63 | 0.727 |

¹ A leave-one-out mean is mechanically anti-correlated with the held-out values (here R = −0.48), so R
is not meaningful for this baseline.
² Unregularised regression on 7 person-level blood values with only 44 training people extrapolates
wildly for some held-out people. It is a real failure mode, reported rather than tuned away.

Paired differences (participant bootstrap):
- Zeevi SGB vs carbohydrate-only: **MAE −7.7 (CI −10.6 to −4.3)**; R +0.42 (CI +0.28 to +0.54).
- Zeevi SGB vs the non-personalised GB: MAE −4.2 (CI −7.5 to −0.7).
- **Per-tree vs per-split feature sampling makes no difference** (sklearn vs Zeevi SGB: R difference
  −0.007 to +0.011). XGBoost and LightGBM also match Zeevi SGB (CIs include 0).
- **CatBoost is modestly better** than Zeevi SGB: R +0.02 to +0.08; MAE −2.4 to −0.5. Its
  configuration necessarily differs (leaf cap of 64, per-split feature sampling), so this is a
  better modern model, not a more faithful reconstruction.
- Seeds 0, 1 and 2 (LightGBM-Zeevi): R = 0.575, 0.575, 0.575; MAE 32.27, 32.22, 32.26.
- Runtime (45 LOPO fits, 4 CPUs): LightGBM 111 s, sklearn 156 s, XGBoost 159 s, Zeevi SGB 202 s,
  CatBoost 561 s.

**Comparison with the paper.** Zeevi: carbohydrate R 0.38, energy 0.33, model 0.68 (800 people,
137 features). Here: carbohydrate 0.15, energy 0.08, model 0.57–0.63 (45 people, 28 Zeevi features + 5 extras).
The *gap* from carbohydrate counting to the model is larger here (+0.42 vs +0.30), because
CGMacros mixes healthy, prediabetic and T2D participants, so person-level differences dominate.
**This is not a replication of R = 0.68**: different population, sensor, food logging and less than
a quarter of the features.

**Uncertainty (80% LOPO-conformal intervals, Zeevi SGB).** Mean coverage across people was 0.79
(nominal 0.80), but the worst person had 0.26, and the mean interval width was 99 mg/dl·h, nearly
twice the mean response. Population-level intervals are calibrated on average and **not valid for
individuals**.

**Other cohorts, own LOPO (shared features only, no bloodwork).**
- Duke (13 people): model R 0.33 vs carbohydrate 0.17; MAE 24.9 vs 26.2 (difference CI −2.7 to
  +0.1, not significant).
- BUT (63 people): model R 0.50 vs carbohydrate 0.29; MAE 15.7 vs 17.8 (CI −2.6 to −1.5).

## 3. Which inputs matter (ablation, CGMacros LOPO, LightGBM-Zeevi)

Cumulative additions (MAE change vs previous step, 95% CI):

| Step | R | MAE | Δ MAE (CI) |
|---|---|---|---|
| Meal content | 0.41 | 36.9 | — |
| + daily log (prior intake, hour, exercise) | 0.41 | 36.5 | −1.2 to +0.6 (none) |
| + CGM state (iAUC and trend 1/2/4 h before) | 0.51 | 33.6 | **−4.4 to −1.2** |
| + blood tests | 0.58 | 32.0 | −4.2 to +1.4 (not significant) |
| + age, sex, BMI | 0.58 | 32.3 | −0.2 to +0.7 (none) |

Leave-one-group-out from the full model (Δ MAE when removed): meal **+1.2 to +2.6**, CGM
**+1.0 to +3.2**, blood −0.7 to +5.0 (R drops 0.08, CI −0.18 to +0.01), log and personal none.

Extensions:
- Adding the iAUC baseline (pre-meal 30-min median) explicitly: no change (−0.6 to +0.1).
- **Microbiome** (top 20 of 1,982 presence/absence taxa, selected inside each training fold, plus
  richness): R 0.633 vs 0.575, R difference **+0.002 to +0.104**; MAE difference −3.4 to +0.4.
  The signal is weak and inconclusive: one metric's CI barely excludes 0, the other's does not;
  there are 45 people and many selection steps; and the prior audit, using vendor scores and
  richness, found nothing. Testing this properly needs abundance data in a larger cohort.

**Minimum viable dataset (for unseen people):** meal macronutrients + CGM-derived pre-meal
glucose state are indispensable; basic bloodwork (HbA1c, lipids, fasting glucose/insulin) is
probably useful but not yet demonstrated at n = 45; prior-intake windows, time of day, activity,
age, sex and BMI added nothing measurable here; microbiome is unproven.

## 4. External validation (train on one whole cohort, test on another)

Shared features (meal, prior intake, hour, CGM state). Model: LightGBM-Zeevi.

| Train → test | Model R | Model R² | Carb-only R | Model MAE vs carb-only (CI) | Calib. slope |
|---|---|---|---|---|---|
| CGMacros → Duke | 0.30 | −0.09 | 0.31 | −5.0 to +0.3 | 0.51 |
| CGMacros → BUT | 0.32 | −0.44 | 0.31 | **−8.2 to −5.7** | 0.40 |
| Duke → CGMacros | 0.32 | 0.02 | 0.19 | **−3.0 to −0.6** | 1.05 |
| Duke → BUT | 0.36 | −0.07 | 0.31 | −0.4 to +1.0 | 0.52 |
| BUT → CGMacros | 0.20 | −0.13 | 0.19 | **−2.5 to −0.9** | 0.71 |
| BUT → Duke | 0.40 | 0.15 | 0.31 | **−3.2 to −0.5** | 0.97 |

- **No model transfers usefully.** R² is negative in 5 of 6 directions: the model predicts the
  wrong *level* of response, because mean iAUC differs by cohort (CGMacros 54, Duke 36, BUT 29
  mg/dl·h) and pre-meal glucose differs (128 vs 105 mg/dl).
- The model ranks slightly better than carbohydrate counting in most directions, but the
  calibration slopes (0.40–1.05) show the scale does not carry over.
- This independently confirms the prior audit's finding with different code and target.

## 5. Individual adaptation (known people, CGMacros)

Design: each person's chronologically last 30% of meals are the test set (388 meals). History =
the person's first *k* meals. The population model never saw the person. Variance components come
from other people only.

| k | People | Population MAE | EB offset MAE (Δ CI) | Retrain with own meals (Δ CI) | Own mean only (Δ CI) | Mean shrinkage |
|---|---|---|---|---|---|---|
| 0 | 45 | 30.0 | — | — | — | 0 |
| 2 | 45 | 30.0 | 28.8 (−3.3 to +1.0) | — | 44.1 (+9.2 to +19.2) | 0.43 |
| 5 | 45 | 30.0 | 27.9 (−4.8 to +0.3) | 27.7 (**−3.6 to −1.1**) | 35.0 (+0.6 to +9.4) | 0.65 |
| 10 | 44 | 30.0 | 27.6 (**−5.0 to −0.1**) | 26.9 (**−4.7 to −1.6**) | 35.4 (+1.8 to +8.9) | 0.79 |
| 15 | 42 | 30.1 | 27.1 (**−5.7 to −0.8**) | — | 34.3 (+0.6 to +7.6) | 0.85 |
| 20 | 17 | 25.3 | 22.2 (**−5.6 to −1.1**) | 21.0 (**−7.1 to −2.1**) | 26.7 (−2.3 to +4.8) | 0.88 |

Pearson R rises from 0.53 (population) to 0.67 at k = 10 and 0.71 at k = 20 with the offset.

- **Personalisation helps, modestly, from about 5–10 of a person's own meals**: a 7–12% lower MAE.
  At k = 5 the offset's CI still includes 0, while Zeevi-style retraining (adding the person's
  meals to the training set, as in the paper's intervention arm) already helps.
- **It improves the level, not the ranking.** Within-person Spearman (0.64) and pair concordance
  (0.72) are unchanged by the offset by construction, and barely change with retraining
  (0.68 / 0.73 at k = 10–20). For choosing *between* meals, the population model's ranking is
  what you have.
- **Individual carbohydrate sensitivity was not detectable.** After the population model, the
  between-person variance of carbohydrate slopes estimated by method of moments was ≤ 0 (raw
  per-person slope SD 0.26 mg/dl·h per g, all within sampling noise). The empirical-Bayes slope
  therefore shrinks to zero, and the method's results equal the offset's (intercept prior variance
  543 vs offset τ² 547). The paper's Figure 4B shows heterogeneous raw carbohydrate slopes; here
  that heterogeneity is already explained by the population model's person-level inputs.
- Using the person's own mean alone is worse than the population model until about 20 meals.
- The k = 20 row has only 17 people; treat it as indicative.
- Compared with the prior audit (5-fold CV, different target): it also found a modest offset gain
  at 5–10 meals in CGMacros and none in Duke. Consistent.

## 6. What is validated, what is not

| Claim | Status |
|---|---|
| The pipeline implements the published iAUC and filters | Unit-tested (13 tests); rules traced to the text |
| The published hyperparameters give a working predictor on public data | Yes: LOPO R 0.57 (0.48–0.67), stable across seeds and libraries |
| The original R = 0.68/0.70 | **Not replicated and not replicable** with public data |
| Microbiome adds value | **Not established** (weak, inconclusive here) |
| A model transfers to a new population or sensor | **No** (6/6 directions fail calibration) |
| Personalisation with ~10 meals improves accuracy | Yes, modestly, retrospectively, in one 45-person cohort; not prospective |
| Better meals chosen → better health | **Untested.** Needs the trial in `05-roadmap.md` |
