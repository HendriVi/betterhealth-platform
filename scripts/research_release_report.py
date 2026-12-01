import hashlib
import json
from pathlib import Path

root = Path("research")
manifest: dict = {
    "version": "phase2-v1",
    "executed_date": "2026-12-01",
    "clinical_release": False,
    "raw_data_not_in_git": True,
    "inputs": {},
    "artifacts": {},
    "reports": {},
}
for path in sorted((root / "processed").glob("*")):
    if path.is_file():
        manifest["inputs"][path.name] = {
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
for section in ["artifacts", "reports"]:
    for path in sorted((root / section).glob("*")):
        if path.is_file():
            manifest[section][path.name] = {
                "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
(root / "registry/training-manifest.json").write_text(json.dumps(manifest, indent=2))
print("Research input/artifact/report integrity manifest written")
