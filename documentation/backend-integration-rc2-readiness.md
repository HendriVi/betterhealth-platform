# Unified Phase 5 / metabolic backend rc2 readiness

Integration date: 4 December 2026. **Clinical activation, product activation and pilot activation remain disabled.** Synthetic staging is for software review only. No clinical validation or regulatory compliance is claimed.

## Provenance and preserved state

The supplied 411-file source tree exactly matches commit `6ee5388263d7233a8778f58ea015868c69737a7f` in `HendriVi/betterhealth-website`. Its archive SHA256 is `9f8c2f204aca21d5d7456fddaca7b63fc6a0e34e70a9f73ef0a5e27971b20fff`. Comparison against the common Phase 4 baseline found 304 identical, 28 changed and 79 added files. Phase 5's previously uncommitted implementation was preserved as `4bef89a5563fccb8171b5f55afa60e0100d433b5` before integration. No remote branch was modified.

A private, authenticated encrypted pre-integration snapshot was restored/read back and verified against **1,358 file hashes**. Consistent copies of both existing SQLite databases passed integrity checks. The snapshot contains source, repository history and private development artifacts; its directory and key are outside the web root and Git. The original legacy-volume archive and all ten preserved volumes remain intact. Backup location, ciphertext hash and verification details are in the local integration baseline report; never publish the archive or its keys.

The 77 historical scientific artifacts listed in `scientific-preservation.json` remain byte-identical. Frozen upstream reports are retained as supplied. New verification outputs are stored separately under `research/phase5-integration/reports/`; no old research result was replaced with a new result.

## One application

The existing FastAPI application includes the additive precision and study routers. The original authentication, MFA, consent, clinician assignment, tenant isolation, billing, entitlements, diagnostics, pilot operations and neurotechnology workflows remain in place. There is one patient store, one nutritional-plan/approval store, one frontend and one API. The upstream backend-only Compose files are retained as reference material, not deployed as another product.

Added functionality includes named v2 measured-response conventions, response quality and repeatability, whole-meal response memory, prospective descriptive meal comparisons, individual-only research calibration, protocol design, explicit meal-start confirmation/corrections, clinician-assigned challenges, recipe planning profiles and constrained multi-day planning. No new experimental algorithm was introduced. The first 155 lines of the v1 glucose processor remain unchanged from the common baseline.

Client Meals exposes past whole-meal ranges, completeness, explicit start capture/linking/corrections, assigned challenges and descriptive comparison. Comparisons do not log consumption or assign scores. Clinician Nutrition & CGM adds recipe curation, calibration design, authorized challenges, supervised starts, conventional/measured weekly candidates and consent-gated individual research evaluation. Weekly plans render ingredient quantities, daily nutrition, shopping lists, rationale and limitations in the existing care-plan workflow. Therapeutic ketogenic authorization is enforced by the API and is not offered as a default UI strategy.

The existing warm neutral/olive design and typography are retained. The promised external approved mockup files have not been supplied; no pixel-perfect mockup comparison is claimed. Development accounts use newly generated local credentials; previous fixed demo passwords are retired. Normal builds omit demonstration credentials. Synthetic preview builds explicitly opt into fictional account buttons; those assets must never be used for a real-patient deployment.

## Migrations and authorization

Existing Phase 5 head `851a8f258be8` and upstream head `067a70208bee` meet at empty merge revision `769654dbb045`. Applied revisions were not edited or renumbered. Eight additive tables have no naming collision with the 73 pre-existing tables. Both existing persistent SQLite databases were upgraded only after a clone rehearsal; every pre-existing row value and count remained identical. Clean PostgreSQL installation and no-drift checks are exercised by the combined suite.

The supplied guide's `alembic downgrade -1` is ambiguous at a merge. On a **disposable** database, use an explicit parent such as `alembic downgrade 851a8f258be8`, then `alembic upgrade head`. This unmerges the version row without deleting either branch's records. Never automatically downgrade a clinical database or infer that app rollback permits schema rollback.

Additional integration checks close cross-module gaps: mode C plans are consistently withheld from clinical exports, patient views, ordinary timelines and unauthorized clinician views; research consent is rechecked on reads; approval rejects research drafts even with inconsistent stored status. Challenges cannot link another patient's episode. Non-synthetic research study enrollment also requires Phase 5's pilot activation gate. Read actions for measured responses, timing, challenges, quality and calibrations are audited.

