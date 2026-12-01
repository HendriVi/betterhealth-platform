import importlib.metadata
import json
from pathlib import Path

from app.database.session import Base
from app.main import app

root = Path("documentation")
root.mkdir(exist_ok=True)
(root / "openapi.json").write_text(json.dumps(app.openapi(), indent=2))
lines = [
    "# Database entity relationships",
    "",
    "Generated from SQLAlchemy metadata. UUID identifiers and foreign keys are authoritative.",
    "",
    "```mermaid",
    "erDiagram",
]
for table in Base.metadata.sorted_tables:
    lines.append("    " + table.name + " {")
    for col in table.c:
        lines.append(
            "        "
            + str(col.type).replace(" ", "_").replace("(", "_").replace(")", "")
            + " "
            + col.name
            + (" PK" if col.primary_key else "")
        )
    lines.append("    }")
for table in Base.metadata.sorted_tables:
    for fk in table.foreign_keys:
        lines.append(
            "    " + fk.column.table.name + " ||--o{ " + table.name + " : " + fk.parent.name
        )
lines.append("```")
(root / "database-erd.md").write_text("\n".join(lines) + "\n")
packages = []
for dist in importlib.metadata.distributions():
    meta = dist.metadata
    packages.append(
        {
            "name": meta["Name"],
            "version": dist.version,
            "license_expression": meta.get("License-Expression"),
            "license": meta.get("License"),
            "classifiers": [v for v in meta.get_all("Classifier", []) if v.startswith("License")],
            "homepage": meta.get("Home-page"),
            "requires_python": meta.get("Requires-Python"),
            "dependencies": dist.requires,
        }
    )
(root / "dependency-inventory.json").write_text(
    json.dumps(sorted(packages, key=lambda x: x["name"].lower()), indent=2)
)
print("Generated OpenAPI, ERD and installed dependency/license inventory")
