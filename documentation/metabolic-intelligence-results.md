# Metabolic intelligence: commercial data, transfer and individual learning — results (2026-12-03)

All numbers come from three generated reports and one artifact manifest:

- `research/metabolic-intelligence/reports/individual-learning.json`, from `scripts/individual_learning_evaluate.py`;
- `research/metabolic-intelligence/reports/transfer.json`, from `scripts/metabolic_transfer.py`;
- `research/metabolic-intelligence/artifacts/population-prior-duke-but-v1.json`, from `scripts/build_commercial_prior.py`.

Nothing here is a clinical result. Every dataset is retrospective, free-living and from adults without diabetes treatment. Errors are mean absolute errors of the 2-hour positive incremental AUC in mmol/L·min (v1 convention `iauc-v1-premeal15min-positive-linear-maxgap15`), unless stated otherwise. Intervals are participant-bootstrap 95% confidence intervals. "Δ" is method minus comparator, so **negative means the method is better**.

The earlier Weizmann-extension negative findings (`documentation/weizmann-extension-results.md`) still stand and are not revised here. In particular, population models did not transfer to independent data, and no DayTwo-style score exists.

## 1. Summary

| Question | Answer |
|---|---|
| Is a commercially usable population prior available? | One was built from Duke (ODC-By 1.0) and BUT (CC BY 4.0): 1,384 meals from 72 people. Leave-one-dataset-out validation is **weak**: it is no better than predicting the target dataset's own mean in one direction (duke→but MAE 64.3 vs 61.7) and only modestly better in the other (but→duke 74.4 vs 85.7). It is research-only and **not installed** by default |
| Shanghai T1DM/T2DM | Not used. The current figshare record states no licence (`license: null`) |
| Other commercially usable CGM + meal datasets | None found (§2) |
| Why does transfer fail? | Duke↔BUT are statistically indistinguishable in their inputs (domain AUC ≈ 0.51), yet transfer is still near the mean-only level. The ceiling is the limited predictive content of logged nutrients, not a domain shift. CGMacros differs in meal size and response level (AUC ≈ 0.78); recalibration fixes scale but adds no ranking (§3) |
| Can a person's own data replace a population model? | Partly. `individual-bayes-v1` beat the person's own mean from about 5–9 scorable meals (BUT) or 10–19 (Duke, CGMacros). It matched the within-dataset population model on BUT and beat it on CGMacros at 10–39 meals. 77–82% of people with at least 10 history meals benefited (§4) |
| Does timestamp-quality filtering help learning? | **No** (failed hypothesis). It did improve repeated-meal reproducibility. The API default therefore keeps low-confidence meals (§5) |
| Sensor calibration (Libre vs Dexcom) | Same meals rank similarly (Spearman 0.83), and the median Libre/Dexcom ratio is 0.98. A log-linear calibration map made errors **worse** (MAE 62.6 → 72.0): a failed hypothesis (§3.5) |

## 2. Data and rights

Licences and rights are set out in `documentation/metabolic-intelligence-data-rights.md`. Raw data were reused from `research/raw/` and checked against their SHA256SUMS; nothing was downloaded again.

| Dataset | People | Logged meals | Meals per day | Scorable (v1) | Median carbs (g) | Median baseline (mmol/L) | Median iAUC | Sensor | Logged time |
|---|---|---|---|---|---|---|---|---|---|
| Duke | 15 (14 with scorable meals) | 705 | 5.8 | 38% (268) | 32.0 | 5.74 | 91.5 | Dexcom G6, 5 min | start of eating |
| BUT | 58 | 4,218 | 5.4 | 26% (1,116) | 31.2 | 5.70 | 78.1 | Dexcom G7, 5 min | app entry after eating |
| CGMacros (research-only) | 45 | 1,706 | 3.9 | 72% (1,229) | 50.0 | 6.6 | 132.9 | Dexcom G6 and Libre Pro | meal photograph |

Most unscorable meals in Duke and BUT fail the convention's contamination rules: another meal within the 2-hour window, or a previous meal shortly before. This is a consequence of frequent snacking, not of sensor quality.

## 3. Transfer investigation

### 3.1 Characterisation

- **Sampling:** all three Dexcom series are at 5 minutes. Sampling frequency does not explain the poor transfer between Duke and BUT.
- **Fibre:** missing entirely in BUT (median-imputed). Recorded for 89% of Duke meals and 99.9% of CGMacros meals.
- **Onset of the glucose rise after the logged time** (median): Duke 8.0 min, BUT 7.0 min, CGMacros 9.0 min.
- **Timestamp confidence** (high / low / unverifiable):
  - Duke: 0.46 / 0.38 / 0.12
  - BUT: 0.49 / 0.38 / 0.10
  - CGMacros: 0.60 / 0.31 / 0.06

### 3.2 Carbohydrate sensitivity (pooled within dataset)

| Dataset | iAUC per 10 g carbohydrate [95% CI] | Intercept |
|---|---|---|
| Duke | 7.0 [1.4, 14.6] | 76.3 |
| BUT | 6.1 [4.3, 8.3] | 60.0 |
| CGMacros | 9.5 [6.1, 14.8] | 132.3 |

CGMacros has a higher response level at any carbohydrate amount. Its participants include people with prediabetes and type 2 diabetes, it has larger meals, and it has a higher baseline. The two commercial datasets agree with each other.

### 3.3 Timestamp-shift sensitivity

This analysis is descriptive. Meal times were shifted by −20 to +20 minutes, and the within-person carbohydrate–response Spearman was recomputed at each shift:

- **Duke:** 0.37 at 0 min, peaking at 0.43 at +10 min.
- **CGMacros:** 0.33 at 0 min, 0.35 at +10 min.
- **BUT:** flat at 0.42–0.44 from −20 to +10 min, dropping to 0.24 at +20 min.

The BUT pattern is consistent with its documented logging after eating, so the true meal start is earlier than the logged time. The effects are small. Meal times are never changed automatically; the platform reports a suggested offset for review only.

### 3.4 Transfer and domain adaptation (v1 target)

"Oracle" means predicting every meal with the target dataset's own mean, which a deployed model cannot know. "WP ρ" is the median within-person Spearman. Results are shown for ridge regression; GBM results are in `transfer.json`.

| Direction | Domain AUC | Oracle | Raw | Log target | Importance-weighted | Standardised inputs | Few-shot affine, 3 people | Few-shot affine, 10 people | WP ρ (raw) |
|---|---|---|---|---|---|---|---|---|---|
| duke→but | 0.51 | 61.7 | 64.0 | 63.0 | 64.9 | 64.7 | 56.7 | 55.9 | 0.40 |
| but→duke | 0.52 | 85.7 | 74.4 | 85.8 | 74.1 | 75.1 | 83.9 | n/a | 0.48 |
| cgmacros→but* | 0.78 | 61.7 | 115.1 | 92.3 | 114.6 | 111.3 | 60.6 | 60.2 | 0.21 |
| cgmacros→duke* | 0.78 | 85.7 | 112.6 | 133.7 | 122.6 | 109.9 | 87.7 | n/a | 0.20 |
| duke→cgmacros* | 0.78 | 139.4 | 137.7 | 198.4 | 139.9 | 127.4 | 145.4 | 139.2 | 0.45 |
| but→cgmacros* | 0.78 | 139.4 | 143.9 | 223.8 | 145.4 | 132.5 | 144.2 | 140.5 | 0.42 |

\* Involves CGMacros: research-only. "n/a": Duke has too few people for 10 calibration people plus a test set.

Findings:

