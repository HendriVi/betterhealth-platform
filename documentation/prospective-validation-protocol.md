# BetterHealth prospective validation protocol: individual metabolic learning (draft v0.2)

**Status:** draft v0.2 (2026-12-03; changes from v0.1 are listed in §11) for scientific, clinical, ethics and regulatory review. Nothing here has been approved, registered or started, and the protocol must not be used with clients until it has been. It was written by the engineering and science team and needs review by qualified clinicians, a biostatistician and the responsible ethics committee.

## 1. Rationale

Population meal-response models did not transfer between independent public datasets (`documentation/metabolic-intelligence-results.md` §3). Learners that use only a person's own measured responses did improve on that person's own average after roughly 5–20 scorable meals in three retrospective datasets (§4). Retrospective free-living data cannot show whether this holds prospectively, under a structured calibration protocol, or whether it changes anything that matters to clients.

This study tests feasibility and prospective prediction accuracy first. It then estimates, without claiming efficacy, how three nutrition strategies compare on metabolic, psychological and functional outcomes.

It does **not** assume that better glucose regulation improves mental health. Metabolic and mental-health outcomes are analysed as separate endpoints, and any co-variation between them is reported as exploratory.

## 2. Objectives

| Type | Objective |
|---|---|
| Primary 1 (feasibility) | Recruitment and retention; the share of participants who reach ≥10 scorable responses during the 14-day calibration |
| Primary 2 (prediction) | Prospective accuracy of `individual-only-v1` learners against the participant's own mean, on ≥ 12 scorable CGM meals per participant measured in weeks 11–12 and not used for fitting |
| Secondary | Interval calibration (90% coverage); abstention rate; reproducibility of the low-fat reference meal (3 calibration repeats + 2 test repeats); protocol burden |
| Secondary (data quality) | Accuracy of logged meal times and of the timestamp-confidence rules (quality-v1, quality-v2) against independently recorded start times of structured meals |
| Secondary (calibration design) | Usable responses, burden and adherence under the `recommended` versus the `default` calibration preset (separate 1:1 randomisation, see §3) |
| Exploratory | Between-strategy differences in metabolic, psychological and functional outcomes (estimates with intervals, no efficacy claims) |

## 3. Design

- Single-centre, randomised, three-arm, parallel-group pilot.
- Open label, because clients see their plans. Laboratory and questionnaire assessors are blinded to arm where feasible.
- **Sample size:** 30–50 consenting BetterHealth clients, allocated 1:1:1.
- **Randomisation:** computer-generated, permuted blocks of 3 or 6, stratified by HbA1c (<5.7% vs 5.7–6.4%).
- **Concealment:** central allocation. Arm is revealed only after calibration is complete.
- **Calibration-design randomisation** (secondary, independent of arm): 1:1 to the `recommended` or `default` calibration preset at enrolment. It answers the open question in results §15 (information versus burden). Reviewers may drop it in favour of `recommended` for all; the primary analysis does not depend on it.

### Timeline (all arms)

| Weeks | Activity |
|---|---|
| −2 to 0 | Screening, consent (including research consent in the platform), baseline laboratory tests and questionnaires, allergen, intolerance and medication review |
| 1–2 | Calibration: CGM sensor 1 and the 14-day protocol (`POST /api/v1/precision/calibration-protocols/design`). `recommended` preset: 3 low-fat reference repeats (days 2, 8, 13), 25 g and 75 g carbohydrate contrasts, 1 mixed-macronutrient contrast, 7 days of habitual logging. `default` preset: 2 reference repeats, 3 contrasts, 1 mixed contrast, 13 logging days. Progress is followed with `GET /precision/patients/{id}/calibration-progress` |
| 3 | Randomisation and start of the arm's plan; the plan is clinician-approved (exact version) before the patient sees it |
| 3–10 | Intervention; fortnightly dietitian contact (same contact time in all arms) |
| 11–12 | CGM sensor 2 (prospective test meals): 2 repeats of the low-fat reference meal, 4 structured carbohydrate-varying meals (25, 50, 75 g and a mixed meal), all independently timestamped, plus 7 days of habitual logging. Target: ≥ 12 scorable test meals per participant |
| 12 | Outcome assessment (laboratory tests, questionnaires) |
| 24 | Optional follow-up questionnaires and laboratory tests |

