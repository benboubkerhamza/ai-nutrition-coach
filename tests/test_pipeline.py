"""Tests for app/pipeline.py, with the fake LLM (no API cost).

A controlled food table with round values makes every total easy to check:
blanc de poulet 100 kcal/100 g, riz blanc 400, huile d'olive 900, beurre 700.
"""

import logging

import pytest

from app.llm import FakeRecipeGenerator, LLMOutputError
from app.models import Food, Macros, MealRequest, Objective, Recipe, RecipeSet
from app.pipeline import MAX_LLM_CALLS, NoUsableIngredientError, generer_repas
from app.services.food_database import FoodDatabase


def make_food(name: str, kcal: float, proteines: float = 0) -> Food:
    macros = Macros(kcal=kcal, proteines=proteines, glucides=0, lipides=0)
    return Food(name=name, per_100g=macros, is_provisional=True)


DB = FoodDatabase(
    [make_food("blanc de poulet", 100, 20), make_food("riz blanc", 400),
     make_food("huile d'olive", 900), make_food("beurre", 700), make_food("sel", 0)],
    {"poulet": "blanc de poulet", "riz": "riz blanc", "huile": "huile d'olive"},
)
USER = ["poulet", "riz"]


def request(kcal: int = 700, people: int = 1, ingredients: list[str] | None = None,
            objectif: Objective = "gourmand") -> MealRequest:
    """'gourmand' has no macro criterion: most tests here are about calories only."""
    return MealRequest(ingredients=ingredients or USER, nb_personnes=people,
                       calories_par_personne=kcal, objectif=objectif)


def recipe(name: str = "R", chicken: float = 200, rice: float = 100, **extra: float) -> Recipe:
    """Default: 200 + 400 + 90 = 690 kcal (in target for 700)."""
    grams = {"blanc de poulet": chicken, "riz blanc": rice, "huile d'olive": 10, **extra}
    return Recipe(
        nom=name,
        ingredients=[{"nom": n, "grammes": g, "affichage": f"{g} g"} for n, g in grams.items()],
        etapes=["Cuire."],
        bonnes_pratiques=[],
    )


def run(fake: FakeRecipeGenerator, req: MealRequest | None = None):
    return generer_repas(req or request(), fake, DB)


# --- Happy path ---------------------------------------------------------------
def test_three_recipes_in_target_with_one_call() -> None:
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe("A"), recipe("B"), recipe("C")]))
    result = run(fake)
    assert [r.nom for r in result.recettes] == ["A", "B", "C"]
    assert all(r.statut == "dans_la_cible" and r.avertissement is None for r in result.recettes)
    assert result.recettes[0].macros_par_personne.kcal == pytest.approx(690)
    assert len(result.recettes[0].macros_par_ingredient) == 3
    assert result.nb_appels_llm == 1
    assert result.donnees_provisoires is True


def test_macros_are_divided_by_people() -> None:
    # 2 people, target 345/person: 690 total -> 345 per person
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe()] * 3))
    result = run(fake, request(kcal=345, people=2))
    assert result.recettes[0].macros_total.kcal == pytest.approx(690)
    assert result.recettes[0].macros_par_personne.kcal == pytest.approx(345)
    assert result.recettes[0].macros_par_personne.proteines == pytest.approx(20)


# --- Correction loop ----------------------------------------------------------
def test_out_of_target_recipe_is_corrected() -> None:
    too_high = recipe("Trop", rice=150)  # 200 + 600 + 90 = 890 kcal
    fake = FakeRecipeGenerator(RecipeSet(recettes=[too_high, recipe(), recipe()]),
                               fixes=[recipe("Corrigée")])
    result = run(fake)
    assert result.recettes[0].nom == "Corrigée"
    assert result.recettes[0].statut == "dans_la_cible"
    assert fake.feedbacks == [
        "Tu es à 890 kcal par personne, vise 700 (entre 665 et 735). Réduis surtout : riz blanc."
    ]
    assert result.nb_appels_llm == 2


