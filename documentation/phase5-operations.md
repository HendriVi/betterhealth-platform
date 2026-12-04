# Phase 5 deployment and operations runbook

Read `phase5-results.md` for what was actually executed. The Cloud review preview uses an isolated synthetic development profile; it is not the verified production Compose stack. Do not enter patient information into it. Ordinary production-stack startup remains a release gate on a clean, adequately sized host. No external infrastructure was deployed or paid for.

## Architecture and resource boundaries

```mermaid
flowchart LR
  B[Patient / clinician browser] --> P[HTTPS proxy]
  P --> A[FastAPI + built React assets]
  A --> D[(TLS PostgreSQL: restricted app role)]
  A --> R[(TLS Redis / ACL)]
  R --> W[Celery worker / explicitly enabled backup schedule]
  W --> D
  A --> S[HTTPS S3 gateway / encrypted documents]
  W --> S
  W --> K[Authenticated encrypted DB + object archive]
  A --> O[Minimized local metrics / signed audit checkpoints]
  E[Separate rights-gated research environment] -. reviewed candidates only .-> A
```

Python 3.12.14 runtime, uv 0.9.9, frozen dependency lock, prebuilt frontend; no optional ML/research/neuro extras, node_modules, raw/processed participant records or weights in the clinical image. Lazy optional research operations remain unavailable without the separately configured research environment. The image runs as UID/GID 10001 with read-only root, writable tmpfs, dropped capabilities and no-new-privileges in Compose. Keep packaged scientific library internals: NumPy imports an internal test utility at runtime. A failed pruning optimization was corrected after actual image testing; removing every `tests` directory is unsafe.

The selected Cloud host has a 7.9GB overlay and Docker **VFS**. VFS duplicates complete root filesystems for container init/writable layers. Limits were disk, not total RAM. Do not restart the host Docker daemon, change its storage driver or remove legacy volumes to work around this without a reviewed migration plan. Prefer native overlay2 and a separate data disk on the approved hosting platform. Suggested starting review host: 4 vCPU, 8GB RAM, at least 20GB free disk plus separately calculated clinical/object/backup retention. This is a capacity starting point, not measured production sizing. Configured steady-state service limits total about 2.75GiB; load tests, growth and backup headroom remain unmeasured.

`compose.runtime.yml` defines PostgreSQL, TLS/ACL Redis, SeaweedFS S3, HTTPS gateway, separate API/worker and sequential migration/storage/backup-init/seed jobs. `compose.lean.yml` supervises API and worker in one application container for a small host. Either child's exit fails the container; health checks verify child liveness and dependency readiness. The standard split profile remains the deployment template. Neither profile's exact full Compose startup is certified by source-level unit tests.

## Separate environments

- Development: existing `docker-compose.yml`, local-only credentials and synthetic data. No clinical release.
- Synthetic staging: independently generated secrets/CA, isolated database name containing `synthetic`, `SYNTHETIC_PREVIEW=true`, all product/clinical/pilot flags false. Only fictional patients are accessible. Local email/commerce adapters are explicitly labelled.
- Staging with real providers and production: independently provision certificates, least-privilege roles, encrypted host/database volumes, protected secrets and actual service agreements. Never reuse preview keys/accounts. `infrastructure/production.env.example` and `production.compose.env.example` are intentionally nonfunctional placeholders. Independently choose supported/scanned PostgreSQL/Redis/proxy/storage patches and immutable digests. Local flattened/baseline image tags are not approved production artifacts.

The API blocks `/api/v1` in non-synthetic staging/production until independently reviewed product activation. Clinical-model and pilot activation are separate. Live payment credentials are always rejected by this implementation. Opening gates is an operator/governance decision, not part of seeding or deployment.

## Build and synthetic staging on an adequately sized host

```bash
uv sync --frozen
cd frontend
npm ci
npm run build
cd ..
docker build -t betterhealth:phase5 .
# On an intercepting development proxy ONLY, add:
# --secret id=proxy_ca,src=/etc/ssl/certs/ca-certificates.crt

# Set this to the verified owner-only HTTPS preview/domain for the selected host.
export PUBLIC_PREVIEW_URL=https://your-private-synthetic-preview.example.invalid
PYTHONPATH=backend:. uv run python scripts/prepare_synthetic_stage.py \
  --directory /tmp/betterhealth-synthetic-stage \
  --public-url "$PUBLIC_PREVIEW_URL" --app-image betterhealth:phase5

RUNTIME_ENV_FILE=/tmp/betterhealth-synthetic-stage/compose.env \
  SEED_SYNTHETIC=true scripts/deploy_runtime.sh
# Optional bounded single-host profile: also set LEAN_RUNTIME=true.

uv run python scripts/phase5_runtime_smoke.py \
  --url https://localhost:3443 \
  --ca /tmp/betterhealth-synthetic-stage/ca.crt \
  --output /tmp/betterhealth-runtime-check.json
```

The generator refuses to overwrite existing keys and only generates synthetic staging configuration. Its protected parent directory is mode 0700; bound certificates/secrets are readable inside their authorized containers. The generated CA is 90-day and leaf certificates 60-day: schedule renewal with overlap and test it. Move real CA/private keys into approved key management; the generator is not a production PKI.

Deployment validates Compose, stops old API/worker before owner-only migrations, initializes storage and backup permissions, optionally seeds explicitly synthetic records, then waits for service health. It fails on errors and never automatically downgrades a database. `seed` is opt-in; do not enable it on a retained clinical deployment. The DB owner/migration environment is separate from the API role. Review `init.sql`, database name and certificate SANs for the actual environment. Apply TLS-only `pg_hba.conf` host rules and network/firewall isolation on the approved database host; app URLs require `sslmode=verify-full`.

