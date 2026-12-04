> Current integration: earlier fixed demo passwords are retired. Use `scripts/dev_credentials.py` and explicitly build synthetic preview assets with `scripts/build_frontend.py --synthetic-preview`. Keep `.local/` private.

# Run the Phase 4 demonstration

The existing repository now contains one React/TypeScript client/clinician application connected to the existing FastAPI backend. No separate repository, external hosting service or commercial model was created.

Prerequisites: supported Python 3.12, uv 0.9.9, Node 24, npm, and sufficient disk. The complete validation environment additionally installs the locked ml/research/neuro extras. Use synthetic data only.

```sh
./scripts/start_phase4_demo.sh
```

This builds the frontend, migrates a separate SQLite `betterhealth-demo.db`, seeds 20 fictional patients and two configured journeys, adds illustrative sandbox offers, then serves the built application and `/api/v1` on port 3000. It refuses staging/production and non-demo database targets. It is an installation helper; no real email, payment, medical order or partner transmission occurs. Check existing listeners before starting another instance.

The demo needs only the locked core dependencies; optional ml/research/neuro extras are required for the complete research/test environment below. The helper was syntax-checked; its equivalent manual migration/seed/build/serve stages were executed. A fresh seed includes fictional planning foods. To reproduce the real-food demo library, obtain the FSVO v7.1 workbook from https://www.naehrwertdaten.ch/en/downloads/ and run `uv run python scripts/import_swiss.py WORKBOOK --version 7.1 --mapping documentation/swiss-v7.1-mapping.json`. Preserve FSVO attribution and review allergen metadata before planning; the workbook is not redistributed.

For an already prepared environment:

```sh
export PYTHONPATH=backend:.
uv run alembic upgrade head
uv run python scripts/phase4_seed.py
cd frontend
npm ci
npm run build
cd ..
uv run uvicorn app.main:app --host 0.0.0.0 --port 3000 --no-access-log --no-proxy-headers
```

Use the login screen's client, follow-up and clinician demonstration buttons, or `synthetic-patient-01@example.com`, `synthetic-patient-02@example.com`, `synthetic-clinician@example.com`, password `GENERATED_LOCAL_DEMO_PASSWORD`. Credentials are local-development-only. IDs are regenerated on fresh seeding; see phase4-demo-accounts.json. A clinical package covers the first case; an approved conventional plan and fictional documented rTMS history illustrate the follow-up case. No generated stimulation parameters or clinical efficacy are implied.

Development HMR: run API on 127.0.0.1:3001, then `npm run dev` in frontend on port 3000. The Vite proxy preserves the same-origin API contract. Browser access/refresh tokens are HttpOnly cookies; GET `/auth/browser/config` establishes the CSRF nonce used by mutations. Secure cookies and product-release gates apply to staging/production. Do not expose a development server to real patient use.

Checks:

```sh
uv sync --frozen --extra ml --extra research --extra neuro
uv run ruff check backend ml scripts
uv run ruff format --check backend ml scripts
uv run mypy backend/app ml scripts
uv run python scripts/scan_source_secrets.py
uv run pytest -q
cd frontend
npm ci
npm run build
npm test
BH_E2E_URL=http://localhost:3000 npm run test:e2e
```

Playwright uses installed `/usr/bin/chromium` when present; `BH_CHROMIUM` can specify an installed compatible binary, otherwise install its locked Chromium via `npx playwright install chromium`. Tests expect the actual seeded API/application to be running; they create only fictional accounts/records and sandbox payments. For PostgreSQL checks use a disposable `TEST_DATABASE_URL` with 'test' in the database name. Fixtures drop tables. Never target a real or retained clinical database.

`uv run python scripts/phase4_reproduce.py` copies research/code into a disposable tree and executes all five notebooks with the locked interpreter, preserving prior results. It requires the public-data cache or eligible public retrieval; no controlled dataset provider is enabled. Reproduction reports and notebook outputs are under research/phase4/reproduction. Exact original/reproduced metrics are in reports/reproduction-comparison.json. Repeated verification of an already used holdout is not new external validation.

Ordinary image build:

```sh
cd frontend && npm ci && npm run build
cd ..
docker build -t betterhealth:phase4 .
docker compose up --build -d
```

On an intercepting development proxy only, the Dockerfile accepts a BuildKit CA secret: `--secret id=proxy_ca,src=/etc/ssl/certs/ca-certificates.crt`. The CA is not copied into image layers; TLS verification stays enabled. The ordinary image build succeeded in this environment. Docker exhausted disk during container creation before the application could start. Both ordinary-image startup and full exact upstream Compose startup remain unverified on this 7.9GB VFS filesystem. The task image/build cache were removed after capturing build logs to restore disk; source datasets and Phase 3 volumes were retained. The earlier mounted-site-packages override is not evidence that the final production image stack was validated. Follow phase4-release-gates.md and the final machine-readable verification record.

A synthetic PostgreSQL pg_dump/pg_restore round trip was tested separately; it does not establish encrypted-object/key recovery, production RPO/RTO or a disaster-recovery drill. Production hosting, TLS/domain, processor contracts, payment/mail credentials, clinical review and security approval remain prerequisites. No external deployment occurred.