## Scientific limits and data rights

Measured responses have precedence. Mode B admits identical whole-meal repeats with n >= 2 and CV <= 35% by default; this threshold is a design convention, not a validated clinical cutoff. Context from similar meals is not interchangeable evidence. Mode C is always a non-approvable research draft. Individual calibration uses only the patient's earlier observations; research outputs require a clinical/research role and current separate research consent. Patient accounts cannot fit or request experimental predictions. No population prior is installed.

Preserved negative findings include: metabolic variables did not improve NHANES depression prediction; Duke/BUT population transfer was unreliable; repeated-meal responses varied substantially; one replicate did not improve meal ranking; timing filters did not improve individual learning; automatic sensor calibration worsened error; quality-v2 reduced some false alarms but lost late-logging signal; lower-burden calibration simulated less information than the default. Benefits beyond about 40 responses, prospective patient benefit and psychiatric treatment efficacy are unestablished. Research performance is not clinical treatment-selection validation.

Provenance verification checks the **locally available subset**, not every publisher-listed file: Duke 34/130 files and BUT 133/2498 files match recorded checksums; remaining listed files were not downloaded here. Hall and CGMacros raw data are absent in this workspace. The Swiss workbook matches its previously recorded checksum and is excluded from distribution. The frozen Duke/BUT prior is checksum-verified but uninstalled. Seven of ten present Phase 2 registered artifacts match their historical manifest. Three do not: `duke-catboost.joblib`, `duke-hierarchical.nc` and `nhanes-hierarchical.nc`. The authenticated pre-integration snapshot confirms all three current hashes were already present before integration. They remain preserved, excluded from the runtime image and uninstalled; an offline curator must reconcile lineage rather than replace the historical manifest. The upstream verifier originally returned an aggregate `verified` despite these per-file failures; this integration corrects it to return `failed` and exit 1. This is an unresolved provenance gate, not evidence that integration altered the models. CGMacros is noncommercial; Shanghai's current permission is unresolved and deployment excludes it. The historical Phase 2 acquisition registry's different Shanghai license assessment is preserved, not treated as new commercial authorization. No new real-data training or scientific performance improvement is claimed by this integration.

## Execution and deployment scope

See the numerical verification reports alongside this document. The final source retains automated development/staging/production configuration, owner-only migrations, least-privilege app/backup database roles, TLS, restricted object access, authenticated encrypted backup/restore, health checks and manual deployment/rollback controls.

The integrated image was built using the frozen core lockfile. On this 7.9 GB VFS host, ordinary Compose needs additional root-filesystem copies that exceed available disk. Only one identified 445 MB rebuildable app cache was removed after preserving the old image; legacy volumes were not removed. Actual built image filesystems and real PostgreSQL, Redis TLS, SeaweedFS S3, Caddy and Celery were exercised in a disposable RAM harness. This verifies image processes and service behavior, **not ordinary Docker Compose orchestration on a clean production host**. The private preview is tied to this Cloud environment's lifetime and is not durable hosting. The workflow-dispatch runtime verification job is supplied for an adequately sized independent runner; no remote CI execution is claimed.

## Open release requirements

- Independent Swiss/GDPR data-protection review, DPIA, hosting/data-residency decision, controller/processor agreements, retention/tombstone operations and incident-response exercise.
- Intended-use/medical-device classification, qualified clinical ownership, ethical approval where applicable, prospective protocol and monitoring/escalation staffing. No autonomous treatment or medication adjustment.
- Independent security assessment, real host/container OS vulnerability scan, external audit anchoring, monitoring/on-call operations and disaster recovery on the selected host.
- Clean exact production Compose startup and resource/backup schedule testing on that host; configured secrets, TLS domain, secure secret storage and certificate renewal.
- Official payment test credentials and provider-account verification, real supplier/laboratory contracts, authorized wearable/hardware access, SMTP and malware scanning. Local payment/provider adapters remain explicitly sandbox/unavailable; no live integration is claimed.
- Complete scientific appendix review and prospective external validation, dataset and code legal review, including the Shanghai discrepancy. No restricted research data may enter commercial clinical artifacts.
- Approved design mockup files and stakeholder usability review. Automated selected-page accessibility checks are not a full accessibility certification.

## Numerical verification

