from sqlalchemy import select

from app.models.entities import Food, Nutrient


def composition(db, items):
    """Unknown nutrient values propagate; no implicit zero for missing entries."""
    maps = []
    for food_id, grams in items:
        if db.get(Food, food_id) is None:
            raise ValueError("Unknown food")
        maps.append(
            (
                grams,
                {
                    n.code: (n.per_100g, n.unit)
                    for n in db.scalars(select(Nutrient).where(Nutrient.food_id == food_id))
                },
            )
        )
    codes = set().union(*(m.keys() for _, m in maps)) if maps else set()
    result = {}
    for code in codes:
        units = {m[code][1] for _, m in maps if code in m}
        if len(units) != 1:
            raise ValueError("Incompatible nutrient units")
        result[code] = {
            "value": sum(g * m[code][0] / 100 for g, m in maps)
            if all(code in m for _, m in maps)
            else None,
            "unit": next(iter(units)),
            "complete": all(code in m for _, m in maps),
        }
    return result
