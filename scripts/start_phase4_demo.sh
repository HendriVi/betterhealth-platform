#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=backend:.
if [[ "${ENVIRONMENT:-development}" == production || "${ENVIRONMENT:-development}" == staging ]]; then
  echo "Demo launcher refuses staging/production" >&2
  exit 1
fi
export ENVIRONMENT=development
export DATABASE_URL="${DATABASE_URL:-sqlite:///./betterhealth-demo.db}"
if [[ "$DATABASE_URL" != sqlite:* || ( "$DATABASE_URL" != *demo* && "$DATABASE_URL" != *test* ) ]]; then
  echo "Demo launcher requires a separate SQLite demo/test database" >&2
  exit 1
fi
uv sync --frozen
uv run alembic upgrade head
if ! uv run python -c 'from app.database.session import SessionLocal;from app.models.entities import Organization;from sqlalchemy import select;db=SessionLocal();assert db.scalar(select(Organization).where(Organization.name=="SYNTHETIC BetterHealth"))'; then
  uv run python scripts/seed_synthetic.py
fi
uv run python scripts/phase4_seed.py
(cd frontend && npm ci && npm run build)
exec uv run uvicorn app.main:app --host 0.0.0.0 --port 3000 --no-access-log --no-proxy-headers
