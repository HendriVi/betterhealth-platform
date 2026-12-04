# STATUS — precision-nutrition backend: Weizmann extension + metabolic-intelligence phase (2026-12-03)

Branch `claude/dreamy-galileo-xmbam9`. Source was a ZIP archive whose original Git history is
not recovered (see `BASELINE.md` for the archive checksum and the baseline test run).

## Release candidate `backend-v0.2.0-rc2` (2026-12-04) — latest, maintenance only

rc2 is a maintenance release with the same API, schema (`067a70208bee`) and scientific content as rc1. Release notes:
`documentation/release-backend-v0.2.0-rc2.md`. Integration guide (updated):
`documentation/phase5-integration-guide.md`.

**Changes**
- The backup script's empty source archive is fixed.
- Hardcoded demonstration credentials were replaced by a generated per-machine development password (`scripts/dev_credentials.py`, git-ignored `.local/`).
- The committed demo-account manifests were removed.
- The synthetic accounts in the preserved development database were rotated to the generated password.
- Version `0.2.0rc2`.

**Verification**
- pytest: SQLite 129 passed, 2 skipped; PostgreSQL 130 passed, 1 skipped.
- HTTP acceptance: 56/56.
- Frontend: build and unit tests 4/4; Playwright 3/3.
- ruff, format, mypy and the secret scan are clean. pip-audit is clean; bandit found 0 medium or high findings.
- Provenance: verified.

The tags `backend-v0.2.0-rc1` (`c68e5bf`) and `backend-v0.2.0-rc2` are local. GitHub refuses tag creation from this environment, so they are carried in the backup's git bundle.

## Release candidate `backend-v0.2.0-rc1` (2026-12-03) — superseded by rc2, preserved

The backend is frozen for integration and prospective evaluation. Release notes:
`documentation/release-backend-v0.2.0-rc1.md`. Integration guide:
`documentation/phase5-integration-guide.md`.

**Added for the release**
- Start-of-meal confirmations:
  - server-generated receipt time;
  - supervised (staff-observed) starts;
  - offline queue with delayed-upload flags;
  - append-only corrections and links;
  - future or stale client times rejected;
  - timing provenance (`meal-timing-v1`) separating verified from self-reported times.

  Migration `067a70208bee` creates tables only.
- Calibration progress reports missing observations and timestamp verification. Responses are
  recomputed when delayed CGM data arrive.
- Study periods and a pseudonymised, consent-filtered research export that separates calibration
  and evaluation meals and contains no predictions.
- The full `recommended` 14-day calibration plus evaluation days runs through the API in a test.
- `scripts/verify_provenance.py`: verified.
- Security: `cryptography` was upgraded to 50.0.2 after pip-audit advisories. bandit found no
  medium or high findings, the secret scan is clean, and access-control tests cover the new
  endpoints.

**Verification:**
- SQLite: 129 passed, 2 skipped. PostgreSQL: 130 passed, 1 skipped.
- E2E: 56/56. OpenAPI: 166 paths.
- Clinical activation stays disabled, and nothing is clinically validated.

## Fourth session (2026-12-03): individual learning, calibration and readiness

quality-v1 is still the default, and all negative findings are kept. Clinical activation stays
disabled. Readiness assessment: `documentation/backend-readiness-assessment.md`.

**Added**
- **Minimum data** (results §14). Individual estimates were informative from ≥ 10 usable
  responses and ≥ 7 calibration days, retrospectively. Not established: more than about 40
  responses, 14 versus 7 days, the spacing-instruction effect, and anything prospective.
- **Recommended 14-day calibration preset** (results §15):
  - 3 low-fat reference repeats (days 2, 8, 13);
  - 25 g and 75 g contrasts and a mixed meal;
  - 7 logging days;
  - independent start-of-meal timestamps, with the first reference supervised.

  It gives less model information than the default (slope SD 35.8 vs 28.3) for half the logging
  burden. The default is unchanged.
- **`GET /precision/patients/{id}/calibration-progress`** (`calibration-progress-v1`): data
  completeness, repeated meals, measurement quality and remaining requirements, each with its
  evidence basis.
- **Evidence classes** (`app/precision/evidence.py`, results §16): observed reliable, variable or
  single; estimated; experimental prediction. They label prospective-meal alternatives and plan
  meals.
- **Planning changes:**
  - Mode B uses only reliable observed responses by default (`include_variable_observed_responses`
    to widen).
  - Mode C falls back to reliable observed responses where the model abstains.
- **Prospective protocol draft v0.2:**
  - ≥ 12 test meals per participant;
  - independent timestamps and a timestamp-rule validation objective;
  - optional randomisation of the calibration preset.

  The start-of-meal confirmation endpoint it needs is **not implemented**.

