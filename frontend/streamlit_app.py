"""Streamlit interface: form -> generer_repas -> display. No business logic here."""

import logging
import re
import sys
from pathlib import Path

# `streamlit run frontend/...` only puts frontend/ on the import path: add the project root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from app.adjustment import adjust_ingredient, can_adjust, review_adjustment  # noqa: E402
from app.llm import LLMOutputError, LLMServiceError, OpenAIRecipeGenerator  # noqa: E402
from app.models import (  # noqa: E402
    MAX_CALORIES,
    MAX_PEOPLE,
    MIN_CALORIES,
    AdjustmentReview,
    FinalRecipe,
    IngredientMacros,
    MealRequest,
    MealResult,
    RecipeIngredient,
    format_validation_errors,
)
from app.pipeline import NoUsableIngredientError, generer_repas  # noqa: E402
from app.services.objectives import RULES  # noqa: E402

logging.basicConfig(level=logging.INFO)

DEFAULT_INGREDIENTS = "poulet, épinards, tomates, riz, pommes de terre"
RESULT_KEY = "result"  # st.session_state key: keeps the last result across reruns
SELECTED_KEY = "selected"  # index of the recipe opened in the detail view (absent = cards)
ADJUSTED_KEY = "adjusted"  # {recipe index: adjusted FinalRecipe}; originals stay in the result
REVIEWS_KEY = "reviews"  # {recipe index: AdjustmentReview} of the CURRENT adjusted version
CARD_INGREDIENTS = 3  # ingredients previewed on a card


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


def current_recipe(result: MealResult, index: int) -> FinalRecipe:
    """The adjusted version if the user clicked + / -, else the original."""
    return st.session_state.get(ADJUSTED_KEY, {}).get(index, result.recettes[index])


def change_quantity(recipe_index: int, ingredient_index: int, direction: int) -> None:
    """Button callback: one step on one ingredient, recomputed by app/ (no LLM)."""
    result: MealResult = st.session_state[RESULT_KEY]
    recipe = current_recipe(result, recipe_index)
    adjusted = adjust_ingredient(recipe, ingredient_index, direction, result.demande)
    st.session_state.setdefault(ADJUSTED_KEY, {})[recipe_index] = adjusted
    # The previous analysis described other quantities: it no longer applies.
    st.session_state.get(REVIEWS_KEY, {}).pop(recipe_index, None)


def reset_recipe(recipe_index: int) -> None:
    """Button callback: back to the LLM's original quantities."""
    for key in (ADJUSTED_KEY, REVIEWS_KEY):
        st.session_state.get(key, {}).pop(recipe_index, None)


def run_review(result: MealResult, index: int) -> None:
    """One LLM call on the adjusted recipe; the review is stored for later reruns."""
    try:
        llm = OpenAIRecipeGenerator.from_env()
        with st.spinner("Analyse de tes modifications…"):
            review = review_adjustment(llm, result.demande, result.recettes[index],
                                       current_recipe(result, index))
    except (LLMServiceError, LLMOutputError) as error:
        st.error(str(error))
        return
    st.session_state.setdefault(REVIEWS_KEY, {})[index] = review


def render_review(review: AdjustmentReview) -> None:
    st.markdown("**Avis du coach**")
    st.info(review.avis)
    for alert in review.alertes:
        st.warning(alert)
    st.markdown("**Étapes adaptées aux nouvelles quantités**")
    st.markdown("\n".join(f"{n}. {step}" for n, step in enumerate(review.etapes, start=1)))


def render_review_section(result: MealResult, index: int) -> None:
    """Only for an adjusted recipe: the 'Analyser' button and the stored review."""
    if index not in st.session_state.get(ADJUSTED_KEY, {}):
        return
    st.divider()
    # Not an on_click callback: we want the spinner and errors displayed in the page.
    if st.button("Analyser mes modifications", key=f"review_{index}"):
        run_review(result, index)
    review = st.session_state.get(REVIEWS_KEY, {}).get(index)
    if review is not None:
        render_review(review)


def render_quantity_buttons(recipe: FinalRecipe, recipe_index: int, i: int, columns: list) -> None:
    for column, label, direction in ((columns[0], "−", -1), (columns[1], "+", 1)):
        column.button(label, key=f"qty_{recipe_index}_{i}_{direction}",
                      on_click=change_quantity, args=(recipe_index, i, direction),
                      disabled=not can_adjust(recipe, i, direction))


def render_ingredients(recipe: FinalRecipe, index: int) -> None:
    # A unique key per recipe: Streamlit rejects identical widgets.
    show_detail = st.toggle("Voir le détail nutritionnel", key=f"detail_{index}")
    header = "**Ingrédients** (poids crus, pour toutes les personnes)"
    if show_detail:
        header += " — macros pour toute la recette"
    st.markdown(header)
    # macros_par_ingredient is built in the same order as ingredients (see nutrition_calculator).
    pairs = zip(recipe.ingredients, recipe.macros_par_ingredient, strict=True)
    for i, (ingredient, macros) in enumerate(pairs):
        text, minus, plus = st.columns([10, 1, 1], vertical_alignment="center")
        text.markdown(format_ingredient_line(ingredient, macros, show_detail))
        render_quantity_buttons(recipe, index, i, [minus, plus])


