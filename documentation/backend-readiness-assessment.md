# Backend readiness assessment: precision nutrition and individual metabolic learning

**Date:** 2026-12-04 (updated for release candidate `backend-v0.2.0-rc2`, a maintenance release over rc1). **Scope:** the backend under `platform/` on branch `claude/dreamy-galileo-xmbam9`; the frontend was not developed or assessed.

**Overall verdict.** The backend is a tested **research and pilot-preparation platform**. It is not production-ready, has no regulatory approval, and has shown no clinical efficacy. Clinical activation is **disabled** (`clinical_activation: false` at `/health/ready`; enabling it requires a review reference by configuration). It must stay disabled until the prospective study (`documentation/prospective-validation-protocol.md`, draft v0.2) and the approvals in section 4 are complete.

**Evidence for this assessment:**
- Tests: SQLite 129 passed, 2 skipped. PostgreSQL 16: 130 passed, 1 skipped (including migration tests).
- Security: pip-audit found no known vulnerabilities (after upgrading `cryptography` to 50.0.2); bandit found no medium or high findings (3 low); the source secret scan is clean; access-control tests cover the new endpoints. Development credentials are generated per machine; no password is committed (retired ones remain in Git history).
- Provenance: `scripts/verify_provenance.py` reports `verified`.
- ruff, format and mypy are clean.
- HTTP E2E: 56/56 checks against the rebuilt backend-only container stack, on the preserved development database.
- OpenAPI: 166 paths, 30 under `/api/v1/precision`. Alembic head: `067a70208bee`.
- All of this was run on synthetic accounts and public research data. No real client data has passed through the system.

## 1. Completed functionality (tested; descriptive or rule-based)

These features use measured data and fixed rules. They make no prediction. "Completed" means implemented and tested, not clinically validated.

| Area | Functionality | Where |
|---|---|---|
| Measured responses | 2-h iAUC per meal (`iauc-v1…`, byte-compatible), harmonised convention alongside, repeated-meal groups, reproducibility (CV, ICC) | `/patients/{id}/responses`, `app/precision/memory.py` |
| Evidence classes | Every response statement is labelled observed (reliable / variable / single), estimated (own comparable meals, no model) or experimental | `app/precision/evidence.py`, results §16 |
| Data quality | Timestamp confidence (quality-v1 default; quality-v2 opt-in), contamination flags, sensor metadata, usability; never changes meal times | `/patients/{id}/response-quality` |
| Calibration progress | Completeness by day, repeated meals, measurement quality, remaining requirements with their evidence basis, items not established | `/patients/{id}/calibration-progress` (`calibration-progress-v1`) |
| Clinical prerequisites | Verified intake, CGM coverage, labs, medication review, standardized challenges | `/patients/{id}/calibration` |
| Meal timing provenance | Server-generated receipt time for start-of-meal confirmations; staff-observed (supervised) starts; offline queue with delayed-upload flags; append-only corrections; rejection of future or stale client times; classes verified versus self-reported (`meal-timing-v1`) | `/patients/{id}/meal-starts…`, `/patients/{id}/meal-timing` |
| Missing and late data | CGM gaps and days without readings, unscored meals and overdue structured meals reported, never imputed; responses recomputed automatically when delayed CGM arrives | `/patients/{id}/calibration-progress` |
| Prospective-study support | Study periods; pseudonymised, consent-filtered export separating calibration and evaluation meals; full 14-day protocol exercised through the API in a test | `/patients/{id}/study-periods`, `/research/studies/{key}/export` |
| Calibration protocol design | 14-day schedule, `default` and `recommended` presets, expected information with assumption basis | `POST /calibration-protocols/design` |
| Standardized challenges | Clinician protocols, eligibility review, recording (±5% composition), invalidation, repeatability | `/challenge-protocols`, `/challenges/…` |
| Prospective meal comparison | Measured, comparable and (gated) experimental evidence per alternative; no score, no ranking; never records a meal | `POST /patients/{id}/prospective-meals` |
| Planning | Constraint-based weekly plans: mode A (conventional) and mode B (reliable observed responses only, no model). Exact-version clinician approval before patient visibility. Allergen review, medication acknowledgement and ketogenic authorisation enforced | `/patients/{id}/plans/weekly`, `/nutrition/plans/{id}/approve` |
| Governance | Tenant and assignment checks, consent gating, audit of clinical reads and writes, licence guard against non-commercial priors in staging/production | `app/precision/routes.py`, `_population_state` |

