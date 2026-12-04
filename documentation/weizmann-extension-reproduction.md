# Weizmann extension — reproduction

All commands run from `platform/`. Python 3.12 and uv are required. Use `UV_SYSTEM_CERTS=1` (not the
deprecated `UV_NATIVE_TLS`) behind a TLS-inspecting proxy.

## 1. Environment

```bash
uv sync --frozen --extra ml --extra research --extra neuro   # full research/test environment
export PYTHONPATH=backend:.
```

- The API itself needs only the core dependencies; see section 6.
- With only the `ml` extra, test collection fails (`networkx` missing). This is a pre-existing
  baseline finding.

## 2. Tests and static checks

```bash
uv run ruff check backend ml scripts && uv run ruff format --check backend ml scripts
uv run mypy backend/app ml scripts
uv run pytest -q                                            # SQLite: 101 passed, 2 skipped
TEST_DATABASE_URL=postgresql+psycopg://USER:PASS@localhost/bh_test uv run pytest -q
                                                            # PostgreSQL 16: 102 passed, 1 skipped
```

- The test database name must contain `test`.
- Do not run two suites against the same database at the same time.
- The single PostgreSQL skip and the two SQLite skips are the absent offline model artifact and
  SQLite-only conditions recorded in `BASELINE.md`.

## 3. Data (not redistributed; `research/raw/` is gitignored)

| Dataset | Command | Verification |
|---|---|---|
| Duke BIG IDEAs 1.1.3, BUT CGM 1.0.0 | `uv run python scripts/research_download_cgm.py` | PhysioNet SHA256SUMS (34 + 133 files) |
| CGMacros 1.0.0 | `uv run python scripts/weizmann_download_cgmacros.py` | archive SHA-256 `05c8b0e6…` from SHA256SUMS; licence from the PhysioNet licence page because the S3 LICENSE.txt mirror is empty |
| Swiss FSVO V7.1 | manual download from naehrwertdaten.ch, then `scripts/import_swiss.py WORKBOOK --version 7.1 --mapping documentation/swiss-v7.1-mapping.json` | SHA-256 `323bae2e…` (identical to Phase 4) |

- **Shanghai:** the download script deliberately stops with "Shanghai release or rights changed".
  This is a guard, not a bug.
- **CGMacros:** CC BY-NC-SA 4.0. Use is non-commercial research only. Do not build deployable
  artifacts from it. Meal photographs are not extracted.

## 4. Scientific evaluation

```bash
uv run python scripts/weizmann_evaluate.py            # about 2.5 min on 4 CPUs; --quick for a smoke run
uv run python scripts/weizmann_synthetic_validation.py --n 100
uv run python scripts/weizmann_synthetic_validation.py --n 1000 --out /tmp/synthetic-1000.json   # about 3 min
uv run python scripts/weizmann_update_ledger.py       # idempotent
```

- Outputs go to `research/weizmann/reports/*.json`. They contain aggregate metrics only.
- Seeds are fixed (7 for evaluation, 2026 for journeys). Hyperparameters are fixed in the scripts.
- Re-running gives identical numbers on the same library versions.
- CatBoost writes `catboost_info/` (gitignored). Delete it afterwards.

## 5. Backend-only container stack and HTTP acceptance

```bash
# Behind a TLS-inspecting proxy, pass its CA as a build secret.
DOCKER_BUILDKIT=1 docker build --network host -f Dockerfile.backend \
  --secret id=proxy_ca,src=/path/to/ca.crt -t betterhealth-backend-api:dev .
docker compose -f docker-compose.backend.yml up -d --no-build
curl -s http://127.0.0.1:3000/health/ready              # {"status":"ready",...}

# Synthetic admin; development databases only. Upserts the admin with the generated
# development password (scripts/dev_credentials.py -> .local/dev-credentials.json).
uv run python scripts/weizmann_e2e.py --print-bootstrap-sql | \
  docker compose -f docker-compose.backend.yml exec -T db psql -q -U betterhealth -d betterhealth
NO_PROXY=127.0.0.1,localhost uv run python scripts/weizmann_e2e.py   # 56/56 checks
docker compose -f docker-compose.backend.yml stop        # keeps the named volume
```

