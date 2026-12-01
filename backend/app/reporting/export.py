from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from app.database.session import Base


def export_patient(db, patient):
    """Patient-owned tables plus all linked detail rows; never exports authentication secrets."""
    records = {}
    parent_ids = {}
    for table in Base.metadata.sorted_tables:
        if "patient_id" in table.c and table.name != "audit_logs":
            rows = (
                db.execute(select(table).where(table.c.patient_id == patient.id)).mappings().all()
            )
            records[table.name] = [dict(r) for r in rows]
            parent_ids[table.name] = [r["id"] for r in rows if "id" in r]
    for table in Base.metadata.sorted_tables:
        if table.name in records or table.name in {
            "users",
            "sessions",
            "action_tokens",
            "organizations",
            "role_permissions",
            "patients",
            "recipes",
            "recipe_ingredients",
            "foods",
            "nutrients",
            "model_versions",
            "audit_logs",
        }:
            continue
        for column in table.c:
            for fk in column.foreign_keys:
                if fk.column.table.name in parent_ids:
                    rows = (
                        db.execute(
                            select(table).where(column.in_(parent_ids[fk.column.table.name]))
                        )
                        .mappings()
                        .all()
                    )
                    records[table.name] = [dict(r) for r in rows]
    food_ids = {row["food_id"] for row in records.get("meal_items", [])}
    for name in ["foods", "nutrients"]:
        table = Base.metadata.tables[name]
        key = table.c.id if name == "foods" else table.c.food_id
        records[name] = [
            dict(r) for r in db.execute(select(table).where(key.in_(food_ids))).mappings()
        ]
    # Audit is included with identifiers and action only (no narrative PHI).
    audit_table = Base.metadata.tables["audit_logs"]
    records["audit_logs"] = [
        dict(r)
        for r in db.execute(
            select(audit_table).where(audit_table.c.patient_id == patient.id)
        ).mappings()
    ]
    return jsonable_encoder(
        {
            "schema_version": "export-v1",
            "synthetic": patient.synthetic,
            "patient": {
                "id": patient.id,
                "label": patient.label,
                "age": patient.age,
                "sex": patient.sex,
            },
            "records": records,
            "documents": "Object keys provided; binaries require authorized storage retrieval",
        }
    )
