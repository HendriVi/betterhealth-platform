# BetterHealth Phase 4 — executed delivery

This phase delivers a functioning descriptive client/clinician product slice in the existing repository. **It is a synthetic development demonstration, not a released clinical service.** The complete Phase 4 specification is not fulfilled: the operational, supplier, production and evidence-review gaps below remain open. No real patient, payment, medical order, external deployment or clinical model promotion occurred.

## Implemented and verified

One shared React/TypeScript application uses the existing FastAPI authentication, patient assignments, consent, measurements, nutrition optimizer, research gates and audit services. Client pages cover Today, Meals, Health, Plan, Progress and Settings; clinician pages cover authorized patients, Overview, filtered Timeline, Nutrition/CGM, Records, Hypotheses, Plans and Treatments. Forms persist through actual APIs and refresh; the interfaces are not static mockups. Built assets are served by FastAPI on the same origin. English is implemented; German navigation is a partial foundation.

The supplied warm off-white/olive/charcoal tokens, restrained system typography, desktop sidebar, mobile navigation, accessible labels/dialogs and readable chart tables are implemented. The named approved PNG/PDF assets and BEIDS archive were not supplied in the workspace; pixel matching is not claimed. Actual running screens are under [screenshots](screenshots/). Original assets remain necessary for final visual comparison.

Ten new relational tables and migration `4d51677394e1` persist care episodes/history, corrected diary entries, laboratory review, catalog offers, entitlements, checkouts, webhook receipts and diagnostic orders/events. Episode transitions enforce consent, intake, measurement and exact plan-approval requirements with optimistic versions. The clinician can revise an existing episode while preserving state/history. Configurable standardized challenges are supported through the API; their full scheduling UI remains open.

Meal logging supports real food search, grams/preparation/time confirmation, repeat/correction, missing-aware nutrient composition and actual CGM plots. The measured-response API uses the existing independently tested iAUC implementation, excludes inadequate and overlapping windows, groups comparable meals and reports repeat count/dispersion. It returns no fabricated prediction or arbitrary meal score. The four-item anchored check-in, sleep, activity, medication/adherence and adverse-event diary writes normalized measurements where applicable. Corrections preserve original entries and superseded observations.

Clinical forms provide intake verification, CSV CGM import, manual bloodwork/review, optional microbiome import, processed HRV entry, source-aware records, competing explanations with support/counterevidence/evidence IDs/cost/review criteria, conventional OR-Tools plan drafting and exact-version approval, treatment/adverse-event records, package assignment and manual diagnostic fulfillment. The patient sees only approved clinical plans; experimental derived results are withheld from patient UI and ordinary exports. Existing research, model abstention, consent and rollback behavior remains tested.

Browser sessions use HttpOnly access/refresh cookies, same-origin CSRF checks and shared session renewal across concurrent requests. Local signup, single-use verification/invitation/recovery and reset revocation work without pretending to send email. Production enrollment/recovery remains disabled. Existing tenant/assignment/MFA controls are retained. Clinical PHQ item-9 review flags and adverse-event acknowledgment are visible; the application explicitly states that it is not continuously monitored.

Sandbox commerce persists CHF offers, explicit price confirmation, eligibility, expiring subscriptions/packages, no duplicate premium purchase for covered patients, signed/replay-checked/idempotent local events, cancellation at period end and refund revocation. A real entitlement gates optional weekly logged-nutrient analytics. Own records, diary, safety and export remain accessible independently of payment. Diagnostics require clinical authorization before checkout and real entered/verified laboratory references before final result stages. No laboratory/provider connection is fabricated. Business reporting returns observed synthetic counts, zero real revenue and unknown costs instead of invented margins.

## Executed checks

Final commands, output excerpts, hashes and timings are recorded in [verification.json](../research/phase4/reports/verification.json). The baseline before extension was 80 PostgreSQL tests and 79 SQLite tests plus one PostgreSQL-only skip. New coverage checks browser auth/CSRF/recovery, actual daily records/corrections, tenant boundaries, episode approvals/history, sandbox webhooks, entitlement and fulfillment gates, safety visibility, exports and reviewed erasure.

Final checks passed: **86 PostgreSQL tests** (18 warnings, 41.65s), **85 SQLite tests plus one PostgreSQL-only skip** (13 warnings, 34.63s), Ruff lint/format (141 files), mypy (125 source files), frontend TypeScript and Prettier, and Compose configuration validation. Dependency deprecations/exploratory statistical warnings remain recorded. A repeated browser run from the same IP hit the existing 30-auth-requests/minute limiter (HTTP 429 at browser/config); its failure log is retained. The final acceptance run must be read with its own result record, rather than treating every intermediate attempt as successful. Frontend verification includes a production build, **four unit checks** and **three Playwright journeys** (21.592s) against the real API and selected desktop/mobile Axe checks. A bounded source credential-pattern scan found no matches; npm audit reported zero known vulnerabilities at execution time. Neither is an independent security audit. The journeys cover saved daily records, a clinician episode revision and nutrition approval visible to the client, and external signup/verification/sandbox upgrade/cancellation. Zero automated accessibility violations on these selected pages is not a full accessibility audit. Screenshots are taken by those tests.

PostgreSQL tests include migration upgrade/check/downgrade/re-upgrade/no-drift against a separate clean database. A separate `pg_dump -Fc`/`pg_restore` round trip preserved one synthetic patient and one HbA1c observation, including value 5.4 and unit %. This does not establish production encrypted-object/key recovery, RPO/RTO or disaster recovery.