- **Image:** about 1.5 GB. It contains no Node, GPU, CatBoost, XGBoost, PyMC or MNE.
- **Ports:** bind to 127.0.0.1 only.
- **Credentials:** development-only placeholders that production settings reject.
- **Volume:** the stack uses its own volume (`backend-postgres-data`). Never pass `-v` to `down`
  unless you intend to delete it.
- **Re-runs:** the E2E script tags every account and food per run, so it can be repeated against the
  same database.

## 6. API surface

All new endpoints are under `/api/v1/precision` (OpenAPI tag "precision nutrition", with request
examples in `documentation/openapi.json`). Regenerate the OpenAPI document and ERD with
`uv run python scripts/generate_artifacts.py`.

| Endpoint | Purpose |
|---|---|
| `POST/GET /challenge-protocols` | Clinician-configured standardized meals |
| `POST /patients/{id}/challenges` | Schedule a challenge (eligibility-reviewed) |
| `GET /patients/{id}/challenges` | Challenges and repeatability |
| `POST /challenges/{id}/record`, `/invalidate` | Record or invalidate a challenge |
| `GET /patients/{id}/calibration?days=14` | Measured completeness; never imputes |
| `GET /patients/{id}/responses?convention=` | Measured responses, groups, ICC |
| `GET .../responses/{meal}/sensitivity` | Clinician only |
| `POST /patients/{id}/comparable-meals` | Comparable-meal retrieval |
| `POST /patients/{id}/prospective-meals` | Never records a meal; statuses: measured / comparable / experimental / insufficient / out-of-distribution / abstained; `evidence_class` per alternative (results §16) |
| `GET /patients/{id}/nutrient-targets` | Conventional; needs clinician confirmation |
| `POST /recipes/{id}/profile` | Recipe slot and preparation metadata |
| `POST /patients/{id}/plans/weekly` | Modes A/B/C; mode C is a non-approvable `research_draft`. Each meal has an `evidence_class`; mode B admits only `observed_reliable` responses unless `include_variable_observed_responses` is true; mode C falls back to reliable observed responses where the model abstains (results §16) |
| `GET /plans/{id}/explanation` | Plan rationale and constraints |
| `POST/GET /patients/{id}/calibrations` | Research consent and clinical/research role required |
| `GET /patients/{id}/model-uncertainty` | Uncertainty of the experimental calibration |
| `GET /patients/{id}/progress` | Descriptive monitoring |
| `GET /patients/{id}/report` | Longitudinal report |
| `POST /patients/{id}/metabolic-psychiatry` | Exploratory, BH-corrected, no decisions |
| `GET /research/{report}` | Read-only aggregate reports |
| `GET /patients/{id}/response-quality` | quality-v1 per meal: timestamp confidence, contamination flags, usability, reproducibility. Descriptive; normal patient access and consent rules; `exclude_low_timestamp_confidence` defaults to false; `quality_version` = `quality-v1` (default) or `quality-v2` (opt-in) |
| `GET /patients/{id}/prospective-evaluation?split_at=` | Pre-specified Primary-2 evaluation of one participant (history before, test after the split). Research consent plus clinical/research role; research-only |
| `POST /calibration-protocols/design` | Clinician only. calibration-protocol-v1 schedule, expected information (assumed scorable fractions) and alternatives; 422 when infeasible. `preset`: `default` (unchanged) or `recommended` (3 low-fat reference repeats, 7 logging days, independent timestamps; results §15) |
| `POST /patients/{id}/meal-starts` | Start-of-meal confirmation; the server sets `server_received_at`. `capture_mode` `realtime` or `offline_queue`; optional photo metadata, `challenge_id`, `meal_id`. Future or >14-day-old client times give 422 |
| `POST /patients/{id}/meal-starts/supervised` | Assigned clinician records a staff-observed start (in person or video call) |
| `POST /meal-starts/{id}/link`, `/meal-starts/{id}/corrections` | Append-only: each creates a superseding row; superseded rows give 409 |
| `GET /patients/{id}/meal-starts`, `/patients/{id}/meal-timing` | Active confirmations; timing provenance per meal (`meal-timing-v1`) |
| `POST/GET /patients/{id}/study-periods` | Study phases; clinician plus research consent; overlaps give 409 |
| `GET /research/studies/{key}/export` | Administrator or researcher. Pseudonymised, research-consenting participants only, relative times, calibration and evaluation meals separated, no predictions |
| `GET /patients/{id}/calibration-progress?days=14` | `calibration-progress-v1`: completeness by day, repeated meals with evidence classes, measurement quality, remaining requirements with their basis, and what is not established (results §14). Descriptive; normal patient access |
| `POST /patients/{id}/calibrations` with `method: individual-only-v1` | Learns only from the patient's own measured responses; no population prior. Abstains below 3 usable responses; estimates carry 90% intervals or abstain |

