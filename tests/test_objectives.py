"""Tests for app/services/objectives.py (deterministic objective check).

Energy shares use 4 / 4 / 9 kcal per gram (protein / carbs / fat).
"""

import pytest

from app.models import Macros
from app.services.objectives import (
    RULES,
    check_objective,
    energy_shares,
    objective_feedback,
)


def macros(protein: float, carbs: float, fat: float) -> Macros:
    return Macros(kcal=4 * protein + 4 * carbs + 9 * fat, proteines=protein, glucides=carbs, lipides=fat)


# P 25 g = 100 kcal, G 50 g = 200 kcal, L 100/9 g = 100 kcal -> 25 % / 50 % / 25 %
QUARTER_HALF_QUARTER = macros(25, 50, 100 / 9)


def test_energy_shares_in_percent() -> None:
    shares = energy_shares(QUARTER_HALF_QUARTER)
    assert shares["proteines"] == pytest.approx(25)
    assert shares["glucides"] == pytest.approx(50)
    assert shares["lipides"] == pytest.approx(25)


def test_energy_shares_of_an_empty_dish_are_zero() -> None:
    assert energy_shares(macros(0, 0, 0)) == {"proteines": 0, "glucides": 0, "lipides": 0}


def test_balanced_dish_meets_equilibre() -> None:
    # P 20 %, G 50 %, L 30 %
    check = check_objective(macros(20, 50, 30 / 9 * 4), "equilibre")
    assert check.met is True and check.problems == []


def test_rice_heavy_dish_fails_equilibre_on_carbs() -> None:
    # Measured V1 recipe: P 29 g, G 119 g, L 10 g -> 476 / (116 + 476 + 90) = carbs ~70 %
    check = check_objective(macros(29, 119, 10), "equilibre")
    assert check.met is False
    assert check.problems == ["Glucides : 70 % des calories, vise au plus 55 %."]


def test_equilibre_limits_are_inclusive() -> None:
    # P exactly 20 %, G exactly 55 %, L 25 %.
    # 220 / 400 * 100 = 55.00000000000001 in floating point: must still count as 55 %.
    assert check_objective(macros(20, 55, 25 / 9 * 4), "equilibre").met is True


def test_proteine_requires_25_percent() -> None:
    assert check_objective(QUARTER_HALF_QUARTER, "proteine").met is True
    check = check_objective(macros(17, 63, 20 / 9 * 4), "proteine")
    assert check.problems == ["Protéines : 17 % des calories, vise au moins 25 %."]


def test_proteine_also_limits_fat() -> None:
    # P 30 %, G 20 %, L 50 %
    check = check_objective(macros(30, 20, 50 / 9 * 4), "proteine")
    assert check.problems == ["Lipides : 50 % des calories, vise au plus 40 %."]


def test_gourmand_has_no_criterion() -> None:
    assert RULES["gourmand"].ranges == {}
    assert check_objective(macros(5, 10, 80), "gourmand").met is True


def test_feedback_names_objective_and_problems() -> None:
    check = check_objective(macros(29, 119, 10), "equilibre")
    feedback = objective_feedback(check, "equilibre")
    assert feedback.startswith("Objectif « Équilibré » non atteint : Glucides : 70 %")
    assert "mêmes calories totales" in feedback


def test_feedback_is_empty_when_met() -> None:
    check = check_objective(QUARTER_HALF_QUARTER, "proteine")
    assert objective_feedback(check, "proteine") == ""


def test_message_never_contradicts_the_limit() -> None:
    # Real-LLM case: protein 20.3 % was refused while displayed as "20 %, vise au plus 20 %".
    # P 20.3 %, G 54.7 %, L 25 %  -> rounded 20 / 55 / 25: accepted.
    assert check_objective(macros(20.3, 54.7, 25 / 9 * 4), "equilibre").met is True
    # P 20.6 % -> rounded 21 %: refused, and the message shows 21 %.
    check = check_objective(macros(20.6, 54.4, 25 / 9 * 4), "equilibre")
    assert check.problems == ["Protéines : 21 % des calories, vise au plus 20 %."]