For production use the same script with `PRODUCTION_RUNTIME=true`, an independent `RUNTIME_ENV_FILE` and **all** security-reviewed immutable image digests. Product access remains closed while review flags are false. The script checks digest format; it does not perform a vulnerability scan or verify a signature. Domain/DNS/TLS, actual HTTPS termination, Swiss data location and exact startup must be verified independently before accepting real data.

Application rollback: set `ROLLBACK_IMAGE` to a reviewed registry `@sha256:` digest and run `scripts/rollback_runtime.sh` with the same runtime/profiles. This rolls back the application only. Exact Alembic-head readiness rejects a schema-incompatible old application. Review expand/contract migrations before release and retain a tested compatible rollback image. Database downgrade or clinical restore/cutover needs a separate reviewed recovery plan.

## Local owner review preview

When Docker capacity is unavailable, `scripts/run_review_preview.py --env-file PATH --initialize` migrates/seeds **only** `betterhealth-phase5-synthetic-review.db` and serves port 3000 with clinical/product activation false. Use the generated synthetic env file and prebuild the frontend. Subsequent starts omit `--initialize`. `--port 3443 --tls` provides a loopback test endpoint using the supplied private CA. This helper deliberately selects development mode and disables scheduled backups; readiness lists `database` only. Real Redis/S3/jobs are not asserted in that profile. It is a usable UI/API review, not a production-startup substitute.

## Backup and restoration

`runtime_backup.py` streams binary PostgreSQL COPY rows plus every referenced S3 ciphertext into independently authenticated, numbered Fernet frames with an authenticated final digest. A PostgreSQL advisory lock coordinates snapshots with API/worker sessions. No plaintext clinical dump or arbitrary SQL/pickle is accepted. Archives publish atomically only after complete authentication; interrupted `.partial` files are not successful backups. A configured daily Celery task retains 1–365 completed local archives (default 7) and emits minimized status. Local backup scheduling is not an off-host disaster-recovery service.

Operator commands run inside the protected worker/migration environment, where `DATABASE_URL`, S3 and CA settings are available:

```bash
python scripts/runtime_backup.py backup /backup/manual.bh5 \
  --key-file /run/secrets/backup.key
python scripts/runtime_backup.py verify /backup/manual.bh5 \
  --key-file /run/secrets/backup.key
# Provision/migrate an EMPTY isolated *_restore_test database and separate
# *restore-test bucket, with a protected target environment and current tombstones.
python scripts/runtime_backup.py restore /backup/manual.bh5 \
  --key-file /run/secrets/backup.key \
  --tombstones /approved/private/current-deletion-exclusions.json \
  --review-reference 'Independent isolated recovery review reference'
```

Set `BACKUP_DATABASE_URL` to the SELECT-only role for backups. Restore requires a privileged isolated migration/restore role and matches PostgreSQL major, Alembic revision, table/column maps and row counts. It authenticates the whole archive before writes, checks object hashes and revokes restored sessions/action tokens, then applies current deletion exclusions. Review the report before any production cutover; the command intentionally cannot overwrite an ordinary clinical database/bucket. A failed restore may leave objects in the disposable bucket; destroy only that reviewed isolated target before retrying. Do not reuse it as a clinical bucket.

Custody of the backup encryption key, object key, MFA key, audit key, current deletion-exclusion ledger and off-host encrypted copies must be independent and documented. Changing a key without migration can destroy recoverability. Host/database-volume encryption, off-host copy verification, disaster recovery, RPO/RTO and legal backup retention remain release gates. Legacy `backup.sh`/`restore.sh` cover age-encrypted SQL only and are not the complete Phase 5 object/key recovery workflow.

Ten old stopped volumes were cold-archived, all 6,243 regular-file hashes verified, and one 40-file volume restored to a new isolated target with ownership preserved. The originals remain intact. Archive: `/workspace/betterhealth-phase5-preserved-legacy-volumes.tar.gz`; manifest alongside it. Its SHA256 is `4e05a18d9dba54ee6da4b100633cfd5e86374fc7c8f41a08378cb1022bc4430b`. This private workspace archive is not a source-code deliverable or an approved off-host backup. `restore_legacy_volume.py` only creates a new explicitly named target and refuses existing volumes.

## Monitoring and incident operation

- `/health/live`: process; `/health/ready`: exact migration head plus real Redis/S3 in staging/production. It reports checked dependencies and mode. Readiness is not clinical approval.
- `/metrics`: operations bearer token, route templates/status/latency only. Counter data are process-local and reset on restart. Do not expose the token in query parameters.
- `scripts/health_watch.py --url https://APP` emits minimized JSON and a failing exit on outage. Schedule it on an independently observed host; connect failure to a staffed, approved alert route. No external alert destination is activated here.
- Monitor queue age/failed jobs, disk/inodes, backup age/off-host verification, certificate expiry, checkpoint verification and security advisories. CPU/memory limits are guardrails, not load-test results. Restrict all infrastructure ports to private networks; only the proxy is published.
- Keep logs out of third-party crash/analytics systems until privacy review. Review infrastructure logging, retention and access separately. Follow `phase5-security-review.md` for incident containment, evidence custody, legal/clinical notification and recovery.

The manual GitHub workflow `runtime-verification.yml` defines isolated full Compose verification on a clean runner. It is not an external deployment and was not remotely executed from this workspace. Existing CI runs full locked backend and frontend tests; the frontend seed is updated to Phase 5.
