"""Central pipeline: generer_repas(request) -> MealResult.

validation (done before) -> LLM (3 recipes) -> food matching -> macros
-> ±5 % check -> correction loop (max 3 attempts per recipe) -> result
"""

import logging
from dataclasses import dataclass

from app.llm import SCHEMA_ATTEMPTS, LLMOutputError, RecipeGenerator
from app.models import FinalRecipe, Food, MealRequest, MealResult, Recipe
from app.services.checker import (
    BASE_PRODUCTS,
    TOLERANCE_PERCENT,
    check_calories,
    find_unauthorized_ingredients,
)
from app.services.food_database import FoodDatabase, get_default_database
from app.services.nutrition_calculator import (
    RecipeNutrition,
    UnknownIngredientError,
    compute_recipe_nutrition,
)
from app.services.objectives import RULES, check_objective, objective_feedback

logger = logging.getLogger(__name__)

RECIPES_PER_REQUEST = 3
MAX_ATTEMPTS_PER_RECIPE = 3
# 1 generation + 2 corrections per recipe, each possibly retried once for format.
MAX_LLM_CALLS = (1 + RECIPES_PER_REQUEST * (MAX_ATTEMPTS_PER_RECIPE - 1)) * SCHEMA_ATTEMPTS


class NoUsableIngredientError(Exception):
    """None of the user's ingredients exists in the food table (no LLM call)."""


@dataclass(frozen=True)
class Evaluation:
    final: FinalRecipe | None  # None = recipe rejected (invalid ingredients)
    feedback: str | None  # None = nothing to fix


def generer_repas(
    request: MealRequest, llm: RecipeGenerator, db: FoodDatabase | None = None
) -> MealResult:
    """Generate 3 recipes whose macros are computed by Python."""
    db = db or get_default_database()
    calls_before = llm.call_count
    catalog, unknown = build_catalog(request.ingredients, db)
    messages = _initial_messages(request, unknown)

    recipe_set = llm.generate_recipes(request, catalog)
    finals: list[FinalRecipe] = []
    for index, recipe in enumerate(recipe_set.recettes, start=1):
        final = improve_recipe(recipe, request, llm, db, catalog)
        if final is None:
            messages.append(f"La recette {index} a été écartée : ses ingrédients restent invalides.")
        else:
            finals.append(final)

    calls = llm.call_count - calls_before
    logger.info("Appels LLM pour cette demande : %d (maximum %d)", calls, MAX_LLM_CALLS)
    is_provisional = any(food.is_provisional for food in catalog)
    return MealResult(demande=request, recettes=finals, messages=messages, nb_appels_llm=calls,
                      donnees_provisoires=is_provisional)


def build_catalog(user_ingredients: list[str], db: FoodDatabase) -> tuple[list[Food], list[str]]:
    """Foods the LLM may use (user's + base products), and unknown user ingredients."""
    user_foods: list[Food] = []
    unknown: list[str] = []
    for name in user_ingredients:
        food = db.find(name)
        if food is None:
            unknown.append(name)
        elif food not in user_foods:
            user_foods.append(food)
    if not user_foods:
        raise NoUsableIngredientError(
            "Aucun de tes ingrédients n'est dans la base d'aliments : " + ", ".join(unknown) + "."
        )
    base_foods = [f for n in BASE_PRODUCTS if (f := db.find(n)) is not None and f not in user_foods]
    return user_foods + base_foods, unknown


def _initial_messages(request: MealRequest, unknown: list[str]) -> list[str]:
    messages: list[str] = []
    warning = request.calorie_warning()
    if warning:
        messages.append(warning)
    if unknown:
        messages.append("Ingrédients absents de la base, ignorés : " + ", ".join(unknown) + ".")
    return messages


def improve_recipe(
    recipe: Recipe, request: MealRequest, llm: RecipeGenerator, db: FoodDatabase, catalog: list[Food]
) -> FinalRecipe | None:
    """Correction loop: up to MAX_ATTEMPTS_PER_RECIPE, then the best valid version."""
    best: FinalRecipe | None = None
    candidate = recipe
    for attempt in range(1, MAX_ATTEMPTS_PER_RECIPE + 1):
        evaluation = evaluate_recipe(candidate, request, db)
        if evaluation.final is not None and evaluation.feedback is None:
            return evaluation.final
        best = _closest(best, evaluation.final)
        if attempt == MAX_ATTEMPTS_PER_RECIPE:
            break
        feedback = evaluation.feedback or ""
        try:
            candidate = llm.fix_recipe(request, candidate, feedback, catalog)
        except LLMOutputError:
            logger.warning("Invalid LLM correction, keeping the best version so far")
            break
    return _with_warning(best, request) if best is not None else None


