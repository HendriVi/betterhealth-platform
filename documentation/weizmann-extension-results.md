# Weizmann-inspired precision nutrition — results (research only)

Generated 2026-12-03. All numbers come from the JSON reports in `research/weizmann/reports/`.
Every report records its target, licences and fixed hyperparameters. Reproduction steps are in
`weizmann-extension-reproduction.md`.

**Scope.** This is not evidence of clinical efficacy, production readiness or regulatory approval.
It does not reproduce the proprietary Weizmann or DayTwo model, and no Weizmann, DayTwo or HPP data
were accessed. CGMacros results are non-commercial research results (CC BY-NC-SA 4.0); no deployable
artifact was built from CGMacros.

**Target.** `iauc-v1-premeal15min-positive-linear-maxgap15` is the positive 2 h iAUC in mmol/L·min.
It is the existing versioned Phase-4 target and is unchanged. A reconstructed Zeevi-2015 operational
convention is reported alongside it as a separate target, never as a replacement.

**Datasets.** Each dataset is analysed only within its own participants. Nobody is linked across
datasets.

| Dataset | Scored meals | Participants | Sensor | Licence |
|---|---|---|---|---|
| CGMacros 1.0.0 | 1,229 of 1,706 logged | 45 | Dexcom G6, reduced from the distributed 1-min interpolation to its native 5-min grid | CC BY-NC-SA 4.0 |
| Duke BIG IDEAs 1.1.3 | 268 | 14 | Dexcom | ODC-By |
| BUT CGM 1.0.0 | 1,116 | 58 | — | CC BY 4.0 |

## 1. Phase-4 negative findings (preserved, not re-litigated)

| Finding | Value |
|---|---|
| NHANES PHQ-9 | Model MAE 2.552585 vs baseline 2.556298: no useful improvement |
| Duke → BUT external | R² near zero or negative for all models |
| Individual calibration (Duke/BUT) | No gain at 5/10/20/40 meals; only two BUT participants reached 40 meals |
| Bayesian intervals | Coverage 90.4% → 94.9%, but intervals ~41.5% wider |

The Duke results re-derived here are consistent with these findings (Sections 2 and 3).

## 2. Population models — unseen individuals

Design: 5-fold GroupKFold by participant. CIs are 95%, from a participant bootstrap.

**CGMacros, full feature set** (nutrition, time, glucose state, previous meals, activity/HR,
demographics, bloodwork):

| Model | MAE (95% CI) | Pearson R (95% CI) | R² | Within-person Spearman | Calibration slope |
|---|---|---|---|---|---|
| Population mean | 140.1 (127.0–154.5) | — | −0.01 | — | — |
| Energy only | 138.3 | 0.08 | 0.005 | 0.22 | 0.71 |
| Carbohydrate only | 135.8 (120.8–151.0) | 0.16 (0.11–0.25) | 0.02 | 0.35 | 0.68 |
| Hierarchical fixed effects (linear) | 133.5 | 0.27 | 0.06 | 0.37 | 0.75 |
| Elastic net | 124.8 | 0.41 | 0.17 | 0.47 | 1.06 |
| Random forest | 110.4 | 0.58 | 0.34 | 0.58 | 1.01 |
| Gradient boosting | 109.3 | 0.58 | 0.33 | 0.57 | 0.86 |
| XGBoost | 108.0 | 0.59 | 0.35 | 0.59 | 0.90 |
| **CatBoost** | **107.4 (94.9–118.2)** | **0.60 (0.49–0.68)** | **0.36** | **0.60** | 0.95 |

- Compared with the population mean, CatBoost lowers MAE by 32.6 (CI −42.5 to −21.9). Compared with
  the carbohydrate-only model, it lowers MAE by 28.4 (CI −38.4 to −17.5).
- With only the core meal features (macronutrients, time, baseline glucose), CatBoost reaches
  R = 0.52 and MAE 118.5.
- For context, these figures sit near those reported in the literature: Zeevi 2015 R = 0.68/0.70
  (leave-one-person-out, n = 800/100) and HPP split-by-person R = 0.59 (n = 8,334). This is a
  different dataset, sensor and target, so the comparison is not a replication.
- **Duke (core features):** the best models reach R ≈ 0.34–0.40 with R² ≤ 0.13 (CatBoost MAE 77.0
  vs population mean 86.0; CI of the difference −17.9 to −0.8). Weak, consistent with Phase 4.

## 3. Individual calibration — known individuals

Design: each participant's last 30% of meals is a fixed, chronologically later test set. The first
k earlier meals are calibration history. Population components never see the test participants.
Values are the MAE change vs population gradient boosting (negative = better), with
participant-bootstrap 95% CIs.

