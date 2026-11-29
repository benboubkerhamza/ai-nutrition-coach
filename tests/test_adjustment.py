"""Tests for app/adjustment.py: + / - recompute in pure Python (no LLM).

Round values: blanc de poulet 100 kcal/100 g, riz blanc 400, œuf 140.
"""

import pytest

from app.adjustment import (
    adjust_ingredient,
    can_adjust,
    can_change,
    display_text,
    next_quantity,
    review_adjustment,
)
from app.llm import FakeRecipeGenerator
from app.models import (
    MAX_GRAMS,
    AdjustmentReview,
    FinalRecipe,
    Food,
    Macros,
    MealRequest,
    Recipe,
    RecipeSet,
)
from app.pipeline import build_final_recipe
from app.services.food_database import FoodDatabase
from app.services.nutrition_calculator import compute_recipe_nutrition
from app.services.portions import PortionStep


def make_food(name: str, kcal: float) -> Food:
    return Food(name=name, per_100g=Macros(kcal=kcal, proteines=0, glucides=0, lipides=0),
                is_provisional=True)


DB = FoodDatabase([make_food("blanc de poulet", 100), make_food("riz blanc", 400),
                   make_food("œuf", 140)], {})
STEPS = {"blanc de poulet": PortionStep(25), "riz blanc": PortionStep(25),
         "oeuf": PortionStep(50, "œuf(s)")}
REQUEST = MealRequest(ingredients=["poulet", "riz", "œuf"], nb_personnes=2,
                      calories_par_personne=700)


def final_recipe(chicken: float = 300, rice: float = 275, egg: float = 100) -> FinalRecipe:
    """Default: 300 + 1100 + 140 = 1540 kcal total, 770 per person (hors cible, +10 %)."""
    grams = {"blanc de poulet": chicken, "riz blanc": rice, "œuf": egg}
    recipe = Recipe(
        nom="R",
        ingredients=[{"nom": n, "grammes": g, "affichage": f"{g} g"} for n, g in grams.items()],
        etapes=["Cuire."],
        bonnes_pratiques=[],
    )
    nutrition = compute_recipe_nutrition(recipe, REQUEST.nb_personnes, DB.find)
    return build_final_recipe(recipe, nutrition, REQUEST)


# --- next_quantity ------------------------------------------------------------
def test_plus_adds_one_step() -> None:
    assert next_quantity(150, 25, +1) == 175


def test_minus_removes_one_step() -> None:
    assert next_quantity(150, 25, -1) == 125


def test_minus_stops_at_one_step() -> None:
    assert next_quantity(25, 25, -1) == 25
    assert next_quantity(30, 25, -1) == 25


def test_minus_leaves_amount_below_one_step_unchanged() -> None:
    assert next_quantity(3, 5, -1) == 3


def test_plus_stops_at_max_grams() -> None:
    assert next_quantity(MAX_GRAMS - 10, 25, +1) == MAX_GRAMS


def test_invalid_direction_is_rejected() -> None:
    with pytest.raises(ValueError):
        next_quantity(100, 25, 2)


def test_can_change_is_false_at_the_limits() -> None:
    assert can_change(25, 25, -1) is False
    assert can_change(MAX_GRAMS, 25, +1) is False
    assert can_change(100, 25, -1) is True


# --- display_text -------------------------------------------------------------
def test_display_text_counts_units() -> None:
    assert display_text("œuf", 150, PortionStep(50, "œuf(s)")) == "3 œuf(s)"
    assert display_text("œuf", 120, PortionStep(50, "œuf(s)")) == "2.4 œuf(s)"


def test_display_text_without_unit_is_the_name() -> None:
    assert display_text("riz blanc", 300, PortionStep(25)) == "riz blanc"


