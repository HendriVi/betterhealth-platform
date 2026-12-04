#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${RUNTIME_ENV_FILE:?Protected compose environment file required}"
compose=(docker compose --env-file "$RUNTIME_ENV_FILE" -f infrastructure/compose.runtime.yml)
if [[ "${LEAN_RUNTIME:-false}" == true ]]; then compose+=(-f infrastructure/compose.lean.yml); fi
if [[ "${PRODUCTION_RUNTIME:-false}" == true ]]; then compose+=(-f infrastructure/compose.production.yml); fi
"${compose[@]}" config --quiet
if [[ "${PRODUCTION_RUNTIME:-false}" == true ]]; then
  # Local/research tags are never promoted implicitly. No credentials are printed.
  "${compose[@]}" config --images | python3 -c 'import sys; images=sys.stdin.read().splitlines(); assert images and all("@sha256:" in i and len(i.rsplit("@sha256:",1)[1])==64 for i in images), "Production requires independently scanned immutable digests for every image"'
fi
# Prevent old API/worker writes during owner-only migrations. Never auto-downgrade a database.
"${compose[@]}" stop api worker
# Jobs run sequentially and are removed, avoiding idle VFS copies on small hosts.
"${compose[@]}" up -d db redis storage proxy
"${compose[@]}" run --rm -T migrate
"${compose[@]}" run --rm -T storage-init
"${compose[@]}" run --rm -T backup-init
if [[ "${SEED_SYNTHETIC:-false}" == true ]]; then "${compose[@]}" run --rm -T seed; fi
if [[ "${LEAN_RUNTIME:-false}" == true ]]; then
  "${compose[@]}" up -d --wait --wait-timeout 180 api
else
  "${compose[@]}" up -d --wait --wait-timeout 180 api worker
fi
"${compose[@]}" ps