1. **Duke and BUT** cannot be told apart from their inputs (domain AUC 0.51–0.52), yet R² stays between −0.05 and 0.10. Poor transfer here comes from the low predictive content of logged nutrients, not from domain shift. Within-person ranking (ρ 0.40–0.48) survives transfer.
2. **Few-shot affine recalibration** uses 3 people from the target dataset:
   - It helped duke→but (64.0 → 56.7, below the oracle).
   - It **hurt** but→duke (74.4 → 83.9), because Duke's small, heterogeneous group gives unstable calibration.
3. **For CGMacros sources**, recalibration removes the scale bias (cgmacros→but 115.1 → 60.6) but only reaches the oracle. Ranking stays poor (ρ ≈ 0.2).
4. **Log target** helped GBM from CGMacros (cgmacros→duke 104.1 → 82.5) but was harmful elsewhere: it is unstable for ridge (R² as low as −173).
5. **Importance weighting and input standardisation** had small, inconsistent effects. The best single improvement was GBM with importance weighting on duke→but (62.3 → 57.9).
6. **Harmonised target** (`iauc-h15-premeal30min-positive-linear-maxgap20`, 15-min grid): no material change. For example, duke→but raw ridge was 66.0 vs an oracle of 63.4. This is expected, because Duke and BUT are both 5-minute Dexcom.

**Conclusion.** Domain adaptation cannot create a usable population predictor from these sources. Independent external validation is retained; the prior's manifest records its leave-one-dataset-out results.

### 3.5 Sensor-specific calibration (CGMacros, research-only)

This analysis compares the same meals recorded by Dexcom G6 and by Libre Pro, under the harmonised convention: 1,228 meals from 45 people.

- Spearman across meals: 0.83. Median within-person Kendall τ: 0.70.
- Median Libre/Dexcom ratio: 0.98.
- Uncalibrated MAE between sensors: 62.6.
- A log-linear map, fitted on half the people and tested on the other half over 30 splits, gave MAE 72.0. **This is worse than no calibration: a failed hypothesis.** A monotone map cannot repair within-person ranking disagreement between sensors.
- Scorable fraction under the harmonised convention: Dexcom 72%, Libre 74%.

**Consequence.** The platform records sensor metadata (`sensor_metadata`, `SENSORS` registry) and keeps learning per person. It applies no cross-sensor conversion. A person who switches sensor type should be treated as needing recalibration; this is a recommendation, not something enforced automatically.

## 4. Individual learning without a population model

### 4.1 Methods (`ml/individual/learners.py`, version `individual-only-v1`)

| Learner | Rule | Minimum own data |
|---|---|---|
| `individual-mean-v1` | Person's historical mean; t-interval | 3 |
| `repeated-meal-v1` | Mean of earlier responses to the same meal key | 2 repeats |
| `similar-meal-v1` | kNN on scaled macronutrients, distance ≤ 1.0 | 3 |
| `individual-ridge-v1` | Ridge (penalty 2), at most n/5 features | 10 |
| `individual-bayes-v1` | Conjugate normal-inverse-gamma regression with documented weakly informative priors (below) | 5 |
| `sequential-kalman-v1` | Random-walk coefficients, process SD 10 per meal | 5 |
| `individual-auto-v1` | Picks the learner with the best prequential error on the person's own history; otherwise uses the mean | 3 |

**Priors** (feature scales: carbohydrate 50 g, fat 20 g, protein 20 g, fibre 5 g, baseline deviation 1 mmol/L):

| Term | Prior |
|---|---|
| Intercept | N(50, 150²) |
| Carbohydrate | N(100, 150²) per 50 g |
| Fat, protein, fibre, baseline | N(0, 75²) |
| σ² | InvGamma(2, 100²) |

The priors are deliberately wide and are not fitted to any dataset.

**Abstention.** Every learner abstains when it has too few responses. Bayes, Kalman, ridge and auto also abstain when the proposed carbohydrate amount is outside the person's measured range: below the minimum − 15 g, or above the maximum × 1.25 + 15 g.

### 4.2 Design B: prequential learning curves (primary)

Each meal is predicted from the same person's earlier meals only, and results are binned by history size. Columns: "Answered" is the fraction of meals a method did not abstain on; "Cov90" is the coverage of its 90% interval. "Δ own mean" compares with the person's own mean on the same meals. "Δ population" compares with an out-of-fold within-dataset GBM population model; this comparator is an upper bound for a population model, because it was trained on the same dataset.

**Duke** (14 people, 268 meals; licence ODC-By-1.0)

| History | Meals | Method | Answered | MAE | Cov90 | Δ own mean [95% CI] | Δ population [95% CI] |
|---|---|---|---|---|---|---|---|
| 3-4 | 28 | individual-mean-v1 | 1.00 | 72.1 | 0.89 | — | 6.0 [−24.4, 33.6] |
| 3-4 | 28 | similar-meal-v1 | 0.54 | 63.3 | 0.8 | −19.1 [−49.9, 10.2] | 0.1 [−39.8, 35.0] |
| 3-4 | 28 | individual-auto-v1 | 0.82 | 67.0 | 0.91 | 0.0 [0.0, 0.0] | 4.7 [−30.1, 39.1] |
| 5-9 | 63 | individual-mean-v1 | 1.00 | 68.4 | 0.9 | — | −13.0 [−28.4, 2.7] |
| 5-9 | 63 | repeated-meal-v1 | 0.19 | 65.6 | 0.92 | −8.4 [−48.5, 43.4] | −20.5 [−43.3, 1.0] |
| 5-9 | 63 | similar-meal-v1 | 0.59 | 63.2 | 0.78 | 5.6 [−9.4, 22.7] | −7.2 [−25.9, 13.3] |
| 5-9 | 63 | individual-bayes-v1 | 0.97 | 58.6 | 0.93 | −5.0 [−17.6, 5.5] | −18.1 [−37.8, 1.5] |
| 5-9 | 63 | sequential-kalman-v1 | 0.97 | 58.9 | 0.95 | −4.8 [−15.9, 5.5] | −17.9 [−36.9, 2.3] |
| 5-9 | 63 | individual-auto-v1 | 0.97 | 63.3 | 0.92 | −0.3 [−1.0, 0.0] | −13.4 [−29.4, 2.8] |
| 10-19 | 103 | individual-mean-v1 | 1.00 | 88.9 | 0.86 | — | 6.2 [−7.0, 18.2] |
| 10-19 | 103 | repeated-meal-v1 | 0.24 | 75.1 | 0.8 | −47.6 [−69.8, −20.6] | −7.0 [−18.7, 1.1] |
| 10-19 | 103 | similar-meal-v1 | 0.69 | 79.6 | 0.85 | −16.3 [−30.1, −6.1] | 1.5 [−9.7, 11.4] |
| 10-19 | 103 | individual-ridge-v1 | 0.96 | 83.1 | 0.88 | −4.4 [−17.2, 4.4] | −0.0 [−12.0, 10.7] |
| 10-19 | 103 | individual-bayes-v1 | 0.96 | 75.4 | 0.86 | −12.0 [−25.2, −1.4] | −7.7 [−19.0, 1.4] |
| 10-19 | 103 | sequential-kalman-v1 | 0.96 | 84.5 | 0.84 | −2.9 [−15.2, 5.8] | 1.4 [−11.1, 12.8] |
| 10-19 | 103 | individual-auto-v1 | 0.96 | 79.4 | 0.87 | −8.0 [−20.4, 2.3] | −3.7 [−15.0, 6.2] |
| 20-39 | 32 | individual-mean-v1 | 1.00 | 100.8 | 0.91 | — | 0.7 [−16.4, 19.6] |
| 20-39 | 32 | similar-meal-v1 | 0.66 | 84.6 | 0.9 | −13.9 [−47.4, 24.3] | −17.3 [−65.2, 39.2] |
| 20-39 | 32 | individual-ridge-v1 | 0.97 | 76.6 | 0.94 | −24.9 [−60.3, 1.9] | −25.4 [−73.8, 15.1] |
| 20-39 | 32 | individual-bayes-v1 | 0.97 | 67.9 | 0.94 | −33.7 [−79.8, 1.3] | −34.2 [−91.5, 12.6] |
| 20-39 | 32 | sequential-kalman-v1 | 0.97 | 83.5 | 0.97 | −18.0 [−65.5, 15.7] | −18.5 [−76.7, 31.1] |
| 20-39 | 32 | individual-auto-v1 | 0.97 | 81.9 | 0.9 | −19.6 [−61.6, 12.8] | −20.1 [−76.9, 27.5] |