| Dataset | k | Participants | Shrunken offset | Random slopes | Ridge-to-population | Individual mean |
|---|---|---|---|---|---|---|
| CGMacros | 5 | 45 | **−7.8 (−15.8, −0.7)** | −4.1 (−14.6, 6.0) | +4.4 (−5.0, 12.7) | +1.2 |
| CGMacros | 10 | 44 | **−10.5 (−17.6, −3.6)** | −8.6 (−20.2, 0.9) | −1.7 | −0.4 |
| CGMacros | 20 | 20 | −8.4 (−18.3, 1.1) | −11.3 (−27.3, 4.4) | **−14.3 (−29.1, −0.9)** | −5.4 |
| CGMacros | 40 | 0 | not evaluable | | | |
| Duke | 5 | 12 | +2.3 (−1.1, 5.9) | −2.0 | −4.5 | +3.5 |
| Duke | 10 | 11 | −0.8 (−5.7, 3.4) | −8.8 (−34.6, 9.6) | −6.9 | +0.6 |
| Duke | 20 / 40 | 1 / 0 | not evaluable | | | |

How to read this:

- In CGMacros, a simple shrunken personal offset gives a modest gain (about 7–9% of MAE) at 5–10
  meals. Random slopes are never clearly better than the offset.
- These are 15 unadjusted method-by-k comparisons, so isolated CI exclusions may be chance. No
  conclusion is drawn for k = 40.
- Duke shows no gain, which reproduces the Phase-4 null.
- **Decision:** individual calibration stays experimental and research-only. By the
  retain-simpler-model rule, the only candidate worth prospective testing is the shrunken offset;
  random slopes are not preferred.

## 4. Prospective time split and the value of personal history

Design: each participant's last 30% of meals is held out, and training uses all earlier meals from
all participants. This mirrors the HPP "5-day" design.

- **CGMacros:** CatBoost MAE 85.1, R = 0.73; gradient boosting MAE 84.1, R = 0.73. The earlier-meal
  individual mean gives MAE 113.0.
  - Adding explicit personal response history does not help tree models (CatBoost ±0.0, CI −3.1 to
    3.0). It helps ridge (−6.8, CI −10.6 to −3.1).
  - The large drop from the unseen design (MAE 107 → 85) comes from participant-level features
    (demographics, bloodwork). In this design they let a model recognise participants it has
    already seen (cumulative step +demographics −15.2, +bloodwork −9.4). That is participant
    identification, not a transferable physiological effect.
- **Duke:** personal history does not help (CatBoost +6.3, CI −2.5 to 16.4).

## 5. Minimum dataset and value of information (CGMacros, CatBoost)

Cumulative steps, unseen individuals (MAE change vs the previous step):

| Added group | MAE change (95% CI) |
|---|---|
| Time of day | +2.2 (0.5, 4.2) |
| Glucose state (baseline, 30-min trend) | **−9.4 (−16.4, −1.6)** |
| Previous meals | **−2.5 (−4.0, −0.7)** |
| Activity / heart rate (pre-meal) | +3.0 (1.1, 5.0) |
| Demographics / BMI | +0.4 (−6.3, 6.7) |
| Bloodwork (HbA1c, fasting glucose/insulin, TG, HDL) | **−11.3 (−18.7, −4.0)** |
| Microbiome (richness + vendor functional scores) | +3.2 (−2.2, 10.0) — no demonstrated value |

Leave-one-group-out from the full model, unseen individuals:

| Removed group | MAE change (95% CI) |
|---|---|
| Bloodwork | +7.7 (2.0, 14.0) |
| Previous meals | +2.7 (0.9, 4.5) |
| Glucose state | +5.2 (−0.2, 9.6) |
| Every other group | CI includes 0 |

In the prospective design, no single group's removal has a CI that excludes 0.

**Minimum-dataset conclusion for unseen individuals:**

- **Valuable:** logged meal composition, CGM-derived pre-meal state, previous-meal intake and basic
  bloodwork. Bloodwork rests on only 45 participant-level values.
- **No demonstrated value in this data:** time of day, wearable activity/HR, demographics and
  microbiome. CGMacros microbiome data are binary presence for 1,979 taxa plus vendor scores, with
  unknown timing relative to meals.

The microbiome result agrees with the HPP finding of no split-by-person microbiome benefit. A
44–45-person dataset cannot show a small effect.

## 6. External validation and distribution shift

| Train → test | Best R | R² | Note |
|---|---|---|---|
| CGMacros → Duke | 0.22–0.36 | −0.26 to −0.34 | MAE 101–104 vs source-mean 113 |
| Duke → CGMacros | ≤ 0.14 | −0.40 to −6.9 | Worse than the source mean |
| CGMacros → BUT | 0.22–0.30 | −0.17 to −0.58 | |
| Duke → BUT | 0.30–0.36 | −0.08 to +0.07 | Matches the Phase-4 finding |

- A domain classifier separates CGMacros from Duke or BUT with AUC 0.77. The largest shifts are in
  baseline glucose (SMD 0.82) and protein (SMD 0.55–0.58).
- Mean target: CGMacros 186, Duke 117, BUT 93.
- **Conclusion:** no model transfers across cohorts. A population prior must be fitted on the
  population and sensor it will be used on.

