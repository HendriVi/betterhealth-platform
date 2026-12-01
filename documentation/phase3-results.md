# Phase 3 executed results — 2026-12-01

Functional extensions to the existing backend are implemented. The scientific finding is **no consistent predictive accuracy gain**, with an improvement in observed interval coverage obtained by widening intervals. No model is clinically validated or approved for treatment selection.

## Data and execution

Phase 2 code, migrations, preprocessing, source/license inventories, model artifacts and numerical reports were inspected. Original reports were preserved in `research/phase3/audit/`; original Phase 2 archives remain in the parent workspace. Baseline tests: 71 passed and one PostgreSQL-only skip.

Downloaded **20 additional public NHANES XPORT files, 53,914,800 bytes**: 17 components from 2017–18 plus 2013/2015 prescription files and 2015 hsCRP. SHA256s and URLs are recorded in the two acquisition manifests. 2013 hsCRP was unavailable; missing data were not replaced by zero. No restricted, credentialed or noncommercial dataset was newly obtained. Medication coding comes from the **Multum Lexicon** via NCHS; its attribution and commercial-rights review requirements are documented separately. Existing Duke/BUT/Shanghai source rights remain distinct from CGMacros and controlled psychiatric trials.

All four existing notebooks were executed in real kernels, and a fifth Phase 3 notebook reran the new studies. Executed notebooks, cell outputs, timing records, posterior samples and preprocessing parameters are retained. The new untouched 2017–18 analysis cohort has **2,222** eligible adults; development cycles have **4,505**. These are repeated cross-sectional cohorts, not individual psychiatric trajectories.

## Phase 2 audit

**NHANES.** A verified instrument change matters: CDC documents a glucose C501→C311 bridge, `Y = 1.023X − 0.5108` in mg/dL. A copied 2013 analytic frame was bridged to the 2015/2017 scale and HOMA recomputed; original source records remain unchanged. The 2017 codebook confirms C311 continuity with 2015. The 2011→2013 insulin-method change must not be mistakenly applied again to 2013→2015; the inspected later codebooks do not justify that extra correction.

The conventional model already includes BMI, blood pressure, sleep, demographics and behavior. Added glucose/insulin/HOMA are correlated, waist overlaps adiposity, and PHQ items overlap sleep/fatigue constructs. A laboratory value at one survey visit, a 24-hour recall and two-week PHQ symptoms are not time-aligned longitudinal exposures/outcomes. Fasting-subsample selection and missing covariates limit generalization. HOMA missingness among eligible participants is approximately 2.4%, 1.6%, 2.0% across the three cycles; medication-proxy missingness is 0.8%, 1.5%, 1.4%. hsCRP is entirely unavailable in the 2013 panel. None of these observations proves the biological hypothesis true or false.

**Duke→BUT.** Units were explicitly normalized from source mg/dL or mmol/L. Repeat BUT records were grouped by participant; the 63 acquired CGM recordings represent 58 people, rather than 63 independent patients. Duke has 268 clean meals from 14 people, BUT 1,116 from 58. Target iAUC standardized mean difference is −0.238 (BUT minus Duke), whereas several common meal-feature differences are small. Thus a large shift in every measured feature is **not** established. BUT fiber is completely absent and imputed from Duke training data, not observed as zero. Logging, preparation, unmeasured medication/activity/sleep, CGM methodology, physiology, limited source population and target noise remain plausible contributors. Both studies use source-local/shifted dates on an analysis axis; absolute cross-cohort clock alignment is not validated. Missing microbiome data prevent the requested real microbiome ablation. Phase 2 CatBoost external R² was −0.0027 and MAE 57.186 mmol/L·min: convergence or a sophisticated estimator cannot rescue missing signal or transportability.

**Bayesian intervals.** Phase 2 PHQ coverage was 91.0% at nominal 95%, despite good MCMC diagnostics. A continuous Student-t likelihood does not respect the bounded, zero-heavy PHQ distribution; all new raw lower bounds are negative. Residual assumptions, estimated hierarchy variance and cross-cycle transport can invalidate nominal intervals. The acute log-response Bayesian model was also unsuccessful; its original poor MAE is retained, not relabeled a successful candidate. The audit quantifies missingness and distribution differences but cannot uniquely identify the cause of generalization failure without better matched measurements and independent longitudinal data.