| Check | Fresh pre-integration baseline | Integrated result |
|---|---:|---:|
| PostgreSQL backend/security | 106 passed | 156 passed, 35 warnings, 243.34 s |
| SQLite backend/security | 105 passed + 1 PostgreSQL-only skip | 155 passed + 1 skip, 30 warnings, 189.47 s |
| Frontend unit tests | 4 passed | 6 passed |
| Full browser journeys | 5 passed | 7 passed, zero skipped/flaky; 1.6 min against actual built image / HTTPS |
| Supplied HTTP metabolic workflow | Not present | 56/56 passed against unified PostgreSQL app |
| OpenAPI | Phase 5: 157 paths; rc2: 166 | 187 paths / 221 operations; neither side lost an operation |
| Persistent migration preservation | 73 original tables in each of two SQLite databases | All original row values/counts identical after migration; 8 tables added |
| Encrypted live database/object restore | — | 81 tables, 2 encrypted objects; all counts and object checksums matched; 9,582,434 ciphertext bytes |
| Ruff / mypy | Passed | Lint and format passed; 190 Python files type checked |
| Public dependency advisory queries | Earlier reports retained | 211 Python lockfile packages, zero reported advisory matches; npm zero reported vulnerabilities |
| Historical scientific artifacts | 77 captured | 77/77 byte-identical |
| Provenance gate | Historical registry not reconciled | Fails closed for 3 pre-existing research-artifact discrepancies; dataset/prior/workbook checks otherwise passed |

Warnings include upstream scientific-library/deprecation warnings and read-only pytest cache warnings. Their full logs are retained; they are not represented as clinical validation. Advisory queries exclude OS packages and do not replace independent security testing. No new model performance metric was produced or claimed.

Initial browser runs failed from transient disk exhaustion during Docker export, concurrent bulk/API traffic, and a real legacy-plan renderer collision. The renderer fix uses the explicit planner version, with regression tests for both contracts. Final browser results and screenshots are recorded separately after rerunning the whole suite against the rebuilt image.

The final browser run also corrected an inherited assertion that reselected the next remaining draft after approval; it now verifies exactly one fewer approval form and one additional patient-visible approved plan. Multiple drafts are supported.

## Installation and review

1. Install Python 3.12 and uv, Node 24, Docker Engine and Compose; run `uv sync --frozen --extra ml --extra research --extra neuro` for the full research/test environment, or `uv sync --frozen` for core runtime/development. Run `npm ci --prefix frontend`.
2. Build ordinary frontend assets with `PYTHONPATH=backend:. uv run python scripts/build_frontend.py`. For a private synthetic-only preview, explicitly use `--synthetic-preview`; do not expose those assets as a clinical service.
3. Set protected environment files outside Git. `scripts/prepare_synthetic_stage.py` prepares isolated fictional staging credentials and local test certificates; it refuses to overwrite an existing encryption configuration. Use the actual owner-only preview URL.
4. Build `docker build -t betterhealth:integrated-rc2 .`. Set `APP_IMAGE`, protected app/migration env files and secret paths in a private Compose env file. Run `scripts/deploy_runtime.sh` with `RUNTIME_ENV_FILE` and, only for isolated synthetic staging, `SEED_SYNTHETIC=true`. The script performs owner migrations and runtime grants before starting API/worker. Use a host with enough space for image/build/VFS copies; the independent exact-Compose verification remains mandatory.
5. Run `PYTHONPATH=backend:. uv run pytest -q`, repeat with a dedicated `TEST_DATABASE_URL` whose database name contains `test`, then frontend unit/browser checks. Current generated OpenAPI and ERD are in `documentation/`. Read and apply the original integration guide together with the explicit-parent migration correction above.
6. Backups and keys stay outside the source/archive/web root. `scripts/runtime_backup.py` authenticates the complete archive before restore and requires an empty independently migrated `restore_test` database, isolated restore-test bucket, current tombstone list and explicit review reference. Never restore over a live database or automatically roll back an applied schema.

The available private review link is the owner-authenticated Cloud portal on port 3000. No external hosting was purchased or published. The synthetic account buttons are restricted to this preview build; passwords and backup keys are not delivered in a public link or source archive.

Final core image: `betterhealth:integrated-rc2`, SHA256 `f9073d204290f47dc12940cf3a6fa64e4d9e18eac2b2655cde13bbc982e7f63d`, 569,873,797 bytes, runtime UID/GID `10001:10001`. It excludes raw datasets, machine credentials, research model binaries and integration reports.