**BUT** (58 people, 1116 meals; licence CC-BY-4.0)

| History | Meals | Method | Answered | MAE | Cov90 | Δ own mean [95% CI] | Δ population [95% CI] |
|---|---|---|---|---|---|---|---|
| 3-4 | 115 | individual-mean-v1 | 1.00 | 64.5 | 0.89 | — | 15.2 [5.8, 24.6] |
| 3-4 | 115 | similar-meal-v1 | 0.52 | 60.3 | 0.8 | −3.5 [−13.5, 6.1] | 13.1 [−2.5, 29.8] |
| 3-4 | 115 | individual-auto-v1 | 0.83 | 62.8 | 0.89 | 0.0 [0.0, 0.0] | 12.6 [1.5, 22.9] |
| 5-9 | 266 | individual-mean-v1 | 1.00 | 68.4 | 0.9 | — | 14.5 [7.4, 21.4] |
| 5-9 | 266 | repeated-meal-v1 | 0.06 | 71.2 | 0.82 | 14.8 [−18.1, 67.1] | 30.3 [−9.7, 95.5] |
| 5-9 | 266 | similar-meal-v1 | 0.73 | 65.9 | 0.87 | −0.9 [−6.4, 4.7] | 14.9 [7.9, 23.4] |
| 5-9 | 266 | individual-bayes-v1 | 0.91 | 58.7 | 0.91 | −9.2 [−14.3, −5.1] | 6.2 [0.5, 13.1] |
| 5-9 | 266 | sequential-kalman-v1 | 0.91 | 60.0 | 0.95 | −7.9 [−12.4, −3.8] | 7.5 [1.0, 13.9] |
| 5-9 | 266 | individual-auto-v1 | 0.91 | 67.5 | 0.91 | −0.4 [−1.4, 0.4] | 15.0 [8.6, 21.2] |
| 10-19 | 405 | individual-mean-v1 | 1.00 | 62.3 | 0.92 | — | 9.1 [4.5, 14.3] |
| 10-19 | 405 | repeated-meal-v1 | 0.13 | 53.5 | 0.81 | −1.2 [−14.0, 11.5] | 5.1 [−12.6, 21.8] |
| 10-19 | 405 | similar-meal-v1 | 0.85 | 60.1 | 0.86 | −1.8 [−8.8, 5.4] | 8.5 [1.1, 18.3] |
| 10-19 | 405 | individual-ridge-v1 | 0.98 | 59.0 | 0.91 | −2.6 [−7.0, 1.7] | 5.8 [0.2, 11.8] |
| 10-19 | 405 | individual-bayes-v1 | 0.98 | 53.3 | 0.9 | −8.3 [−13.3, −3.3] | 0.1 [−4.7, 5.9] |
| 10-19 | 405 | sequential-kalman-v1 | 0.98 | 58.9 | 0.94 | −2.7 [−8.6, 3.0] | 5.6 [−1.2, 13.2] |
| 10-19 | 405 | individual-auto-v1 | 0.98 | 55.6 | 0.91 | −6.0 [−10.9, −0.9] | 2.4 [−3.0, 8.4] |
| 20-39 | 105 | individual-mean-v1 | 1.00 | 62.5 | 0.92 | — | 10.4 [−0.5, 25.3] |
| 20-39 | 105 | similar-meal-v1 | 0.87 | 59.5 | 0.8 | −2.1 [−9.6, 6.2] | 4.9 [−6.9, 24.4] |
| 20-39 | 105 | individual-ridge-v1 | 0.99 | 55.2 | 0.85 | −7.5 [−18.9, −0.9] | 3.2 [−5.2, 13.6] |
| 20-39 | 105 | individual-bayes-v1 | 0.99 | 53.3 | 0.85 | −9.4 [−21.6, −2.8] | 1.3 [−7.5, 12.3] |
| 20-39 | 105 | sequential-kalman-v1 | 0.99 | 57.3 | 0.91 | −5.4 [−10.8, 1.9] | 5.2 [−8.1, 23.9] |
| 20-39 | 105 | individual-auto-v1 | 0.99 | 50.9 | 0.88 | −11.8 [−18.6, −7.2] | −1.1 [−12.6, 12.4] |

**CGMacros* (research-only)** (45 people, 1229 meals; licence CC-BY-NC-SA-4.0)

| History | Meals | Method | Answered | MAE | Cov90 | Δ own mean [95% CI] | Δ population [95% CI] |
|---|---|---|---|---|---|---|---|
| 3-4 | 90 | individual-mean-v1 | 1.00 | 147.7 | 0.84 | — | 30.4 [−2.1, 64.3] |
| 3-4 | 90 | individual-auto-v1 | 0.83 | 145.5 | 0.84 | 0.0 [0.0, 0.0] | 19.5 [−14.4, 56.0] |
| 5-9 | 225 | individual-mean-v1 | 1.00 | 150.8 | 0.9 | — | 18.8 [−3.3, 43.0] |
| 5-9 | 225 | similar-meal-v1 | 0.15 | 155.6 | 0.85 | 9.3 [−24.0, 41.9] | 27.4 [−16.2, 72.1] |
| 5-9 | 225 | individual-bayes-v1 | 0.92 | 148.2 | 0.81 | −2.3 [−32.0, 31.9] | 12.3 [−19.6, 48.0] |
| 5-9 | 225 | sequential-kalman-v1 | 0.92 | 137.6 | 0.87 | −13.0 [−22.3, −2.6] | 1.6 [−16.5, 21.8] |
| 5-9 | 225 | individual-auto-v1 | 0.92 | 150.5 | 0.9 | 0.0 [0.0, 0.0] | 14.6 [−7.6, 36.4] |
| 10-19 | 442 | individual-mean-v1 | 1.00 | 119.1 | 0.95 | — | 0.4 [−14.6, 15.6] |
| 10-19 | 442 | repeated-meal-v1 | 0.18 | 109.2 | 0.92 | −32.7 [−75.6, 3.9] | −62.3 [−97.0, −33.8] |
| 10-19 | 442 | similar-meal-v1 | 0.41 | 113.2 | 0.93 | −3.1 [−21.1, 14.3] | −12.0 [−32.2, 7.8] |
| 10-19 | 442 | individual-ridge-v1 | 0.99 | 113.4 | 0.95 | −6.1 [−11.1, −1.4] | −5.5 [−19.6, 9.2] |
| 10-19 | 442 | individual-bayes-v1 | 0.99 | 94.4 | 0.88 | −25.1 [−36.6, −15.5] | −24.6 [−35.5, −13.2] |
| 10-19 | 442 | sequential-kalman-v1 | 0.99 | 111.9 | 0.95 | −7.6 [−13.5, −1.5] | −7.1 [−20.2, 7.3] |
| 10-19 | 442 | individual-auto-v1 | 0.99 | 107.8 | 0.91 | −11.7 [−21.6, −2.3] | −11.2 [−25.0, 2.0] |
| 20-39 | 337 | individual-mean-v1 | 1.00 | 113.9 | 0.96 | — | −7.0 [−20.8, 7.4] |
| 20-39 | 337 | repeated-meal-v1 | 0.32 | 111.1 | 0.79 | 0.4 [−21.3, 22.5] | −37.6 [−62.7, −12.5] |
| 20-39 | 337 | similar-meal-v1 | 0.57 | 121.0 | 0.91 | 9.9 [−2.6, 23.4] | −10.7 [−27.9, 5.5] |
| 20-39 | 337 | individual-ridge-v1 | 0.99 | 97.9 | 0.93 | −16.0 [−28.6, −6.3] | −22.4 [−35.2, −10.0] |
| 20-39 | 337 | individual-bayes-v1 | 0.99 | 97.4 | 0.89 | −16.4 [−28.7, −6.5] | −22.8 [−35.2, −11.3] |
| 20-39 | 337 | sequential-kalman-v1 | 0.99 | 110.6 | 0.95 | −3.3 [−9.5, 2.0] | −9.6 [−24.4, 5.0] |
| 20-39 | 337 | individual-auto-v1 | 0.99 | 99.2 | 0.9 | −14.7 [−24.8, −5.5] | −21.0 [−34.3, −9.4] |

