# Zeevi et al. 2015 — scientific and technical reverse-engineering report

Sources read in full in this session:
- Main article PDF (`zeevi_cell_2015.pdf`, SHA-256 `15f82c03…bfb376`, from the Weizmann author page).
- Supplemental Information `mmc1.pdf` (6 pages, SHA-256 `7e057558…5126ff4`, Elsevier CDN): Supplemental
  Experimental Procedures and Table S1.

Tags used throughout: **[PAPER]** main article, **[SUPP]** supplement, **[INFERRED]** our reading
where the text is silent, **[EXTENSION]** deliberate change.

## 1. What the researchers actually did

### 1.1 Cohorts and data [PAPER, SUPP]
- Main cohort 800, validation cohort 100, dietary-intervention cohort 26. Main cohort: 5,435 days,
  46,898 meals, 1.56 M glucose measurements (Figure 1). Ages 18–70; exclusions
  include diagnosed T1D/T2D, antibiotics within 3 months, pregnancy, IBD/celiac.
- One week of CGM (Medtronic iPro2, Enlite sensor, blinded, retrospective calibration with
  ≥ 4 fingersticks/day, Bayer Contour). 5-minute sampling (device property).
- Before the week: food-frequency, lifestyle and medical questionnaires; anthropometrics (height,
  weight, waist, hip), blood pressure and heart rate; **non-fasting** blood panel: CBC, HbA1c, ALT,
  AST, total and HDL cholesterol, TSH, Na, K, Ca, P, Cl, creatinine, CRP; one stool sample for
  16S (MiSeq) and shotgun metagenomics.
- Logging on a smartphone website: every meal with components and weights, sleep, exercise
  (duration, intensity), stress, hunger, supplements and drugs; reviewed by staff in real time.
- Standardised meals (50 g available carbohydrate): glucose ×2, white bread ×2, bread+butter ×2 (or
  bread+chocolate), fructose ×1 for some participants.

### 1.2 What "46,898 meals" means — and what was actually trained on
- 46,898 is the number of **logged meals** [PAPER]. After the six preprocessing filters the
  predictor used **15,918 meals (main) and 2,102 meals (validation)**, a median of 20 and 21 meals per
  person [SUPP]. A training row therefore represents roughly one in three logged meals.
- Standardised and free-living meals both entered the dataset; the supplement does not say whether
  standardised meals were included in the 15,918 [INFERRED: probably yes, since they pass all filters].

### 1.3 Outcome: PPGR [SUPP]
- 2-h iAUC after the logged meal time (Wolever & Jenkins 1986), in mg/dl·h.
- **Baseline = median of all glucose values in the 30 min before the meal.**
- Meals with **incomplete glucose in [−30, +120] min** were removed. The gap tolerance is not
  stated [INFERRED: we reject gaps > 15 min, i.e. ≥ 2 missing 5-min readings].
- No transformation or truncation of the target is described for the 2015 predictor. (The 2019
  Mayo study truncated iAUC to 0–80 mg/dl·h; that is not a 2015 rule.)
- Area below baseline is ignored (Wolever-Jenkins). A segment that crosses the baseline contributes
  only its triangle above it.

### 1.4 Meal preprocessing, in order [SUPP]
1. Merge meals logged < 30 min apart if the earliest has > 50 kcal; sums of components; time of
   the earliest component.
2. Remove meals logged within 90 min of other meals with > 50 kcal. [INFERRED: before *or* after,
   because the text does not restrict direction and both contaminate the window.]
3. Remove meals with a component > 1 kg unless < 20 kcal.
4. Remove meals with incomplete logging.
5. Remove meals with < 70 kcal **and** < 15 g total weight.
6. Remove meals in the first and last 12 h of the CGM connection.

Overlapping meals are therefore handled by exclusion, not by modelling.

### 1.5 Features: 137 [PAPER, SUPP]
The supplement lists the groups (the numbering skips "iii" in the original). The complete
reconstructed list, with units, status and dataset availability, is
[`feature-dictionary.csv`](feature-dictionary.csv). Summary:

| Group | Count | Status |
|---|---|---|
| i Meal content (alcohol, caffeine, carbohydrate, fibre, energy, fat, protein, sodium, sugars, water, carbohydrate:fat ratio) | 11 | stated |
| ii Daily log (time to next/last exercise and sleep; water 1 h before / 2 h after; carbohydrate 3/6/12 h prior; energy 2/3/6/12 h prior; fibre 12/24 h prior; hour) | 16 | stated |
| iv CGM-derived (iAUC and trend in the 1, 2, 4 h before the meal) | 6 | stated; estimators inferred |
| v Blood tests (13 named analytes + CBC components) | 25 | analytes stated; **CBC count of 12 inferred** |
| vi Personal (age, sex, smoking, hunger, activity, stress, defecation) | 7 | stated |
| vii Microbiome (16S phyla > 20% prevalence; 30 KEGG modules; 20 species; 10 PTRs; 3 mapping %) | 72 | 72 stated [PAPER: "The 72 PDPs of the microbiome-based features"]; **phylum count of 9 inferred** |
| **Total** | **137** | sums exactly; the two inferred counts are the only values that close the total |

Notable points:
- **BMI, waist-hip ratio and blood pressure are not in the feature list.** Figure 4G uses them as
  risk factors for correlation, not as predictors.
- **Baseline glucose is not an explicit feature**; it enters indirectly through the 1-h CGM iAUC
  and trend.
