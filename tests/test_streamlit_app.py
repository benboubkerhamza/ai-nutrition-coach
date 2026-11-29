"""Smoke tests for the Streamlit interface (no LLM call)."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from app.llm import FakeRecipeGenerator, OpenAIRecipeGenerator
from app.models import (
    AdjustmentReview,
    FinalRecipe,
    IngredientMacros,
    Macros,
    MealRequest,
    MealResult,
    RecipeIngredient,
    RecipeSet,
)

APP_FILE = str(Path(__file__).resolve().parents[1] / "frontend" / "streamlit_app.py")
TIMEOUT_S = 10  # the first run imports streamlit/pandas/openai: 3 s (default) can be too short
DETAIL = "330 kcal · P 46.5 g · G 0.0 g · L 15.0 g"


def _stored_result() -> MealResult:
    macros = Macros(kcal=330, proteines=46.5, glucides=0, lipides=15)
    recipe = FinalRecipe(
        nom="Poulet grillé",
        ingredients=[RecipeIngredient(nom="poulet", grammes=150, affichage="150 g de poulet")],
        etapes=["Griller."],
        bonnes_pratiques=[],
        macros_total=macros,
        macros_par_personne=macros,
        macros_par_ingredient=[IngredientMacros(nom="poulet", **macros.model_dump())],
        statut="hors_cible",
        ecart_pourcent=-52.9,
    )
    request = MealRequest(ingredients=["poulet"], nb_personnes=1, calories_par_personne=700)
    return MealResult(demande=request, recettes=[recipe], messages=[], nb_appels_llm=1,
                      donnees_provisoires=True)


def _all_markdown(app: AppTest) -> str:
    return "\n".join(m.value for m in app.markdown)


def test_app_renders_form() -> None:
    app = AppTest.from_file(APP_FILE, default_timeout=TIMEOUT_S).run()
    assert not app.exception
    assert app.title[0].value == "AI Nutrition Coach"
    assert app.number_input[1].value == 700


def test_empty_ingredients_show_french_error() -> None:
    app = AppTest.from_file(APP_FILE, default_timeout=TIMEOUT_S).run()
    app.text_area[0].input(" , ")
    app.button[0].click().run()
    assert not app.exception
    assert [e.value for e in app.error] == ["Indique entre 1 et 15 ingrédients."]


def _app_with_result() -> AppTest:
    app = AppTest.from_file(APP_FILE, default_timeout=TIMEOUT_S)
    app.session_state["result"] = _stored_result()
    return app.run()


def test_result_starts_on_cards() -> None:
    app = _app_with_result()
    assert not app.exception
    assert "**Poulet grillé**" in _all_markdown(app)
    assert "⚠️ 330 kcal / pers" in _all_markdown(app)
    assert "150 g de poulet (150 g)" not in _all_markdown(app)  # detail not shown yet


def test_open_card_then_toggle_detail_then_go_back() -> None:
    app = _app_with_result()
    app.button(key="open_0").click().run()  # a click = a full rerun of the script
    assert not app.exception
    assert "150 g de poulet (150 g)" in _all_markdown(app)
    assert DETAIL not in _all_markdown(app)

    app.toggle[0].set_value(True).run()
    assert DETAIL in _all_markdown(app)

    back = next(b for b in app.button if b.label == "← Retour aux 3 plats")
    back.click().run()
    assert not app.exception
    assert "150 g de poulet (150 g)" not in _all_markdown(app)
    assert "⚠️ 330 kcal / pers" in _all_markdown(app)


def test_plus_minus_recompute_and_reset() -> None:
    app = _app_with_result()
    app.button(key="open_0").click().run()
    assert app.button(key="qty_0_0_-1").disabled is False

    app.button(key="qty_0_0_1").click().run()  # poulet: +25 g (step of "blanc de poulet")
    assert not app.exception
    assert "poulet (175 g)" in _all_markdown(app)
    assert any("Quantités modifiées" in i.value for i in app.info)

    app.button(key="reset_0").click().run()
    assert not app.exception
    assert "150 g de poulet (150 g)" in _all_markdown(app)
    assert not any("Quantités modifiées" in i.value for i in app.info)


def test_adjusted_recipe_is_shown_on_the_card() -> None:
    app = _app_with_result()
    app.button(key="open_0").click().run()
    app.button(key="qty_0_0_1").click().run()
    back = next(b for b in app.button if b.label == "← Retour aux 3 plats")
    back.click().run()
    # 175 g of blanc de poulet at 110 kcal/100 g (provisional table) = 192.5 kcal, 1 person
    assert "192 kcal / pers" in _all_markdown(app)


def test_review_button_shows_coach_opinion_and_is_cleared_by_a_new_click(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    review = AdjustmentReview(avis="Plus de poulet, c'est parfait.", alertes=["Pense au sel."],
                              etapes=["Griller 175 g de poulet."])
    fake = FakeRecipeGenerator(RecipeSet(recettes=[_stored_result().recettes[0]] * 3),
                               review=review)
    monkeypatch.setattr(OpenAIRecipeGenerator, "from_env", classmethod(lambda cls: fake))

    app = _app_with_result()
    app.button(key="open_0").click().run()
    assert not any(b.key == "review_0" for b in app.button)  # nothing to analyse yet

    app.button(key="qty_0_0_1").click().run()
    app.button(key="review_0").click().run()
    assert not app.exception
    assert fake.call_count == 1
    assert "Plus de poulet, c'est parfait." in [i.value for i in app.info]
    assert "Pense au sel." in [w.value for w in app.warning]
    assert "1. Griller 175 g de poulet." in _all_markdown(app)

    app.button(key="qty_0_0_1").click().run()  # quantities changed: old review is dropped
    assert "Plus de poulet, c'est parfait." not in [i.value for i in app.info]


def test_form_offers_the_three_objectives_with_equilibre_first() -> None:
    app = AppTest.from_file(APP_FILE, default_timeout=TIMEOUT_S).run()
    select = app.selectbox[0]
    assert select.label == "Objectif"
    assert select.options == ["Équilibré", "Riche en protéines", "Gourmand"]
    assert select.value == "equilibre"


def test_objective_badge_on_card_and_detail() -> None:
    result = _stored_result()
    missed = result.recettes[0].model_copy(update={
        "objectif_atteint": False,
        "ecarts_objectif": ["Protéines : 58 % des calories, vise au plus 20 %."],
    })
    app = AppTest.from_file(APP_FILE, default_timeout=TIMEOUT_S)
    app.session_state["result"] = result.model_copy(update={"recettes": [missed]})
    app.run()
    assert "✖️ Objectif non atteint" in [c.value for c in app.caption]
    app.button(key="open_0").click().run()
    assert ("Objectif non atteint : Protéines : 58 % des calories, vise au plus 20 %."
            in [w.value for w in app.warning])


def test_plus_minus_recompute_the_objective_badge() -> None:
    app = _app_with_result()  # stored badge: atteint (default value of the fixture)
    app.button(key="open_0").click().run()
    app.button(key="qty_0_0_1").click().run()  # recompute: chicken only -> protein far above 20 %
    assert any(w.value.startswith("Objectif non atteint : Protéines") for w in app.warning)