def test_too_low_asks_to_increase() -> None:
    too_low = recipe("Bas", rice=50)  # 200 + 200 + 90 = 490 kcal
    fake = FakeRecipeGenerator(RecipeSet(recettes=[too_low, recipe(), recipe()]),
                               fixes=[recipe()])
    run(fake)
    assert "Augmente surtout" in fake.feedbacks[0]


def test_best_version_after_three_attempts() -> None:
    first = recipe("890", rice=150)  # +27.1 %
    fake = FakeRecipeGenerator(
        RecipeSet(recettes=[first, recipe(), recipe()]),
        fixes=[recipe("1090", rice=200), recipe("790", rice=125)],  # +55.7 %, +12.9 %
    )
    result = run(fake)
    best = result.recettes[0]
    assert best.nom == "790"
    assert best.statut == "hors_cible"
    assert best.avertissement is not None and "790 kcal" in best.avertissement
    assert result.nb_appels_llm == 3  # 1 generation + 2 corrections


def test_invalid_correction_keeps_best_version() -> None:
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe("890", rice=150), recipe(), recipe()]),
                               fixes=[LLMOutputError("format")])
    result = run(fake)
    assert result.recettes[0].nom == "890"
    assert result.recettes[0].avertissement is not None


# --- Rejected ingredients -----------------------------------------------------
def test_unknown_ingredient_is_rejected_then_fixed() -> None:
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe(quinoa=50), recipe(), recipe()]),
                               fixes=[recipe("OK")])
    result = run(fake)
    assert result.recettes[0].nom == "OK"
    assert "quinoa" in fake.feedbacks[0] and "catalogue" in fake.feedbacks[0]


def test_ingredient_outside_user_list_is_rejected() -> None:
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe(beurre=10), recipe(), recipe()]),
                               fixes=[recipe("OK")])
    result = run(fake)
    assert result.recettes[0].nom == "OK"
    assert "beurre" in fake.feedbacks[0] and "liste de l'utilisateur" in fake.feedbacks[0]


def test_base_products_are_accepted() -> None:
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe(sel=2)] * 3))
    assert len(run(fake).recettes) == 3


def test_recipe_always_invalid_is_discarded() -> None:
    bad = recipe("Mauvaise", beurre=10)
    fake = FakeRecipeGenerator(RecipeSet(recettes=[bad, recipe("B"), recipe("C")]),
                               fixes=[bad, bad])
    result = run(fake)
    assert [r.nom for r in result.recettes] == ["B", "C"]
    assert any("recette 1 a été écartée" in m for m in result.messages)


# --- Before the LLM -----------------------------------------------------------
def test_no_known_ingredient_means_no_llm_call() -> None:
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe()] * 3))
    with pytest.raises(NoUsableIngredientError):
        run(fake, request(ingredients=["quinoa", "tofu"]))
    assert fake.call_count == 0


def test_unknown_user_ingredient_is_reported() -> None:
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe()] * 3))
    result = run(fake, request(ingredients=["poulet", "riz", "quinoa"]))
    assert "Ingrédients absents de la base, ignorés : quinoa." in result.messages


def test_soft_calorie_warning_is_forwarded() -> None:
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe()] * 3))
    result = run(fake, request(kcal=250))
    assert any("250 kcal" in m for m in result.messages)


# --- Budget -------------------------------------------------------------------
def test_llm_calls_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe()] * 3))
    with caplog.at_level(logging.INFO, logger="app.pipeline"):
        run(fake)
    assert f"Appels LLM pour cette demande : 1 (maximum {MAX_LLM_CALLS})" in caplog.text


def test_max_llm_calls_value() -> None:
    assert MAX_LLM_CALLS == 14  # (1 + 3 * 2) * 2


def test_result_keeps_the_request_for_later_recompute() -> None:
    req = request(kcal=700, people=2)
    fake = FakeRecipeGenerator(RecipeSet(recettes=[recipe("A"), recipe("B"), recipe("C")]))
    assert run(fake, req).demande == req