### Arms

| Arm | Plan basis | What the clinician sees |
|---|---|---|
| A: conventional | Planner mode A: conventional targets and guideline constraints | Calibration CGM is recorded but not used for planning |
| B: measured-response personalisation | Planner mode B: the participant's own reliable observed responses only (identical meal, ≥ 2 repeats, CV ≤ 35%; evidence class `observed_reliable`); no predictions | Measured responses with evidence classes, data-quality report |
| C: experimental predictive personalisation | Clinician-authored plan (mode A or B, approved as usual), informed by experimental `individual-only-v1` estimates as research decision support | Experimental estimates with 90% intervals and abstentions, shown to the clinician only |

The platform's release restrictions are unchanged in all arms:

- Experimental estimates are never shown to participants.
- Mode C plans stay non-approvable `research_draft`s.
- Allergen review, medication acknowledgement and ketogenic authorisation remain preconditions.

## 4. Eligibility

**Inclusion criteria**
- Adult aged 18–75.
- Gives written informed consent, including research consent.
- Able to wear a CGM and log meals with a smartphone.

**Exclusion criteria**
- Diabetes treated with insulin, a sulfonylurea or another hypoglycaemia-inducing drug (structured meals carry hypoglycaemia risk).
- Type 1 diabetes.
- Pregnancy or breastfeeding.
- Current or past eating disorder, or a positive SCOFF screen pending clinical review.
- Active suicidality: a PHQ-9 item 9 score above 0 triggers the clinical safety pathway, not enrolment.
- Severe kidney or liver disease.
- Recent bariatric surgery.
- Unreviewed allergies relevant to the challenge foods.

## 5. Measurements

| Domain | Measures |
|---|---|
| Metabolic | CGM mean glucose, CV and time 3.9–7.8 mmol/L (sensors 1 and 2); reference-meal 2-h iAUC (v1 convention, mean of repeats); HbA1c; fasting glucose and insulin (HOMA-IR); lipids; weight; waist; blood pressure |
| Psychological | PHQ-9, GAD-7, WHO-5, PSS-10, PSQI |
| Functional | WHODAS 2.0 (12-item), IPAQ-SF, WPAI |
| Eating behaviour and safety | SCOFF (weeks 0 and 12), TFEQ-R18, adverse events, symptomatic hypoglycaemia |
| Process | Logged meals; scorable responses; timestamp-confidence distribution (`/response-quality`); protocol burden questionnaire; adherence |

### Independent meal timestamps

Logged meal times are unreliable (results §5, §13), and no rule derived from the glucose curve can verify them. For every structured meal (calibration and weeks 11–12):

1. The participant confirms the **first bite** in the app at that moment. The server records its own receipt time; this, not the meal log, is the reference start time.
2. The participant takes a photo of the meal before eating. The photo's capture time is stored as a second, independent timestamp.
3. The first reference repeat of the calibration is **supervised** (clinic visit or video call), and the observer records the start time.
4. Discrepancies over 10 min between the confirmation and the photo time are flagged for review. Meal times are never changed automatically.

Habitual meals are logged as usual (photo, time of first bite, portion). Their timestamps are not independently verified, and analyses state this.

## 6. Endpoints and prespecified analysis

### Primary 1: feasibility
Reported as proportions with Wilson 95% intervals:
- ≥75% of randomised participants complete week 12.
- ≥75% reach ≥10 scorable calibration responses.