\* CGMacros: research-only (CC BY-NC-SA 4.0). Methods that abstained on every meal in a bin are omitted.

k = 40 and 60, and the 40+ history bins, cannot be evaluated: only 2 BUT participants and no Duke or CGMacros participants have enough meals.

### 4.3 Design A: fixed test set (last 30% of each person's meals)

Each learner is trained on the first k scorable meals. "External prior" is the random-slopes posterior personalised with a prior fitted on the **other** dataset(s), using commercial sources only: Duke→BUT, BUT→Duke, Duke+BUT→CGMacros.

| Dataset | k | People | Own mean | Bayes (Δ own mean [95% CI]) | Auto (Δ) | External prior (Δ; cov90) |
|---|---|---|---|---|---|---|
| Duke | 5 | 12 | 94.5 | 81.2 (−8.1 [−18.7, 2.9]) | 89.3 (0.0) | −13.5 [−31.2, 4.0]; 1.00 |
| Duke | 10 | 11 | 84.2 | 67.8 (−17.1 [−36.2, −3.7]) | 66.7 (−18.1 [−41.6, 1.8]) | −7.9 [−20.1, 5.9]; 1.00 |
| BUT | 5 | 54 | 69.8 | 66.3 (−1.9 [−7.5, 4.8]) | 68.2 (0.0) | −8.0 [−18.6, −1.2]; 0.89 |
| BUT | 10 | 46 | 63.8 | 59.7 (−2.8 [−9.0, 3.3]) | 61.2 (−1.3 [−8.3, 6.5]) | −2.0 [−8.4, 4.0]; 0.89 |
| CGMacros* | 5 | 45 | 119.7 | 135.3 (+12.4 [−7.2, 34.2]) | 122.9 (0.0) | +14.1 [−1.7, 29.5]; 0.61 |
| CGMacros* | 10 | 44 | 118.3 | 106.7 (−12.6 [−24.7, −0.5]) | 111.3 (−8.0 [−15.7, −2.1]) | +7.6 [−5.8, 21.3]; 0.64 |
| CGMacros* | 20 | 20 | 107.5 | 93.0 (−15.2 [−34.3, 0.7]) | 95.4 (−12.8 [−33.8, 5.3]) | +1.4 [−6.5, 10.0]; 0.72 |

k = 20 for Duke (1 person) and BUT (3 people), and k = 40 or 60 in every dataset, are not evaluable.

The external prior's answered subset differs from the other methods', so its Δ is paired on its own subset. Its coverage is too high on Duke (1.00, intervals too wide) and too low on CGMacros (0.61–0.72): it does not transfer calibrated uncertainty.

### 4.4 Minimum data and failure conditions

**First history bin in which a method's mean Δ vs own mean is negative with a CI excluding 0:**

| Method | Duke | BUT | CGMacros |
|---|---|---|---|
| individual-bayes-v1 | 10–19 | 5–9 | 10–19 |
| sequential-kalman-v1 | not reached | 5–9 | 5–9 |
| individual-auto-v1 | not reached | 10–19 | 10–19 |
| individual-ridge-v1 | not reached | 20–39 | 10–19 |
| repeated-meal-v1 | 10–19 (answers 24%) | not reached | not reached |
| similar-meal-v1 | 10–19 | not reached | not reached |

**Per-person benefit of Bayes over own mean** (predictions with at least 10 history meals):

| Dataset | People | Fraction helped | Median gain |
|---|---|---|---|
| Duke | 10 | 0.80 | −9.5 |
| BUT | 44 | 0.77 | −6.7 |
| CGMacros | 44 | 0.82 | −13.4 |

Gain was larger (more negative) for people with:
- a larger response SD (ρ −0.33 / −0.33 / −0.46);
- in Duke and BUT, a stronger carbohydrate–response coupling (ρ −0.66 / −0.34; CGMacros −0.02).

Gain was unrelated to the fraction of low-confidence timestamps (ρ −0.05 to 0.14).

**Failure conditions.** Individual regression does not help, and the auto learner stays with the mean, when:
- the person's responses vary little;
- the responses are not driven by logged carbohydrate;
- the proposed meal is outside the person's measured range (the learner abstains).

**Abstention counts (BUT, all predictions):**
- Bayes: 231 for fewer than 5 responses, 34 for out of range.
- Repeated-meal: 969 for a meal not measured before.

**Interval calibration.** Coverage of the nominal 90% intervals was mostly 0.78–0.97. Bayes ranged 0.81–0.94 and Kalman 0.84–0.97. Similar-meal and repeated-meal were sometimes lower (down to 0.78–0.79). On low-noise synthetic data the Bayes intervals are conservative (coverage about 0.99, unit test), because σ² has a wide prior.

**Prior sensitivity** (all prior SDs scaled by ×0.5 / ×1 / ×2):

| Dataset | MAE | Cov90 |
|---|---|---|
| Duke | 70.0 / 68.8 / 70.6 | 0.88 / 0.90 / 0.88 |
| BUT | 53.5 / 54.6 / 56.7 | 0.91 / 0.90 / 0.89 |
| CGMacros | 103.9 / 106.8 / 112.9 | 0.89 / 0.87 / 0.85 |

Conclusions are robust to the prior scale.

### 4.5 Interpretation

- A person's own data **can** support experimental individual estimates after roughly 10 scorable meals, matching or beating a within-dataset population model and never needing external training data. The gains are modest: about 8–25 iAUC units on mean errors of 53–120.
- Repeated-meal memory is accurate when it answers but rarely answers in free-living data: 5–32% of meals. Structured repeats in the calibration protocol (§6) are designed to raise this.
- The population model still beats the person's own mean when history is small (BUT 3–9 meals: own mean +14.5 to +15.2 worse). Individual-only learning is therefore not a reason to discard a validated prior; none is available for commercial use.

## 5. Data quality (`app/glucose/quality.py`, `quality-v1`)

### 5.1 Implemented

