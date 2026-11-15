# Architecture V1

## Principe
Une fonction centrale `generer_repas(input) -> output`.
Streamlit ne fait qu'afficher : aucune logique métier dans l'interface.

## Pipeline
Streamlit → validation → LLM (OpenAI) → matching Ciqual
→ calcul macros → vérification ±5 % → (redemande, max 3 essais) → affichage

## Blocs

### 1. Validation (app/models.py)
- Reçoit : liste d'ingrédients (texte), nb de personnes, kcal par personne.
- Renvoie : un objet Pydantic validé.
- Erreurs : liste vide, nb de personnes <= 0, kcal hors de 200-1500
  -> message clair à l'utilisateur, aucun appel LLM.

### 2. Génération de recette (app/llm.py)
- Reçoit : input validé (+ message de correction éventuel).
- Renvoie : recette SANS macros (nom, ingrédients en grammes crus + affichage,
  étapes, bonnes pratiques), sortie structurée validée par Pydantic.
- Règles du prompt : poids crus, ingrédients de la liste + produits de base
  (huile, sel, poivre, épices, eau), huile toujours comptée en grammes.
- Erreurs : retries réseau gérés par le SDK ; sortie invalide -> 1 nouvel essai.

### 3. Matching Ciqual (app/services/food_database.py)
- Reçoit : un nom d'ingrédient.
- Renvoie : la ligne Ciqual crue correspondante.
- Méthode : fichier de synonymes (ex. "poulet" -> blanc de poulet cru),
  sinon recherche textuelle.
- Erreurs : aucun match -> ingrédient signalé "inconnu", la recette est
  rejetée et on redemande au LLM d'utiliser un autre ingrédient.

### 4. Calcul des macros (app/services/nutrition_calculator.py)
- Reçoit : ingrédients (nom + grammes).
- Renvoie : macros par ingrédient et total (kcal, protéines, glucides, lipides).
- Python pur, déterministe, testé. Jamais de LLM.
- Valeurs "traces" ou "< 0,5" converties en nombres au chargement.

### 5. Vérification (app/services/checker.py)
- Reçoit : total kcal, cible.
- Renvoie : statut dans la cible / hors cible + écart en %.
- Vérifie aussi : tous les ingrédients sont dans la liste ou dans les produits de base.

### 6. Boucle de correction (app/pipeline.py)
- Si hors cible : redemande au LLM avec un message précis
  ("tu es à 820 kcal, vise 700, réduis le riz").
- Max 3 essais, puis renvoie la meilleure recette avec un avertissement.
- Compte les appels pour contrôler le budget.

### 7. Interface (frontend/streamlit_app.py)
- Formulaire -> appelle generer_repas -> affiche recettes, macros, statut.