# AI Nutrition Coach

À partir d'une liste d'ingrédients, d'un nombre de personnes et d'un objectif
calorique, l'application propose **3 recettes**. Le LLM (OpenAI) propose les
recettes ; **les calories et macros sont calculées en Python**, jamais par le LLM.

Projet d'apprentissage. Références : [SPEC.md](SPEC.md),
[docs/architecture.md](docs/architecture.md), [CLAUDE.md](CLAUDE.md).

> ⚠️ **Données provisoires.** Le fichier Ciqual n'est pas encore intégré.
> Les valeurs de `data/foods_provisional.csv` sont des **approximations**
> pour 100 g d'aliment cru, pas des valeurs officielles.

## Installation (Windows / PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # puis renseigner OPENAI_API_KEY dans .env
```

Variables du fichier `.env` (jamais commité) :

| Variable | Rôle |
|---|---|
| `OPENAI_API_KEY` | Clé API OpenAI (obligatoire pour générer des recettes) |
| `OPENAI_MODEL` | Modèle utilisé, par défaut `gpt-5-mini` (vérifier la grille de prix) |

## Lancer

```powershell
pytest                                   # tests (aucun appel API, faux LLM)
streamlit run frontend/streamlit_app.py  # interface
```

## Fonctionnement

```
saisie → validation Pydantic → LLM (3 recettes, sans macros)
→ correspondance avec la table d'aliments → calcul des macros (Python)
→ vérification ±5 % → correction (max 3 essais par recette) → affichage
```

| Fichier | Rôle |
|---|---|
| `app/models.py` | Contrats Pydantic : entrée, recette du LLM, sortie finale |
| `app/services/food_database.py` | Table d'aliments, synonymes, `find_food(name)` |
| `app/services/nutrition_calculator.py` | Macros par ingrédient, total, par personne |
| `app/services/checker.py` | Cible ±5 %, ingrédients autorisés |
| `app/llm.py` | Appel OpenAI (sortie structurée) + `FakeRecipeGenerator` |
| `app/pipeline.py` | `generer_repas` : orchestration et boucle de correction |
| `frontend/streamlit_app.py` | Interface, sans logique métier |

Règles clés :
- Poids **crus**, pour toutes les personnes ; l'huile est comptée en grammes.
- Ingrédients autorisés : ceux de l'utilisateur + huile, sel, poivre, épices, eau.
- « poulet » seul = blanc de poulet cru.
- Au maximum 14 appels LLM par demande (1 génération + 2 corrections × 3
  recettes, chaque réponse pouvant être redemandée une fois si son format
  est invalide). Le nombre réel est affiché et écrit dans les logs.

## État d'avancement (V1)

- [x] Modèles Pydantic et messages d'erreur en français
- [x] Vérification ±5 % (665 et 735 acceptés, 660 et 740 refusés pour 700)
- [x] Table d'aliments provisoire + synonymes
- [x] Calculateur de macros
- [x] Client OpenAI + faux LLM pour les tests
- [x] Pipeline avec boucle de correction
- [x] Interface Streamlit
- [ ] Remplacer la table provisoire par Ciqual (seul `food_database.py` change)
- [ ] Mesurer le critère de réussite V1 avec le vrai LLM (≥ 2 recettes sur 3 dans la cible)

## Limites connues

- Valeurs nutritionnelles approximatives tant que Ciqual n'est pas intégré.
- Correspondance des noms volontairement stricte (pas de recherche floue) :
  un ingrédient absent de la table est ignoré et signalé.
- Les restes déjà cuits (exception de la SPEC) ne sont pas encore gérés.