- **Timestamp confidence:** high, medium, low or unverifiable, based on rise onset relative to the logged time (expected 0–35 min). It is descriptive only, and any suggested offset is for review.
- **Contamination flags:**
  - another meal within 2 hours after;
  - a previous meal within 2 hours before;
  - a signal gap over 20 minutes;
  - hypoglycaemia in the window;
  - a suspected compression artefact;
  - an unstable pre-meal trend;
  - physical activity in the window;
  - the first sensor day.
- **Sensor metadata:** model, sampling interval, warm-up, provider mapping.
- **Measurement-quality policy:** `usable_for_learning` (configurable, with blocking flags).
- **Repeated-meal reproducibility:** ICC, CV, and reproducible at CV ≤ 35%.

### 5.2 Effect of filtering on learning: a failed hypothesis

The hypothesis was that excluding low timestamp-confidence, compression-artefact and signal-gap meals from the history would improve predictions. It did not:

| Dataset | Unfiltered | Filtered |
|---|---|---|
| BUT, Bayes 10–19 | −8.3 [−13.3, −3.3] | −4.5 [−13.1, 6.1] |

Filtering removes roughly a third or more of the history (low-confidence meals alone are 31–38%), and the loss of data appears to outweigh the gain in label quality. Errors on *low-confidence target meals* were not systematically higher for Bayes (BUT 60.0 vs 56.6 on high; CGMacros 103.2 vs 112.7).

The API default is therefore `exclude_low_timestamp_confidence = false`. The strict policy is available as an option (`GET /precision/patients/{id}/response-quality?exclude_low_timestamp_confidence=true`; calibration input field).

### 5.3 Effect of filtering on reproducibility: supported

| Dataset | All repeated meals | Excluding low confidence |
|---|---|---|
| Duke | ICC 0.55, median CV 42%, 36% reproducible | ICC 0.53, CV 29%, 56% reproducible |
| BUT | ICC 0.34, CV 43%, within-SD 66 | ICC 0.46, CV 37%, within-SD 46 |
| CGMacros* | ICC 0.76, CV 32%, 55% reproducible | ICC 0.78, CV 26%, 64% reproducible |

Timestamp confidence is therefore useful for *assessing* measured responses, such as deciding whether a repeated meal is reproducible, even though it does not help regression.

## 6. Calibration protocol (`ml/individual/protocol.py`, `calibration-protocol-v1`)

The protocol is configurable through `POST /api/v1/precision/calibration-protocols/design`, which is clinician-only.

**Default design:**
- 14 days, the first a warm-up day;
- a 50 g carbohydrate reference meal twice;
- three carbohydrate contrasts (15 / 45 / 75 g) and one mixed-macronutrient contrast;
- habitual logging with a meal-spacing instruction;
- at most one structured meal per day.

**Expected information.** These figures are computed from **assumed** scorable fractions, not measured: 0.85 for structured meals, 0.45 for habitual meals with spacing, 0.30 for habitual meals without. They must be replaced with pilot data.

| Design | Median scorable responses | Carb-slope posterior SD |
|---|---|---|
| Habitual logging only | 12 | 37.4 |
| Habitual with spacing | 17 | 30.8 |
| Default | 23 | 28.3 |
| Intensive | 26 | 26.1 |

The default reaches the ≥10-response region in which individual learning helped in §4, with one structured meal per day. The intensive design adds little information for its extra burden.

A lower-burden `recommended` preset (7 logging days, 3 low-fat reference repeats, independent timestamps) was added later; see §15.

## 7. Commercial experimental prior (`population-prior-duke-but-v1`)

**Training:**
- Duke + BUT, pooled and not linked: 1,384 meals from 72 people.
- Model `random-slopes-eb-v1`.
- The manifest holds licences, attributions, source checksums, the excluded datasets (CGMacros, Shanghai) and validation.

**Leave-one-dataset-out validation:**

| Direction | MAE | Oracle | R² | WP ρ | Out of distribution |
|---|---|---|---|---|---|
| duke→but | 64.3 | 61.7 | −0.06 | 0.40 | 1.6% |
| but→duke | 74.4 | 85.7 | 0.09 | 0.48 | 77% (BUT lacks fibre) |

**Verdict:** weak. Its status is `allowed_uses: ["research"]` and `clinical_use: false`.

**Installation:**
- Installing is a manual step: `build_commercial_prior.py --install`, which refuses to overwrite an existing prior without `--force`.
- Without an installed prior, the platform's population pathways keep abstaining as before. The individual-only pathway needs no prior.
- In staging and production, `_population_state` refuses any prior with an NC licence or a non-commercial source.

## 8. Ledger of negative and failed results (this phase)

1. No commercially usable population prior transfers better than about the target mean (§3.4, §7).
2. Domain adaptation (importance weighting, standardisation, log target, harmonised target) gave no consistent gain (§3.4).
3. Few-shot affine recalibration hurt but→duke (§3.4).
4. The cross-sensor log-linear calibration made errors worse (§3.5).
5. Timestamp-quality filtering of the learning history did not improve prediction (§5.2).
6. Repeated-meal memory rarely answers in free-living data (§4.2).
7. The external prior's intervals were miscalibrated on CGMacros and Duke (§4.3).
8. Design A at k = 5 showed no Bayes gain on BUT or CGMacros; gains appear from about 10 meals (§4.3).
9. Shanghai cannot be used (no licence). The only additional commercial dataset found is Hall 2018, a small standardized-meal set (§2, §10).
10. quality-v1 rates 32% of correctly timed standardized meals as low timestamp confidence (§10.2).
11. Standardized meals are poorly reproducible within a person (median CV 44%), and one-replicate personal ranking did not beat the population ranking (§10.3–10.4).
12. The commercial prior has Spearman 0.00 on Hall 2018 (§10.6).
13. quality-v2 removed false alarms on timed meals but lost the late-logging signal in BUT; neither timestamp rule set dominates (§13).
14. The minimum useful calibration could not be established beyond 7 days or 40 responses, and not at all prospectively (§14.2).
15. The lower-burden recommended protocol gives less expected model information than the default (carbohydrate-slope SD 35.8 vs 28.3); it trades information for burden and timestamp quality (§15).

## 9. Limitations

- These are retrospective free-living datasets with meal-time uncertainty, and the sample sizes are small: Duke 14 people.
- Learning curves beyond 40 meals cannot be evaluated.
- "Same meal" keys are approximations: normalised food names, or identical macronutrients in CGMacros.
- The calibration protocol's information estimates use assumed scorable fractions.
- None of this shows clinical benefit. The prospective protocol (`documentation/prospective-validation-protocol.md`) is a draft that requires ethics, regulatory and registry approvals before use.

## 10. Standardized meals: Hall et al. 2018 (added 2026-12-03, second session)

Source: `research/metabolic-intelligence/reports/standardized-meals.json` (`scripts/standardized_meal_evaluate.py`, under 1 s). Hall 2018 is CC BY 4.0 and therefore commercially usable. Thirty adults (20 without diabetes, 7 with prediabetes, 3 with diabetes; Dexcom G4, 5-minute sampling) each ate three standardized breakfasts twice: bread with peanut butter (51 g carbohydrate, 20 g fat, 12 g fibre), an energy bar (48 g, 18 g fat) and cereal with milk and raisins (54 g, 2.5 g fat). Meal starts were set by the study. Hall was not used to fit anything; this is an independent check.

### 10.1 Scorable fraction of structured meals

150 of 176 meals (85%) were scorable under v1. The others had insufficient CGM coverage (22) or data (4). This is the first measured value for the calibration protocol's structured-meal assumption (0.85), and it agrees. Habitual-meal fractions remain assumptions for meals logged *with* a spacing instruction. Without one, free-living data give 26% (BUT), 38% (Duke) and 72% (CGMacros), around the assumed 0.30.

