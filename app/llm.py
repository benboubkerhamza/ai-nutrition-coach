"""Recipe generation by the LLM. The LLM proposes, Python computes.

The LLM never returns nutritional values: its output is validated against
Recipe / RecipeSet, which forbid any extra field.
"""

import logging
import os
from typing import Any, Protocol, TypeVar

import openai
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from app.models import (
    AdjustmentReview,
    FinalRecipe,
    Food,
    MealRequest,
    Recipe,
    RecipeSet,
)
from app.services.objectives import RULES

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "gpt-5-mini"  # cheap model; check current pricing before use
SCHEMA_ATTEMPTS = 2  # 1 call + 1 retry if the output does not match the schema
# JSON Schema keys kept for OpenAI strict mode. Other constraints are checked by Pydantic.
STRUCTURAL_KEYS = {"type", "properties", "required", "additionalProperties", "items",
                   "$defs", "$ref", "enum", "anyOf", "description"}

T = TypeVar("T", bound=BaseModel)


class LLMOutputError(Exception):
    """The LLM output did not match the schema, even after a retry."""


class LLMServiceError(Exception):
    """API problem (key, quota, network). The message is user-facing (French)."""


class RecipeGenerator(Protocol):
    """What the pipeline needs from an LLM. Implemented by the real and fake LLM."""

    call_count: int

    def generate_recipes(self, request: MealRequest, catalog: list[Food]) -> RecipeSet: ...

    def fix_recipe(
        self, request: MealRequest, recipe: Recipe, feedback: str, catalog: list[Food]
    ) -> Recipe: ...


class AdjustmentReviewer(Protocol):
    """What the V2 'Analyser' button needs. Implemented by the real and fake LLM."""

    call_count: int

    def review_adjustment(
        self, request: MealRequest, original: Recipe, adjusted: FinalRecipe
    ) -> AdjustmentReview: ...


# --- Prompts (pure functions, easy to test) -----------------------------------
SYSTEM_PROMPT = """Tu es un coach en nutrition qui propose des recettes simples et réalistes.
Règles strictes :
- Utilise UNIQUEMENT les aliments du catalogue fourni, en recopiant leur nom exact dans "nom".
- "grammes" = poids CRU total pour toutes les personnes.
- L'huile est toujours comptée en grammes (1 c. à soupe ≈ 10 g).
- "affichage" = texte lisible en cuisine (ex. "2 œufs", "1 c. à soupe d'huile d'olive").
- Ne donne AUCUNE valeur nutritionnelle : elles sont calculées ailleurs.
- Étapes courtes et claires. Bonnes pratiques utiles (cuisson, hygiène).
Réponds uniquement avec le JSON demandé."""


def format_catalog(catalog: list[Food]) -> str:
    """One line per allowed food: exact name and indicative values per 100 g raw."""
    return "\n".join(_catalog_line(food) for food in catalog)


def _catalog_line(food: Food) -> str:
    m = food.per_100g
    return (f"- {food.name} : {m.kcal:g} kcal, protéines {m.proteines:g} g, "
            f"glucides {m.glucides:g} g, lipides {m.lipides:g} g / 100 g cru")


def objective_line(request: MealRequest) -> str:
    """The nutritional objective, as a hint for the LLM (Python checks it afterwards)."""
    return f"Objectif nutritionnel : {RULES[request.objectif].prompt_hint}.\n"


def build_generation_prompt(request: MealRequest, catalog: list[Food]) -> str:
    total = request.calories_par_personne * request.nb_personnes
    return (
        "Propose exactement 3 recettes différentes.\n"
        f"Nombre de personnes : {request.nb_personnes}\n"
        f"Objectif : {request.calories_par_personne} kcal par personne, "
        f"soit environ {total} kcal pour la recette entière.\n"
        f"{objective_line(request)}"
        "Catalogue autorisé (valeurs indicatives pour choisir les quantités) :\n"
        f"{format_catalog(catalog)}"
    )


