"""Quantity adjustment (+ / - buttons): pure Python, no LLM call.

One click changes one ingredient by its cooking step, then the whole recipe
is recomputed exactly like in the pipeline (same calculator, same check).
"""

from app.llm import AdjustmentReviewer
from app.models import (
    MAX_GRAMS,
    AdjustmentReview,
    FinalRecipe,
    MealRequest,
    Recipe,
    RecipeIngredient,
)
from app.pipeline import build_final_recipe
from app.services.food_database import FoodDatabase, get_default_database
from app.services.nutrition_calculator import compute_recipe_nutrition
from app.services.portions import PortionStep, find_step, get_default_steps

Direction = int  # +1 = add one step, -1 = remove one step


def next_quantity(grams: float, step: float, direction: Direction) -> float:
    """Apply one step. + stops at MAX_GRAMS; - never goes below one step."""
    if direction == 1:
        return min(grams + step, MAX_GRAMS)
    if direction == -1:
        # min(step, grams): an amount already below one step is left unchanged.
        return max(grams - step, min(step, grams))
    raise ValueError("direction must be +1 or -1")


def can_change(grams: float, step: float, direction: Direction) -> bool:
    """False when the click would do nothing (used to disable a button)."""
    return next_quantity(grams, step, direction) != grams


def display_text(name: str, grams: float, step: PortionStep) -> str:
    """New 'affichage' after a change: a count for unit foods, else the food name."""
    if step.unit is None:
        return name  # the interface already shows the grams next to it
    return f"{round(grams / step.grams, 1):g} {step.unit}"


def can_adjust(
    recipe: FinalRecipe,
    index: int,
    direction: Direction,
    db: FoodDatabase | None = None,
    steps: dict[str, PortionStep] | None = None,
) -> bool:
    """Would a click on + / - change ingredient n° index? (False = disable the button)."""
    db = db or get_default_database()
    steps = steps if steps is not None else get_default_steps()
    ingredient = recipe.ingredients[index]
    return can_change(ingredient.grammes, find_step(ingredient.nom, steps, db).grams, direction)


def adjust_ingredient(
    recipe: FinalRecipe,
    index: int,
    direction: Direction,
    request: MealRequest,
    db: FoodDatabase | None = None,
    steps: dict[str, PortionStep] | None = None,
) -> FinalRecipe:
    """Change ingredient n° index by one step and recompute the recipe."""
    db = db or get_default_database()
    steps = steps if steps is not None else get_default_steps()
    current = recipe.ingredients[index]
    step = find_step(current.nom, steps, db)
    grams = next_quantity(current.grammes, step.grams, direction)
    if grams == current.grammes:
        return recipe
    changed = RecipeIngredient(nom=current.nom, grammes=grams,
                               affichage=display_text(current.nom, grams, step))
    ingredients = [changed if i == index else ing for i, ing in enumerate(recipe.ingredients)]
    base = Recipe(nom=recipe.nom, ingredients=ingredients, etapes=recipe.etapes,
                  bonnes_pratiques=recipe.bonnes_pratiques)
    nutrition = compute_recipe_nutrition(base, request.nb_personnes, db.find)
    # A fresh FinalRecipe: the old warning ("objectif non atteint...") no longer applies.
    return build_final_recipe(base, nutrition, request)


def review_adjustment(
    llm: AdjustmentReviewer, request: MealRequest, original: Recipe, adjusted: FinalRecipe
) -> AdjustmentReview:
    """One LLM call: opinion on the adjusted recipe. Same ingredients required, only grams change."""
    if [i.nom for i in original.ingredients] != [i.nom for i in adjusted.ingredients]:
        raise ValueError("original and adjusted recipes must have the same ingredients")
    return llm.review_adjustment(request, original, adjusted)
