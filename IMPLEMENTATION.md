# BetterHealth implementation status

Empty workspace inspected 2026-12-01; no existing repository or AGENTS.md. Inspected official FastAPI full-stack template; adapted settings/auth/migration/deployment patterns to Python 3.12 and SQLAlchemy 2. Source inspection/license evidence is preserved. No user data or external infrastructure deployment.

`[x]` denotes implemented software scope, not clinical or production approval. Each domain is covered by automated checks; actual test evidence is in `documentation/verification.md`.

- [x] 01 Project, reproducible uv lock, source/license inspection, core and optional CPU ML dependencies
- [x] 02 UUID relational models, foreign keys/constraints/indexes and three Alembic revisions
- [x] 03 Argon2/JWT, invitations, refresh rotation/revocation, TOTP, organizations, patients and assignments
- [x] 04 Separate consent/research consent, versioned onboarding and clinical review/baseline status
- [x] 05 Swiss XLSX import, food search/barcodes, nutrients, recipes, ingredient meals, immutable corrections and missing-value handling
- [x] 06 LibreView/Dexcom/generic CSV and authorized Nightscout JSON; glucose metrics, quality reports and measured iAUC
- [x] 07 Laboratory JSON/CSV/manual entry, same-fasting-specimen HOMA-IR, MetaPhlAn/HUMAnN profile imports
- [x] 08 Provider-independent wearable receiving, canonical units/methodology and cross-provider original-ID deduplication
- [x] 09 Anchored EMA, questionnaire scoring, persistent concerning-response review queue and cognitive methodology records
- [x] 10 Unified patient timeline, immutable provenance/history and baseline completion
- [x] 11 Initial prediction-time feature contract with strict future-data exclusion and recency windows
- [x] 12 Offline carbohydrate/Ridge/XGBoost/CatBoost framework, grouped/nested/chronological evaluation, conformal intervals, SHAP/MLflow helpers, registry and gated trusted inference
- [x] 13 Exploratory daily/lagged/HAC analysis, rolling means, mixed-effects within/between decomposition, multiple-comparison and change-point utilities
- [x] 14 OR-Tools energy/nutrient/budget/allergen/tag/clinical-exclusion constraints; daily/weekly candidate drafts and shopping quantities
- [x] 15 Treatment/adherence/adverse-effect records, linked outcomes and descriptive baseline/active/followup comparison
- [x] 16 Versioned plans, clinician/dietitian approval, patient visibility of approved plans
- [x] 17 Client/clinician summaries, report jobs/status, structured export, raw document export and audit endpoints
- [x] 18 Core security controls, encrypted/quarantined uploads, secrets/configuration gates and reviewed erasure workflow
- [x] 19 Synthetic 20-patient 14-day dataset, compressed export, two comprehensive results, acceptance/security/scientific tests, Ruff/mypy
- [x] 20 Docker/Compose files, staging/production templates, CI, OpenAPI, ERD, installation/backup/frontend/scientific/security documentation

## Remaining engineering work (not complete)

- [ ] Ordinary application-image build on a host with sufficient Docker storage, image vulnerability scan and immutable release digests. Full development Compose services were verified in Phase 3 using the documented override.
- [ ] Full requested feature set: detailed historical meals, medication exposures, biomarkers/anthropometrics and versioned microbiome inference features. The initial fixed feature contract covers a subset; ablation utilities do not create missing biological features.
- [ ] Model study/release tooling beyond evaluation primitives: prospective representative evaluation, complete intended-population checks beyond age, signed clinical promotion/rollback, operating monitoring and clinically reviewed thresholds.
- [ ] Rich meal/recipe candidate generation, preparation complexity/cultural preference scoring, varied weekly alternatives and validated measured/predicted meal-response optimization. Current plans optimize conventional clinician-configured ingredient quantities, may repeat days and never claim glycemic personalization.
- [ ] Clinician-configurable standardized meal challenge scheduling and repeat-condition protocols; no automatic challenge prescription exists.
- [ ] Configurable psychiatric escalation policies, active notification delivery/staffing and instrument/translation permission records. Current PHQ item-9 review rule is fixed and is not an emergency service.
- [ ] Full domain CRUD/administrative lifecycle, uniform pagination/filtering/output schemas on every route, production request-stream limits, comprehensive per-read/WORM audit, MFA recovery/enforcement, automatic retention scheduling and tested key rotation/recovery.
- [ ] Production PDF rendering, document malware scanning/verification workflow, complete operational dashboards and external identity/EHR integrations.