### 10.2 Timestamp confidence on correctly timed meals: a specificity problem

On meals whose start was recorded by the study, quality-v1 rated 66.5% high, 1.1% medium and **32.4% low**. The median onset of the rise was 5 min (IQR 0–20). The "low" ratings break down as follows:

| Reason | Meals |
|---|---|
| No glucose rise after a carbohydrate meal | 29 |
| Glucose rose before the recorded start | 21 |
| Rise more than 50 min after the start | 7 |

Most "low" ratings therefore reflect physiology (flat responses, pre-meal drift) or the 5-minute sampling grid, not wrong timing. "Low timestamp confidence" must not be read as "wrong time". This also explains why excluding such meals did not help learning (§5.2). On these standardized meals, excluding them also **lowered** the ICC (0.70 → 0.53), because it removes flat responders and so reduces between-person spread. It still lowered the CV (44% → 33%).

No rule change was made: thresholds were fixed before evaluation and are not retuned on evaluation data. The finding is recorded as a limitation of quality-v1 (see NEXT_STEPS).

### 10.3 Reproducibility of standardized meals

| | Groups (person × meal) | ICC | Median CV | Reproducible (CV ≤ 35%) | Within-person SD |
|---|---|---|---|---|---|
| All three meals | 60 | 0.70 | 44% | 43% | 73.0 |
| Cereal, milk, raisins | 20 | 0.84 | 34% | 55% | 68.8 |
| Bread + peanut butter | 21 | 0.35 | 52% | 33% | 55.5 |
| Energy bar | 19 | 0.33 | 52% | 42% | 91.9 |

Even fully standardized, fasted breakfasts vary by about 44% (median CV) within a person. Only the low-fat, high-sugar cereal meal separated people reliably (ICC 0.84). Implications for the calibration protocol:

- The **reference meal should be low in fat and fibre and high in carbohydrate**, as in the protocol's 50 g reference.
- **Two repeats** of a mixed meal do not establish a reliable personal response.

### 10.4 Personal meal ranking from one replicate: not better than population knowledge

Ten people had all six meals scorable. The population order of responses, lowest to highest, was peanut butter < bar < cereal.

| Agreement with replicate 2 | Personal (replicate 1) | Population order | Difference [95% CI] | Chance |
|---|---|---|---|---|
| Lowest-response meal | 0.60 | 0.60 | [−0.5, 0.5] | 0.33 |
| Highest-response meal | 0.50 | 0.30 | [−0.1, 0.6] | 0.33 |
| Pairwise order | 0.67 | 0.63 | [−0.23, 0.30] | 0.50 |

The median Kendall τ between replicates was 0.33. With one measurement per meal, a personal ranking was not shown to beat the population ranking (n = 10, wide intervals). This argues against ranking meals for a client from single measurements. It is consistent with the platform rule that prospective comparison never ranks meals.

### 10.5 Predicting the second replicate

76 second-replicate meals from 29 people were predicted, each from that person's earlier meals only:

| Method | Answered | MAE | Interval coverage | Δ own mean [95% CI] | Δ population meal mean [95% CI] |
|---|---|---|---|---|---|
| Population mean of the same meal (others, leave-one-person-out) | 1.00 | 84.1 | 0.88 | +16.7 [0.5, 38.0] | — |
| `individual-mean-v1` | 0.57 | 72.2 | 0.86 | — | −16.7 [−38.0, −0.5] |
| `repeated-meal-v1` (one earlier replicate) | 0.50 | 83.1 | 0.82 | +5.1 [−14.2, 23.5] | −6.2 [−27.9, 14.4] |
| `similar-meal-v1` | 0.55 | 74.8 | 0.81 | +1.3 [−15.6, 18.2] | −14.6 [−35.7, 8.9] |
| `individual-bayes-v1` | 0.09 (n = 7) | 65.7 | 1.00 | +9.4 [−8.8, 31.1] | +13.7 [−10.9, 35.8] |
| Commercial prior, population only | 0.67 | 97.2 | n/a | +17.9 [−12.7, 46.1] | −0.8 [−16.0, 15.4] |

`individual-auto-v1` equals the own mean here, and ridge never answered.

Findings:

- The person's own average level predicted their next standardized meal better than knowing which meal it was. Person-level differences dominate meal-level differences in these data.
- A single earlier measurement of the *same* meal was no better than the own mean, consistent with the within-person CV of about 44%.
- The regression learners rarely answer with at most five earlier meals, which is by design.

### 10.6 Third independent external validation of `population-prior-duke-but-v1`

On all 150 scorable Hall meals:

| Measure | Value |
|---|---|
| MAE | 91.2 (Hall mean-oracle 93.0) |
| R² | −0.11 |
| Spearman across meals | 0.00 |
| Median within-person Spearman | 0.26 |
| Out of distribution | 34% |
| Mean prediction vs observed | 112.8 vs 138.2 |

The prior has no predictive value on standardized meals in a population that includes prediabetes and diabetes. This confirms the "weak" verdict in §7, and the prior stays research-only and uninstalled.

## 11. Calibration window: what short free-living logging yields (second session)

Source: `research/metabolic-intelligence/reports/calibration-window.json` (`scripts/calibration_window_evaluate.py`, about 25 s). Public recordings cover one sensor session (median about 8 days for Duke, 10 for BUT and 10 for CGMacros), so a 14-day window cannot be observed. 14-day figures below are **extrapolations** (per-day rate × 14).

### 11.1 Yield without any spacing instruction (per-person medians)

| Dataset | People | Logged eating occasions per day | Scorable per day | Scorable fraction | Scorable in first 7 days (observed) | Projected 14-day scorable (IQR) | Share projected ≥10 / ≥20 |
|---|---|---|---|---|---|---|---|
| Duke | 15 | 5.0 | 2.5 | 0.51 | 18 [11, 19.5] | 35 [21, 39] | 0.93 / 0.73 |
| BUT | 58 | 6.5 | 1.8 | 0.30 | 12 [8, 15] | 25 [20, 29] | 0.91 / 0.72 |
| CGMacros* | 45 | 3.8 | 2.7 | 0.76 | 21 [18, 21] | 38 [34, 42] | 1.00 / 0.98 |

These per-person medians differ from the pooled fractions in §2 (Duke 38%, BUT 26%) because people log different amounts. Study participants logged every eating occasion. The protocol asks for main meals (3 per day), so its lower expected counts are an instruction-dependent design choice, not a contradiction. `calibration-protocol-v1` now returns `assumptions.basis`, which marks each input as measured, a measured range, assumed, or instruction-dependent.

### 11.2 Calibration length (history = first L days; test = the same meals from day 7 on, no updating)

