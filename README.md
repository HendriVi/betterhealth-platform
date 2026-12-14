# BetterHealth platform (canonical repository)

This repository is the single integrated BetterHealth application: backend, patient app, clinician dashboard, metabolic-intelligence research code and the experimental glucose-response prototype (a reconstruction of Zeevi et al. 2015, ported from `betterhealth-website/platform/`, which is superseded). See [CLAUDE.md](CLAUDE.md) for commands and the rules this codebase keeps.

The glucose-response prototype is an **experimental research milestone**: not clinically validated, never shown to patients, never installed automatically, and refused in staging/production until dataset rights are verified. See [the prototype](documentation/zeevi2015/06-prototype.md) and the [prospective validation protocol](documentation/glucose-response-validation-protocol.md).

# Phase 4 connected application

The repository includes a working React/TypeScript patient app and clinician workspace connected to the existing backend. Run `./scripts/start_phase4_demo.sh` for an isolated synthetic demo. See [Phase 4 results](documentation/phase4-results.md), [start/reproduction instructions](documentation/phase4-reproduction.md), [actual screenshots](documentation/screenshots/), [67-source evidence ledger](documentation/phase4-evidence-ledger.md) and [release gates](documentation/phase4-release-gates.md).

Latest verification: 86 PostgreSQL tests, 85 SQLite tests plus one PostgreSQL-only skip, four frontend unit tests, three real-API browser journeys and five executed notebooks. Negative scientific findings are preserved. The ordinary application image builds; container startup/full exact Compose remain blocked by storage exhaustion in this environment. This is a development demonstration; real-patient/commercial release is not approved.

Phase 3 extensions are implemented in this repository. Read [executed results](documentation/phase3-results.md), [API integration](documentation/phase3-api.md), and [reproduction instructions](documentation/phase3-reproduction.md). The latest research shows improved interval coverage with wider intervals, **no consistent personalization accuracy gain**, and no clinical validation. Full development Compose services were verified with the documented development override; the then-unverified ordinary image build is superseded by the Phase 4 build result; startup remains unverified.

# BetterHealth backend

Functional modular FastAPI backend for a **synthetic research sandbox**, prioritizing measured-data workflows. It is not approved clinical software. No production model or patient data is bundled.

## Run locally

Python 3.12 and uv are required. The dependency lock includes optional CPU ML libraries.

```sh
cd /workspace/betterhealth-platform
uv sync --frozen --extra ml
export PYTHONPATH=backend:.
# Default local-only SQLite convenience. Compose uses PostgreSQL.
uv run alembic upgrade head
uv run python scripts/seed_synthetic.py
uv run uvicorn app.main:app --host 0.0.0.0 --port 3000 --no-access-log
```

Seed once per fresh database. Synthetic clinician login: `synthetic-clinician@example.com`, development-only password `GENERATED_LOCAL_DEMO_PASSWORD`. Twenty fictional patient accounts and two contrasting profiles are listed in `documentation/synthetic-manifest.json`. No email is sent in unconfigured development mode. Never seed staging/production or reuse development credentials.

Docker Compose starts API, PostgreSQL, Redis, worker and encrypted S3-compatible storage, with migration/bucket initialization jobs:

```sh
docker compose up -d --build
docker compose exec api python scripts/seed_synthetic.py --manifest /tmp/synthetic-manifest.json
docker compose ps
# Optional local-only tracking service
docker compose --profile ml up -d mlflow
```

API documentation: `/docs`; OpenAPI: `/api/v1/openapi.json`. The API listens on port 3000. A live preview can be started on request; no external deployment is authorized or performed.

## Verify

```sh
uv run pytest -q
uv run ruff check backend ml scripts
uv run ruff format --check backend ml scripts
uv run mypy backend/app ml
uv run alembic check
```

Tests use an isolated `/tmp/betterhealth-tests.db` by default. To exercise PostgreSQL set `TEST_DATABASE_URL` to a **disposable test database**; fixtures drop its application tables. Never point tests at a data-bearing database. Detailed executed results and remaining requirements are in `IMPLEMENTATION.md` and `documentation/verification.md`.

