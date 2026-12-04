#!/usr/bin/env bash
# Private, fictional-data-only GitHub Codespaces review. Not a production deployment.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077

if [[ "${CODESPACES:-}" != true || -z "${CODESPACE_NAME:-}" || -z "${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-}" ]]; then
  echo "This launcher is only for GitHub Codespaces." >&2
  exit 1
fi

mkdir -p .local
UV="$PWD/.local/preview-tools/bin/uv"
if [[ ! -x "$UV" || ! -d frontend/node_modules ]]; then
  bash .devcontainer/prepare-preview.sh
fi

export PYTHONPATH=backend:.
export ENVIRONMENT=development
export SYNTHETIC_PREVIEW=true
export DATABASE_URL="sqlite:///./.local/codespaces-synthetic.db"
export PRODUCT_ACTIVATION=false CLINICAL_ACTIVATION=false PILOT_ACTIVATION=false
export PUBLIC_ENROLLMENT_ENABLED=false ENFORCE_STAFF_MFA=false
export PAYMENT_PROVIDER=local_sandbox STRIPE_SECRET_KEY="" STRIPE_WEBHOOK_SECRET=""
export SMTP_HOST="" SMTP_USER="" SMTP_PASSWORD="" MAIL_MODE=local_outbox
export REDIS_URL="redis://127.0.0.1:6379/0"
export S3_ENDPOINT="http://127.0.0.1:9000" S3_ACCESS_KEY=development S3_SECRET_KEY=development-only
export MODEL_ARTIFACT_ROOT="$PWD/.local/preview-models"
export RESEARCH_ROOT="$PWD/.local/preview-research"
export DEMO_MANIFEST_PATH="$PWD/.local/codespaces-demo-accounts.json"
# Do not reuse a shared or production password supplied by environment secrets.
unset BETTERHEALTH_DEV_PASSWORD VITE_DEV_DEMO_PASSWORD
host="${CODESPACE_NAME}-3000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}"
export PUBLIC_URL="https://$host"
export TRUSTED_HOSTS
TRUSTED_HOSTS="$(python -c 'import json,sys; print(json.dumps(["localhost","127.0.0.1",sys.argv[1]]))' "$host")"
if [[ ! -s .local/codespaces-secret ]]; then
  python -c 'import secrets; print(secrets.token_urlsafe(64))' > .local/codespaces-secret
fi
export SECRET_KEY
SECRET_KEY="$(cat .local/codespaces-secret)"

# Do not launch a second instance over an existing listener.
if curl -fsS --max-time 3 http://127.0.0.1:3000/health/ready >/dev/null 2>&1; then
  echo "BetterHealth is already running. Open port 3000 in the Ports panel."
  exit 0
fi
"$UV" run --no-sync alembic upgrade head
if ! "$UV" run --no-sync python -c 'from app.database.session import SessionLocal; from app.models.entities import Organization; from sqlalchemy import select; db=SessionLocal(); assert db.scalar(select(Organization).where(Organization.name=="SYNTHETIC BetterHealth"))'; then
  "$UV" run --no-sync python scripts/seed_synthetic.py
fi
"$UV" run --no-sync python scripts/phase4_seed.py
"$UV" run --no-sync python scripts/build_frontend.py --synthetic-preview
nohup "$UV" run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 3000 --no-access-log --no-proxy-headers > .local/codespaces-preview.log 2>&1 < /dev/null &
pid=$!
echo "$pid" > .local/codespaces-preview.pid
for i in $(seq 1 60); do
  if curl -fsS --max-time 2 http://127.0.0.1:3000/health/ready >/dev/null 2>&1; then
    echo "BetterHealth synthetic preview is ready. In the Ports panel, keep port 3000 PRIVATE and open it in your browser."
    echo "$PUBLIC_URL"
    exit 0
  fi
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "Preview failed to start. Inspect .local/codespaces-preview.log." >&2
    exit 1
  fi
  sleep 1
done
echo "Preview readiness check failed. Inspect .local/codespaces-preview.log." >&2
exit 1