**Verification (fourth session)**
- SQLite: 126 passed, 2 skipped. PostgreSQL 16: 127 passed, 1 skipped.
- ruff, format and mypy are clean. OpenAPI: 159 paths, 23 under `/precision`.
- HTTP E2E: 50/50 on the rebuilt image against the preserved database.

## Third session (2026-12-03): resumed after a second time limit

**Environment check:** the Docker daemon was restarted and the volume is intact (Alembic
`436d45658528`). The source equals `origin` with a clean tree, and the prior's checksum matches.
Raw data: Duke 34/34, BUT 133/133, Hall 4/4. The backend reports ready.

**Added: opt-in quality-v2** (results §13)
- Flat responses are rated unverifiable, and early rises are judged by the threshold crossing.
- On correctly timed Hall meals, v2 cuts false "low" ratings from 30% to 4.7% (in-sample).
- On BUT, v2 loses the late-logging signal that v1 has: flagged/unflagged absolute disagreement
  1.95 [1.43, 2.66] under v1 vs 1.35 (not significant) under v2.
- v1 remains the default. v2 is available only via `?quality_version=quality-v2`, and v1 output
  gains `response_shape`.

**Verification (third session)**
- SQLite: 123 passed, 2 skipped. PostgreSQL 16: 124 passed, 1 skipped.
- ruff, format and mypy are clean. OpenAPI: 158 paths, 22 under `/precision`.
- HTTP E2E: 47/47 on the rebuilt image against the preserved database. The backend was left
  running; the Docker daemon stops at the 2-hour background limit.

## Second session (2026-12-03): resumed after an environment time limit

**Environment check:** the Docker daemon was restarted (reproduction doc §7). The volume
`betterhealth-backend_backend-postgres-data` and its data are intact (Alembic `436d45658528`).
The source matched `origin` and the prior's checksum matched; raw data were re-verified (Duke
34/34, BUT 133/133).

**Added**
- **Hall 2018 "Glucotypes"** (CC BY 4.0, commercially usable): 30 adults, 3 standardized breakfasts
  each eaten twice (`scripts/standardized_meal_evaluate.py`, results §10).
  - Structured meals are 85% scorable (matches the protocol assumption).
  - quality-v1 rates 32% of correctly timed meals as low timestamp confidence (a specificity
    limitation).
  - Within-person CV is 44% even for standardized meals; only the low-fat cereal meal is reliable
    (ICC 0.84).
  - One-replicate personal ranking did not beat the population ranking.
  - The commercial prior has Spearman 0.00 on Hall.
- **Calibration-window evaluation** (`scripts/calibration_window_evaluate.py`, §11). On BUT,
  `individual-bayes-v1` beats the own mean after 5 days (−5.6) and 7 days (−8.3) of free-living
  logging, but not after 3. The protocol now reports which inputs are measured and which assumed
  (`assumptions.basis`).
- **Pre-specified prospective analysis** (`ml/individual/prospective_analysis.py`,
  `GET /precision/patients/{id}/prospective-evaluation`, `scripts/prospective_sap_dry_run.py`,
  §12).
  - The BUT replay meets the statistical criteria (78% benefit, p = 2.6e-5).
  - Synthetic runs show the sign test is conservative under the null, but power is low for modest
    individual effects. The protocol now carries a caveat and recommends ≥12 test meals.

**Verification (second session)**
- SQLite: 122 passed, 2 skipped. PostgreSQL 16: 123 passed, 1 skipped.
- ruff, format and mypy are clean. OpenAPI: 158 paths, 22 under `/precision`.
- HTTP E2E: 47/47 on the rebuilt image against the preserved database.

## Metabolic-intelligence phase (commercial data and individual learning)

**Implemented (backend only; additive API; no migration needed, head still `436d45658528`)**
- `app/glucose/quality.py` (quality-v1): timestamp confidence (descriptive, never corrects times),
  contamination flags, sensor metadata, usability policy, repeated-meal reproducibility.
- Harmonised response convention `iauc-h15-premeal30min-positive-linear-maxgap20` alongside the
  unchanged v1 convention.
- `ml/individual/` (individual-only-v1): mean, repeated-meal, similar-meal, ridge, Bayesian
  (documented weak priors), sequential Kalman and an auto selector; 90% intervals; abstention when
  data are too few or the meal is outside the person's measured range.
- `ml/individual/protocol.py` (calibration-protocol-v1): configurable 14-day protocol with expected
  information. Its scorable fractions are **assumptions**, to be replaced by pilot data.
- Endpoints: `GET /precision/patients/{id}/response-quality`,
  `POST /precision/calibration-protocols/design` (clinician only), and
  `POST /precision/patients/{id}/calibrations` with `method: individual-only-v1` (research consent
  plus clinical/research role; outputs stay experimental and clinician-only).
