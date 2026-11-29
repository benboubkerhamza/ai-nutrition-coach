"""Tests for app/models.py."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.models import (
    FinalRecipe,
    MealRequest,
    Recipe,
    RecipeSet,
    format_validation_errors,
)


# --- Helpers ------------------------------------------------------------------
def valid_request_data(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "ingredients": ["poulet", "épinards", "tomates", "riz", "pommes de terre"],
        "nb_personnes": 1,
        "calories_par_personne": 700,
    }
    data.update(overrides)
    return data


def valid_recipe_data(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "nom": "Poulet aux épinards et riz",
        "ingredients": [
            {"nom": "blanc de poulet", "grammes": 150, "affichage": "150 g de blanc de poulet"},
            {"nom": "huile d'olive", "grammes": 10, "affichage": "1 c. à soupe d'huile d'olive"},
        ],
        "etapes": ["Cuire le riz.", "Saisir le poulet."],
        "bonnes_pratiques": ["Bien cuire le poulet à cœur."],
    }
    data.update(overrides)
    return data


def zero_macros() -> dict[str, float]:
    return {"kcal": 0, "proteines": 0, "glucides": 0, "lipides": 0}


# --- A. MealRequest -----------------------------------------------------------
def test_valid_request_is_accepted_and_stripped() -> None:
    request = MealRequest(**valid_request_data(ingredients=["  poulet ", "riz"]))
    assert request.ingredients == ["poulet", "riz"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"ingredients": []},
        {"ingredients": ["riz"] * 16},
        {"ingredients": ["riz", "   "]},
        {"nb_personnes": 0},
        {"nb_personnes": 11},
        {"calories_par_personne": 49},
        {"calories_par_personne": 3001},
        {"calories_par_personne": 700.5},
    ],
)
def test_invalid_request_is_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        MealRequest(**valid_request_data(**overrides))


@pytest.mark.parametrize("kcal", [50, 3000])
def test_calorie_hard_limits_are_inclusive(kcal: int) -> None:
    assert MealRequest(**valid_request_data(calories_par_personne=kcal))


@pytest.mark.parametrize("kcal", [300, 700, 1500])
def test_no_warning_in_normal_range(kcal: int) -> None:
    request = MealRequest(**valid_request_data(calories_par_personne=kcal))
    assert request.calorie_warning() is None


@pytest.mark.parametrize("kcal", [299, 1501])
def test_warning_outside_normal_range(kcal: int) -> None:
    request = MealRequest(**valid_request_data(calories_par_personne=kcal))
    warning = request.calorie_warning()
    assert warning is not None
    assert str(kcal) in warning


# --- French error messages ----------------------------------------------------
def test_errors_are_formatted_in_french() -> None:
    with pytest.raises(ValidationError) as exc_info:
        MealRequest(ingredients=["riz", ""], nb_personnes=0, calories_par_personne=10)
    messages = format_validation_errors(exc_info.value)
    assert messages == [
        "L'ingrédient n°2 doit être un texte non vide.",
        "Le nombre de personnes doit être un entier entre 1 et 10.",
        "Les calories par personne doivent être un entier entre 50 et 3000.",
    ]


def test_missing_field_message() -> None:
    with pytest.raises(ValidationError) as exc_info:
        MealRequest(ingredients=["riz"], nb_personnes=1)
    assert format_validation_errors(exc_info.value) == [
        "Le champ « calories_par_personne » est obligatoire."
    ]


# --- B. Recipe (LLM output) ---------------------------------------------------
def test_valid_recipe_is_accepted() -> None:
    recipe = Recipe(**valid_recipe_data())
    assert recipe.ingredients[0].grammes == 150


def test_recipe_rejects_macros_from_llm() -> None:
    with pytest.raises(ValidationError):
        Recipe(**valid_recipe_data(kcal=650))


def test_ingredient_rejects_macros_from_llm() -> None:
    data = valid_recipe_data()
    data["ingredients"][0]["kcal"] = 165
    with pytest.raises(ValidationError):
        Recipe(**data)


@pytest.mark.parametrize("grams", [0, -10, 3001])
def test_ingredient_rejects_invalid_grams(grams: float) -> None:
    data = valid_recipe_data()
    data["ingredients"][0]["grammes"] = grams
    with pytest.raises(ValidationError):
        Recipe(**data)


def test_empty_good_practices_is_allowed() -> None:
    assert Recipe(**valid_recipe_data(bonnes_pratiques=[]))


@pytest.mark.parametrize("count", [2, 4])
def test_recipe_set_requires_exactly_three(count: int) -> None:
    with pytest.raises(ValidationError):
        RecipeSet(recettes=[valid_recipe_data()] * count)


def test_recipe_set_with_three_recipes() -> None:
    assert len(RecipeSet(recettes=[valid_recipe_data()] * 3).recettes) == 3


# --- C. FinalRecipe -----------------------------------------------------------
def final_recipe_data(**overrides: Any) -> dict[str, Any]:
    data = valid_recipe_data(
        macros_total=zero_macros(),
        macros_par_personne=zero_macros(),
        macros_par_ingredient=[{"nom": "blanc de poulet", **zero_macros()}],
        statut="dans_la_cible",
        ecart_pourcent=-2.5,
    )
    data.update(overrides)
    return data


def test_final_recipe_is_built() -> None:
    final = FinalRecipe(**final_recipe_data())
    assert final.statut == "dans_la_cible"
    assert final.avertissement is None


def test_final_recipe_rejects_unknown_status() -> None:
    with pytest.raises(ValidationError):
        FinalRecipe(**final_recipe_data(statut="presque"))


def test_macros_reject_negative_values() -> None:
    with pytest.raises(ValidationError):
        FinalRecipe(**final_recipe_data(macros_total={**zero_macros(), "kcal": -1}))