The ordinary locked-dependency application image built without mounted host site-packages (image SHA256 `ae22cb0da72892ea7af723df8ed25acfa68925f6956707828e3f0fb014f5c11e`). That image predates the final frontend scroll-position adjustment and documentation/check-script changes; it was removed after recording the build to reclaim disk. The final source needs a fresh clean image build/startup on a host with sufficient space before release. Exact final image/startup outcomes are in verification.json. Full exact upstream Compose clean startup remains unverified after storage exhaustion on this 7.9GB rootless VFS machine. The Phase 3 override result is preserved separately and is not relabeled final-stack validation. GitHub Actions was extended but was not executed remotely during this task. No production vulnerability scan or penetration test is claimed.

## Data actually processed and scientific results

The existing public-data cache was reused to execute all **five notebooks in an isolated copy**, without overwriting prior model artifacts/reports. The new outputs are in [Phase 4 reproduction](../research/phase4/reproduction/) and [comparison](../research/phase4/reports/reproduction-comparison.json). This is reproduction using previously evaluated cohorts, not fresh external validation. No new restricted participant dataset was obtained and no improved clinical model was trained or promoted.

| Result | Reproduced value | Interpretation |
|---|---|---|
| NHANES conventional PHQ-9 MAE | 2.552585 | Temporal-cycle benchmark. |
| NHANES with metabolic predictors MAE | 2.556298 | Slightly worse; no added predictive benefit. |
| 2017 Bayesian nominal 95% coverage | 90.414% raw; 94.914% calibrated | Calibration improved through wider intervals. |
| Mean interval width | 14.2001 → 20.0944 PHQ-9 points | Approximately 41.5% wider; lower bounds remained negative. No useful-treatment-selection conclusion. |
| Individual acute response calibration | No consistent improvement at 5/10/20/40 meals | BUT at 40 meals has only two patients; Duke has none. Cohort counts and patient bootstrap intervals remain explicit in reports. |

Earlier Duke→BUT near-zero/negative R² findings remain preserved. A2 literature correlation is not BetterHealth performance. Observational associations and uncontrolled before/after changes are not causal treatment effects.

**1,216 Swiss FSVO v7.1 food records** were actually imported from the previously downloaded public workbook into the synthetic demo database. SHA256: `323bae2eecd639d2c3b3bf3797d30b1426ccb0253fb62810f522778b38089196`. Source attribution and import output are in [swiss-import.json](../research/phase4/reports/swiss-import.json). Trace/unknown nutrients remain missing. Imported foods have unreviewed allergens and are excluded from automatic plan candidates until curated. The workbook is not redistributed.

All 67 supplied evidence records are in the ledger. Five received independent selected primary-source review this phase; **62 remain screening-only**, and no source is certified as read in full including all supplements. [Reading coverage](phase4-evidence-ledger.md) and [per-source coverage map](phase4-evidence-coverage.json) distinguish primary facts, supplied summaries and our implementation decisions. All automatic clinical-rule activation remains closed.

## Milestones and remaining scope

| Milestone | Outcome |
|---|---|
| Preserve baseline/source/research and reproduce checks | Passed within the documented reproduction scope; baseline commit `fae7d8a`. |
| Persistent care workflow and measured-response nutrition | Functional; advanced challenge scheduling and full lifestyle prescription UI remain partial. |
| Shared connected client/clinician interfaces | Functional, exercised end to end; complete questionnaire administration, food photos/voice, rich recipe/food-swap management, reminder scheduling and all specialist editors remain open. |
| Entitlements/test commerce/manual diagnostics | Functional local sandbox; real provider, renewal, external referral/provisioning and supplier contracts remain blocked. |
| Evidence review/research | Five notebooks reproduced and 67-source ledger delivered; full systematic review and prospective clinical validation incomplete. |
| Production readiness | Blocked: see [release gates](phase4-release-gates.md). Full exact Compose startup remains unverified. |

Production requires verified mail/payment credentials, recurring billing and legal terms, contracted laboratories and clinical review, external-to-clinical-service account referral, independently protected keys, production TLS/hosting/data residency, least-privilege operational roles, malware scanning, tamper-evident audit storage, MFA/recovery operations, staffed escalation and country-specific support, retention/DPIA/medical-device/legal review, vulnerability testing and complete restore drills. Staging/production product endpoints default closed pending an independent review reference; this flag alone is not approval. No real patient should be enrolled based on this delivery.

Pricing (Premium CHF 29.90/30 days; CGM CHF 590 in the seed) is illustrative sandbox configuration, not an available contracted service or demonstrated demand. No recurring software purchase was made. Contribution margin, acquisition costs, clinician time savings and willingness to pay have not been measured. [Prospective feasibility pilot](phase4-pilot.md) specifies how to measure them with conventional/lower-cost comparators, independent review and required approvals before recruitment.

## Reproduce and inspect

Use [phase4-reproduction.md](phase4-reproduction.md) and `scripts/start_phase4_demo.sh`. The helper creates a separate demo SQLite database, migrates/seeds, builds the frontend and serves it; the equivalent manual stages were executed. The complete helper itself was syntax-checked, not run as a fresh installation. Two contrasting synthetic journeys use `synthetic-patient-01@example.com` and `synthetic-patient-02@example.com`; clinician `synthetic-clinician@example.com`; local password `SyntheticLocalOnly123!`. These credentials are for development only. No raw research data, clinical database, secrets or copyrighted paper files belong in a public release.

See updated [OpenAPI](openapi.json), [ERD](database-erd.md), [design/component guide](phase4-design-system.md), [frontend contract](frontend-integration.md), [third-party inventory](../THIRD_PARTY.md) and the [exact changed-file inventory](../research/phase4/reports/changed-files.txt). The complete original specification remains in phase4-master-specification.md so unresolved requirements are reviewable.