## Provider and clinical activation gates

- Official Libre/Dexcom/Garmin/Oura/Whoop connections need credentials, scopes, patient authorization and approved contracts. HealthKit/Health Connect require native clients. Synthetic/disabled adapters and receiving endpoints exist; no live integration is claimed.
- Food-photo, voice and PDF structured extraction need reviewed providers and explicit data-governance authorization; outputs must be human-confirmed. No identifiable data are sent to external AI by default.
- Real clinical models need rights-cleared representative datasets and prospective clinical validation. No such model is included. Experimental synthetic artifacts are restricted to synthetic patients; clinical mode abstains unless all implemented gates pass. Additional formal release controls remain required.
- CGMacros is CC BY-NC-SA 4.0: no commercial model use without separate authorization. Several reference repositories have unresolved code licenses and were not copied. Swiss food data allows commercial/scientific use with attribution; allergen status requires separate curation.
- Questionnaire versions/usage/translation licenses, Swiss FADP/GDPR governance, DPIA, responsible clinical owner, medical-device classification, escalation operations, penetration test, hosting contracts, least-privilege DB roles and disaster recovery need independent completion.

This is a functioning descriptive backend with experimental ML/analysis infrastructure and documented deployment templates. The entire requested production platform and clinical validation program are **not complete**. No successful tests, trained weights, credentials, regulatory claims or integrations have been fabricated.

# Phase 2 execution checklist — 2026-12-01

- [x] Audit existing code and execute baseline tests: 58 passed, 1 PostgreSQL-only skip.
- [ ] Verify dataset rights/access and retrieve eligible human research subsets with hashes.
- [ ] Harmonize NHANES and CGM cohorts without cross-dataset individual joins.
- [ ] Train and evaluate nutritional/metabolic and psychiatric conventional baselines.
- [ ] Add evidence/dataset/cohort/research model persistence and migrations.
- [ ] Implement PyMC/ArviZ hierarchical, connected and individual update modules.
- [ ] Implement assumption-gated causal analysis, N-of-1 and value-of-information.
- [ ] Implement empirical synthetic generation, fidelity and privacy checks.
- [ ] Integrate authorized research-only API/jobs with consent and audit.
- [ ] Run new/existing tests; generate notebooks, results, rights inventory and clinical roadmap.

No patient clinical model promotion, outside deployment, paid access or restricted dataset access is authorized by implementation alone. The user explicitly authorizes eligible public human research dataset training for this phase; research records remain separate from clinical patient tables.

## Phase 2 implemented and executed

- [x] Downloaded 29 public NHANES XPORT files; Duke CGM/food logs; BUT CGM/meal logs and metadata; Shanghai v5 archive. Source/official checksum and rights evidence retained in research/registry.
- [x] Harmonized release-specific variables, survey missing codes and weights, units, repeated-record identities, UTC analysis-axis caveats and dataset boundaries. Two Shanghai files quarantined for absent explicit units; one malformed Duke meal log excluded.
- [x] Trained carbohydrate/Ridge/XGBoost/CatBoost acute meal models; patient-held-out Duke evaluation and independent Duke→BUT testing (1116 meals, 58 people). Predictive performance remains inadequate for clinical release.
- [x] Trained conventional vs metabolic NHANES symptom-score regression with a temporal cycle holdout, weighted metrics, subgroup/missingness checks and PSU-within-stratum added-value bootstrap. Added metabolic predictors did not clearly improve MAE.
- [x] Ran PyMC/ArviZ hierarchical models on real NHANES and Duke observations; four chains × 1000 retained draws, diagnostics and held-out intervals recorded. Good convergence did not imply good accuracy/calibration.
- [x] Persisted 14 rights/access records and 12 primary-study evidence reports. Published CIs/estimates remain design-, population- and endpoint-specific; all automatic prior approvals remain closed.
- [x] Added research tables/migrations/API, cohort definitions, background benchmark tasks, integrity-checked research inference, versioned competing hypotheses, N-of-1 protocols, conjugate individual updates with duplicate guards, value-of-information and reviewed research recommendations.
- [x] Tested tenant/assignment/research-consent isolation, including patient-linked research runs, export and update access. Existing clinical functionality preserved.
- [x] Implemented assumption-gated DAG/causal reference framework and posterior propagation; connected real-data API abstains when a validated shared-variable/population/time-scale bridge is unavailable.
- [x] Generated 1000 empirical-copula synthetic profiles with physiology constraints and fidelity/nearest-neighbor/subgroup diagnostics; no DP or clinical-validity claim.
- [x] Added validated reproducible notebooks (not kernel-executed), research license inventory, results report, API documentation, reproduction commands and clinical validation roadmap.