- `_population_state` now refuses NC-licensed or non-commercial-source priors in staging/production.
- Commercial experimental prior `research/metabolic-intelligence/artifacts/population-prior-duke-but-v1.json`
  (Duke ODC-By + BUT CC BY; manifest with licences, checksums, validation). **Not installed**;
  research-only; validation weak.

**Findings** (`documentation/metabolic-intelligence-results.md`)
- Duke↔BUT transfer stays at about the target-mean level even though the datasets are
  indistinguishable in their inputs (domain AUC ≈ 0.51). Domain adaptation gave no consistent gain.
- `individual-bayes-v1` beats the person's own mean from about 5–9 (BUT) or 10–19 (Duke, CGMacros)
  scorable meals; 77–82% of people with ≥10 meals benefit. It matches the within-dataset population
  model on BUT and beats it on CGMacros at 10–39 meals. Gains are modest.
- Failed hypotheses: timestamp-quality filtering of history (no gain; API default now keeps
  low-confidence meals), log-linear Libre↔Dexcom calibration (worse), few-shot recalibration
  but→duke (worse). Filtering did improve repeated-meal reproducibility.
- Shanghai: the current figshare record states no licence; not used. No other commercially usable
  CGM + meal dataset was found (`documentation/metabolic-intelligence-data-rights.md`).
- Prospective validation protocol: `documentation/prospective-validation-protocol.md`, draft only;
  needs ethics, regulatory, registry and DPIA approvals before any client is enrolled.

**Verification (this phase)**
- SQLite: 117 passed, 2 skipped. PostgreSQL 16: 118 passed, 1 skipped.
- ruff, format and mypy are clean. OpenAPI: 157 paths, 21 under `/precision`.
- HTTP E2E: 45/45 checks on the rebuilt backend-only Compose stack (stack stopped; volume kept).
- The figures under "Done and verified (Weizmann extension)" below are from the earlier phase.

## Done and verified (Weizmann extension, earlier phase)

**Backend**
- Router `/api/v1/precision` with 19 OpenAPI paths and request examples.
- Migration `436d45658528`: upgrade/downgrade round-trip and `alembic check` are clean.

**Tests and checks**
- SQLite: 101 passed, 2 skipped.
- PostgreSQL 16: 102 passed, 1 skipped.
- ruff, format and mypy are clean.

**Container stack (backend-only Compose)**
- Migrations run to head and readiness returns 200.
- HTTP E2E: 38/38 checks across the 16 acceptance steps, including negative variants
  (`research/weizmann/reports/e2e-acceptance.json`).

**Science**
- `documentation/weizmann-extension-results.md` covers population models, personalization,
  ablation, external validation, response-definition sensitivity, food memory and synthetic
  controls.
- All numbers come from `research/weizmann/reports/*.json`.

**Evidence ledger**
- 67 A-records are kept, 6 of them gaining a `weizmann_review` access status.
- W1–W3 are added, for 70 records in total.

**Data**
- Data acquisition and governance are documented in
  `documentation/weizmann-extension-data-acquisition.md`.

## Main findings (negative findings kept)

**CGMacros, unseen individuals**
- CatBoost reaches iAUC R 0.60 and R² 0.36.
- Carbohydrate-only reaches R 0.16.
- Microbiome adds no value: +3.2 MAE, CI includes 0.

**Duke and external validation**
- Duke R² is at most 0.13.
- No external transfer.
- Duke→BUT R² is near zero, and the NHANES PHQ-9 null results from Phase 4 are preserved.

**Personalization**
- On CGMacros, a shrunken individual offset gives small gains (k=10: −10.5 MAE [−17.6, −3.6]).
- On Duke there is no gain.
- k=40 is not evaluable.

**Synthetic controls**
- The heterogeneous scenario detects a gain.
- The null scenario does not (n=100 and n=1000).

## Not done / limits (do not overstate)

**Calibration and modelling**
- No trusted population prior is installed, so population-based experimental calibration abstains
  by design. The individual-only pathway works without one.
- CGMacros is CC BY-NC-SA, so no CGMacros-trained artifact may be deployed commercially.
- No prospective or interventional validation has been done, and nothing shows clinical efficacy.
- Nothing has regulatory approval or is production-ready.

**Data access**
- HPP and the Weizmann/DayTwo data were not accessed.
- Shanghai is blocked by the release/rights guard; its current record states no licence.

**Infrastructure and frontend**
- The full Compose stack (Redis, object storage, frontend) was not re-verified.
- The frontend is untouched; API changes are additive only.
- The backend-only stack containers are stopped and their volume is kept.
