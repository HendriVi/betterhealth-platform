#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p .local
python -m venv .local/preview-tools
.local/preview-tools/bin/python -m pip install uv==0.9.9
.local/preview-tools/bin/uv sync --frozen --no-dev
(cd frontend && npm ci)