### Primary 2: prospective prediction
1. For each participant, fit `individual-bayes-v1` (documented priors, unchanged) on all usable responses from weeks 1–10.
2. Predict each scorable meal from weeks 11–12. Prediction is sequential: earlier test meals may update the model, following `own_track_record`. Participants with fewer than 6 scorable test meals are reported but are not evaluable for the sign test.
3. For each participant, compute their mean (|error of the learner| − |error of their own mean|).
4. Hypothesis: more than 50% of participants benefit, tested with an exact one-sided sign test at α = 0.05.
5. Also report the mean per-participant difference with a participant-bootstrap 95% CI, interval coverage and the abstention rate.

### Power for Primary 2
In the retrospective data, 77–82% of participants with ≥10 history meals benefited from `individual-bayes-v1` (Duke 0.80, BUT 0.77, CGMacros 0.82). With 30 evaluable participants, the exact sign test (critical value 20) has power:
- 0.95 if the true proportion is 0.78;
- 0.73 at 0.70;
- 0.51 at 0.65.

With 45 evaluable participants, power is 0.99 at 0.78, 0.84 at 0.70 and 0.60 at 0.65. All three arms contribute, because every participant has calibration and week 11–12 CGM.

**Caveat from the dry run** (`documentation/metabolic-intelligence-results.md` §12). A retrospective replay of this exact analysis on BUT gave 78% benefit (Wilson 0.65–0.87) with a median of 6 test meals. Synthetic simulations show that power collapses when individual responses depend only weakly on meal content: with a carbohydrate slope of 30 per 50 g and residual SD 55, rejection was 1–2%. Reviewers should therefore consider:

- at least **12 scorable test meals** per participant in weeks 11–12, including carbohydrate-varying structured meals (with 12 test meals, simulated power rose from 0.80 to 0.99 for a strong effect);
- treating the stated power as optimistic.

The analysis code is fixed in `ml/individual/prospective_analysis.py` (`prospective-sap-v0.1`) and its tests.

### Secondary and exploratory analyses
- **Model:** between-arm differences (B − A, C − A) for each outcome at week 12, using linear models adjusted for the baseline value and stratum. Report estimates with 95% CIs.
- **No efficacy claims:** the pilot is not powered for efficacy.
- **Multiplicity:** Benjamini–Hochberg control within each outcome domain.
- **Mental-health outcomes:** analysed and reported separately from metabolic outcomes. Any association between metabolic change and mental-health change is reported as an exploratory, BH-corrected correlation. There are no mediation or causal claims.
- **Missing data:**
  - Intention-to-treat.
  - Multiple imputation under missing-at-random for questionnaires and laboratory values.
  - CGM meals are never imputed.
- **Sensitivity analyses:**
  - Test set restricted to independently timestamped structured meals.
  - Excluding low timestamp-confidence meals.
  - Using the harmonised convention if sensors differ.

### Timestamp-rule validation (secondary)
For each structured meal, the logged time is compared with the independent start time. Report:
- the distribution of logging error (minutes);
- sensitivity and specificity of a "low" timestamp-confidence rating, under quality-v1 and quality-v2, for a logging error over 15 min, with Wilson 95% intervals.

Neither rule set is assumed valid; this is the first test of either against a known start time.

### Prespecified decision rules
These decide product use after the study:

1. **Learners as clinician-facing decision support:** at a minimum, Primary 2 must be met, 90% interval coverage must be 0.85–0.95, and there must be no safety signal. Promotion beyond research status also needs independent replication and regulatory assessment.
2. **If Primary 2 is not met:** keep measured-response personalisation (arm B logic) as the only personalised mode. Report the negative result.
3. **Arm differences:** these are hypothesis-generating only and cannot justify product claims.

## 7. Safety

- **Hypoglycaemia:** structured meals are skipped if the participant is unwell or hypoglycaemic. Symptomatic hypoglycaemia is reported as an adverse event.
- **Psychological risk:** a positive SCOFF result or PHQ-9 item 9 above 0 triggers clinical review.
- **Monitoring:** an independent safety monitor reviews adverse events monthly.
- **Stopping rules:** any serious adverse event plausibly related to protocol meals, or an emerging signal of disordered eating, pauses enrolment.