## Patient-specific meal learning

Implemented empirical-Bayes hierarchical Gaussian regression: population coefficient uncertainty plus patient random-intercept updating. Population hyperparameters are learned from other fit patients, calibration patients are separate, and target-patient history precedes a fixed final five-meal test horizon. Learned two-hour response windows must finish before the test prediction. Future test outcomes cannot change predictions. Hyperparameter uncertainty is not fully integrated; this is a conditional hierarchical model, not an unrestricted patient-specific physiology model.

MAE in mmol/L·min, averaging equally across eligible held-out patients:

| Dataset | Prior responses | Patients | Population model | Personalized | Individual historical mean |
|---|---:|---:|---:|---:|---:|
| Duke | 5 | 12 | 95.928 | 96.316 | 94.021 |
| Duke | 10 | 10 | 90.768 | 92.697 | 87.812 |
| Duke | 20 | 3 | 109.203 | 111.841 | 121.810 |
| Duke | 40 | 0 | unavailable | unavailable | unavailable |
| BUT | 5 | 51 | 52.654 | 53.413 | 67.493 |
| BUT | 10 | 46 | 51.872 | 52.017 | 63.799 |
| BUT | 20 | 10 | 49.030 | 53.442 | 74.133 |
| BUT | 40 | 2 | 50.128 | 58.822 | 63.335 |

The changing eligible populations must not be read as a learning curve. On the **same two** BUT patients eligible at every history size, personalized MAEs are 53.258, 53.170, 53.644 and 58.822; the population comparator is 50.128 throughout. This does not support a reliable personalization gain. Patient bootstrap intervals are in the full JSON when at least five independent patients exist; fewer than five are explicitly flagged. Duke has no valid independent interval calibrator at these history sizes. BUT experimental standardized calibration coverage is 96.9%, 96.5%, 95.0% at 5/10/20; 40-response calibration is unavailable. Within-person dependence and population shift preclude nominal conformal guarantees.

These fixed-final-horizon studies differ from Phase 2 pooled CV/external splits; direct subtraction against those Phase 2 MAEs would be misleading. The required same-split population and simple individual baselines are compared above. Random-intercept adaptation alone may be inadequate for heterogeneous, noisy meal responses. More complex patient-specific slopes were not promoted or tuned against the holdout.

## Phenotypes and psychiatric prediction

Predefined hypotheses: obesity (BMI≥30), training-quartile HOMA, a measured metabolic-syndrome proxy, curated psychiatric medication exposure proxy, and inflammation. Neither the syndrome proxy nor medication indication establishes a diagnosis. Formal interaction models use fasting weights, stratum-centered PSU sandwich uncertainty, design degrees of freedom, demographic/behavioral/medication covariates and cohort effects. Complete-case selection remains a limitation. Five development tests and five 2017 replication tests each use Benjamini–Hochberg correction. No diagnosis-specific schizophrenia/bipolar model was fabricated from PHQ data.

| 2017–18 held-out model | Weighted MAE | RMSE | R² |
|---|---:|---:|---:|
| Conventional plus medication proxy | 2.55259 | 3.68562 | 0.14754 |
| Plus metabolic features | 2.55630 | 3.69115 | 0.14498 |
| Metabolic reference trained on 2015 only | 2.60756 | 3.70777 | 0.13726 |
| Same 2015 training plus hsCRP | 2.60752 | 3.71217 | 0.13521 |

Added metabolic MAE reduction: **−0.00371**, PSU bootstrap 95% CI **[−0.01611, 0.00803]**. hsCRP added value with an identical training cycle: **+0.000038**, CI **[−0.01081, 0.00933]**. Neither establishes improvement. Small subgroup differences, including medication and obesity subsets, are retained with bootstrap uncertainty; they are not selected as validated positive findings. No development or replication interaction survives BH correction (minimum q approximately 0.776 and 0.232 respectively).

