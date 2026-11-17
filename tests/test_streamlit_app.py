"""Smoke tests for the Streamlit interface (no LLM call)."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from app.models import FinalRecipe, IngredientMacros, Macros, MealResult, RecipeIngredient

APP_FILE = str(Path(__file__).resolve().parents[1] / "frontend" / "streamlit_app.py")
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
    return MealResult(recettes=[recipe], messages=[], nb_appels_llm=1, donnees_provisoires=True)


def _all_markdown(app: AppTest) -> str:
    return "\n".join(m.value for m in app.markdown)


def test_app_renders_form() -> None:
    app = AppTest.from_file(APP_FILE).run()
    assert not app.exception
    assert app.title[0].value == "AI Nutrition Coach"
    assert app.number_input[1].value == 700


def test_empty_ingredients_show_french_error() -> None:
    app = AppTest.from_file(APP_FILE).run()
    app.text_area[0].input(" , ")
    app.button[0].click().run()
    assert not app.exception
    assert [e.value for e in app.error] == ["Indique entre 1 et 15 ingrédients."]


def test_stored_result_survives_rerun_and_toggle_shows_detail() -> None:
    app = AppTest.from_file(APP_FILE)
    app.session_state["result"] = _stored_result()
    app.run()
    assert not app.exception
    assert "150 g de poulet (150 g)" in _all_markdown(app)
    assert DETAIL not in _all_markdown(app)

    app.toggle[0].set_value(True).run()  # a click = a full rerun of the script
    assert not app.exception
    assert DETAIL in _all_markdown(app)
