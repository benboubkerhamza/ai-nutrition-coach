"""Tests for app/services/portions.py (cooking steps of the + / - buttons)."""

from pathlib import Path

import pytest

from app.models import Food, Macros
from app.services.food_database import FoodDatabase
from app.services.portions import (
    DEFAULT_STEP,
    STEPS_FILE,
    PortionStep,
    find_step,
    load_steps,
)

ZERO = Macros(kcal=0, proteines=0, glucides=0, lipides=0)
DB = FoodDatabase(
    [Food(name=n, per_100g=ZERO, is_provisional=True) for n in ("œuf", "riz blanc", "sel")],
    {"riz": "riz blanc"},
)
STEPS = {"oeuf": PortionStep(50, "œuf(s)"), "riz blanc": PortionStep(25)}


def test_known_food_has_its_step() -> None:
    assert find_step("œuf", STEPS, DB) == PortionStep(50, "œuf(s)")


def test_synonym_is_resolved_through_the_food_table() -> None:
    assert find_step("riz", STEPS, DB) == PortionStep(25)


def test_food_without_step_gets_default_10_g() -> None:
    assert find_step("sel", STEPS, DB) == DEFAULT_STEP
    assert DEFAULT_STEP.grams == 10


def test_unknown_food_gets_default() -> None:
    assert find_step("licorne", STEPS, DB) == DEFAULT_STEP


def test_load_steps_reads_unit_and_empty_unit(tmp_path: Path) -> None:
    path = tmp_path / "steps.csv"
    path.write_text("# comment\nnom,pas_grammes,unite\nŒuf,50,œuf(s)\nriz blanc,25,\n",
                    encoding="utf-8")
    assert load_steps(path) == {"oeuf": PortionStep(50, "œuf(s)"), "riz blanc": PortionStep(25)}


def test_load_steps_rejects_non_positive_step(tmp_path: Path) -> None:
    path = tmp_path / "steps.csv"
    path.write_text("nom,pas_grammes,unite\nriz blanc,0,\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_steps(path)


def test_real_steps_file_loads() -> None:
    steps = load_steps(STEPS_FILE)
    assert steps["oeuf"] == PortionStep(50, "œuf(s)")
    assert steps["huile d'olive"] == PortionStep(5)