## 8. Data governance

- Data stay in the BetterHealth platform. Analysis uses pseudonymised research exports.
- No linkage to any public dataset.
- CGMacros-derived artifacts are not used.
- The Duke+BUT experimental prior (`population-prior-duke-but-v1`) may be analysed only as a research comparator.
- Experimental outputs are withheld from participants and from clinical exports, as the platform already enforces.
- Participants may withdraw research consent at any time. Experimental outputs are then refused (`403`).

## 9. Approvals required before start (to be confirmed by qualified advisors)

- Approval from the competent ethics committee. In Switzerland, the Human Research Act and its ordinances are expected to apply.
- Assessment of whether the experimental decision-support software is a medical device under the applicable regulation, and of the regulatory route that follows, before predictions are used clinically.
- Registration in a public trial registry before the first enrolment.
- A data-protection impact assessment.

## 10. Platform support (implemented)

| Need | Endpoint or module |
|---|---|
| Calibration schedule and expected information | `POST /api/v1/precision/calibration-protocols/design` (`preset`: `default` or `recommended`) |
| Calibration progress: completeness, repeated meals, quality, remaining requirements | `GET /api/v1/precision/patients/{id}/calibration-progress` |
| Standardised reference and contrast meals | `/api/v1/precision/challenge-protocols`, `/patients/{id}/challenges` |
| Data quality per meal | `GET /api/v1/precision/patients/{id}/response-quality` |
| Individual-only learner fit and own track record | `POST /api/v1/precision/patients/{id}/calibrations` with `method: individual-only-v1` |
| Experimental estimates (clinician, research consent) | `POST /api/v1/precision/patients/{id}/prospective-meals` with `mode: experimental` |
| Plans and approval | `/precision/patients/{id}/plans/weekly` (modes A, B; meals labelled with evidence classes), `/nutrition/plans/{id}/approve` |
| Pre-specified per-participant Primary-2 evaluation | `GET /api/v1/precision/patients/{id}/prospective-evaluation?split_at=` (research consent plus clinical/research role); aggregate with `ml/individual/prospective_analysis.primary2` |
| Outcomes, questionnaires, progress | Existing assessment, laboratory and `/precision/patients/{id}/progress` and `/report` endpoints |
| Start-of-meal confirmation (server receipt time, self-reported and device times, photo metadata); staff-observed starts; corrections | `POST /patients/{id}/meal-starts`, `/meal-starts/supervised`, `/meal-starts/{id}/link`, `/meal-starts/{id}/corrections`; timing provenance via `GET /patients/{id}/meal-timing` (`meal-timing-v1`) |
| Study phases (calibration, intervention, evaluation, follow-up) | `POST/GET /patients/{id}/study-periods` |
| Pseudonymised study export, calibration and evaluation meals separated, no predictions | `GET /api/v1/precision/research/studies/{study_key}/export` (administrator or researcher role; research-consenting participants only) |

**Not yet implemented:**
- Storage of the meal photo itself. Only its metadata is recorded (capture time, optional SHA-256), and the capture time is device-supplied, so it is not independently verified.
- Questionnaire scheduling and reminders.

## 11. Changes from v0.1

- Calibration: `recommended` preset (3 low-fat reference repeats, 7 logging days, independent timestamps) and an optional 1:1 randomisation against the `default` preset.
- Weeks 11–12: ≥ 12 scorable test meals per participant, including 4 carbohydrate-varying structured meals, following the dry-run power analysis (results §12).
- Independent timestamps for every structured meal, with a supervised first reference repeat.
- New secondary objective: validation of logged meal times and timestamp-confidence rules against independent start times.
- Arm B restricted to reliable observed responses (evidence class `observed_reliable`).
- Participants with fewer than 6 scorable test meals are not evaluable for Primary 2.