# --- adjust_ingredient --------------------------------------------------------
def test_minus_rice_recomputes_macros_and_status() -> None:
    before = final_recipe()
    assert before.statut == "hors_cible"
    after = adjust_ingredient(before, 1, -1, REQUEST, DB, STEPS)  # rice 275 -> 250 g
    assert after.ingredients[1].grammes == 250
    assert after.macros_total.kcal == pytest.approx(300 + 1000 + 140)
    assert after.macros_par_personne.kcal == pytest.approx(720)
    assert after.macros_par_ingredient[1].kcal == pytest.approx(1000)
    assert after.statut == "dans_la_cible"
    assert after.ecart_pourcent == pytest.approx(720 / 7 - 100)


def test_plus_egg_adds_one_egg_and_updates_display() -> None:
    after = adjust_ingredient(final_recipe(), 2, +1, REQUEST, DB, STEPS)
    assert after.ingredients[2].grammes == 150
    assert after.ingredients[2].affichage == "3 œuf(s)"


def test_other_ingredients_are_untouched() -> None:
    before = final_recipe()
    after = adjust_ingredient(before, 0, +1, REQUEST, DB, STEPS)
    assert after.ingredients[1:] == before.ingredients[1:]


def test_blocked_click_returns_the_same_recipe() -> None:
    before = final_recipe(chicken=25)
    assert adjust_ingredient(before, 0, -1, REQUEST, DB, STEPS) is before


def test_old_warning_is_cleared_after_adjustment() -> None:
    before = final_recipe().model_copy(update={"avertissement": "Objectif non atteint"})
    assert adjust_ingredient(before, 1, -1, REQUEST, DB, STEPS).avertissement is None


def test_can_adjust_uses_the_ingredient_step() -> None:
    recipe = final_recipe(chicken=25, egg=100)
    assert can_adjust(recipe, 0, -1, DB, STEPS) is False  # chicken already at one step
    assert can_adjust(recipe, 2, -1, DB, STEPS) is True  # 2 eggs -> 1 egg


# --- review_adjustment --------------------------------------------------------
def test_review_calls_the_llm_once() -> None:
    review = AdjustmentReview(avis="Ok", alertes=[], etapes=["Cuire."])
    fake = FakeRecipeGenerator(RecipeSet(recettes=[final_recipe()] * 3), review=review)
    before = final_recipe()
    after = adjust_ingredient(before, 1, -1, REQUEST, DB, STEPS)
    assert review_adjustment(fake, REQUEST, before, after) is review
    assert fake.call_count == 1


def test_review_refuses_different_ingredients() -> None:
    fake = FakeRecipeGenerator(RecipeSet(recettes=[final_recipe()] * 3))
    other = final_recipe().model_copy(update={"ingredients": final_recipe().ingredients[:2]})
    with pytest.raises(ValueError):
        review_adjustment(fake, REQUEST, final_recipe(), other)
    assert fake.call_count == 0


def test_adjustment_recomputes_the_objective() -> None:
    protein_request = REQUEST.model_copy(update={"objectif": "proteine"})
    db = FoodDatabase([
        Food(name="blanc de poulet", per_100g=Macros(kcal=100, proteines=25, glucides=0, lipides=0),
             is_provisional=True),
        Food(name="riz blanc", per_100g=Macros(kcal=400, proteines=0, glucides=100, lipides=0),
             is_provisional=True),
        make_food("œuf", 140),
    ], {})
    recipe = Recipe(nom="R", etapes=["Cuire."], bonnes_pratiques=[], ingredients=[
        {"nom": "blanc de poulet", "grammes": 50, "affichage": "50 g"},
        {"nom": "riz blanc", "grammes": 50, "affichage": "50 g"},
    ])
    nutrition = compute_recipe_nutrition(recipe, 2, db.find)
    before = build_final_recipe(recipe, nutrition, protein_request)  # protein 50/(50+200) = 20 %
    assert before.objectif_atteint is False
    after = adjust_ingredient(before, 0, +1, protein_request, db, STEPS)  # 75/(75+200) = 27 %
    assert after.objectif_atteint is True and after.ecarts_objectif == []
