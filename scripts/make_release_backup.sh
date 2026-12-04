#!/usr/bin/env bash
# Build a complete, checksummed backup of a backend release.
#
# Usage (from platform/): bash scripts/make_release_backup.sh <git-tag> [output-dir]
#
# Contents of <output-dir>/betterhealth-backend-<tag>.tar.gz:
#   source/      git bundle (full history of the release branch and tag) + source archive
#   database/    dumps of the backend-only development database (synthetic data only): custom
#                format (pg_restore, same or newer major version) and plain SQL (psql, any version)
#   datasets/    raw files of the commercially licensed datasets (Duke ODC-By 1.0, BUT CC BY 4.0,
#                Hall 2018 CC BY 4.0) with licence and checksum files. Excluded: CGMacros
#                (CC BY-NC-SA, non-commercial) and the Swiss FSVO workbook (not redistributed by
#                project policy); restore instructions say where to re-download them.
#   artifacts/   committed model artifacts and the provenance verification report
#   RESTORE.md   restore and verification instructions
#   SHA256SUMS   checksums of every file above
# Requires: git, tar, sha256sum and the running backend-only Compose stack (for pg_dump).
set -euo pipefail

TAG=${1:?usage: make_release_backup.sh <git-tag> [output-dir]}
OUT=${2:-release}
cd "$(dirname "$0")/.."
git rev-parse --verify --quiet "refs/tags/$TAG" >/dev/null || { echo "unknown tag $TAG" >&2; exit 1; }
if [ "$(git rev-parse --is-shallow-repository)" = "true" ]; then
  echo "shallow clone: run 'git fetch --unshallow origin' first (the bundle needs full history)" >&2
  exit 1
fi
NAME="betterhealth-backend-$TAG"
STAGE="$OUT/$NAME"
rm -rf "$STAGE"
mkdir -p "$STAGE"/{source,database,datasets,artifacts}

# Source: full history (bundle) and a plain archive of platform/ at the tag.
BRANCH=$(git branch --show-current)
# Include every backend release tag, so earlier candidates stay restorable from one bundle.
mapfile -t TAGS < <(git tag -l 'backend-v*' | sed 's#^#refs/tags/#')
git bundle create "$STAGE/source/repository.bundle" "$BRANCH" "refs/tags/$TAG" "${TAGS[@]}" 2>/dev/null
# Run from the repository root: inside platform/, "$TAG:platform" resolves relative to the
# current directory and yields an empty archive.
git -C "$(git rev-parse --show-toplevel)" archive --format=tar.gz --prefix="platform/" \
  -o "$(pwd)/$STAGE/source/platform-$TAG.tar.gz" "$TAG:platform"
test "$(tar -tzf "$STAGE/source/platform-$TAG.tar.gz" | wc -l)" -gt 100 \
  || { echo "source archive is unexpectedly small" >&2; exit 1; }

# Database: custom-format dump of the development database (synthetic accounts and data only).
docker compose -f docker-compose.backend.yml exec -T db \
  pg_dump -Fc -U betterhealth betterhealth > "$STAGE/database/betterhealth-dev.dump"
# Plain SQL as well: restorable with psql of any PostgreSQL version.
docker compose -f docker-compose.backend.yml exec -T db \
  pg_dump -Fp --no-owner -U betterhealth betterhealth | gzip -9 > "$STAGE/database/betterhealth-dev.sql.gz"
docker compose -f docker-compose.backend.yml exec -T db pg_dump --version \
  > "$STAGE/database/pg_dump_version.txt"
docker compose -f docker-compose.backend.yml exec -T db \
  psql -q -U betterhealth -d betterhealth -tAc "select version_num from alembic_version" \
  > "$STAGE/database/alembic_version.txt"

# Datasets: commercially licensed raw data only.
for d in duke but hall2018; do
  cp -a "research/raw/$d" "$STAGE/datasets/$d"
done

# Artifacts and provenance.
cp -a research/metabolic-intelligence/artifacts/. "$STAGE/artifacts/"
cp research/metabolic-intelligence/reports/provenance-verification.json "$STAGE/artifacts/"

cat > "$STAGE/RESTORE.md" <<EOF
# Restore $NAME

Created $(date -u +%Y-%m-%dT%H:%M:%SZ) from tag \`$TAG\` (commit $(git rev-parse --short "$TAG")).
Not clinically validated; clinical activation is disabled.

1. Verify: \`sha256sum -c SHA256SUMS\`.
2. Source: \`git clone source/repository.bundle betterhealth-website && cd betterhealth-website &&
   git checkout $TAG\` (or unpack \`source/platform-$TAG.tar.gz\`).
3. Environment (from \`platform/\`): \`uv sync --frozen --extra ml --extra research --extra neuro\`.
4. Datasets: copy \`datasets/{duke,but,hall2018}\` to \`platform/research/raw/\`.
   - CGMacros (CC BY-NC-SA 4.0, research-only) is not included: download it from PhysioNet
     (CGMacros 1.0.0) and check \`research/raw/cgmacros/SHA256SUMS.txt\` from the source tree if needed.
   - Swiss FSVO V7.1 workbook is not included: download it from naehrwertdaten.ch; SHA-256
     323bae2eecd639d2c3b3bf3797d30b1426ccb0253fb62810f522778b38089196.
5. Verify provenance: \`PYTHONPATH=backend:. uv run python scripts/verify_provenance.py\`.
6. Database (development data only): build and start the backend-only stack
   (\`documentation/weizmann-extension-reproduction.md\` section 5), then into a fresh volume:
   \`docker compose -f docker-compose.backend.yml exec -T db pg_restore --clean --if-exists
   -U betterhealth -d betterhealth < database/betterhealth-dev.dump\`.
   The custom-format dump needs pg_restore $(cut -d' ' -f3 "$STAGE/database/pg_dump_version.txt") or newer
   (the container's own). With another PostgreSQL version, use the plain SQL dump instead:
   \`gunzip -c database/betterhealth-dev.sql.gz | psql -d <empty database>\`.
   Expected Alembic version: $(cat "$STAGE/database/alembic_version.txt").
7. Tests: \`uv run pytest -q\`; acceptance: \`scripts/weizmann_e2e.py\`.

The database contains only synthetic development accounts. Never restore it into staging or
production, and never reuse its credentials.
EOF

(cd "$STAGE" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
tar -C "$OUT" -czf "$OUT/$NAME.tar.gz" "$NAME"
(cd "$OUT" && sha256sum "$NAME.tar.gz" > "$NAME.tar.gz.sha256")
du -h "$OUT/$NAME.tar.gz"
cat "$OUT/$NAME.tar.gz.sha256"
