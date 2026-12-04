"""Idempotent fictional recipes for the isolated synthetic preview; no real food claims."""

from app.models.entities import Food, Recipe, RecipeIngredient
from app.precision.models import RecipeProfile
from sqlalchemy import select


def seed_recipes(db, org, actor):
    if org.name != "SYNTHETIC BetterHealth":
        raise ValueError("Synthetic organization required")
    food = db.scalar(select(Food).where(Food.name == "SYNTHETIC balanced ingredient"))
    if not food or not food.source_record.get("synthetic"):
        raise ValueError("Explicitly synthetic ingredient required")
    created = 0
    for n in range(12):
        name = f"SYNTHETIC planning recipe {n + 1:02d}"
        recipe = db.scalar(select(Recipe).where(Recipe.org_id == org.id, Recipe.name == name))
        if recipe:
            continue
        recipe = Recipe(org_id=org.id, name=name, servings=1, preparation="fictional cooked meal")
        db.add(recipe)
        db.flush()
        db.add(RecipeIngredient(recipe_id=recipe.id, food_id=food.id, grams=120 + n * 2))
        db.add(
            RecipeProfile(
                recipe_id=recipe.id,
                meal_types=["breakfast", "lunch", "dinner"],
                prep_minutes=15,
                tags=["synthetic"],
                reviewed_by=actor.id,
            )
        )
        created += 1
    return created
