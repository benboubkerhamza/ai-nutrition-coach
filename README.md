# AI Nutrition Coach

## Problème
Je perds du temps à décider quoi cuisiner et à tester des recettes. Je ne suis pas un bon cuisinier et je ne sais pas rattraper une erreur (trop d'un ingrédient).

## Utilisateur
Toute personne qui cuisine et veut gagner du temps tout en suivant son régime.

## V1 (MVP)
- **Input** : liste d'ingrédients en texte + objectif calorique.
- **Output** : 2 à 3 recettes, chacune avec ingrédients et quantités en grammes, macros calculées (kcal, protéines, glucides, lipides), étapes de préparation et conseils.

## Règles
- Les produits de base (huile, sel, poivre, épices, eau) sont autorisés même s'ils ne sont pas dans la liste. L'huile et tout ingrédient calorique sont comptés dans les macros.
- Le LLM propose des recettes et des quantités. Python calcule les macros, jamais le LLM.
- Une recette est une structure de données (ingrédients + grammes), pas du texte libre.

## Hors périmètre V1
Photos, ajout/suppression/substitution d'ingrédients, correction d'erreurs, budget, stock, multi-agents, déploiement.

## Données
Table Ciqual (ANSES) pour les valeurs nutritionnelles.

## Contraintes
Moins de 10 €/mois d'API, projet solo, Python.

## Risques et parades
- Le LLM invente des valeurs : il ne fournit que des quantités.
- Le LLM utilise des ingrédients absents de la liste : vérification de la recette contre la liste.
- Input absurde : validation et message d'erreur clair.

## Critère de réussite
Avec 5 ingrédients et un objectif de 700 kcal, j'obtiens 2 recettes entre 665 et 735 kcal, avec macros calculées à partir de Ciqual.