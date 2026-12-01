import os
import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


def test_postgres_migration_roundtrip(monkeypatch):
    url = os.getenv("TEST_DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("Requires explicitly configured disposable PostgreSQL test server")
    parsed = make_url(url)
    name = "bh_migration_" + uuid.uuid4().hex
    admin = create_engine(parsed, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.exec_driver_sql(f'CREATE DATABASE "{name}"')
    target = parsed.set(database=name)
    import app.core.config as config_module
    from app.core.config import Settings

    monkeypatch.setattr(
        config_module,
        "get_settings",
        lambda: Settings(database_url=target.render_as_string(hide_password=False)),
    )
    try:
        cfg = Config("alembic.ini")
        command.upgrade(cfg, "head")
        command.check(cfg)
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        command.check(cfg)
    finally:
        with admin.connect() as connection:
            connection.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
        admin.dispose()