## 7. Response definition, sensors and measurement sensitivity

**Conventions (CGMacros):**

- v1 scores 1,229 meals and Zeevi-operational scores 1,264.
- Spearman correlation between the two targets is 0.988; the median Zeevi/v1 ratio is 0.99.
- The difference lies mainly in eligibility (the 90-min vs 120-min prior-meal rule), not in values.

**Sensors (same meals, same people):**

- **v1 eligibility:** v1 can score 72% of meals on Dexcom but only 5% on Libre. Its dense-sampling
  requirements make v1 unusable for 15-min sensors.
- **Agreement under the Zeevi convention:**
  - Spearman across meals 0.83 (1,263 meals, 45 participants).
  - Within-person Kendall τ median 0.70 (IQR 0.58–0.82).
  - Howard 2020 reported τ = 0.43 with different devices and data (abstract-level comparison).
- **Implication:** meal rankings depend on the sensor, so a response target must record sensor type
  and sampling interval.

**Perturbations (91 CGMacros meals, deterministic seed):**

| Perturbation | Median effect on iAUC |
|---|---|
| Meal time shifted ±5 min | 8–10% change |
| Meal time shifted ±10 min | ~20% change |
| Meal time shifted ±15 min | 28–31% change |
| Sensor noise SD 0.2 mmol/L | 12% relative SD |
| Sensor noise SD 0.4 mmol/L | 22% relative SD |
| Halved sampling | 72 of 90 windows become unscorable under v1 |
| 20% random missingness | 42 of 90 windows become unscorable |

Meal-timing error is the largest single source of measurement noise.

**Repeated meals:**

- Sample: 183 groups (374 meals) with identical logged macronutrients within a participant. These
  are not verified identical foods.
- ICC(1) = 0.76; within-person SD 111 mmol/L·min; median CV 32%.
- For context, Zeevi standardized-meal replicates gave R = 0.71–0.77.

## 8. Food-response memory (within person, strictly earlier meals)

Predicting a meal from the 3 most similar earlier meals:

| Comparison | MAE change (95% CI) |
|---|---|
| Overall vs population model | +11.0 (0.6, 21.6) — worse |
| Overall vs personal mean | −6.1 (−11.2, −1.4) — better |
| Close matches only (distance ≤ 1) vs population model | −3.4 (−17.3, 10.0) — no difference |

The product therefore presents memory as measured or comparable evidence with a caution, never as
a prediction.

## 9. Synthetic controls (journeys-v1, 100 profiles × 12 weeks, seed 2026)

- **Measurement:** measured vs true iAUC Spearman 0.99 (5,348 scored of 5,653 logged CGM-week
  meals).
- **Positive control (real heterogeneity):** random slopes lower MAE vs truth by 11.7 compared with
  the population model (CI −16.9 to −7.1). Offset: 30.9; population: 37.6.
- **Null control (no between-person variation):** difference 0.003 (CI −0.15 to 0.16).

The methods find heterogeneity when it exists and do not invent it. The real-data results above
are therefore informative.

- **Psychiatric negative control:** adherence vs PHQ-9 change r = 0.007, p = 0.94. This is
  independent by construction, so the pipeline did not produce a false positive.
- **Scalability:** 1,000 profiles run with the same script (`--n 1000`). Timing is in
  `STATUS.md`.

## 10. Workflow acceptance (HTTP + PostgreSQL)

`scripts/weizmann_e2e.py` against `docker-compose.backend.yml` (PostgreSQL 17, Alembic head
`436d45658528`): **38/38 checks passed**. The run covers:

- the 16-step journey, intake through the longitudinal report;
- incomplete-data reporting;
- unauthorized access (unassigned clinician, patient role);
- abstention (no calibration, no trusted population prior);
- refusals: mode C without authorization, ketogenic without authorization, medication
  acknowledgement, duplicate approval;
- proposed meals not recorded as consumed;
- experimental state withheld from the clinical export.

The log is in `research/weizmann/reports/e2e-acceptance.json`.

## 11. What these results do and do not license

- **Licensed:**
  - descriptive measured-response memory with uncertainty;
  - challenge protocols with repeatability statistics;
  - conventional planning (mode A) and measured-response tie-breaking (mode B) under hard
    constraints.
- **Not licensed:**
  - showing experimental predictions to patients;
  - a universal meal score;
  - claims of glycaemic, weight or psychiatric benefit;
  - deploying any CGMacros-derived prior;
  - cross-cohort transfer.
- **Next evidence needed** (prospective, pre-registered):
  - Does a shrunken-offset calibration from a 7–14 day run-in improve week-12 prediction in the
    target population, using a commercially licensable population prior?
  - Do PPT-style plans improve clinical outcomes vs conventional plans?

  For the second question, the available RCT evidence is mixed: Ben-Yacov 2021 found modest
  glycaemic surrogate gains, and Popp 2022 found no weight-loss benefit.
