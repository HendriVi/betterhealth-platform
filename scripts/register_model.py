"""Trusted offline registry entry. Never an arbitrary public upload endpoint."""

import argparse
import hashlib
import json
from pathlib import Path
from uuid import UUID

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.entities import ModelVersion, User

p = argparse.ArgumentParser()
p.add_argument("artifact")
p.add_argument("manifest")
p.add_argument("--curator-id", required=True)
p.add_argument("--version", required=True)
args = p.parse_args()
root = Path(get_settings().model_artifact_root).resolve()
path = Path(args.artifact).resolve()
if not path.is_relative_to(root):
    raise SystemExit("Place trusted artifact under MODEL_ARTIFACT_ROOT")
manifest = json.load(open(args.manifest))
manifest["artifact_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
with SessionLocal() as db:
    curator = db.get(User, UUID(args.curator_id))
    if not curator or curator.role != "admin":
        raise SystemExit("Registry administrator required")
    db.add(
        ModelVersion(
            name="glucose-iauc",
            version=args.version,
            status="experimental",
            manifest=manifest,
            artifact_path=str(path.relative_to(root)),
        )
    )
    db.commit()
print("Registered experimental version; clinical promotion remains a separate reviewed process")