These comparisons use a different test cycle and expanded development set from Phase 2. They replicate the absence of clear added value; they do not prove an overall Phase 3 accuracy improvement. No eligible individual-level longitudinal psychiatric intervention trial was acquired. No new treatment-effect estimate is claimed by joining observational associations.

## Interval calibration result

Fit 450 randomly selected 2013 people and reserve 150 other 2013 people for calibration. No 2015/2017 outcomes fit the model or calibration factor. Four chains ×1,000 retained draws: maximum reported R-hat 1.0, minimum bulk ESS 1,658, zero divergences. The asymmetric posterior-width split-conformal factor is **1.41509**.

| Temporal test | N | MAE | Raw 95% coverage | Calibrated coverage | Mean width, raw→calibrated |
|---|---:|---:|---:|---:|---:|
| 2015–16 | 2,170 | 2.80952 | 91.06% | 95.02% | 14.221→20.124 PHQ points |
| 2017–18 | 2,222 | 2.85836 | 90.41% | 94.91% | 14.200→20.094 PHQ points |

This improves observed marginal coverage by about 4–4.5 percentage points by widening intervals about 41.5%. It does not improve the point predictor. Metrics are unweighted exploratory measurements, not survey-population inference, and temporal exchangeability remains unproved. The new model trains on 450 rather than Phase 2's 600, so this is not an isolated architecture ablation. Better bounded-score likelihoods, subgroup calibration and prospective validation remain necessary.

## Implemented software and verification

Nine new relational tables and an Alembic migration extend existing patient/consent/audit infrastructure. Added: competing brain-health mechanisms/formulations; standardized neurotechnology records and descriptive EEG/ERP/processed-fNIRS/HRV processing; strict longitudinal comparison and human measurement review; consent-bound population snapshots; candidate training, independent patient validation, approval, research-shadow release, rollback and drift monitoring; sequential measured-meal updates; and an aggregated frontend workspace. Raw EDF/SNIRF attachments are encrypted and quarantined; a lazy MNE metadata parser is supplied. Raw fNIRS preprocessing, normative qEEG and disease classifiers are not implemented. MNE-Python is exercised against synthetic signals; NeuroKit2 is an available locked dependency, not a separately validated production processor. MNE-NIRS and BrainFlow were investigated but not incorporated.

Three fictional TBI/sleep, cognition/vascular/medication, and stress/metabolic scenarios augment the existing 20-patient, 14-day population. Competing hypotheses do not assume metabolic causation. Reviewed descriptive neurofeatures are visible to the owning patient; unreviewed features and hypotheses remain separate. Existing N-of-1, treatment tracking, clinical plan review and recommendation interfaces are reused.

The development Compose stack was started successfully with the documented read-only site-packages profile and locally flattened equivalent public images. API/DB/Redis health, migration and bucket initialization, actual Redis→Celery→persisted report, encrypted S3 write/readback and ciphertext, patient isolation, neuro review visibility and export were exercised. Ordinary application-image build remains unverified because nested VFS storage exhausted disk; production image/security validation remains open. Latest tests and static checks are recorded in `documentation/verification.md` and `research/phase3/reports/verification.json`.

## Remaining requirements

No clinical deployment, clinically approved adaptive model, validated treatment selector, neurodevice live integration, normative qEEG library, raw fNIRS analysis pipeline, psychiatric disease classifier, or representative external longitudinal intervention model was delivered. Hardware SDK/device and measurement-protocol validation, official-provider credentials, controlled-trial access and separate commercial permissions remain necessary. BrainFlow has an MIT core with a restrictive SimpleBLE notice; no BrainFlow/SimpleBLE code was added. NCHS prescription coding requires Multum attribution and commercial terms review. CGMacros remains noncommercial and unused for commercial models.

Before clinical release: acquire representative rights-cleared longitudinal cohorts with enough clean repeated responses (at least 45 per patient for a 40-history/five-test design); prospectively lock protocols and calibration; validate across devices, populations and disorders; assess missing-not-at-random and medication confounding; establish clinical benefit in appropriate intervention designs; independently review model releases and rollback; complete security, medical-device, DPIA, retention, incident-response and Swiss/GDPR organizational review. Current clinician approval controls authorize research shadow use only and are not signed clinical release certification. New observations never automatically deploy a model.