- Three features use **future information** (time to next exercise, time to next sleep, water in
  the 2 h after). They are legitimate for explaining a logged meal, but not available when a
  meal is being planned. The reconstruction drops them [EXTENSION].
- Microbiome features were **selected with the predictor itself** ("according to number of
  estimators using them in an additional predictor run on training data"). Relative abundances
  were floored at 1e-9 (PTR 0.5) and "corrected to mapping percentage".
- Identities of 22 of the 60 selected KEGG/species/PTR features can be read from Figure 4F/4G and
  the text (listed in the dictionary); the rest are unknown.

### 1.6 Algorithm [PAPER, SUPP]
| Parameter | Published value |
|---|---|
| Implementation | "code adapted from the sklearn 0.15.2 GradientBoostingRegressor class" |
| Loss | not stated [INFERRED: least squares, sklearn's default] |
| Estimators | 4,000 |
| Learning rate | 0.002 |
| Rows per estimator | 80% (stochastic GB) |
| Features per estimator | 40% |
| Max depth | unlimited |
| Min meals per leaf | 60 |
| Missing values | not stated (sklearn 0.15 trees did not accept NaN, so they must have been filled; method unknown) |

**The key technical ambiguity:** stock sklearn samples `max_features` *per split*; the paper says 40%
of features "for each estimator". The adaptation presumably implemented per-tree sampling, but the
code is unpublished. The reconstruction implements both (`ZeeviSGB` per tree; stock
`GradientBoostingRegressor` per split) and measures the difference.

### 1.7 Validation [PAPER]
- **Leave-one-person-out** on the main cohort: each person predicted by a model trained on all
  others. Pearson R over all held-out meals pooled.
- **Independent cohort** of 100 people, recruited later, predicted by the main-cohort model.
- Reported Pearson R: energy alone 0.33, carbohydrate alone 0.38, model 0.68 (main, LOPO), 0.70
  (validation). Carbohydrate counting gave 0.38 on the validation cohort as well.
- Within-person replicate agreement for standardised meals: R = 0.71–0.77 — the practical ceiling.
- No MAE, RMSE, R², calibration or within-person ranking metric was reported.

### 1.8 Dietary intervention [PAPER]
- 26 people, blinded randomised, 1 profiling week, then a "good" and a "bad" diet week each.
- **Prediction arm (12 analysed):** the predictor ranked each person's profiling-week meals "in a
  leave-one-out scheme" — the meal itself was hidden but **the person's other meals were in the
  training data**. So the intervention used *seen-person / unseen-meal* prediction, not the
  pure unseen-person setting of the R = 0.68 figure.
- Expert arm: a dietitian plus a CGM analyst picked meals from the measured profiling-week CGM.
- Prediction arm: 10 of 12 participants had significantly higher PPGRs on the "bad" diet (p < 0.05).
  Expert arm: 8 of 14 at p < 0.05 (11 of 14 at p < 0.1). The paper calls the predictor's success
  "comparable" to the expert arm. This is evidence about 1-week glucose responses in 26 people, not
  about clinical outcomes.

## 2. Four prediction settings that must not be confused

| Setting | Person's own responses in training? | Meal in training? | Zeevi 2015 |
|---|---|---|---|
| Population, unseen person | No | No | R = 0.68 (LOPO), 0.70 (new cohort) |
| Seen person, unseen meal | Yes (other meals) | No | Used for the intervention arm; accuracy not reported separately |
| Unseen food for a seen person (true novel food) | Yes | No, and no similar food | Not evaluated |
| Continuous individual adaptation | Yes, updated over time | — | Not part of the paper (our §11 extension) |

## 3. Later work relevant to reproduction (checked in this session)
- **Mendes-Soares et al. 2019, JAMA Netw Open (Mayo, n = 327, iPro2):** model retrained on 293 US +
  397 Israeli participants, 10-fold person-grouped CV, **R = 0.62**; carbohydrate 0.40, energy
  0.34; XGBoost 0.6, 72 features including microbiome; iAUC truncated to 0–80 mg/dl·h. Mayo
  reports a financial interest in DayTwo.
- **Berry et al. 2020, Nat Med (PREDICT 1, n ≈ 1,002 + 100):** for glycaemia, meal macronutrients
  explained more variance than person-specific factors including the microbiome (15.4% vs 6.0%).
- **Prior BetterHealth audit** also cites Ben-Yacov 2023, Popp 2022 and the HPP successor cohort
  (split-by-person R = 0.59, no microbiome benefit when splitting by person); those were not
  re-read in this session.

## 4. What can and cannot be reconstructed

| Item | Status |
|---|---|
| iAUC definition and meal filters | **Reproducible** (two small gaps inferred, flagged) |
| Model architecture and hyperparameters | **Reproducible** (per-tree vs per-split ambiguity measured) |
| LOPO and external validation protocol | **Reproducible** |
| The 137 features | **Partly**: 27–28 available in CGMacros; ~22–23 in Duke/BUT. No sodium, alcohol, caffeine, water, sleep, questionnaires, CBC, 10 of 13 blood analytes, or abundance-based microbiome in any public linked dataset |
| The fitted model, its PDPs, its R = 0.68/0.70 | **Not reproducible** without the PNP data |
| Microbiome contribution as published | **Not testable** with public data (presence/absence only) |
| Dietary intervention | Not reproducible (needs a prospective study) |

Results of the reconstruction on public data: [`02-results.md`](02-results.md).
