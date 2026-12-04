"""Owner-only synthetic review server, distinct from verified production-mode staging."""

import argparse
import os
import runpy
from pathlib import Path

from dotenv import dotenv_values

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--env-file", type=Path, required=True)
    p.add_argument("--initialize", action="store_true")
    p.add_argument("--port", type=int, default=3000)
    p.add_argument("--tls", action="store_true")
    a = p.parse_args()
    os.environ.update({k: v for k, v in dotenv_values(a.env_file).items() if v is not None})
    os.environ.update(
        ENVIRONMENT="development",
        DATABASE_URL="sqlite:///./betterhealth-phase5-synthetic-review.db",
        SYNTHETIC_PREVIEW="true",
        CLINICAL_ACTIVATION="false",
        PRODUCT_ACTIVATION="false",
        BACKUP_SCHEDULE_ENABLED="false",
    )
    from app.core.config import get_settings

    if not get_settings().synthetic_preview:
        raise SystemExit("Synthetic-only review mode required")
    if a.initialize:
        from alembic import command
        from alembic.config import Config

        command.upgrade(Config("alembic.ini"), "head")
        runpy.run_path("scripts/phase5_seed.py", run_name="__main__")
    import uvicorn

    certs = a.env_file.parent
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1" if a.tls else "0.0.0.0",
        port=a.port,
        access_log=False,
        proxy_headers=False,
        ssl_keyfile=str(certs / "proxy.key") if a.tls else None,
        ssl_certfile=str(certs / "proxy.crt") if a.tls else None,
    )
