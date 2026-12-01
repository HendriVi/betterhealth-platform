"""Swiss FSVO workbook import. Header mappings are explicit and release-specific."""

import hashlib
import math
from pathlib import Path

import openpyxl
from sqlalchemy import select

from app.models.entities import Food, Nutrient

ATTRIBUTION = "Swiss Food Composition Database, Federal Food Safety and Veterinary Office FSVO"


def import_workbook(db, path, version, sheet, header_row, name_column, nutrient_columns):
    """Mapping: nutrient_code -> {column: exact workbook header, unit: explicit canonical unit}."""
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = workbook[sheet].iter_rows(values_only=True)
    for _ in range(header_row - 1):
        next(rows)
    header = [str(v).strip() if v is not None else "" for v in next(rows)]
    if name_column not in header:
        raise ValueError("Name header missing; review workbook release")
    for spec in nutrient_columns.values():
        if spec["column"] not in header:
            raise ValueError("Nutrient header missing: " + spec["column"])
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    count = 0
    for raw in rows:
        record = dict(zip(header, raw))
        name = record.get(name_column)
        if not name or not isinstance(name, str):
            continue
        if db.scalar(
            select(Food).where(
                Food.source == "FSVO", Food.source_version == version, Food.name == name
            )
        ):
            continue
        food = Food(
            name=name,
            source="FSVO",
            source_version=version,
            source_record={
                "columns": header,
                "values": [str(v) if v is not None else None for v in raw],
                "file_sha256": digest,
                "attribution": ATTRIBUTION,
            },
            license="FSVO attribution-required commercial/scientific use",
            allergens=[],
            tags=[],
        )
        db.add(food)
        db.flush()
        for code, spec in nutrient_columns.items():
            value = record.get(spec["column"])
            # Missing/trace/below-detection values remain absent rather than becoming zero.
            if (
                value is None
                or value in {"", "-", "tr", "Tr", "NA"}
                or isinstance(value, str)
                and value.startswith("<")
            ):
                continue
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(value) or value < 0:
                raise ValueError("Invalid source nutrient")
            db.add(Nutrient(food_id=food.id, code=code, per_100g=value, unit=spec["unit"]))
        count += 1
    workbook.close()
    return {
        "imported": count,
        "file_sha256": digest,
        "attribution": ATTRIBUTION,
        "allergen_notice": "FSVO nutrient import does not certify allergen absence. Curator review required before planning.",
    }