**Known limits of completed parts:**
- Within-person reproducibility is low even for standardized meals (median CV 44%; results §10.3). Observed responses are therefore shown with their spread, and only `observed_reliable` ones drive mode B plans.
- Neither timestamp-confidence rule set is validated against known meal times (results §13).
- The reliability criterion (CV ≤ 35%) is a design choice, not an empirically validated threshold.

## 2. Experimental functionality (research-only; not for clinical use)

These features are available only with patient research consent plus a clinical or research role. They are never shown to patients and are withheld from clinical exports.

| Functionality | Evidence | Status |
|---|---|---|
| Individual-only learners (`individual-only-v1`: Bayes, Kalman, ridge, auto, repeated-meal, similar-meal) with 90% intervals and abstention | Beat the person's own mean from ≥ 10 usable responses on three public datasets, retrospectively (results §4.4, §14) | Prospectively unvalidated |
| Experimental estimates in prospective comparisons and mode C plans | As above; mode C falls back to reliable observed responses where the model abstains | Mode C plans are non-approvable `research_draft`s |
| Per-participant prospective evaluation (`prospective-sap-v0.1`) | Dry run on BUT: 78% benefit; low power for modest effects (results §12) | Analysis code fixed for the pilot |
| Commercial population prior `population-prior-duke-but-v1` | Weak external validation (Spearman 0.00 on Hall 2018) | Built, **not installed**; research comparator only |
| quality-v2 timestamp rules | Fewer false alarms on timed meals, loses late-logging signal (results §13) | Opt-in only |
| Metabolic-psychiatry view | Exploratory, BH-corrected | No composite scores, no decisions |

Not built and not to be built without new evidence:
- a DayTwo-style meal score;
- an allostatic or mismatch score;
- autonomous diagnosis or medication decisions.

## 3. Failed or unestablished (kept on record)

The full list is in results §8 (items 1–15). The main points:
- No population model transfers between public datasets (results §3).
- Timestamp-quality filtering did not improve learning (results §5.2).
- One-replicate personal meal rankings are no better than population rankings (results §10.4).
- The minimum useful calibration is unknown beyond 7 days or about 40 responses, and has not been established prospectively at all (results §14.2).
- The recommended lower-burden protocol gives less model information than the default (results §15).

## 4. External dependencies (outside this codebase; none obtained)

| Dependency | Needed for | Status |
|---|---|---|
| Ethics committee approval (Swiss Human Research Act expected to apply) | Any study with clients | Not requested |
| Medical-device qualification and classification advice (Swissmedic/EU) | Any clinical use of experimental estimates | Not requested |
| Trial registry entry, DPIA, controller/processor agreements | Study start | Not done |
| Clinician and biostatistician review of protocol v0.2 | Study start | Not done |
| CGM data integration with a commercial provider | Real-world data intake | Only CSV import and a Nightscout adapter exist; no commercial CGM agreement or tested live integration |
| Meal photo storage and a verified capture time | Corroborating structured-meal timing | Photo metadata only (device-supplied); server receipt and staff-observed times are the verified clocks |
| Allergen review of the Swiss V7.1 foods used in planning | Automatic planning | Incomplete; planning stays blocked for unreviewed foods |
| Security programme (penetration test, threat model, secret manager, key rotation, separate DB roles) | Handling real data | Open items in `security-and-regulatory-readiness.md` |
| Commercially licensed training data beyond Duke, BUT and Hall | Any population model | None found; HPP/Weizmann/DayTwo not accessed; Shanghai has no licence; CGMacros is non-commercial |
| Full Compose stack (Redis, object storage, frontend) re-verification | Deployment | Not re-verified in this phase |

## 5. Conditions before clinical activation

All of the following, at a minimum:

1. Protocol v0.2 approved, registered and completed.
2. Primary 2 met, with 90% interval coverage of 0.85–0.95 and no safety signal (protocol decision rule 1).
3. Independent replication.
4. A regulatory determination for the decision-support software.
5. The security and data-protection gates in `security-and-regulatory-readiness.md` closed.

**If Primary 2 is not met:** measured-response personalisation (evidence class `observed_reliable`, planner mode B) remains the only personalised mode. That mode needs no predictive model, and its use in client care still requires the clinical-governance approvals above.
