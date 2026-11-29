"""Tests for app/llm.py. No real API call: the OpenAI client is replaced by a stub."""

import json
from types import SimpleNamespace
from typing import Any

import openai
import pytest

from app import llm
from app.llm import (
    REVIEW_SYSTEM_PROMPT,
    FakeRecipeGenerator,
    LLMOutputError,
    LLMServiceError,
    OpenAIRecipeGenerator,
    build_fix_prompt,
    build_generation_prompt,
    build_review_prompt,
    strict_json_schema,
)
from app.models import (
    AdjustmentReview,
    FinalRecipe,
    Food,
    Macros,
    MealRequest,
    Recipe,
    RecipeSet,
)

REQUEST = MealRequest(ingredients=["poulet", "riz"], nb_personnes=2, calories_par_personne=700)
CATALOG = [
    Food(name="blanc de poulet", per_100g=Macros(kcal=110, proteines=23, glucides=0, lipides=1.8),
         is_provisional=True),
    Food(name="riz blanc", per_100g=Macros(kcal=355, proteines=7, glucides=78, lipides=0.6),
         is_provisional=True),
]
RECIPE_DATA: dict[str, Any] = {
    "nom": "Poulet riz",
    "ingredients": [{"nom": "blanc de poulet", "grammes": 300, "affichage": "300 g de poulet"}],
    "etapes": ["Cuire."],
    "bonnes_pratiques": [],
}
RECIPE_SET_JSON = json.dumps({"recettes": [RECIPE_DATA] * 3})


class StubClient:
    """Mimics client.chat.completions.create with scripted outputs or errors."""

    def __init__(self, outputs: list[str | Exception]) -> None:
        self._outputs = list(outputs)
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        output = self._outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        message = SimpleNamespace(content=output)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def connection_error() -> openai.APIConnectionError:
    # Built without __init__: its signature depends on the SDK's internal HTTP library.
    return openai.APIConnectionError.__new__(openai.APIConnectionError)


# --- Prompts and schema -------------------------------------------------------
def test_generation_prompt_contains_targets_and_catalog() -> None:
    prompt = build_generation_prompt(REQUEST, CATALOG)
    assert "exactement 3 recettes" in prompt
    assert "700 kcal par personne" in prompt
    assert "1400 kcal" in prompt  # 700 * 2 people
    assert "- blanc de poulet : 110 kcal, protéines 23 g, glucides 0 g, lipides 1.8 g / 100 g cru" in prompt
    assert "Objectif nutritionnel : assiette équilibrée" in prompt  # default objective


def test_fix_prompt_contains_feedback_and_recipe() -> None:
    prompt = build_fix_prompt(REQUEST, Recipe(**RECIPE_DATA), "Réduis le riz.", CATALOG)
    assert "Réduis le riz." in prompt
    assert '"nom":"Poulet riz"' in prompt


def test_strict_schema_keeps_structure_only() -> None:
    schema = strict_json_schema(RecipeSet)
    text = json.dumps(schema)
    assert "minLength" not in text and "minItems" not in text and "title" not in text
    recipe_schema = schema["$defs"]["Recipe"]
    assert recipe_schema["additionalProperties"] is False
    assert set(recipe_schema["required"]) == {"nom", "ingredients", "etapes", "bonnes_pratiques"}


# --- OpenAIRecipeGenerator ----------------------------------------------------
def test_valid_output_is_parsed() -> None:
    client = StubClient([RECIPE_SET_JSON])
    generator = OpenAIRecipeGenerator(client, "test-model")
    result = generator.generate_recipes(REQUEST, CATALOG)
    assert len(result.recettes) == 3
    assert generator.call_count == 1
    assert client.calls[0]["model"] == "test-model"
    assert client.calls[0]["response_format"]["json_schema"]["strict"] is True


def test_invalid_output_is_retried_once() -> None:
    generator = OpenAIRecipeGenerator(StubClient(["pas du json", RECIPE_SET_JSON]), "m")
    assert len(generator.generate_recipes(REQUEST, CATALOG).recettes) == 3
    assert generator.call_count == 2


