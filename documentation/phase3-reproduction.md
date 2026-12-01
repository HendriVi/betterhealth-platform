# Reproduce Phase 3

Use Python 3.12 and uv 0.9.9. `uv.lock` pins resolved core, ML, research, neurotechnology and development dependencies.

```sh
uv sync --frozen --extra ml --extra research --extra neuro
export PYTHONPATH=backend:.
uv run alembic upgrade head
uv run scripts/seed_synthetic.py
uv run scripts/phase3_seed_frontend.py
```

Use a fresh development database for the base seed; the Phase 3 augmentation is idempotent and only targets the fictional organization. Never seed a clinical database.

Ordinary local deployment:

```sh
docker compose up --build -d
docker compose ps -a
curl http://localhost:3000/health/ready
```

The ordinary image build remains **unverified** on this 7.9GB VFS Docker host: builds exhausted disk. A complete development stack was verified using the alternative profile below. It runs API, PostgreSQL, Redis, worker and encrypted S3 storage; migration and bucket initialization completed, followed by authenticated API, real queue/job, upload/readback, ciphertext and export checks. This is not a production image certification.

```sh
uv sync --frozen --extra ml --extra research --extra neuro
docker compose -f docker-compose.yml -f infrastructure/compose.cloud-dev.yml up -d --no-build
```

This profile mounts the workspace and this workspace's locked Python 3.12 site-packages read-only. It is development-only. On the verification host, equivalent public Python/PostgreSQL/SeaweedFS root filesystems were locally flattened to avoid VFS parent-layer duplication, using `BH_CLOUD_PYTHON_IMAGE=betterhealth-python-flat:3.12`, `BH_CLOUD_DB_IMAGE=betterhealth-postgres-flat:17.6`, and `BH_CLOUD_STORAGE_IMAGE=betterhealth-seaweedfs-flat:3.97`. These local image tags are not included in the source archive, are not required on ordinary Docker hosts, and are not immutable production release images. The default profile values are the official upstream images. Internal `no_proxy`/`NO_PROXY` include db/redis/storage/api.

For container seeding, run the two seed scripts with `docker compose exec -T api python … --manifest /tmp/…`, then copy the generated manifest out. `scripts/phase3_compose_smoke.py` exercises fictional local HTTP accounts, patient isolation, measurement review, the real Celery queue, S3 upload/readback and data export. It refuses nonlocal base URLs. The Compose database, Redis and storage remain unexposed to the host.

Real research reproduction, after reviewing `THIRD_PARTY.md` and dataset access terms:

```sh
uv run scripts/phase3_execute_notebooks.py
uv run scripts/phase3_download_validation.py
uv run scripts/phase3_personalization.py
uv run scripts/phase3_phenotypes.py
uv run scripts/phase3_calibration.py
uv run scripts/phase3_audit.py
uv run scripts/generate_artifacts.py
```

The four original notebooks acquire/harmonize/train the Phase 2 inputs. The validation script additionally retrieves `RXQ_RX_H.xpt`, `RXQ_RX_I.xpt`, and `HSCRP_I.xpt`; exact CDC URLs/hashes are in `research/phase3/audit/additional-data.json`. `HSCRP_H` was unavailable and must not be fabricated. The same script retrieves the 17 J-cycle files with hashes. `research/phase3/notebooks/05_adaptive_research.ipynb` reruns personalization, phenotype and interval studies; all five notebooks were kernel-executed. Run Jupyter from repository root with the locked environment. The helper creates a private kernelspec for the four original notebooks. Cache directories can be set to writable `/tmp` paths using XDG_CACHE_HOME, MPLCONFIGDIR and PYTENSOR_FLAGS.

```sh
uv run ruff check backend ml scripts
uv run ruff format --check backend ml scripts
uv run mypy backend/app ml scripts
uv run pytest -q
```

Set `TEST_DATABASE_URL` to an explicitly disposable PostgreSQL database for the migration round-trip test. Tests drop application tables; never point them at clinical/development data you need to retain. The recorded PostgreSQL suite ran inside the development API container with `ENVIRONMENT=test`, `GIT_PYTHON_REFRESH=quiet` (Git is absent in that minimal image), and a temporary MLflow artifact directory. GitHub Actions was updated but not executed on GitHub.

`scripts/phase3_import.py` imports public research reports into the existing research-run API for the fictional clinician. It does not activate model inference for patients. The source archive excludes raw/processed research data, weights, credentials, local databases, caches and virtual environments. The separate research archive contains public-data experimental artifacts, processed tables, reports and manifests with the stated rights restrictions; no raw clinical database or restricted dataset is included.