def render_recipe(recipe: FinalRecipe, index: int) -> None:
    st.subheader(recipe.nom)
    per_person = recipe.macros_par_personne
    status_text = f"{per_person.kcal:.0f} kcal par personne (écart {recipe.ecart_pourcent:+.1f} %)"
    if recipe.statut == "dans_la_cible":
        st.success(f"Dans la cible : {status_text}")
    else:
        st.warning(f"Hors cible : {status_text}")
    if recipe.objectif_atteint:
        st.success("Objectif atteint", icon="🎯")
    else:
        st.warning("Objectif non atteint : " + " ".join(recipe.ecarts_objectif), icon="✖️")
    if recipe.avertissement:
        st.warning(recipe.avertissement)
    if index in st.session_state.get(ADJUSTED_KEY, {}):
        notice, reset = st.columns([3, 1], vertical_alignment="center")
        notice.info("Quantités modifiées : macros recalculées par Python.")
        reset.button("Réinitialiser", key=f"reset_{index}", on_click=reset_recipe, args=(index,))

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


def card_ingredients(recipe: FinalRecipe) -> str:
    """Preview of the first ingredients, e.g. 'riz blanc, blanc de poulet, brocoli…'."""
    names = [ingredient.nom for ingredient in recipe.ingredients[:CARD_INGREDIENTS]]
    suffix = "…" if len(recipe.ingredients) > CARD_INGREDIENTS else ""
    return ", ".join(names) + suffix


def select_recipe(index: int | None) -> None:
    """Button callback: open a recipe (index) or go back to the cards (None)."""
    if index is None:
        st.session_state.pop(SELECTED_KEY, None)
    else:
        st.session_state[SELECTED_KEY] = index


def objective_badge(recipe: FinalRecipe) -> str:
    return "🎯 Objectif atteint" if recipe.objectif_atteint else "✖️ Objectif non atteint"


def render_card(recipe: FinalRecipe, index: int) -> None:
    per_person = recipe.macros_par_personne
    icon = "✅" if recipe.statut == "dans_la_cible" else "⚠️"
    with st.container(border=True):
        st.markdown(f"**{recipe.nom}**")
        st.markdown(f"{icon} {per_person.kcal:.0f} kcal / pers")
        st.caption(f"P {per_person.proteines:.0f} g · G {per_person.glucides:.0f} g"
                   f" · L {per_person.lipides:.0f} g")
        st.caption(objective_badge(recipe))
        st.caption(card_ingredients(recipe))
        # on_click runs BEFORE the rerun, so the detail view shows up on this very click.
        st.button("Voir ce plat", key=f"open_{index}", on_click=select_recipe, args=(index,))


def render_cards(recipes: list[FinalRecipe]) -> None:
    for column, (index, recipe) in zip(st.columns(len(recipes)), enumerate(recipes)):
        with column:
            render_card(recipe, index)


def render_result(result: MealResult) -> None:
    if result.donnees_provisoires:
        st.warning("Valeurs nutritionnelles APPROXIMATIVES : table provisoire, pas encore Ciqual.")
    for message in result.messages:
        st.info(message)
    if not result.recettes:
        st.error("Aucune recette valide n'a pu être générée. Essaie d'autres ingrédients.")
        return
    selected = st.session_state.get(SELECTED_KEY)
    if selected is None or selected >= len(result.recettes):
        render_cards([current_recipe(result, i) for i in range(len(result.recettes))])
    else:
        st.button("← Retour aux 3 plats", on_click=select_recipe, args=(None,))
        render_recipe(current_recipe(result, selected), selected)
        render_review_section(result, selected)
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
        objective = st.selectbox("Objectif", list(RULES), format_func=lambda o: RULES[o].label)
        submitted = st.form_submit_button("Générer 3 recettes")

    if submitted:
        handle_submit(text, int(people), int(kcal), objective)
    # Any other click (e.g. a toggle) reruns the script: redisplay the stored result.
    if RESULT_KEY in st.session_state:
        render_result(st.session_state[RESULT_KEY])


def handle_submit(text: str, people: int, kcal: int, objective: str) -> None:
    """Validate, call the pipeline, store the result. The old state is cleared first."""
    for key in (RESULT_KEY, SELECTED_KEY, ADJUSTED_KEY, REVIEWS_KEY):
        st.session_state.pop(key, None)
    try:
        request = MealRequest(ingredients=split_ingredients(text), nb_personnes=people,
                              calories_par_personne=kcal, objectif=objective)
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