def test_output_with_macros_is_rejected_then_error() -> None:
    with_macros = json.dumps({**RECIPE_DATA, "kcal": 650})
    generator = OpenAIRecipeGenerator(StubClient([with_macros, with_macros]), "m")
    with pytest.raises(LLMOutputError):
        generator.fix_recipe(REQUEST, Recipe(**RECIPE_DATA), "feedback", CATALOG)
    assert generator.call_count == 2


def test_api_error_becomes_french_service_error() -> None:
    generator = OpenAIRecipeGenerator(StubClient([connection_error()]), "m")
    with pytest.raises(LLMServiceError, match="connexion"):
        generator.generate_recipes(REQUEST, CATALOG)


def test_from_env_without_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "load_dotenv", lambda: None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(LLMServiceError, match="OPENAI_API_KEY"):
        OpenAIRecipeGenerator.from_env()


def test_from_env_reads_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "load_dotenv", lambda: None)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("OPENAI_MODEL", "mon-modele")
    assert OpenAIRecipeGenerator.from_env().model == "mon-modele"


# --- FakeRecipeGenerator ------------------------------------------------------
def test_fake_generator_replays_and_counts() -> None:
    recipe_set = RecipeSet.model_validate_json(RECIPE_SET_JSON)
    fixed = Recipe(**{**RECIPE_DATA, "nom": "Corrigée"})
    fake = FakeRecipeGenerator(recipe_set, fixes=[fixed, LLMOutputError("boom")])
    assert fake.generate_recipes(REQUEST, CATALOG) is recipe_set
    assert fake.fix_recipe(REQUEST, recipe_set.recettes[0], "trop", CATALOG).nom == "Corrigée"
    with pytest.raises(LLMOutputError):
        fake.fix_recipe(REQUEST, recipe_set.recettes[0], "encore", CATALOG)
    assert fake.call_count == 3
    assert fake.feedbacks == ["trop", "encore"]


# --- V2: review of an adjusted recipe -----------------------------------------
REVIEW_JSON = json.dumps({"avis": "Bien.", "alertes": [], "etapes": ["Cuire 300 g."]})


def _adjusted() -> FinalRecipe:
    macros = Macros(kcal=360, proteines=69, glucides=0, lipides=5.4)
    data = {**RECIPE_DATA, "ingredients": [{**RECIPE_DATA["ingredients"][0], "grammes": 325}]}
    return FinalRecipe(**data, macros_total=macros, macros_par_personne=macros,
                       macros_par_ingredient=[], statut="hors_cible", ecart_pourcent=-48.6)


def test_review_prompt_shows_before_after_and_python_macros() -> None:
    prompt = build_review_prompt(REQUEST, Recipe(**RECIPE_DATA), _adjusted())
    assert "- blanc de poulet : 300 g -> 325 g" in prompt
    assert "360 kcal, protéines 69 g" in prompt
    assert "ne pas recalculer" in prompt
    assert "Objectif nutritionnel : assiette équilibrée" in prompt
    assert "1. Cuire." in prompt


def test_review_uses_its_own_system_prompt_and_is_validated() -> None:
    client = StubClient([REVIEW_JSON])
    review = OpenAIRecipeGenerator(client, "m").review_adjustment(
        REQUEST, Recipe(**RECIPE_DATA), _adjusted())
    assert review == AdjustmentReview(avis="Bien.", alertes=[], etapes=["Cuire 300 g."])
    assert client.calls[0]["messages"][0]["content"] == REVIEW_SYSTEM_PROMPT


def test_review_with_macros_is_rejected() -> None:
    with_macros = json.dumps({"avis": "Bien.", "alertes": [], "etapes": ["x"], "kcal": 500})
    generator = OpenAIRecipeGenerator(StubClient([with_macros, with_macros]), "m")
    with pytest.raises(LLMOutputError):
        generator.review_adjustment(REQUEST, Recipe(**RECIPE_DATA), _adjusted())


def test_fake_review_is_scripted() -> None:
    review = AdjustmentReview(avis="Ok", alertes=["Trop d'huile"], etapes=["Cuire."])
    fake = FakeRecipeGenerator(RecipeSet.model_validate_json(RECIPE_SET_JSON), review=review)
    assert fake.review_adjustment(REQUEST, Recipe(**RECIPE_DATA), _adjusted()) is review
    assert fake.call_count == 1
