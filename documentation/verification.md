# Latest Phase 4 verification

86 PostgreSQL tests passed (18 warnings, 41.65s); 85 SQLite tests passed with one PostgreSQL-only skip (13 warnings, 34.63s). Four frontend unit tests and three real-API browser journeys passed. Five notebooks were rerun in isolation. The ordinary application image built; container creation/startup failed from VFS disk exhaustion. Full exact Compose startup remains unverified. See [Phase 4 results](phase4-results.md) and [machine-readable checks](../research/phase4/reports/verification.json). Historical phase records below are retained for provenance.

# Latest verification: Phase 3

See [Phase 3 executed results](phase3-results.md), research/phase3/reports/verification.json and compose-smoke.json. Final Phase 3 checks: **80 PostgreSQL tests passed** (18 warnings, 29.47s); **79 SQLite tests passed, one PostgreSQL-only skip** (13 warnings, 44.29s). Ruff lint/format and mypy for backend/app, ml and scripts passed. The historical Phase 1 table below is retained for provenance; its Compose limitation is superseded for the **development override**, while the ordinary image build remains unverified. Phase 3 research used public deidentified human data; API demonstration and automated patient workflows used synthetic data only.

# Executed verification

Execution date: 2026-12-01, Python 3.12.14. Only fictional/synthetic data used.

| Check | Observed result |
|---|---|
| Complete automated suite on PostgreSQL 17.6 | 59 passed; 17 warnings; 84% aggregate statement coverage of backend/app and ml |
| Complete SQLite suite | 58 passed, 1 intentionally skipped PostgreSQL-only migration test; 12 warnings |
| Ruff lint / format | Passed at recorded final checks |
| mypy backend/app ml | Passed, 59 source files; check_untyped_defs enabled, not strict typing |
| Alembic | SQLite and PostgreSQL upgrade/downgrade/re-upgrade and no-drift checks exercised in tests; default local schema check passed |
| Swiss V7.1 workbook import | 1,216 generic foods imported into a disposable database; hash 323bae2eecd639d2c3b3bf3797d30b1426ccb0253fb62810f522778b38089196; attribution retained |
| Real S3-compatible storage | Local SeaweedFS encrypted write, authenticated readback and all-version erasure smoke check passed |
| Real background queue | Local Redis 8.2.2 -> Celery worker -> persisted completed descriptive report passed |
| Synthetic cases | 20 patients × 14 days; 4,033 CGM readings each; two profiles return observed meal-response status ok and exploratory longitudinal outputs |
| Compose configuration | Syntax validation passed |
| Complete Compose startup / application container image | Not verified: nested Docker VFS exhausted the 7.9GB filesystem. Ordinary build also encountered proxy CA trust; a secret-mounted CA retry was prevented by disk exhaustion. No successful image build is claimed. |
| GitHub Actions / external deployment | Workflow supplied; not run on GitHub, no external deployment performed |

Tests exercise authentication/refresh revocation, invitations, MFA, tenant and patient isolation, consent and withdrawal, versioned corrections/idempotency, onboarding review, missing nutrients, units, CGM formats/quality/coverage, independently calculated iAUC, fasting HOMA inputs, microbiome parsing/CLR, questionnaire scoring/escalation flags, wearable deduplication, timeline, prediction abstention and trusted inference, patient-separated/nested/chronological validation primitives, boosted models, conformal intervals, SHAP, MLflow, mixed effects, constrained optimization, approval visibility, treatment comparison, export, erasure, encrypted payloads, rate limiting, background processing, migration round trips and OpenAPI.

The acceptance integration test follows one newly created/invited fictional patient through consent, onboarding, blood/microbiome/CGM imports, meal and lifestyle/EMA logging, observed response, prediction abstention, longitudinal insufficient-data handling, candidate plan, clinician approval, treatment comparison, export and audit. The seed dataset separately exercises 14-day exploratory longitudinal output and contrasting measured meal responses. No synthetic metric is evidence of clinical predictive validity or therapeutic benefit.

Warnings include dependency deprecations and exploratory mixed-model fitting warnings; they are not silently represented as external scientific validation. No penetration test, medical validation, real-provider OAuth integration, restore drill or real-patient workflow was performed.
