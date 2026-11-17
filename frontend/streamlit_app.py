"""Streamlit interface: form -> generer_repas -> display. No business logic here."""

import logging
import re
import sys
from pathlib import Path

# `streamlit run frontend/...` only puts frontend/ on the import path: add the project root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from app.llm import LLMOutputError, LLMServiceError, OpenAIRecipeGenerator  # noqa: E402
from app.models import (  # noqa: E402
    MAX_CALORIES,
    MAX_PEOPLE,
    MIN_CALORIES,
    FinalRecipe,
    IngredientMacros,
    MealRequest,
    MealResult,
    RecipeIngredient,
    format_validation_errors,
)
from app.pipeline import NoUsableIngredientError, generer_repas  # noqa: E402

logging.basicConfig(level=logging.INFO)

DEFAULT_INGREDIENTS = "poulet, épinards, tomates, riz, pommes de terre"
RESULT_KEY = "result"  # st.session_state key: keeps the last result across reruns


def split_ingredients(text: str) -> list[str]:
    """Split on commas, semicolons or new lines; drop empty entries."""
    return [part.strip() for part in re.split(r"[,;\n]", text) if part.strip()]


def format_ingredient_line(
    ingredient: RecipeIngredient, macros: IngredientMacros, show_detail: bool
) -> str:
    """One markdown bullet; with the detail, adds the ingredient's macros."""
    line = f"- {ingredient.affichage} ({ingredient.grammes:g} g)"
    if not show_detail:
        return line
    return (
        f"{line} — {macros.kcal:.0f} kcal · P {macros.proteines:.1f} g"
        f" · G {macros.glucides:.1f} g · L {macros.lipides:.1f} g"
    )


def render_ingredients(recipe: FinalRecipe, index: int) -> None:
    # A unique key per recipe: Streamlit rejects identical widgets.
    show_detail = st.toggle("Voir le détail nutritionnel", key=f"detail_{index}")
    header = "**Ingrédients** (poids crus, pour toutes les personnes)"
    if show_detail:
        header += " — macros pour toute la recette"
    st.markdown(header)
    # macros_par_ingredient is built in the same order as ingredients (see nutrition_calculator).
    pairs = zip(recipe.ingredients, recipe.macros_par_ingredient, strict=True)
    st.markdown("\n".join(format_ingredient_line(i, m, show_detail) for i, m in pairs))


def render_recipe(recipe: FinalRecipe, index: int) -> None:
    st.subheader(recipe.nom)
    per_person = recipe.macros_par_personne
    status_text = f"{per_person.kcal:.0f} kcal par personne (écart {recipe.ecart_pourcent:+.1f} %)"
    if recipe.statut == "dans_la_cible":
        st.success(f"Dans la cible : {status_text}")
    else:
        st.warning(f"Hors cible : {status_text}")
    if recipe.avertissement:
        st.warning(recipe.avertissement)

    cols = st.columns(4)
    cols[0].metric("Calories", f"{per_person.kcal:.0f} kcal")
    cols[1].metric("Protéines", f"{per_person.proteines:.1f} g")
    cols[2].metric("Glucides", f"{per_person.glucides:.1f} g")
    cols[3].metric("Lipides", f"{per_person.lipides:.1f} g")

    render_ingredients(recipe, index)
    st.markdown("**Étapes**")
    st.markdown("\n".join(f"{n}. {step}" for n, step in enumerate(recipe.etapes, start=1)))
    if recipe.bonnes_pratiques:
        st.markdown("**Bonnes pratiques**")
        st.markdown("\n".join(f"- {tip}" for tip in recipe.bonnes_pratiques))
    st.divider()


def render_result(result: MealResult) -> None:
    if result.donnees_provisoires:
        st.warning("Valeurs nutritionnelles APPROXIMATIVES : table provisoire, pas encore Ciqual.")
    for message in result.messages:
        st.info(message)
    if not result.recettes:
        st.error("Aucune recette valide n'a pu être générée. Essaie d'autres ingrédients.")
    for index, recipe in enumerate(result.recettes):
        render_recipe(recipe, index)
    st.caption(f"Appels LLM pour cette demande : {result.nb_appels_llm}")


def main() -> None:
    st.set_page_config(page_title="AI Nutrition Coach", page_icon="🥗")
    st.title("AI Nutrition Coach")
    st.write("Indique tes ingrédients et ton objectif : 3 recettes, calories calculées par Python.")

    with st.form("meal_form"):
        text = st.text_area("Ingrédients (séparés par des virgules ou un par ligne)",
                            DEFAULT_INGREDIENTS)
        col_people, col_kcal = st.columns(2)
        people = col_people.number_input("Nombre de personnes", 1, MAX_PEOPLE, 1, step=1)
        kcal = col_kcal.number_input("Calories par personne", MIN_CALORIES, MAX_CALORIES, 700,
                                     step=50)
        submitted = st.form_submit_button("Générer 3 recettes")

    if submitted:
        handle_submit(text, int(people), int(kcal))
    # Any other click (e.g. a toggle) reruns the script: redisplay the stored result.
    if RESULT_KEY in st.session_state:
        render_result(st.session_state[RESULT_KEY])


def handle_submit(text: str, people: int, kcal: int) -> None:
    """Validate, call the pipeline, store the result. The old result is cleared first."""
    st.session_state.pop(RESULT_KEY, None)
    try:
        request = MealRequest(ingredients=split_ingredients(text), nb_personnes=people,
                              calories_par_personne=kcal)
    except ValidationError as error:
        for message in format_validation_errors(error):
            st.error(message)
        return
    try:
        llm = OpenAIRecipeGenerator.from_env()
        with st.spinner("Génération des recettes en cours…"):
            st.session_state[RESULT_KEY] = generer_repas(request, llm)
    except (LLMServiceError, LLMOutputError, NoUsableIngredientError) as error:
        st.error(str(error))


main()
