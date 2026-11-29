"""Tests for app/services/checker.py."""

import pytest

from app.services.checker import check_calories, find_unauthorized_ingredients
from app.services.food_database import get_default_database


@pytest.mark.parametrize("kcal", [665, 700, 735, 665.0, 735.0])
def test_within_target_including_limits(kcal: float) -> None:
    assert check_calories(kcal, 700).status == "dans_la_cible"


@pytest.mark.parametrize("kcal", [660, 740, 664.99, 735.01, 0])
def test_outside_target(kcal: float) -> None:
    assert check_calories(kcal, 700).status == "hors_cible"


def test_limits_with_small_target() -> None:
    # 5 % of 50 = 2.5 -> 47.5 and 52.5 are the exact limits
    assert check_calories(47.5, 50).status == "dans_la_cible"
    assert check_calories(52.5, 50).status == "dans_la_cible"
    assert check_calories(52.6, 50).status == "hors_cible"


def test_gap_is_zero_on_target() -> None:
    assert check_calories(700, 700).gap_percent == 0


def test_gap_is_signed() -> None:
    # (820 - 700) / 700 * 100 = 17.142857...
    assert check_calories(820, 700).gap_percent == pytest.approx(17.142857, abs=1e-6)
    # (630 - 700) / 700 * 100 = -10
    assert check_calories(630, 700).gap_percent == pytest.approx(-10)


@pytest.mark.parametrize("target", [0, -700])
def test_invalid_target_raises(target: int) -> None:
    with pytest.raises(ValueError):
        check_calories(700, target)


# --- find_unauthorized_ingredients --------------------------------------------
USER_LIST = ["poulet", "épinards", "tomates", "riz", "pommes de terre"]


def test_synonym_of_user_ingredient_is_allowed() -> None:
    names = ["blanc de poulet", "riz blanc", "épinard"]
    assert find_unauthorized_ingredients(names, USER_LIST, get_default_database()) == []


def test_base_products_are_allowed() -> None:
    names = ["huile d'olive", "sel", "poivre", "épices", "eau"]
    assert find_unauthorized_ingredients(names, USER_LIST, get_default_database()) == []


def test_ingredient_outside_list_is_reported() -> None:
    names = ["blanc de poulet", "beurre", "saumon"]
    result = find_unauthorized_ingredients(names, USER_LIST, get_default_database())
    assert result == ["beurre", "saumon"]


def test_unknown_food_is_not_reported_here() -> None:
    names = ["blanc de poulet", "quinoa"]
    assert find_unauthorized_ingredients(names, USER_LIST, get_default_database()) == []
