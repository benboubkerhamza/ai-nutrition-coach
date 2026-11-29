"""Nutrition table lookup.

Stable public interface: find_food(name) -> Food | None.
The source is currently a PROVISIONAL table (approximate values, not Ciqual).
Swapping to Ciqual later only changes the loading code in this module.
"""

import unicodedata
from functools import lru_cache
from pathlib import Path

import pandas as pd

from app.models import Food, Macros

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
FOODS_FILE = DATA_DIR / "foods_provisional.csv"
SYNONYMS_FILE = DATA_DIR / "food_synonyms.csv"
MACRO_COLUMNS = ["kcal", "proteines", "glucides", "lipides"]


def normalize_name(name: str) -> str:
    """Lowercase, remove accents, collapse spaces, drop a final plural s/x per word."""
    text = name.lower().replace("œ", "oe").replace("æ", "ae")
    decomposed = unicodedata.normalize("NFKD", text)
    no_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(_singular(word) for word in no_accents.split())


def _singular(word: str) -> str:
    if len(word) > 3 and word[-1] in "sx":
        return word[:-1]
    return word


class FoodDatabase:
    """In-memory food table with synonym-aware lookup."""

    def __init__(self, foods: list[Food], synonyms: dict[str, str]) -> None:
        self._foods: dict[str, Food] = {}
        for food in foods:
            key = normalize_name(food.name)
            if key in self._foods:
                raise ValueError(f"Duplicate food after normalization: {food.name!r}")
            self._foods[key] = food
        self._synonyms = {normalize_name(a): normalize_name(n) for a, n in synonyms.items()}
        for alias, target in self._synonyms.items():
            if target not in self._foods:
                raise ValueError(f"Synonym {alias!r} points to unknown food {target!r}")

    def find(self, name: str) -> Food | None:
        """Return the matching food, or None. No fuzzy matching on purpose."""
        key = normalize_name(name)
        key = self._synonyms.get(key, key)
        return self._foods.get(key)

    def names(self) -> list[str]:
        """Display names of all foods, e.g. to tell the LLM what exists."""
        return [food.name for food in self._foods.values()]


def load_foods(path: Path, is_provisional: bool) -> list[Food]:
    """Read a CSV with columns nom, kcal, proteines, glucides, lipides."""
    table = pd.read_csv(path, comment="#", encoding="utf-8")
    return [
        Food(
            name=row["nom"],
            per_100g=Macros(**{col: float(row[col]) for col in MACRO_COLUMNS}),
            is_provisional=is_provisional,
        )
        for _, row in table.iterrows()
    ]


def load_synonyms(path: Path) -> dict[str, str]:
    """Read a CSV with columns alias, nom."""
    table = pd.read_csv(path, comment="#", encoding="utf-8")
    return dict(zip(table["alias"], table["nom"], strict=True))


@lru_cache(maxsize=1)
def get_default_database() -> FoodDatabase:
    """Load the default table once, then reuse it."""
    foods = load_foods(FOODS_FILE, is_provisional=True)
    return FoodDatabase(foods, load_synonyms(SYNONYMS_FILE))


def find_food(name: str) -> Food | None:
    """Stable interface used by the rest of the app."""
    return get_default_database().find(name)