Executed combined tests reached **71 passed on PostgreSQL** and **70 passed + 1 PostgreSQL-only skip on SQLite** before one additional background-source-failure test; final counts are appended after that run. Ruff and mypy pass for the extended source. Real-data acquisition/training scripts ran separately from pytest; Phase 2 pytest-only statement coverage was 56%, not a claim of exhaustive research pipeline validation.

### Phase 2 limits and unresolved dependencies

No real Model C psychiatric intervention-effect model, validated end-to-end connected model, neuronal mitochondrial measurement, multiweek dietary intervention predictor or bipolar/schizophrenia-labelled population model was fitted. No microbiome ablation is claimed when matched features are absent. Disease-specific fitting refuses unverified labels. Public evidence summaries do not grant individual-level trial access. Controlled/noncommercial/unknown-rights sources remain gated; SDV Business Source License software was investigated but not incorporated. DoWhy/EconML are not dependencies; NetworkX/PyMC/statistical methods provide the implemented causal framework.

Synthetic privacy attacks, differential privacy, prospective psychiatric calibration, formal model transport, signed clinical release and safety/regulatory/operational review remain unresolved. The Bayesian acute model performed poorly and is not promoted. Research recommendation review does not authorize treatment. General cohort extraction and controlled providers remain incomplete; the background endpoint supports only its explicitly named fixed NHANES benchmark. Full Compose build/startup remains unverified due previously recorded nested-Docker disk/CA constraints; no external deployment occurred.


### Final Phase 2 verification

