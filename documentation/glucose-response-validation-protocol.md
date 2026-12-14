# Glucose-response prototype: prospective validation protocol (draft v0.1)

**Status:** draft v0.1 (2026-12-14) for scientific, clinical, ethics and regulatory review. Not
approved, registered or started. **No customer data may be collected for it until the approvals in
§10 exist.** Analysis code is fixed in `ml/validation/glucose_response_sap.py`
(`glucose-response-sap-v0.1`); its dry run is in
`research/zeevi2015/reports/validation-sap-dry-run.json`.

This protocol complements the individual-learning protocol
(`documentation/prospective-validation-protocol.md`). It can run **standalone** (14 days) or be
**nested in weeks 1–2** of that study, which already has 14 days of CGM and meal logging. The same
platform infrastructure is used either way: study periods, meal-start confirmation, standard
meals and the pseudonymised research export.

## 1. Question

Does the frozen glucose-response prototype (`zeevi-prototype-catboost-v1`, Duke + BUT sources),
with or without the per-person offset, predict a new person's 2-h glucose response better than
simple alternatives? Two questions are answered separately:

1. **Absolute accuracy:** how close is the predicted 2-h iAUC to the measured one?
2. **Ranking accuracy:** for one person, does it order that person's meals correctly?

Earlier analyses showed that the per-person offset improves the level of predictions but cannot
change their order (`documentation/zeevi2015/06-prototype.md` §4), so one number cannot answer
both.

## 2. Design

- Single-centre, prospective, observational validation; no intervention is chosen by the model.
- **Participants:** 30–50 adults (eligibility as in `prospective-validation-protocol.md` §4;
  people on insulin or sulfonylureas are excluded because of the structured meals).
- **Duration:** 14 days of CGM (one sensor; Libre or Dexcom, recorded per participant) and meal
  logging.
- **The model is frozen before the first enrolment.** Bundle path, `artifact_sha256`,
  `created_at` and the analysis version are recorded in the registry entry. Retraining during the
  study is forbidden.

### Days

| Days | Phase | Meals |
|---|---|---|
| 1 | Run-in (sensor warm-up) | Logged; excluded from analysis (first 12 h of CGM are also removed by the meal filters) |
| 2–10 | **Calibration** | Habitual meals plus standard meals: low-fat reference meal on days 2, 6 and 9; 25 g and 75 g carbohydrate contrasts; one mixed meal |
| 11–14 | **Evaluation** | Habitual meals plus standard meals: reference meal on days 11 and 14; 25 g, 50 g and 75 g carbohydrate meals and one mixed meal, in randomised order |

The standard meals repeat across phases on purpose. Without identical meals, a person's history
cannot rank meals at all (§5). The target is **≥ 10 scorable calibration meals** (the offset's
threshold) and **≥ 8 scorable evaluation meals** (minimum 6 to be evaluable).

### Timestamps

As in the existing protocol §5:
- first-bite confirmation in the app (server receipt time);
- photo metadata;
- one supervised reference meal.

Meal times are never shifted automatically.

## 3. Leakage prevention (enforced by `check_leakage`)

| Leakage | Rule |
|---|---|
| Participant level | The model is trained only on public data (Duke, BUT). If a future bundle contains customer data, it must be shown that no study participant is in its training set (`contains_customer_data` plus a verified non-overlap hash), otherwise the analysis refuses to run. |
| Model version | Bundle `created_at` must precede study start; bundle hash recorded before enrolment. |
| Temporal | Each evaluation meal starts ≥ 120 min after the participant's last calibration meal, so no 2-h response window is shared. Phases come from `study-periods`, not from the data. |
| Meal level | No meal (id) may appear in both sets. |
| Parameter level | The offset and personal history use calibration meals only. The carbohydrate line is fitted on *other* participants' calibration meals (leave-one-participant-out). Variance components come from the bundle (public out-of-fold residuals), not from study data. |
| Analysis | Evaluation-phase data are not opened until the calibration-phase data are locked. The SAP version is recorded. |

## 4. Predictors compared on the same evaluation meals

| Method | Definition |
|---|---|
| Carbohydrate | Ranking: carbohydrate grams. Absolute: line fitted on other participants' calibration meals. |
| Population model | Frozen bundle prediction from pre-meal information only. |
| Personal history | Mean measured response of the identical meal in the person's calibration phase; otherwise the person's calibration mean (reported as fallback share). |
| Calibrated prototype | Population + empirical-Bayes offset from calibration meals (on only with ≥ 10). This is what the product shows clinicians. |

## 5. Endpoints

**Absolute accuracy (per participant, then averaged):**
- MAE;
- bias;
- pooled calibration slope and intercept (measured on predicted).

