# Deployment and operations

Local development uses the root docker-compose.yml only. Staging/production use the separate `infrastructure/compose.production.yml` with an immutable APP_IMAGE, protected PRODUCTION_ENV_FILE, approved HTTPS DOMAIN and independently managed PostgreSQL/Redis/S3 services. No local default credentials are carried into that template. Deployments to external infrastructure require separate authorization.

Configuration fields and examples are in `.env.example` and `infrastructure/staging.env.example`. Settings reject staging/production without a long nondevelopment signing secret, PostgreSQL, HTTPS public/storage endpoints, independent object/MFA encryption keys, mail host and nondevelopment storage secret. Keys must be valid Fernet keys (generate locally with `Fernet.generate_key()`) and remain secret. Production uses a separately documented clinical review reference before clinical activation; that flag does not validate any model. The same settings apply to staging with an isolated database and synthetic data.

Run schema changes through a migration role before starting API/worker:

```sh
export PYTHONPATH=backend:.
uv run alembic upgrade head
uv run alembic check
```

`/health/live` checks API process health; `/health/ready` checks DB/migration availability. Queue/storage checks must be part of platform monitoring. Compose does not expose database, Redis or storage ports to the host; API binds to 127.0.0.1:3000. No request URLs or health data should be sent to ordinary access logs or third-party analytics. Set TRUSTED_HOSTS to actual approved names. Behind a reverse proxy, configure proxy forwarding trust explicitly; forwarded IP headers are not trusted by the development command. Without it, production rate limits operate per proxy IP rather than per end user.

Object storage is S3-compatible SeaweedFS locally with application-layer authenticated encryption. Source PDFs/photos remain quarantined. `OBJECT_ENCRYPTION_KEY` must be separately backed up and rotated under a tested procedure; replacing a key without re-encrypting existing objects makes them unreadable. Provider-specific KMS/SSE can be enabled in addition to application encryption. Use an approved Swiss-region service in production, with least-privilege credentials, region verification and access controls. Local SeaweedFS is not evidence that production object handling has been certified.

Back up DB using a libpq-compatible URL or PGSERVICE/PGPASSFILE, not the SQLAlchemy `postgresql+psycopg` prefix:

```sh
DATABASE_URL=postgresql://... BACKUP_RECIPIENT=age1... scripts/backup.sh backup.dump.age
RESTORE_DATABASE_URL=postgresql://... AGE_IDENTITY_FILE=/protected/key scripts/restore.sh backup.dump.age
```

Provision pg_dump/pg_restore and age from maintained distribution packages. Keep credentials out of shell history/process listings using service/password files in production. Backup objects and keys separately; the supplied scripts cover DB only. Restore into an isolated environment, verify checksums/migration revision/row counts, apply erasure tombstones before reopening access, and run representative patient isolation/export tests. A script is not a completed disaster-recovery drill. Define operator-approved RPO/RTO and retention, test them, and record evidence.

GitHub Actions runs lint, formatting, typing, tests on PostgreSQL, migration upgrade/check and Compose syntax validation. It has not been run on GitHub in this session. Lockfile covers optional model dependencies; Docker's default image installs core dependencies only. CPU-only XGBoost avoids unnecessary GPU runtime; optional model serving requires a reviewed image built with the ml extra and read-only artifact mount. MLflow profile is local development only and not a clinical data sink.
