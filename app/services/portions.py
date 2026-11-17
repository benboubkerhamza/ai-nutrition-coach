"""Cooking steps for the + / - buttons: how much one click adds or removes.

Kept apart from the nutrition table so it survives the switch to Ciqual.
These are cooking quantities, not nutritional values.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

from app.services.food_database import DATA_DIR, FoodDatabase, normalize_name

STEPS_FILE = DATA_DIR / "food_steps.csv"
DEFAULT_STEP_GRAMS = 10.0


@dataclass(frozen=True)
class PortionStep:
    grams: float  # raw grams added or removed by one click
    unit: str | None = None  # e.g. "œuf(s)": shown as a count instead of grams


DEFAULT_STEP = PortionStep(DEFAULT_STEP_GRAMS)


def load_steps(path: Path) -> dict[str, PortionStep]:
    """Read a CSV with columns nom, pas_grammes, unite (unite may be empty)."""
    # keep_default_na=False: an empty "unite" stays "" instead of becoming NaN.
    table = pd.read_csv(path, comment="#", encoding="utf-8", keep_default_na=False)
    steps: dict[str, PortionStep] = {}
    for _, row in table.iterrows():
        grams = float(row["pas_grammes"])
        if grams <= 0:
            raise ValueError(f"Step must be positive for {row['nom']!r}")
        steps[normalize_name(row["nom"])] = PortionStep(grams, row["unite"].strip() or None)
    return steps


def find_step(name: str, steps: dict[str, PortionStep], db: FoodDatabase) -> PortionStep:
    """Step of an ingredient (synonyms resolved through the food table), else the default."""
    food = db.find(name)
    key = normalize_name(food.name if food is not None else name)
    return steps.get(key, DEFAULT_STEP)


@lru_cache(maxsize=1)
def get_default_steps() -> dict[str, PortionStep]:
    """Load the default steps file once, then reuse it."""
    return load_steps(STEPS_FILE)