def evaluate_recipe(recipe: Recipe, request: MealRequest, db: FoodDatabase) -> Evaluation:
    """Validate ingredients, compute macros, check the target. Pure Python."""
    names = [ingredient.nom for ingredient in recipe.ingredients]
    problems: list[str] = []
    unauthorized = find_unauthorized_ingredients(names, request.ingredients, db)
    if unauthorized:
        problems.append("Ces ingrédients ne sont pas dans la liste de l'utilisateur : "
                        + ", ".join(unauthorized) + ". Retire-les.")
    try:
        nutrition = compute_recipe_nutrition(recipe, request.nb_personnes, db.find)
    except UnknownIngredientError as error:
        problems.append("Ces ingrédients ne sont pas dans le catalogue : "
                        + ", ".join(error.names) + ". Utilise les noms exacts du catalogue.")
    if problems:
        return Evaluation(final=None, feedback=" ".join(problems))

    final = build_final_recipe(recipe, nutrition, request)
    return Evaluation(final=final, feedback=recipe_feedback(final, nutrition, request))


def build_final_recipe(recipe: Recipe, nutrition: RecipeNutrition, request: MealRequest) -> FinalRecipe:
    """Recipe + Python-computed macros + calorie and objective checks. Shared with adjustment.py."""
    check = check_calories(nutrition.per_person.kcal, request.calories_par_personne)
    objective = check_objective(nutrition.per_person, request.objectif)
    return FinalRecipe(
        **recipe.model_dump(),
        macros_total=nutrition.total,
        macros_par_personne=nutrition.per_person,
        macros_par_ingredient=nutrition.per_ingredient,
        statut=check.status,
        ecart_pourcent=check.gap_percent,
        objectif_atteint=objective.met,
        ecarts_objectif=objective.problems,
    )


def recipe_feedback(final: FinalRecipe, nutrition: RecipeNutrition, request: MealRequest) -> str | None:
    """Correction message: calories first, then objective. None = recipe accepted."""
    parts: list[str] = []
    if final.statut != "dans_la_cible":
        parts.append(calorie_feedback(nutrition, request))
    if not final.objectif_atteint:
        check = check_objective(nutrition.per_person, request.objectif)
        parts.append(objective_feedback(check, request.objectif))
    return " ".join(parts) or None


def calorie_feedback(nutrition: RecipeNutrition, request: MealRequest) -> str:
    """Precise correction message, e.g. 'Tu es à 820 kcal..., vise 700... Réduis surtout : riz'."""
    target = request.calories_par_personne
    actual = nutrition.per_person.kcal
    low = target * (100 - TOLERANCE_PERCENT) / 100
    high = target * (100 + TOLERANCE_PERCENT) / 100
    main = max(nutrition.per_ingredient, key=lambda m: m.kcal).nom
    action = "Réduis surtout" if actual > target else "Augmente surtout"
    return (f"Tu es à {actual:.0f} kcal par personne, vise {target} "
            f"(entre {low:.0f} et {high:.0f}). {action} : {main}.")


def _rank(recipe: FinalRecipe) -> tuple[bool, bool, float]:
    """Lower is better: calories in target first, then objective met, then smallest gap."""
    return (recipe.statut != "dans_la_cible", not recipe.objectif_atteint,
            abs(recipe.ecart_pourcent))


def _closest(best: FinalRecipe | None, candidate: FinalRecipe | None) -> FinalRecipe | None:
    if candidate is None:
        return best
    if best is None or _rank(candidate) < _rank(best):
        return candidate
    return best


def _with_warning(recipe: FinalRecipe, request: MealRequest) -> FinalRecipe:
    parts: list[str] = []
    if recipe.statut != "dans_la_cible":
        kcal = recipe.macros_par_personne.kcal
        parts.append(f"Calories non atteintes : {kcal:.0f} kcal par personne au lieu de "
                     f"{request.calories_par_personne} (écart {recipe.ecart_pourcent:+.1f} %).")
    if not recipe.objectif_atteint:
        parts.append(f"Objectif « {RULES[request.objectif].label} » non atteint.")
    message = " ".join(parts) + " Meilleure version proposée."
    return recipe.model_copy(update={"avertissement": message})