| Dataset | L (days) | People | Median history meals | Bayes Δ own mean [95% CI] | Kalman Δ | Auto Δ | Population dataset mean Δ |
|---|---|---|---|---|---|---|---|
| BUT | 3 | 51 | 5 | −1.1 [−7.0, 5.4] (answers 55%) | +0.4 [−5.2, 6.9] | +1.1 [−0.2, 4.0] | −3.8 [−9.6, 0.5] |
| BUT | 5 | 51 | 9 | **−5.6 [−9.9, −1.6]** | −2.4 [−6.3, 2.5] | −2.7 [−5.5, 0.3] | −2.7 [−6.4, 0.2] |
| BUT | 7 | 51 | 12 | **−8.3 [−13.0, −4.3]** | **−5.9 [−10.3, −1.8]** | **−5.3 [−9.5, −0.9]** | −2.2 [−5.6, 0.9] |
| CGMacros* | 3 | 44 | 9 | −11.5 [−24.8, 2.3] | −5.2 [−11.0, 0.3] | −0.5 [−3.3, 2.5] | +11.8 [1.3, 23.4] |
| CGMacros* | 5 | 44 | 15 | **−12.7 [−23.7, −2.0]** | −1.4 [−6.6, 3.8] | −8.7 [−20.7, 1.1] | +16.6 [7.4, 27.4] |
| CGMacros* | 7 | 44 | 21 | **−15.1 [−24.8, −5.2]** | −4.6 [−10.6, 0.9] | **−13.7 [−24.0, −3.1]** | +17.1 [7.7, 27.4] |

On BUT at L = 7: Bayes MAE 53.2 vs own mean 62.1; coverage 0.91.

Duke has only 4 people with three or more scorable meals after day 7 (25 test meals), so its estimates are reported in the JSON but not interpreted.

\* CGMacros: research-only.

**Interpretation:**

- With free-living logging alone, about 5 days are needed before the individual Bayesian learner helps, and the gain grows to 7 days. With 3 days it does not help.
- On BUT, a constant population mean is about as good as the own mean, so at 3 days neither individual nor population information is useful.
- These results support keeping the habitual-logging component and a calibration of at least one week. They do not establish that 14 days are better than 7: that comparison cannot be made in public data and is an objective of the pilot.

## 12. Pre-specified prospective analysis: dry run (second session)

Code: `ml/individual/prospective_analysis.py` (`prospective-sap-v0.1`). Endpoint: `GET /precision/patients/{id}/prospective-evaluation?split_at=…` (research consent plus clinical/research role). Dry run: `scripts/prospective_sap_dry_run.py` → `reports/prospective-sap-dry-run.json`, about 150 s. The code implements protocol §6 Primary 2 exactly: sequential prediction of test meals, a per-participant mean difference against the own mean, an exact one-sided sign test, a participant-bootstrap CI, coverage and abstention.

**Exact power** (reproduces the protocol table):

| Participants | Critical value | p = 0.78 | p = 0.70 | p = 0.65 |
|---|---|---|---|---|
| 30 | 20 | 0.95 | 0.73 | 0.51 |
| 45 | 29 | 0.99 | 0.84 | 0.60 |

**Retrospective replay on BUT** (CC BY 4.0). History is days 0–6 and test meals are from day 7 on; the exact analysis code was used.

| Measure | Value |
|---|---|
| Evaluable participants | 54 of 56 |
| Benefited | 42 (0.78; Wilson 95% [0.65, 0.87]) |
| Sign test | p = 2.6 × 10⁻⁵ |
| Mean difference | −10.1 [−14.6, −5.5] |
| Coverage | 0.88 |
| Abstention | 8% |
| Paired test meals per person | median 6 (IQR 5–8) |

Both decision-rule-1 statistical criteria are met in this replay. It is retrospective and not a prospective result.

**Synthetic operating characteristics** (synthetic participants only; level ~ N(70, 30), residual SD 55, 12–25 history meals):

| Scenario | Carbohydrate slope (per 50 g) | Test meals | n | Rejection rate | Median share benefiting |
|---|---|---|---|---|---|
| Null | 0 | 6 | 30 / 45 | 0.00 / 0.00 | 0.33 |
| Effect | 30 | 6 | 30 / 45 | 0.02 / 0.01 | 0.47 / 0.44 |
| Effect | 30 | 12 | 30 | 0.01 | 0.43 |
| Effect | 60 | 6 / 12 | 30 | 0.29 / 0.41 | 0.60 / 0.63 |
| Effect | 90 | 6 / 12 | 30 | 0.80 / 0.99 | 0.73 / 0.80 |

**Interpretation:**

- The analysis is conservative under the null: the Bayesian learner is slightly worse than the mean when responses do not depend on the meal, so false rejections did not occur.
- Power depends almost entirely on how strongly responses depend on logged meal content in the trial population. The protocol's power claim (p ≈ 0.78) is supported by BUT but would fail for weaker individual effects.
- Doubling the number of test meals helps when the effect is moderate to large.
- Recommendation to reviewers: specify **at least 12 scorable test meals** in weeks 11–12, including carbohydrate-varying structured meals, and treat the BUT-based power figure as optimistic.

## 13. quality-v2 timestamp confidence: an opt-in alternative, not a replacement (third session)

Source: `research/metabolic-intelligence/reports/quality-v2.json` (`scripts/quality_v2_evaluate.py`, about 25 s).

**Rules.** quality-v2 changes two quality-v1 rules. Both were motivated by §10.2, so Hall 2018 is the **development** set here and its result is in-sample:

1. A flat response (no clear rise) is rated *unverifiable*, with `response_shape: flat`, instead of *low*. The absence of a rise carries no evidence about timing.
2. "Rose before the logged time" requires the 0.5 mmol/L threshold crossing, not the walked-back onset, to precede the logged time by more than 5 min.

**Test.** On the free-living datasets the true meal time is unknown. A useful timing flag should therefore mark repeated meals whose responses disagree. Pairs in which either meal is rated low are compared with unflagged pairs by absolute and relative difference, with a participant-bootstrap 95% CI for the ratio. Relative difference is inflated for flat (small) responses, so the absolute difference is the primary metric.

| Dataset (role) | Version | Scorable meals rated low | Flagged pairs | Absolute-difference ratio, flagged/unflagged [95% CI] | Relative-difference ratio |
|---|---|---|---|---|---|
| Hall (development, correctly timed) | v1 | 30% | 27 / 60 | 1.01 [0.61, 1.63] | 1.61 [1.17, 2.29] |
| Hall (development, correctly timed) | v2 | 4.7% | 6 / 60 | 1.02 [0.25, 2.40] | 1.59 [0.87, 2.49] |
| Duke (test) | v1 | 38% | 27 / 74 | 1.35 [0.55, 2.02] | 1.08 [0.57, 2.55] |
| Duke (test) | v2 | 9% | 8 / 74 | 1.13 [0.50, 1.81] | 0.77 [0.44, 1.27] |
| BUT (test; logged after eating) | v1 | 38% | 74 / 146 | **1.95 [1.43, 2.66]** | 1.54 [1.10, 2.17] |
| BUT (test; logged after eating) | v2 | 14% | 23 / 146 | 1.35 [0.75, 2.32] | 1.09 [0.57, 1.66] |
| CGMacros* (test) | v1 | 31% | 69 / 201 | 1.06 [0.70, 1.53] | 1.73 [1.35, 2.18] |
| CGMacros* (test) | v2 | 14% | 26 / 201 | 0.82 [0.51, 1.23] | 1.52 [1.17, 2.05] |

**Findings:**

- **Hall:** v1's low ratings on correctly timed meals carry no information about absolute disagreement (ratio 1.01): they are false alarms. v2 removes most of them (30% → 4.7%), but this is in-sample.
- **BUT,** where meals were logged after eating so timing errors are real: v1's low ratings do mark discordant repeated meals (1.95 [1.43, 2.66]). v2 loses most of this signal.
  - A unit test pins the mechanism. When a meal is logged 25 min late, the pre-meal baseline already contains the rise, the crossing falls at −5 min, and v2 rates the meal high while v1 rates it low.
- **Duke and CGMacros:** neither version discriminates on the absolute metric.
- **Reproducibility after excluding low-rated meals:** v2 keeps more meals but improves CV less. For example, BUT median CV is 37% with v1 exclusion and 48% with v2 exclusion, against 43% with no exclusion.

