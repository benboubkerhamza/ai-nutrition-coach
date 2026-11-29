"""Checks on a recipe: calorie target (±5 %) and allowed ingredients."""

from dataclasses import dataclass

from app.models import TargetStatus
from app.services.food_database import FoodDatabase

TOLERANCE_PERCENT = 5
# Allowed even if the user did not list them (SPEC rule 3).
BASE_PRODUCTS = ["huile", "sel", "poivre", "épices", "eau"]


@dataclass(frozen=True)
class CalorieCheck:
    """Result of the calorie check."""

    status: TargetStatus
    gap_percent: float  # signed: negative = below target (for display only)


def check_calories(kcal_per_person: float, target_kcal: int) -> CalorieCheck:
    """Compare kcal per person to the target, with ±TOLERANCE_PERCENT tolerance.

    The decision uses multiplications only (no division), so the limits
    (e.g. 665 and 735 for a 700 target) are evaluated exactly.
    """
    if target_kcal <= 0:
        raise ValueError("target_kcal must be strictly positive")

    difference = kcal_per_person - target_kcal
    is_within = abs(difference) * 100 <= target_kcal * TOLERANCE_PERCENT
    status: TargetStatus = "dans_la_cible" if is_within else "hors_cible"
    gap_percent = difference / target_kcal * 100
    return CalorieCheck(status=status, gap_percent=gap_percent)


def find_unauthorized_ingredients(
    recipe_names: list[str], user_ingredients: list[str], db: FoodDatabase
) -> list[str]:
    """Return recipe ingredients that are neither from the user list nor base products.

    Comparison is done on the resolved food (synonyms applied), so "poulet"
    in the user list allows "blanc de poulet" in the recipe.
    Unknown foods are ignored here: the calculator reports them.
    """
    allowed = _resolved_names(user_ingredients + BASE_PRODUCTS, db)
    unauthorized: list[str] = []
    for name in recipe_names:
        food = db.find(name)
        if food is not None and food.name not in allowed:
            unauthorized.append(name)
    return unauthorized


def _resolved_names(names: list[str], db: FoodDatabase) -> set[str]:
    return {food.name for name in names if (food := db.find(name)) is not None}
