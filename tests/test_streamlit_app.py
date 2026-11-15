"""Smoke tests for the Streamlit interface (no LLM call)."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_FILE = str(Path(__file__).resolve().parents[1] / "frontend" / "streamlit_app.py")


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
