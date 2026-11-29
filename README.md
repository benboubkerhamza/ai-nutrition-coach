# AI Nutrition Coach

À partir d'une liste d'ingrédients, d'un nombre de personnes et d'un objectif
calorique, l'application propose **3 recettes**. Le LLM (OpenAI) propose les
recettes ; **les calories et macros sont calculées en Python**, jamais par le LLM.

Projet d'apprentissage. Références : [SPEC.md](SPEC.md), [SPEC_V2.md](SPEC_V2.md),
[docs/architecture.md](docs/architecture.md), [CLAUDE.md](CLAUDE.md).

**V2** : les 3 recettes s'affichent en cartes ; on en choisit une pour voir le
détail, ajuster les quantités avec **+ / −** (recalcul Python instantané) et
demander l'avis du coach sur les modifications (1 appel LLM, à la demande).

## Pourquoi ce projet

### Problème
Je perds du temps à décider quoi cuisiner et à tester des recettes. Je ne suis pas un bon cuisinier et je ne sais pas rattraper une erreur (trop d'un ingrédient).

### Utilisateur
Toute personne qui cuisine et veut gagner du temps tout en suivant son régime.

### Risques et parades
- Le LLM invente des valeurs : il ne fournit que des quantités.
- Le LLM utilise des ingrédients absents de la liste : vérification de la recette contre la liste.
- Input absurde : validation et message d'erreur clair.

> ⚠️ **Données provisoires.** Le fichier Ciqual n'est pas encore intégré.
> Les valeurs de `data/foods_provisional.csv` sont des **approximations**
> pour 100 g d'aliment cru, pas des valeurs officielles.

## Installation (Windows / PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt   # app + outils de dev (pytest, ruff)
Copy-Item .env.example .env   # puis renseigner OPENAI_API_KEY dans .env
```

Variables d'environnement, lues depuis le fichier `.env` en local (jamais commité)
ou depuis les variables du serveur en production :

| Variable | Rôle |
|---|---|
| `OPENAI_API_KEY` | Clé API OpenAI (obligatoire pour générer des recettes) |
| `OPENAI_MODEL` | Modèle utilisé, par défaut `gpt-5-mini` (vérifier la grille de prix) |
| `LOG_LEVEL` | Niveau de log, par défaut `INFO` (valeur invalide → `INFO` avec un avertissement) |

Dépendances : `requirements.txt` donne les plages de versions, `requirements.lock`
les versions exactes installées partout (dev, CI, Docker).

## Lancer

```powershell
pytest                                   # tests (aucun appel API, faux LLM)
ruff check .                             # lint (mêmes règles que la CI)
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
| `app/services/portions.py` | V2 : pas des boutons + / − (`data/food_steps.csv`) |
| `app/services/objectives.py` | V2.1 : objectifs, seuils, vérification Python |
| `app/adjustment.py` | V2 : ajustement d'un ingrédient + recalcul, analyse LLM |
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
  - Mesure indicative sur la table provisoire (2026-11-17, `gpt-5-mini`) :
    poulet, riz, brocoli, carotte, oignon ; 2 personnes ; 700 kcal/pers
    → 3/3 dans la cible (700, 705, 706 kcal), 1 seul appel LLM.
    À refaire avec Ciqual pour valider le critère.

## État d'avancement (V2)

- [x] Détail des macros par ingrédient (bouton)
- [x] SPEC V2
- [x] Cartes des 3 recettes, sélection, retour
- [x] Pas par aliment + recalcul Python (`MealResult.demande`)
- [x] Boutons + / −, réinitialiser
- [x] Bouton « Analyser mes modifications » (sortie `AdjustmentReview` validée)
- [x] Tester l'analyse avec le vrai LLM (prompt raccourci après le test)
- [x] V2.1 : objectif nutritionnel (Équilibré, Riche en protéines, Gourmand),
  vérifié en Python et intégré à la boucle de correction
- [ ] Confirmer les seuils glucides / lipides sur le rapport ANSES 2016

## État d'avancement (mise en production, voir SPEC_PROD.md)

- [x] Étape 0 : spec, fusion `dev` → `main`, tag `v1.0.0`
- [x] Étape 1 : CI GitHub Actions (ruff + pytest à chaque push et PR)
- [x] Étape 2 : dépendances figées, configuration, logs
- [x] Étape 3 : Docker (image construite et testée par la CI ; pas de Docker en local)
- [ ] Étape 4 : déploiement
- [ ] Étape 5 : suivi

## Limites connues

- Valeurs nutritionnelles approximatives tant que Ciqual n'est pas intégré.
- Correspondance des noms volontairement stricte (pas de recherche floue) :
  un ingrédient absent de la table est ignoré et signalé.
- Les restes déjà cuits (exception de la SPEC) ne sont pas gérés : reporté en V2.
- En V1, seules les calories étaient visées : le LLM chargeait les féculents
  (ex. 300 g de riz pour 150 g de poulet à 2). Traité en V2.1 par l'objectif
  nutritionnel. Ses seuils sont des repères **journaliers** ANSES appliqués à un
  seul repas (approximation), et glucides / lipides restent à confirmer.
- Le champ `affichage` est du texte libre du LLM et peut être approximatif
  (ex. « 15 g (≈1,5 c. à soupe) d'huile » pour ≈1 c. à soupe). Les calculs
  utilisent uniquement `grammes`, donc sans impact sur les macros.
- Les pas de `data/food_steps.csv` sont des ordres de grandeur de cuisine
  (dont 50 g pour un œuf, à confirmer). Après un + / −, l'affichage devient
  le nom de l'aliment (ou « 3 œuf(s) ») au lieu du texte du LLM.
