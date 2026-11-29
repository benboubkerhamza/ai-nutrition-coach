# CLAUDE.md

## Projet
AI Nutrition Coach : projet d'apprentissage. Lire SPEC.md et docs/architecture.md
avant toute modification.

## Stack
Python, OpenAI API, Pydantic, Streamlit, pandas (Ciqual), pytest.
Pas de FastAPI ni de Claude Agent SDK en V1.

## Règles d'apprentissage (prioritaires)
- Je veux comprendre chaque ligne : explique avant de coder, en français.
- Une seule étape à la fois. Attends ma validation avant la suivante.
- Ne crée pas de fichiers au-delà de l'étape en cours.
- Quand tu proposes un choix technique, donne les alternatives et pourquoi.
- Pour les bugs : explique la cause, puis propose la correction.
  Ne corrige pas silencieusement.

## Règles du projet
- Les calculs nutritionnels sont toujours en Python déterministe, jamais par le LLM.
- Poids cru + ligne Ciqual crue, sauf reste déjà cuit.
- Toute sortie du LLM est validée par un modèle Pydantic.
- La logique métier vit dans app/, jamais dans Streamlit.
- Aucun secret dans le code : clé API dans .env (ignoré par Git).
- Ne jamais inventer une valeur Ciqual : lire le fichier.

## Conventions
- Code en anglais, textes utilisateur en français.
- Fonctions courtes, type hints partout.
- Un test pour chaque fonction de calcul.

## Commandes
- Activer l'environnement : .venv\Scripts\Activate.ps1
- Tests : pytest
- Lancer l'app : streamlit run frontend/streamlit_app.py

## Workflow Git
Un commit par étape terminée, message clair.