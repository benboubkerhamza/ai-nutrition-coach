"""Tests for app/services/nutrition_calculator.py.

Foods are defined here with known values, so every expected number can be
checked by hand, independently of the provisional table.
"""

import pytest

from app.models import Food, Macros, Recipe
from app.services.nutrition_calculator import (
    UnknownIngredientError,
    compute_recipe_nutrition,
    divide_macros,
    ingredient_macros,
    sum_macros,
)

RICE = Food(
    name="riz blanc",
    per_100g=Macros(kcal=355, proteines=7, glucides=78, lipides=0.6),
    is_provisional=True,
)
OIL = Food(
    name="huile d'olive",
    per_100g=Macros(kcal=900, proteines=0, glucides=0, lipides=100),
    is_provisional=True,
)
FOODS = {"riz blanc": RICE, "huile d'olive": OIL}


def fake_find(name: str) -> Food | None:
    return FOODS.get(name)


def make_recipe(*ingredients: tuple[str, float]) -> Recipe:
    return Recipe(
        nom="Test",
        ingredients=[{"nom": n, "grammes": g, "affichage": f"{g} g de {n}"} for n, g in ingredients],
        etapes=["Cuire."],
        bonnes_pratiques=[],
    )


def test_ingredient_macros_200g_rice() -> None:
    # 355 * 200 / 100 = 710 ; 7*2 = 14 ; 78*2 = 156 ; 0.6*2 = 1.2
    m = ingredient_macros(RICE, 200, "riz blanc")
    assert m.nom == "riz blanc"
    assert m.kcal == pytest.approx(710)
    assert m.proteines == pytest.approx(14)
    assert m.glucides == pytest.approx(156)
    assert m.lipides == pytest.approx(1.2)


def test_ingredient_macros_10g_oil() -> None:
    # 900 * 10 / 100 = 90 kcal ; 100 * 10 / 100 = 10 g lipides
    m = ingredient_macros(OIL, 10, "huile d'olive")
    assert m.kcal == pytest.approx(90)
    assert m.lipides == pytest.approx(10)


def test_sum_macros() -> None:
    a = Macros(kcal=710, proteines=14, glucides=156, lipides=1.2)
    b = Macros(kcal=90, proteines=0, glucides=0, lipides=10)
    total = sum_macros([a, b])
    assert total.kcal == pytest.approx(800)
    assert total.lipides == pytest.approx(11.2)


def test_sum_of_empty_list_is_zero() -> None:
    assert sum_macros([]).kcal == 0


def test_divide_macros() -> None:
    half = divide_macros(Macros(kcal=800, proteines=14, glucides=156, lipides=11.2), 2)
    assert half.kcal == pytest.approx(400)
    assert half.lipides == pytest.approx(5.6)


def test_divide_by_zero_raises() -> None:
    with pytest.raises(ValueError):
        divide_macros(Macros(kcal=1, proteines=0, glucides=0, lipides=0), 0)


def test_full_recipe_for_two_people() -> None:
    # Total: 710 + 90 = 800 kcal -> 400 kcal per person
    result = compute_recipe_nutrition(make_recipe(("riz blanc", 200), ("huile d'olive", 10)), 2, fake_find)
    assert result.total.kcal == pytest.approx(800)
    assert result.total.glucides == pytest.approx(156)
    assert result.per_person.kcal == pytest.approx(400)
    assert result.per_person.proteines == pytest.approx(7)
    assert [m.nom for m in result.per_ingredient] == ["riz blanc", "huile d'olive"]


def test_all_unknown_ingredients_are_reported() -> None:
    recipe = make_recipe(("riz blanc", 100), ("quinoa", 50), ("tofu", 80))
    with pytest.raises(UnknownIngredientError) as exc_info:
        compute_recipe_nutrition(recipe, 1, fake_find)
    assert exc_info.value.names == ["quinoa", "tofu"]