def build_fix_prompt(request: MealRequest, recipe: Recipe, feedback: str, catalog: list[Food]) -> str:
    return (
        "Corrige cette recette et renvoie-la complète.\n"
        f"Problème : {feedback}\n"
        f"Nombre de personnes : {request.nb_personnes}\n"
        f"{objective_line(request)}"
        "Catalogue autorisé (valeurs indicatives pour choisir les quantités) :\n"
        f"{format_catalog(catalog)}\n"
        f"Recette actuelle :\n{recipe.model_dump_json()}"
    )


REVIEW_SYSTEM_PROMPT = """Tu es un coach en nutrition et un cuisinier.
Un utilisateur a modifié les quantités d'une recette. Donne ton avis.
Règles strictes :
- Les valeurs nutritionnelles fournies sont calculées par un programme : ne les recalcule
  pas, n'en invente aucune. Tu peux citer celles fournies.
- Juge surtout la cuisine : faisabilité, texture, cuisson, proportions (ex. trop d'œufs).
- Sois bref : l'utilisateur lit sur un écran.
- "avis" : 2 à 3 phrases maximum.
- "alertes" : 3 maximum, les plus importantes, une phrase courte chacune ;
  liste vide s'il n'y a pas de vrai problème.
- "etapes" : 6 maximum, une phrase courte chacune, adaptées aux NOUVELLES quantités,
  sans ajouter d'ingrédient. Ne les numérote pas (l'interface le fait).
Réponds uniquement avec le JSON demandé."""