# --- V2.1: nutritional objective ----------------------------------------------
# Chicken: 100 kcal/100 g, all from protein (25 g). Rice: 400 kcal/100 g, all from carbs.
# So protein share = chicken grams / (chicken grams + 4 * rice grams).
OBJ_DB = FoodDatabase(
    [Food(name="blanc de poulet", per_100g=Macros(kcal=100, proteines=25, glucides=0, lipides=0),
          is_provisional=True),
     Food(name="riz blanc", per_100g=Macros(kcal=400, proteines=0, glucides=100, lipides=0),
          is_provisional=True)],
    {"poulet": "blanc de poulet", "riz": "riz blanc"},
)
PROTEIN = request(objectif="proteine")


def obj_recipe(chicken: float, rice: float) -> Recipe:
    grams = {"blanc de poulet": chicken, "riz blanc": rice}
    return Recipe(nom="R", etapes=["Cuire."], bonnes_pratiques=[],
                  ingredients=[{"nom": n, "grammes": g, "affichage": f"{g} g"} for n, g in grams.items()])


def test_objective_failure_triggers_a_correction() -> None:
    rice_heavy = obj_recipe(chicken=100, rice=150)  # 700 kcal, protein 14 %
    protein_rich = obj_recipe(chicken=300, rice=100)  # 700 kcal, protein 43 %
    fake = FakeRecipeGenerator(RecipeSet(recettes=[rice_heavy] * 3), fixes=[protein_rich] * 3)
    result = generer_repas(PROTEIN, fake, OBJ_DB)
    assert all(r.objectif_atteint and r.statut == "dans_la_cible" for r in result.recettes)
    assert result.nb_appels_llm == 4  # 1 generation + 1 fix per recipe
    assert fake.feedbacks[0] == ("Objectif « Riche en protéines » non atteint : Protéines : 14 % "
                                 "des calories, vise au moins 25 %. Ajuste les quantités en gardant "
                                 "les mêmes calories totales.")


def test_feedback_lists_calories_first_then_objective() -> None:
    too_much_rice = obj_recipe(chicken=100, rice=200)  # 900 kcal, protein 11 %
    fake = FakeRecipeGenerator(RecipeSet(recettes=[too_much_rice] * 3))
    generer_repas(PROTEIN, fake, OBJ_DB)
    first = fake.feedbacks[0]
    assert first.startswith("Tu es à 900 kcal par personne")
    assert first.index("kcal par personne") < first.index("Objectif « Riche en protéines »")


def test_warning_when_only_the_objective_is_missed() -> None:
    rice_heavy = obj_recipe(chicken=100, rice=150)
    fake = FakeRecipeGenerator(RecipeSet(recettes=[rice_heavy] * 3))
    best = generer_repas(PROTEIN, fake, OBJ_DB).recettes[0]
    assert best.statut == "dans_la_cible" and best.objectif_atteint is False
    assert best.ecarts_objectif == ["Protéines : 14 % des calories, vise au moins 25 %."]
    assert best.avertissement == ("Objectif « Riche en protéines » non atteint. "
                                  "Meilleure version proposée.")


def test_best_version_prefers_objective_met_when_both_miss_calories() -> None:
    missed = obj_recipe(chicken=150, rice=150)  # 750 kcal (+7.1 %), protein 20 % -> fails
    met = obj_recipe(chicken=360, rice=100)  # 760 kcal (+8.6 %), protein 47 % -> met
    fake = FakeRecipeGenerator(RecipeSet(recettes=[missed] * 3), fixes=[met, missed] * 3)
    best = generer_repas(PROTEIN, fake, OBJ_DB).recettes[0]
    assert best.objectif_atteint is True
    assert best.macros_par_personne.kcal == pytest.approx(760)
    assert best.avertissement is not None and "Calories non atteintes : 760 kcal" in best.avertissement
