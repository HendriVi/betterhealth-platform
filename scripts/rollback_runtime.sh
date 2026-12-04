#!/usr/bin/env bash
# Application-only rollback. Database rollback requires a separate reviewed recovery plan.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${RUNTIME_ENV_FILE:?Protected Compose environment required}"
: "${ROLLBACK_IMAGE:?Reviewed immutable image digest required}"
[[ "$ROLLBACK_IMAGE" == *@sha256:* ]] || { echo 'Use a reviewed immutable registry digest' >&2; exit 1; }
export APP_IMAGE="$ROLLBACK_IMAGE"
compose=(docker compose --env-file "$RUNTIME_ENV_FILE" -f infrastructure/compose.runtime.yml)
if [[ "${PRODUCTION_RUNTIME:-false}" == true ]]; then compose+=(-f infrastructure/compose.production.yml); fi
if [[ "${LEAN_RUNTIME:-false}" == true ]]; then compose+=(-f infrastructure/compose.lean.yml); fi
"${compose[@]}" config --quiet
if [[ "${PRODUCTION_RUNTIME:-false}" == true ]]; then
  "${compose[@]}" config --images | python3 -c 'import sys; images=sys.stdin.read().splitlines(); assert images and all("@sha256:" in i and len(i.rsplit("@sha256:",1)[1])==64 for i in images), "Production requires reviewed immutable image digests"'
fi
"${compose[@]}" stop api worker
if [[ "${LEAN_RUNTIME:-false}" == true ]]; then
  "${compose[@]}" up -d --wait --wait-timeout 180 api
else
  "${compose[@]}" up -d --wait --wait-timeout 180 api worker
fi
# Readiness also verifies the exact Alembic head. A schema mismatch fails this operation.