def build_review_prompt(request: MealRequest, original: Recipe, adjusted: FinalRecipe) -> str:
    """Original vs new grams, plus the Python-computed macros per person."""
    lines = [
        f"- {new.nom} : {old.grammes:g} g -> {new.grammes:g} g"
        for old, new in zip(original.ingredients, adjusted.ingredients, strict=True)
    ]
    m = adjusted.macros_par_personne
    status = "dans la cible" if adjusted.statut == "dans_la_cible" else "hors cible"
    return (
        f"Recette : {adjusted.nom}\n"
        f"Nombre de personnes : {request.nb_personnes}\n"
        f"Objectif : {request.calories_par_personne} kcal par personne\n"
        f"{objective_line(request)}"
        "Quantités crues pour toutes les personnes (avant -> après) :\n"
        + "\n".join(lines) + "\n"
        f"Valeurs par personne après modification (calculées, ne pas recalculer) : "
        f"{m.kcal:.0f} kcal, protéines {m.proteines:.0f} g, glucides {m.glucides:.0f} g, "
        f"lipides {m.lipides:.0f} g ({status}, écart {adjusted.ecart_pourcent:+.1f} %).\n"
        "Étapes d'origine :\n"
        + "\n".join(f"{n}. {step}" for n, step in enumerate(original.etapes, start=1))
    )


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON schema of a Pydantic model, reduced to keys accepted by OpenAI strict mode."""
    return _keep_structural_keys(model.model_json_schema())


def _keep_structural_keys(node: Any) -> Any:
    if isinstance(node, list):
        return [_keep_structural_keys(item) for item in node]
    if not isinstance(node, dict):
        return node
    kept = {k: v for k, v in node.items() if k in STRUCTURAL_KEYS}
    if "properties" in kept:
        kept["properties"] = {name: _keep_structural_keys(s) for name, s in kept["properties"].items()}
    if "$defs" in kept:
        kept["$defs"] = {name: _keep_structural_keys(s) for name, s in kept["$defs"].items()}
    for key in ("items", "anyOf"):
        if key in kept:
            kept[key] = _keep_structural_keys(kept[key])
    return kept


# --- Real LLM -----------------------------------------------------------------
class OpenAIRecipeGenerator:
    """Calls the OpenAI API. Network retries are handled by the SDK."""

    def __init__(self, client: Any, model: str) -> None:
        self._client = client
        self.model = model
        self.call_count = 0

    @classmethod
    def from_env(cls) -> OpenAIRecipeGenerator:
        """Build from environment variables (or .env locally): OPENAI_API_KEY (required),
        OPENAI_MODEL (optional)."""
        load_dotenv()
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise LLMServiceError(
                "Clé API absente : définis OPENAI_API_KEY dans le fichier .env (en local) "
                "ou dans les variables d'environnement du serveur."
            )
        model = os.getenv("OPENAI_MODEL") or DEFAULT_MODEL
        return cls(openai.OpenAI(api_key=api_key, max_retries=2), model)

    def generate_recipes(self, request: MealRequest, catalog: list[Food]) -> RecipeSet:
        return self._ask(build_generation_prompt(request, catalog), RecipeSet)

    def fix_recipe(
        self, request: MealRequest, recipe: Recipe, feedback: str, catalog: list[Food]
    ) -> Recipe:
        return self._ask(build_fix_prompt(request, recipe, feedback, catalog), Recipe)

    def review_adjustment(
        self, request: MealRequest, original: Recipe, adjusted: FinalRecipe
    ) -> AdjustmentReview:
        prompt = build_review_prompt(request, original, adjusted)
        return self._ask(prompt, AdjustmentReview, REVIEW_SYSTEM_PROMPT)

    def _ask(self, user_prompt: str, output_model: type[T], system_prompt: str = SYSTEM_PROMPT) -> T:
        """Call the LLM and validate with Pydantic; retry once if invalid."""
        for attempt in range(1, SCHEMA_ATTEMPTS + 1):
            raw = self._call(user_prompt, output_model, system_prompt)
            try:
                return output_model.model_validate_json(raw)
            except ValidationError as error:
                logger.warning("Invalid LLM output (attempt %d): %s", attempt, error)
        raise LLMOutputError("La réponse du LLM ne respecte pas le format attendu.")

    def _call(self, user_prompt: str, output_model: type[BaseModel], system_prompt: str) -> str:
        self.call_count += 1
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": output_model.__name__,
                        "schema": strict_json_schema(output_model),
                        "strict": True,
                    },
                },
            )
        except openai.APIError as error:
            raise LLMServiceError(api_error_message(error)) from error
        return response.choices[0].message.content or ""


def api_error_message(error: openai.APIError) -> str:
    """User-facing French message for an OpenAI API error."""
    if isinstance(error, openai.AuthenticationError):
        return "Clé API OpenAI invalide. Vérifie OPENAI_API_KEY (fichier .env ou variables du serveur)."
    if isinstance(error, openai.RateLimitError):
        return "Quota ou limite de requêtes OpenAI atteint. Réessaie plus tard."
    if isinstance(error, (openai.APIConnectionError, openai.APITimeoutError)):
        return "Impossible de joindre OpenAI. Vérifie ta connexion internet."
    return "Le service OpenAI a renvoyé une erreur. Réessaie plus tard."


# --- Fake LLM (tests, offline demo) -------------------------------------------
class FakeRecipeGenerator:
    """Scripted LLM: returns prepared answers, no network, no cost.

    `fixes` is a queue consumed by fix_recipe. An item can be an Exception,
    which is raised instead (to simulate a failure). When the queue is empty,
    the recipe is returned unchanged.
    """

    def __init__(
        self,
        recipe_set: RecipeSet,
        fixes: list[Recipe | Exception] | None = None,
        review: AdjustmentReview | Exception | None = None,
    ) -> None:
        self._recipe_set = recipe_set
        self._fixes = list(fixes or [])
        self._review = review  # answer of review_adjustment (or an Exception to raise)
        self.call_count = 0
        self.feedbacks: list[str] = []

    def generate_recipes(self, request: MealRequest, catalog: list[Food]) -> RecipeSet:
        self.call_count += 1
        return self._recipe_set

    def fix_recipe(
        self, request: MealRequest, recipe: Recipe, feedback: str, catalog: list[Food]
    ) -> Recipe:
        self.call_count += 1
        self.feedbacks.append(feedback)
        if not self._fixes:
            return recipe
        next_fix = self._fixes.pop(0)
        if isinstance(next_fix, Exception):
            raise next_fix
        return next_fix

    def review_adjustment(
        self, request: MealRequest, original: Recipe, adjusted: FinalRecipe
    ) -> AdjustmentReview:
        self.call_count += 1
        if self._review is None:
            raise LLMOutputError("No scripted review in this fake.")
        if isinstance(self._review, Exception):
            raise self._review
        return self._review
