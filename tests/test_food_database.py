"""Tests for app/services/food_database.py."""

import pytest

from app.models import Food, Macros
from app.services.food_database import (
    FoodDatabase,
    find_food,
    get_default_database,
    normalize_name,
)


def make_food(name: str, kcal: float = 100) -> Food:
    macros = Macros(kcal=kcal, proteines=0, glucides=0, lipides=0)
    return Food(name=name, per_100g=macros, is_provisional=True)


# --- normalize_name -----------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Épinards  ", "epinard"),
        ("Œufs", "oeuf"),
        ("pommes   de terre", "pomme de terre"),
        ("riz", "riz"),
        ("pois chiches", "poi chiche"),
    ],
)
def test_normalize_name(raw: str, expected: str) -> None:
    assert normalize_name(raw) == expected


# --- FoodDatabase with controlled data ----------------------------------------
def test_find_exact_and_synonym() -> None:
    db = FoodDatabase([make_food("blanc de poulet")], {"poulet": "blanc de poulet"})
    assert db.find("blanc de poulet").name == "blanc de poulet"
    assert db.find("Poulet").name == "blanc de poulet"


def test_unknown_food_returns_none() -> None:
    db = FoodDatabase([make_food("tomate")], {})
    assert db.find("quinoa") is None


def test_no_fuzzy_matching() -> None:
    db = FoodDatabase([make_food("riz blanc")], {"riz": "riz blanc"})
    assert db.find("riz basmati") is None


def test_duplicate_food_is_rejected() -> None:
    with pytest.raises(ValueError):
        FoodDatabase([make_food("tomate"), make_food("Tomates")], {})


def test_synonym_to_unknown_food_is_rejected() -> None:
    with pytest.raises(ValueError):
        FoodDatabase([make_food("tomate")], {"poulet": "blanc de poulet"})


# --- Real provisional table ---------------------------------------------------
def test_poulet_means_raw_chicken_breast() -> None:
    food = find_food("poulet")
    assert food is not None
    assert food.name == "blanc de poulet"
    assert food.is_provisional is True


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("épinards", "épinard"),
        ("tomates", "tomate"),
        ("riz", "riz blanc"),
        ("pommes de terre", "pomme de terre"),
        ("huile", "huile d'olive"),
        ("oeufs", "œuf"),
        ("pates", "pâtes"),
    ],
)
def test_common_ingredients_are_found(query: str, expected: str) -> None:
    food = find_food(query)
    assert food is not None
    assert food.name == expected


def test_unknown_ingredient_in_real_table() -> None:
    assert find_food("dragon fruit") is None


def test_real_table_values_are_read_from_file() -> None:
    oil = find_food("huile d'olive")
    assert oil is not None
    assert oil.per_100g.kcal == 900
    assert oil.per_100g.lipides == 100


def test_default_database_is_loaded_once() -> None:
    assert get_default_database() is get_default_database()
