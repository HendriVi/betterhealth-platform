"""Explicitly configured local encrypted backup schedule; no outside data transfer."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from app.workers.tasks import celery


@celery.task(name="betterhealth.encrypted_backup")
def encrypted_backup():
    from scripts.runtime_backup import backup

    if os.environ.get("BACKUP_SCHEDULE_ENABLED") != "true":
        return {"status": "disabled"}
    keep = int(os.environ.get("BACKUP_KEEP", "7"))
    if not 1 <= keep <= 365:
        raise ValueError("Backup retention must keep between 1 and 365 completed archives")
    folder = Path("/backup")
    key = Path("/run/secrets/backup.key").read_bytes().strip()
    target = folder / (
        "betterhealth-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f") + ".bh5"
    )
    result = backup(target, key, os.environ["BACKUP_DATABASE_URL"])
    status = {
        "status": result["status"],
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "bytes": result["bytes"],
        "sha256": result["sha256"],
        "filename": target.name,
        "offhost_copy_verified": False,
    }
    (folder / "status.json").write_text(json.dumps(status))
    # Only completed encrypted archives are retained; no clinical record deletion.
    completed = sorted(folder.glob("betterhealth-*.bh5"), key=lambda p: p.name)
    for path in completed[:-keep]:
        path.unlink()
    return status
