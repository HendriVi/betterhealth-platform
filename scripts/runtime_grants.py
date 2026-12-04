"""Run as migration owner, never as the restricted API role."""

from app.database.session import engine
from sqlalchemy import text

if engine.dialect.name != "postgresql":
    raise SystemExit("PostgreSQL runtime grants only")
with engine.begin() as db:
    db.execute(text("GRANT USAGE ON SCHEMA public TO betterhealth_app"))
    db.execute(
        text(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO betterhealth_app"
        )
    )
    db.execute(
        text(
            "REVOKE UPDATE, DELETE ON audit_logs, audit_checkpoints, commerce_webhook_receipts FROM betterhealth_app"
        )
    )
    db.execute(text("REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM betterhealth_app"))
    db.execute(
        text(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO betterhealth_app"
        )
    )
print(
    "Restricted runtime grants installed; audit/checkpoint/webhook rows deny runtime update/delete"
)

with engine.begin() as db:
    db.execute(text("GRANT USAGE ON SCHEMA public TO betterhealth_backup"))
    db.execute(text("GRANT SELECT ON ALL TABLES IN SCHEMA public TO betterhealth_backup"))
    db.execute(
        text(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO betterhealth_backup"
        )
    )