Plan approval stays on the existing `POST /api/v1/nutrition/plans/{id}/approve`, which accepts only
status `draft` (exact version).

## 7. Metabolic-intelligence phase (commercial data, transfer, individual learning)

All commands run from `platform/` with `PYTHONPATH=backend:.`. They reuse `research/raw/{duke,but,cgmacros}`; nothing is downloaded. Hall 2018 needs the four small supporting-information files listed in `research/raw/hall2018/SOURCE.md` (download them from journals.plos.org, `article/file?type=supplementary&id=10.1371/journal.pbio.2005143.s0NN`, and check them against `SHA256SUMS.txt`, which is reproduced in the data-rights document).

```bash
uv run python scripts/individual_learning_evaluate.py   # ~70 s -> research/metabolic-intelligence/reports/individual-learning.json
uv run python scripts/metabolic_transfer.py             # ~75 s -> research/metabolic-intelligence/reports/transfer.json
uv run python scripts/build_commercial_prior.py         # Duke+BUT prior + .sha256 + manifest; never installs
uv run python scripts/standardized_meal_evaluate.py     # <1 s -> reports/standardized-meals.json (Hall 2018, CC BY 4.0)
uv run python scripts/calibration_window_evaluate.py    # ~25 s -> reports/calibration-window.json
uv run python scripts/prospective_sap_dry_run.py        # ~150 s -> reports/prospective-sap-dry-run.json
uv run python scripts/quality_v2_evaluate.py            # ~25 s -> reports/quality-v2.json
# Optional, explicit only: --install [--force] copies it to <MODEL_ARTIFACT_ROOT>/precision/population-state.json
```

If the Docker daemon is not running in a fresh container, start it with `dockerd > /tmp/dockerd.log 2>&1 &` before building.

### 7.1 Resuming after an environment time limit

The Docker daemon runs as a background process and is stopped when the session's time limit is reached. To resume:

1. Start the daemon: `dockerd > /tmp/dockerd.log 2>&1 &`, then wait until `docker info` answers.
2. Check that the database volume still exists: `docker volume ls | grep backend-postgres-data`. Never pass `-v` to `down`.
3. Start the stack: `docker compose -f docker-compose.backend.yml up -d --no-build`, then `curl -s http://127.0.0.1:3000/health/ready`. It should report `"clinical_activation": false`.
4. Rebuild the image only after backend code changes (section 5), then run the E2E script.
5. Research reports in `research/metabolic-intelligence/reports/` are committed; re-run a script only when its inputs or code change.

The fourth-session work (calibration progress, evidence classes, recommended preset, protocol v0.2) adds no script and no migration. The release-candidate work adds migration `067a70208bee` (applied automatically by the container at start), `scripts/verify_provenance.py` and `scripts/make_release_backup.sh`.

```bash
uv run python scripts/verify_provenance.py            # -> reports/provenance-verification.json; exit 1 on failure
bash scripts/make_release_backup.sh backend-v0.2.0-rc2 release   # private; needs the stack running (pg_dump)
```

Release notes: `documentation/release-backend-v0.2.0-rc2.md` (maintenance) and `documentation/release-backend-v0.2.0-rc1.md` (functionality). Integration with Phase 5: `documentation/phase5-integration-guide.md`.

Readiness: `documentation/backend-readiness-assessment.md`. Results: `documentation/metabolic-intelligence-results.md`. Rights: `documentation/metabolic-intelligence-data-rights.md`. Prospective protocol (draft, unapproved): `documentation/prospective-validation-protocol.md`.