**Ranking accuracy (within participant):**
- Pairwise concordance over evaluation-meal pairs whose measured responses differ by more than
  10 mg/dl·h. Prediction ties count 0.5 and chance is 0.5.
- Spearman correlation.

**Paired comparisons:** calibrated versus each baseline, for the per-participant difference in MAE
and in concordance. Each is reported as the mean with a participant-bootstrap 95% CI and an exact
sign test.

**Uncertainty:**
- coverage of the product's `pooled_residual_range_80`, overall **and per participant** (worst
  participant; number below 0.6);
- mean width.

The ranges are evaluated, not assumed to be valid individual intervals.

**Abstention:** the product's abstention rate (meal outside the training range, missing content).
Abstained meals stay in the evaluation set for the baselines.

**Feasibility:** share of participants with ≥ 10 calibration and ≥ 6 evaluation meals (Wilson
95% CI).

## 6. Pre-specified decision rules (`decision_rules`)

| Rule | Meaning |
|---|---|
| R1 / R2 | Calibrated MAE is better than carbohydrate / personal history (CI of the difference below 0) |
| R3 / R4 | Calibrated ranking is better than carbohydrate / personal history (CI of the difference above 0) |
| R5 | Calibrated ranking is above chance (CI lower bound > 0.5) |
| R6 | Mean pooled-range coverage is 0.7–0.9 |
| R7 | ≤ 10 % of participants have coverage below 0.6 |

- Meal **ranking** may be offered as clinician-facing research decision support only if R3–R5
  are met.
- **Absolute values** may be offered only if R1 and R2 are met.
- Ranges may be called calibrated only if R6 and R7 are met.
- **No rule permits patient-facing predictions.** That needs independent replication and a
  regulatory assessment.
- Failed rules are published as negative results.

## 7. Sample size

With 30 evaluable participants, the exact sign test detects that a true 78 % of participants are
better off with power 0.95 (0.73 at 70 %), as computed in the existing protocol §6. For mean
differences, the dry-run replay (below) gives a between-participant SD of the MAE difference
calibrated − carbohydrate of about 3.8 mg/dl·h (from the 95 % CI width with 71 people). A difference of −2.7 is then detected with 30
participants at well over 90 % power. A smaller effect, as in Duke (11 people, CI including 0),
may not be detected. Recruit 50 to allow 20 % non-evaluable participants.

## 8. Dry run (retrospective and synthetic; not a result of this study)

`scripts/glucose_response_sap_dry_run.py` runs the exact analysis code.

**A. Retrospective replay on Duke + BUT** (71 evaluable people; predictions from person-grouped
out-of-fold models; first 10 scored meals = calibration, later meals ≥ 2 h after = evaluation):

| Method | MAE (95 % CI) | Within-person concordance (95 % CI) |
|---|---|---|
| Carbohydrate | 19.6 (18.0–21.3) | 0.67 (0.64–0.71) |
| Population model | 17.2 (15.8–18.7) | 0.75 (0.73–0.78) |
| Personal history (no identical meals) | 20.5 (18.8–22.4) | 0.50 (cannot rank) |
| Calibrated prototype | 17.0 (15.5–18.5) | 0.75 (0.73–0.78) |

- Calibrated versus carbohydrate: MAE −2.7 (−3.6 to −1.8); concordance +0.08 (+0.05 to +0.11).
- Calibrated versus population: MAE −0.3 (−0.7 to +0.1), **not distinguishable**. Ranking is
  identical, as expected.
- Pooled-range coverage: 0.79 overall, but 0.42 for the worst participant and below 0.6 for 6 of
  71 people.
- All rules R1–R7 are met in BUT. **In Duke alone (11 people), R1, R2, R3, R6 and R7 fail**, so
  the results do not transfer evenly.

**B. Synthetic 14-day study** (40 generated participants through the real import pipeline and the
frozen bundle): the pipeline runs end to end, including leakage checks, abstentions (0.5 %) and
ranges. The toy simulator differs from the training populations, and the result shows what a
population shift looks like: the population model was mis-calibrated (slope 2.6) and pooled ranges
covered only 0.53. Carbohydrate ranked better than the model. These numbers describe the toy
simulator and are not evidence.

## 9. Safety and data

As in `prospective-validation-protocol.md` §7–8:
- Experimental predictions are shown only to clinicians, never to participants.
- The patient interface stays calorie-free. Energy and all nutrients are recorded internally.
- Pseudonymised research export.
- Withdrawal of research consent stops experimental outputs.
- CGMacros-derived bundles are not used.

## 10. Approvals required before start

Ethics committee approval (Swiss Human Research Act expected to apply), registry entry, data
protection impact assessment, medical-device qualification of the decision-support software, and
written verification of the Duke and BUT dataset rights (recorded in the bundle's
`rights_verification`; staging and production refuse unverified bundles).
