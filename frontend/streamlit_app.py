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
    MealRequest,
    MealResult,
    format_validation_errors,
)
from app.pipeline import NoUsableIngredientError, generer_repas  # noqa: E402

logging.basicConfig(level=logging.INFO)

DEFAULT_INGREDIENTS = "poulet, épinards, tomates, riz, pommes de terre"


def split_ingredients(text: str) -> list[str]:
    """Split on commas, semicolons or new lines; drop empty entries."""
    return [part.strip() for part in re.split(r"[,;\n]", text) if part.strip()]


def render_recipe(recipe: FinalRecipe) -> None:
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

    st.markdown("**Ingrédients** (poids crus, pour toutes les personnes)")
    st.markdown("\n".join(f"- {i.affichage} ({i.grammes:g} g)" for i in recipe.ingredients))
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
    for recipe in result.recettes:
        render_recipe(recipe)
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

    if not submitted:
        return
    try:
        request = MealRequest(ingredients=split_ingredients(text), nb_personnes=int(people),
                              calories_par_personne=int(kcal))
    except ValidationError as error:
        for message in format_validation_errors(error):
            st.error(message)
        return
    try:
        llm = OpenAIRecipeGenerator.from_env()
        with st.spinner("Génération des recettes en cours…"):
            result = generer_repas(request, llm)
    except (LLMServiceError, LLMOutputError, NoUsableIngredientError) as error:
        st.error(str(error))
        return
    render_result(result)


main()