- Combined PostgreSQL suite: **72 passed, 18 warnings** (27.84 seconds), including research and all existing tests.
- Most recent SQLite run before the last background-error test: **70 passed, 1 PostgreSQL-only skip**.
- Final Ruff lint/format and mypy: passed; Alembic no-drift check: passed.
- Added real Gaussian-mixture latent phenotype fitting (4 BIC-selected components in this development cohort), without disease or treatment interpretation.
- Complete numerical, calibration, external-cohort and synthesis diagnostics: documentation/phase2-results.md and research/reports/*.json.
- Four notebooks are valid/reproducible but were not kernel-executed; their scripts were executed directly. No full Compose build or clinical deployment is claimed.

# Phase 3 execution checklist — 2026-12-01

- [x] Audit Phase 2 code/data/held-out metrics, preserve original reports, rerun baseline tests.
- [x] Execute four existing research notebooks with real kernels and verify full Compose stack.
- [x] Chronological personalized hierarchical Bayes at 5/10/20/40 observations, common test horizon, calibration and statistical baselines.
- [x] Prespecified NHANES phenotype interactions, survey design/missingness/confounding audit and cycle holdout.
- [x] Mechanism-agnostic brain-health formulations with support/counterevidence/outcomes.
- [x] Standardized neurotechnology ingestion, quality, provenance, processing and comparison.
- [x] Consented collective-learning snapshots, independent validation, approval/deployment/rollback and drift monitoring.
- [x] Frontend aggregate APIs and realistic synthetic demo profiles.
- [x] Full tests, numerical reports, reproducible artifacts, rights and remaining clinical gates.

Population learning is research-only until independent validation and explicit review. No clinical deployment is authorized by new measurements or this implementation task.

### Phase 3 final scope

All checklist items refer to the bounded software/research scope described in documentation/phase3-results.md, not the complete clinical validation program. Five notebooks were kernel-executed. Twenty additional public NHANES files were downloaded and processed; no restricted or noncommercial new records were accessed. Real-data personalization did not consistently improve held-out accuracy. Conformal interval widening improved observed coverage. Development Compose API/PostgreSQL/Redis/Celery/encrypted-S3 workflow passed using the Cloud development override. Ordinary application-image build, clinical release, raw fNIRS preprocessing, live hardware/provider integration and independent longitudinal psychiatric treatment validation remain incomplete. Exact final checks are in research/phase3/reports/verification.json.

# Phase 4 execution checklist

Baseline commit: fae7d8a. Complete 262-line supplied specification and all 67 appendix records read. Named approved image/PDF assets and BEIDS archives are absent; supplied design tokens are the visual reference, not a claim of pixel matching.

- [x] Reproduce Phase 3 backend checks, preserve artifacts/results and inventory gaps.
- [x] Persist assessment episodes, measured-response repeatability, verification and care follow-up.
- [x] Build shared React/TypeScript client and clinician interfaces connected to real APIs.
- [x] Implement consent-separated sandbox entitlements, signed/idempotent checkout and manual diagnostic fulfillment.
- [x] Execute end-to-end, selected accessibility, API, migration, bounded credential-pattern and build checks. Container startup failed from disk exhaustion; full exact Compose is unverified.
- [x] Ledger all 67 records and map requirements to code/tests/status; independently review selected sections/abstracts of five sources. The other 62 remain screening-only.
- [x] Document numerical results, release gates, prospective pilot and precise unresolved scope.

No clinical release, external deployment, real payment or supplier order is authorized by implementation alone. Research outputs remain separate; no prediction accuracy improvement is presumed.

Completed boxes describe the bounded end-to-end development slice in documentation/phase4-results.md. They do not signify the full specification or clinical production release. Final PostgreSQL: 86 passed; SQLite: 85 passed + 1 PostgreSQL-only skip; frontend: 4 unit + 3 browser journeys passed. Five research notebooks reproduced the prior mixed/negative findings. Ordinary image build passed; startup exhausted VFS disk before the process could run. Full exact Compose, real providers, tamper-evident audit storage, scanning operations, staffed escalation, full evidence review and prospective clinical validation remain open.

# Phase 5 implementation checklist

Baseline: 04e31db. Existing scientific outputs and negative findings are preserved in a SHA256 inventory. Approved mockup files are absent; originals requested while preserving existing design.

- [ ] Audit/reproduce baseline and diagnose VFS storage; optimize/build runtime and clean startup.
- [ ] Isolated synthetic staging, secure configuration, health/metrics/error reporting and deployment rollback.
- [ ] Encrypted database/object backups with authenticated restore verification.
- [ ] Commercial catalog, appointments, invoices and credential-gated real payment test adapter.
- [ ] Complete missing clinical/neurotechnology/cognition/assessment/upload/account workflows.
- [ ] Tamper-evident audit verification, retention controls and security/authorization regression tests.
- [ ] Configurable 12-week pilot, consent-separated research comparisons and outcome/cost/workload collection.
- [ ] Execute backend/frontend/browser/integration checks; document independent-review gaps and operations.

No real-patient release, live payment, external supplier order or autonomous treatment selection is enabled by this task.

# Metabolic backend rc2 integration — 2026-12-04

Upstream: `backend-v0.2.0-rc2`, commit `6ee5388263d7233a8778f58ea015868c69737a7f`.
The 411-file supplied platform tree matches the independently fetched Git tree exactly.
Phase 5 checkpoint: `4bef89a5563fccb8171b5f55afa60e0100d433b5`.

- [x] Read supplied scientific/release/readiness/integration documents; compare both trees.
- [x] Authenticate private backup (1,358 file hashes, consistent SQLite integrity) before edits.
- [x] Fresh baseline: PostgreSQL 106; SQLite 105 + 1 skip; frontend 4; real-API browser 5.
- [x] Integrate additive runtime components and preserve v1 glucose conventions.
- [x] Merge migration branches; verify both branch entry points and record preservation.
- [x] Integrate generated synthetic credentials while retaining Phase 5 security/commercial flows.
- [x] Connect measured responses, meal comparisons, calibration, individual research and weekly plans to the existing interfaces.
- [x] Verify consent/clinical-export boundaries and access isolation across the unified application.
- [x] Run combined checks, HTTP acceptance, provenance, frontend/browser and private synthetic staging.
- [x] Deliver screenshots, numerical report, data-rights/clinical restrictions and remaining gaps.

Clinical activation stays disabled. Frozen research results are historical evidence, not new validation.

Completed integration boxes refer to the bounded software verification in `documentation/backend-integration-rc2-readiness.md`. They do not signify clinical activation, complete production orchestration, real-provider credential verification or reconciliation of the three pre-existing research-artifact manifest discrepancies. The ordinary Compose startup and independent review gates remain open.

# Windows local trial — 5 December 2026

- [x] Reuse the unchanged app with Docker Desktop Linux containers and local-only port binding.
- [x] Add Start/Stop CMD launchers, PowerShell configuration/bootstrap and frontend build configuration.
- [x] Generate separate local synthetic credentials/keys; preserve existing volumes and refuse implicit replacement keys.
- [x] Execute configuration, syntax and available service verification; report actual Windows execution separately.
- [x] Package the source-only Windows ZIP and deliver user-run instructions without remote control or paid hosting.

Windows native startup and complete exact local-Compose startup were not executed here. PowerShell syntax/configuration, stable keys, tamper rejection, bounded Stop/volume guards, Dockerfile checks and complete Compose isolation were verified. The ZIP is source/configuration only and generates credentials on the user's laptop. This does not authorize or claim clinical use.

# Windows connection investigation — 5 December 2026

- [x] Add a user-run connection check: Docker context classification, service state/ports, API readiness inside Docker and direct host loopback readiness.
- [x] Restrict report fields to operational status; verify secrets and configuration contents are excluded.
- [x] Use a direct loopback startup health request and label the failing startup stage.
- [x] Recheck stable credentials, encryption keys, configuration tamper refusal, saved-volume guard and non-destructive Stop.
- [x] Obtain the user's Windows connection-check report and identify the absent API host-port publication.
- [ ] Confirm the corrected localhost connection in the user's Windows browser.

Controlled PowerShell 7.7.0 Linux tests passed, including unavailable-container handling and direct HTTP readiness with a broken proxy environment. No Windows-native execution, external preview repair or resolved user connection is claimed. Backend, frontend, models and saved records were not modified. See `research/phase5-integration/reports/windows-connection-check-verification.json`.

# Windows host-port repair — 5 December 2026

- [x] Reproduce the internal-only Docker network suppressing the requested localhost binding.
- [x] Add an API-only host-facing bridge; retain internal database, queue, worker and storage isolation.
- [x] Add Repair using existing configuration/image, recreating only the API without builds, pulls, migrations or reseeding.
- [x] Verify actual Compose network publication and HTTP 200 using a minimal disposable HTTP fixture.
- [x] Verify repair refuses missing configuration/clinical gate changes, retains keys and reports failed recreation without success.
- [ ] Confirm actual Windows browser access after the user applies the repair.

Docker Engine 29.9.2 reproduced the missing mapping and HTTP failure, then mapped only `127.0.0.1:3000` after the corrected Compose networks. Test fixtures are not a full app startup or clinical validation. Disk-limited full app startup remains unverified here. Backend, frontend, models and records are unchanged. See `research/phase5-integration/reports/windows-port-repair-verification.json`.

# Installable local trial — 5 December 2026

- [x] Add complete app manifest, branded icons, Apple metadata and a role-neutral start URL.
- [x] Add German/English installation guidance, user-initiated browser prompt and a connection warning without offline health caching.
- [x] Add a local interface updater that preserves backend, database, keys and saved credentials.
- [x] Complete final build, browser, security/workflow and updater checks and record exact results.
- [ ] Configure and verify private phone access after the user's device/connection choice.
- [ ] Confirm native Windows and phone installation on the user's devices.
- [ ] Complete German localization beyond existing navigation and new installation guidance.

The local connection repair was confirmed by the user's successful Windows readiness output. Phone access, complete German localization and clinical release are not implied. No public network binding, hosted deployment or paid provider has been activated. See `documentation/installable-trial.md`.
