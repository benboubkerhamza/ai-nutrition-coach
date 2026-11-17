"""Pydantic models: the data contracts defined in SPEC.md.

Field names stay in French because they ARE the SPEC contract (the LLM reads
and writes these exact keys). Class and function names are in English.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

# --- Limits (single source of truth) ---------------------------------------
MAX_INGREDIENTS = 15
MAX_PEOPLE = 10
MIN_CALORIES = 50  # hard block below
MAX_CALORIES = 3000  # hard block above
LOW_CALORIES_WARNING = 300  # soft warning below
HIGH_CALORIES_WARNING = 1500  # soft warning above
MAX_GRAMS = 3000  # catches absurd LLM quantities

# A string with surrounding spaces removed, which must not end up empty.
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


# Nutritional objective (V2.1). Rules and thresholds live in app/services/objectives.py.
Objective = Literal["equilibre", "proteine", "gourmand"]


# --- A. User input ------------------------------------------------------------
class MealRequest(BaseModel):
    """Validated user request. If this fails, the LLM is never called."""

    model_config = ConfigDict(extra="forbid")

    ingredients: list[NonEmptyStr] = Field(min_length=1, max_length=MAX_INGREDIENTS)
    nb_personnes: int = Field(ge=1, le=MAX_PEOPLE)
    calories_par_personne: int = Field(ge=MIN_CALORIES, le=MAX_CALORIES)
    objectif: Objective = "equilibre"

    def calorie_warning(self) -> str | None:
        """Soft warning: the value is valid but unusual for a single meal."""
        kcal = self.calories_par_personne
        if kcal < LOW_CALORIES_WARNING:
            return (
                f"{kcal} kcal par personne, c'est peu pour un repas complet "
                f"(moins de {LOW_CALORIES_WARNING} kcal). La demande est quand même traitée."
            )
        if kcal > HIGH_CALORIES_WARNING:
            return (
                f"{kcal} kcal par personne, c'est beaucoup pour un seul repas "
                f"(plus de {HIGH_CALORIES_WARNING} kcal). La demande est quand même traitée."
            )
        return None


def format_validation_errors(error: ValidationError) -> list[str]:
    """Turn a Pydantic ValidationError on MealRequest into French messages."""
    return [_format_one_error(err["loc"], err["type"]) for err in error.errors()]


def _format_one_error(loc: tuple[int | str, ...], error_type: str) -> str:
    field = str(loc[0]) if loc else ""
    if error_type == "missing":
        return f"Le champ « {field} » est obligatoire."
    if field == "ingredients" and len(loc) > 1:
        position = int(loc[1]) + 1
        return f"L'ingrédient n°{position} doit être un texte non vide."
    if field == "ingredients":
        return f"Indique entre 1 et {MAX_INGREDIENTS} ingrédients."
    if field == "nb_personnes":
        return f"Le nombre de personnes doit être un entier entre 1 et {MAX_PEOPLE}."
    if field == "objectif":
        return "L'objectif doit être « équilibré », « riche en protéines » ou « gourmand »."
    if field == "calories_par_personne":
        return (
            "Les calories par personne doivent être un entier "
            f"entre {MIN_CALORIES} et {MAX_CALORIES}."
        )
    return f"Le champ « {field} » est invalide."


# --- B. LLM output (NO nutritional values) ------------------------------------
class RecipeIngredient(BaseModel):
    """One ingredient as proposed by the LLM."""

    model_config = ConfigDict(extra="forbid")

    nom: NonEmptyStr
    grammes: float = Field(gt=0, le=MAX_GRAMS)  # RAW weight, for ALL people
    affichage: NonEmptyStr  # human-readable text, e.g. "2 œufs"


class Recipe(BaseModel):
    """A recipe as returned by the LLM. extra='forbid' rejects any macro field."""

    model_config = ConfigDict(extra="forbid")

    nom: NonEmptyStr
    ingredients: list[RecipeIngredient] = Field(min_length=1)
    etapes: list[NonEmptyStr] = Field(min_length=1)
    bonnes_pratiques: list[NonEmptyStr]  # required, but may be empty


class RecipeSet(BaseModel):
    """The 3 recipes returned in a single LLM call."""

    model_config = ConfigDict(extra="forbid")

    recettes: list[Recipe] = Field(min_length=3, max_length=3)


class AdjustmentReview(BaseModel):
    """LLM opinion on a recipe whose quantities the user changed (V2). NO macros."""

    model_config = ConfigDict(extra="forbid")

    avis: NonEmptyStr  # overall opinion, e.g. "4 œufs pour 2, l'omelette sera dense"
    alertes: list[NonEmptyStr]  # required, but may be empty
    etapes: list[NonEmptyStr] = Field(min_length=1)  # steps adapted to the new quantities


# --- C. Final output (after Python computation) -------------------------------
class Macros(BaseModel):
    """Nutritional values, computed by Python only."""

    model_config = ConfigDict(extra="forbid")

    kcal: float = Field(ge=0)
    proteines: float = Field(ge=0)
    glucides: float = Field(ge=0)
    lipides: float = Field(ge=0)


class Food(BaseModel):
    """One row of the nutrition table: values for 100 g of RAW food."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: NonEmptyStr
    per_100g: Macros
    is_provisional: bool  # True = approximate values, not Ciqual


class IngredientMacros(Macros):
    """Macros of a single ingredient (computed in V1, displayed in V2)."""

    nom: NonEmptyStr


TargetStatus = Literal["dans_la_cible", "hors_cible"]


class FinalRecipe(Recipe):
    """Same structure as Recipe, plus the Python-computed nutrition."""

    macros_total: Macros
    macros_par_personne: Macros
    macros_par_ingredient: list[IngredientMacros]
    statut: TargetStatus
    ecart_pourcent: float  # signed: negative = below target
    objectif_atteint: bool = True  # nutritional objective met (V2.1)
    ecarts_objectif: list[str] = []  # French messages, e.g. "Protéines : 17 % des calories..."
    avertissement: str | None = None


class MealResult(BaseModel):
    """Everything returned for one user request."""

    demande: MealRequest  # the request these recipes were computed for (needed to recompute)
    recettes: list[FinalRecipe]
    messages: list[str]  # user-facing notes (warnings, ignored ingredients...)
    nb_appels_llm: int = Field(ge=0)
    donnees_provisoires: bool  # True while the provisional table is used