## Data and model tools

- `scripts/bootstrap_admin.py` securely prompts for an initial organization administrator; invite clinical accounts through the API.
- `scripts/import_swiss.py WORKBOOK --version 7.1 --mapping documentation/swiss-v7.1-mapping.json` imports licensed FSVO nutrition rows with attribution, immutable raw rows and unknown-value preservation. Review allergen metadata separately before planning.
- `ml/glucose_prediction/training.py` and `ml/validation/evaluation.py` provide offline estimator comparison, splits, conformal calibration and evaluation. No trained clinical artifact is included.
- `scripts/register_model.py` registers a trusted operator-provided experimental artifact; clinical use requires independent validation and approval gates. Never load arbitrary uploaded models.
- `scripts/generate_artifacts.py` regenerates OpenAPI, ERD and installed license/dependency inventory.

## Documentation

- [Architecture](documentation/architecture.md) and [database ERD](documentation/database-erd.md)
- [Frontend integration](documentation/frontend-integration.md) and [OpenAPI](documentation/openapi.json)
- [Scientific definitions](documentation/scientific-methods.md) and [model validation](documentation/model-validation.md)
- [Deployment/backup procedures](documentation/deployment.md)
- [Security and regulatory readiness](documentation/security-and-regulatory-readiness.md)
- [Third-party rights and restrictions](THIRD_PARTY.md)

Official wearable/CGM OAuth, AI food/voice/PDF extraction, real clinical datasets and trained models remain provider/rights/validation gates. Advanced feature expansion, production hardening, instrument permissions and scientific validation remain explicitly tracked. Conventional OR-Tools candidate plans require complete constrained nutrient values, reviewed allergen metadata, verified onboarding and clinical approval. Therapeutic ketogenic planning additionally requires explicit clinical authorization and safety constraints. No psychiatric diagnosis, medication/insulin dosing or stimulation prescription is generated.

## Phase 2 research engine

Phase 2 extends this backend with public-data ingestion, dataset/evidence registries, experimental Bayesian/causal modelling, N-of-1 protocols, individual updates, value-of-information, empirical synthesis and `/api/v1/research` endpoints. It includes actual NHANES/Duke training and independent BUT CGM testing. The metabolic panel did not improve the initial NHANES baseline; predictive candidates remain unsuitable for clinical release.

See [Phase 2 reproduction/API guide](documentation/phase2-research.md), [executed numerical results](documentation/phase2-results.md), [clinical roadmap](documentation/phase2-clinical-roadmap.md), [dataset registry](research/registry/datasets.json) and [primary evidence](research/evidence/studies.json). Install `uv sync --frozen --extra ml --extra research` for the optional research environment. Raw human research data are separate from synthetic clinical demonstration cases and are not committed or included in the default application image.

The metabolic backend rc2 is integrated into the existing Phase 5 application. See [integration readiness and verified scope](documentation/backend-integration-rc2-readiness.md) and [generated API](documentation/openapi.json). Clinical activation remains disabled. Source-only distributions exclude private backups, raw datasets, machine credentials and model binaries. Use `PYTHONPATH=backend:. uv run python scripts/build_frontend.py` for ordinary assets; explicitly add `--synthetic-preview` only for isolated fictional accounts.

For a local Windows trial with Docker Desktop, extract the repository ZIP and double-click **Start-BetterHealth.cmd**. No hosting subscription, Python or Node installation is needed on the laptop. See [Windows demo instructions](documentation/windows-demo.md); stop using **Stop-BetterHealth.cmd** to keep your fictional records. If an earlier installation is healthy inside Docker but has no published Windows port, apply the connection-repair patch in the original folder and use **Repair-BetterHealth.cmd**; it reuses the saved configuration and image without rebuilding.

For an installed app window, apply the [installable trial update](documentation/installable-trial.md) in the original Windows folder and run **Update-BetterHealth.cmd**, then use **Use as app / Als App verwenden**. Installation metadata/icons and guidance are implemented; private phone connectivity and complete German localization remain separate, unfinished steps. No health records are cached offline.