**Decision:**

- quality-v1 stays the default everywhere, and learning is unchanged.
- v2 is available on request (`GET /precision/patients/{id}/response-quality?quality_version=quality-v2`) for reviewers who need fewer false alarms on supervised, correctly timed meals such as calibration challenges.
- v1 output gains a backward-compatible `response_shape` field (`flat` or `rise`), and the report notice says that low confidence does not prove a wrong time.
- Neither version is validated as a timing detector. Prospective data with independently recorded meal times would be needed.

\* CGMacros: research-only.

## 14. How much data before individual estimates are informative (consolidated, fourth session)

This section brings together §4.4, §10, §11 and §12. It adds no new analysis. "Informative" means that, in retrospective public data, an individual-only learner predicted the person's next responses better than that person's own average. That is a statistical criterion, not a clinical one.

### 14.1 Established thresholds

| Quantity | Threshold | Evidence | Strength |
|---|---|---|---|
| Usable (scorable, quality-passing) responses | **≥ 10** | individual-bayes beat own mean from 10–19 responses in Duke, BUT and CGMacros* (§4.4) | Three datasets, retrospective |
| | 5–9 | Beat own mean in BUT only (§4.4) | One dataset |
| | < 5 | Learner abstains by design | — |
| Calibration days of free-living history | **≥ 7** | BUT: 7 days −8.3 [−13.0, −4.3]; 5 days −5.6 [−9.9, −1.6]; 3 days no gain (§11) | One dataset with long enough wear |
| Scorable fraction of logged meals | habitual 0.30–0.76; structured fasted 0.85 | §11.1 (BUT, Duke, CGMacros*), §10.1 (Hall) | Measured |
| Projected usable responses in 14 days of habitual logging | BUT 25, Duke 35, CGMacros* 38 | §11.1 | Projection from per-day yield |
| Repeated measurements of a meal needed for a personal ranking | **> 1** | One replicate ranked meals no better than population means (Hall: lowest-response meal agreement 0.60 vs 0.60) (§10.4) | One dataset, 30 people |
| Reproducible repeated meal | CV ≤ 35% over ≥ 2 repeats | Design criterion; Hall median CV 44%, only the low-fat meal reliable (ICC 0.84) (§10.3) | Criterion, not validated |

\* CGMacros: research-only.

### 14.2 What could not be established

- **Benefit beyond about 40 responses.** Too few people in public data have more.
- **14 versus 7 calibration days.** Not separable; Duke has 4 people beyond day 7, and CGMacros wear is about 10 days.
- **The effect of a meal-spacing instruction** on the scorable fraction. The 0.45 used in protocol planning is an assumption.
- **A responder profile.** Gains were larger for people with more variable, more carbohydrate-coupled responses (§4.4), but no threshold on these could be fixed in advance.
- **Prospective accuracy and any clinical benefit.** Every number here is retrospective. The dry run (§12) shows that with 6 test meals per person the planned test has low power for modest effects.
- **When the threshold is reached but nothing is gained.** People whose responses vary little or are not driven by logged carbohydrate do not benefit (§4.4 failure conditions). Their data are still informative as *observed* responses.

### 14.3 How the platform uses these numbers

`GET /api/v1/precision/patients/{id}/calibration-progress` (`calibration-progress-v1`) reports, for each patient:
- the current count against each threshold, with its basis (`empirical`, `design requirement`, `convention`);
- the remaining requirements;
- the list in §14.2 as `not_established`.

It reports `informative_for_experimental_estimates` only when ≥ 10 usable responses, ≥ 7 calibration days, a carbohydrate range ≥ 30 g and CGM coverage ≥ 70% are all present. Even then, estimates remain experimental and research-only.

## 15. Recommended 14-day calibration (fourth session)

`POST /precision/calibration-protocols/design` with `{"preset": "recommended"}`. The default design (§6) is unchanged.

**Design rationale** (inspired by the original Weizmann approach of standardized meals plus free-living logging, adapted to the public evidence above):

| Element | Recommended | Why |
|---|---|---|
| Structured meals | 6 fasted breakfasts, at most one per day | Scorable 85% of the time (§10.1) |
| Reference meal | Low fat (< 5 g), low fibre (< 3 g), 50 g carbohydrate, **3 repeats** spread over days 2, 8 and 13 | Only the low-fat standardized meal was reproducible (ICC 0.84, §10.3); 3 repeats give 2 reproducibility pairs and show drift |
| Carbohydrate contrasts | 25 g and 75 g, plus a mixed-macronutrient meal | A wide range is needed to estimate the carbohydrate slope |
| Habitual logging | **7 days** (days 1–8 including warm-up), not 14 | 7 days carried the measurable gain (§11); a gain from days 8–14 is not established, and halving logging halves the burden |
| Timestamps | Every structured meal: start confirmed in the app at the first bite **plus a photo**, independent of the meal log; the first reference repeat supervised (clinic or video call) | quality-v1 and quality-v2 both fail to verify timing (§13); independent timestamps are the only way to know |

**Expected information** (from assumed scorable fractions; replace with pilot data):

| Design | Median scorable responses (p10) | Carb-slope posterior SD | Structured meals | Habitual logging days |
|---|---|---|---|---|
| Habitual logging only | 12 (8) | 37.4 | 0 | 13 |
| Default | 23 (19) | 28.3 | 6 | 13 |
| Recommended | 15 (11) | 35.8 | 6 | 7 |
| Intensive | 26 (22) | 26.1 | 10 | 13 |

**Trade-off, stated plainly.** The recommended design gives *less* expected model information than the default (slope SD 35.8 vs 28.3), because it halves habitual logging. In exchange it:
- still reaches ≥ 10 scorable responses for 90% of simulated patients;
- adds a third reference repeat, so reproducibility is measured, not assumed;
- produces responses with independently verified meal times.

It is recommended where recording burden limits adherence. Where clients log reliably, the default extracts more information. Which is better in practice is a question for the pilot (protocol v0.2, secondary objective).

## 16. Evidence classes and planning without predictions (fourth session)

`app/precision/evidence.py` (`evidence-classes-v1`) labels every response statement:

| Class | Tier | Definition | Use |
|---|---|---|---|
| `observed_reliable` | observed | Identical meal, ≥ 2 scored repeats, CV ≤ 35% | Mode B planning by default |
| `observed_variable` | observed | Identical meal, ≥ 2 repeats, CV > 35% or undefined | Shown as a range; planning only on opt-in |
| `observed_single` | observed | One scored measurement | Shown; never used for planning (§10.4) |
| `estimated_from_own_comparable_meals` | estimated | The patient's own related meals; no model | Context only |
| `experimental_prediction` | experimental | Fitted individual model | Research only; mode C `research_draft` |
| `no_individual_evidence` | none | — | Conventional guidance |

**Changes** (additive; existing fields keep their meaning):

- **Prospective meal comparisons** add `evidence_class` (the most direct class) and `evidence_classes_present` per alternative.
- **Weekly plans** add `evidence_class` per meal and `response_evidence_by_recipe` per plan.
- **Mode B** now admits only `observed_reliable` responses by default. Before, any whole-recipe response measured at least twice was admitted. `include_variable_observed_responses: true` restores admission of variable responses.
- **Mode C** uses a reliable observed response of the identical recipe where the experimental model abstains. Before, such recipes carried no response information. Mode C plans stay non-approvable.

Mode B needs no calibration fit and no model. A tested scenario confirms that plans use reliable observed responses when no prediction is available.
