"""Deterministic nutrition computation. Never done by the LLM."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.models import Food, IngredientMacros, Macros, Recipe

FoodFinder = Callable[[str], Food | None]
MACRO_FIELDS = ("kcal", "proteines", "glucides", "lipides")


class UnknownIngredientError(Exception):
    """Raised when some recipe ingredients have no match in the food table."""

    def __init__(self, names: list[str]) -> None:
        self.names = names
        super().__init__(f"Unknown ingredients: {', '.join(names)}")


@dataclass(frozen=True)
class RecipeNutrition:
    total: Macros
    per_person: Macros
    per_ingredient: list[IngredientMacros]


def ingredient_macros(food: Food, grams: float, name: str) -> IngredientMacros:
    """Macros for `grams` of a food: value_per_100g * grams / 100."""
    values = {field: getattr(food.per_100g, field) * grams / 100 for field in MACRO_FIELDS}
    return IngredientMacros(nom=name, **values)


def sum_macros(items: Sequence[Macros]) -> Macros:
    """Field-by-field sum. An empty list gives zeros."""
    return Macros(**{field: sum(getattr(m, field) for m in items) for field in MACRO_FIELDS})


def divide_macros(macros: Macros, divisor: int) -> Macros:
    """Field-by-field division, e.g. by the number of people."""
    if divisor <= 0:
        raise ValueError("divisor must be strictly positive")
    return Macros(**{field: getattr(macros, field) / divisor for field in MACRO_FIELDS})


def compute_recipe_nutrition(recipe: Recipe, nb_personnes: int, find: FoodFinder) -> RecipeNutrition:
    """Total, per-person and per-ingredient macros of a recipe (raw weights)."""
    per_ingredient: list[IngredientMacros] = []
    unknown: list[str] = []
    for ingredient in recipe.ingredients:
        food = find(ingredient.nom)
        if food is None:
            unknown.append(ingredient.nom)
            continue
        per_ingredient.append(ingredient_macros(food, ingredient.grammes, ingredient.nom))
    if unknown:
        raise UnknownIngredientError(unknown)
    total = sum_macros(per_ingredient)
    return RecipeNutrition(total, divide_macros(total, nb_personnes), per_ingredient)
