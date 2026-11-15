# SPEC V1 : AI Nutrition Coach

## Objectif
À partir d'une liste d'ingrédients, d'un nombre de personnes et d'un objectif
calorique, générer 3 recettes dont les calories sont calculées par Python
(table Ciqual), pas par le LLM.

## Contrat d'entrée
```json
{
  "ingredients": ["poulet", "épinards", "tomates", "riz", "pommes de terre"],
  "nb_personnes": 1,
  "calories_par_personne": 700
}
```
Validation (Pydantic) :
- ingredients : 1 à 15 éléments, texte non vide
- nb_personnes : entier de 1 à 10
- calories_par_personne : entier de 200 à 1500
- Si invalide : message clair, aucun appel LLM.

## Contrat de sortie du LLM (SANS macros)
```json
{
  "nom": "Poulet aux épinards et riz",
  "ingredients": [
    {"nom": "blanc de poulet", "grammes": 150, "affichage": "150 g de blanc de poulet"},
    {"nom": "huile d'olive", "grammes": 10, "affichage": "1 c. à soupe d'huile d'olive"}
  ],
  "etapes": ["..."],
  "bonnes_pratiques": ["..."]
}
```
- `grammes` : poids CRU, pour TOUTES les personnes. Seule valeur utilisée pour le calcul.
- `affichage` : texte lisible adapté à l'ingrédient (2 œufs, 1 c. à soupe...).
- Le LLM ne fournit aucune valeur nutritionnelle.

## Contrat de sortie finale (après Python)
Même structure, plus :
```json
{
  "macros_total": {"kcal": 0, "proteines": 0, "glucides": 0, "lipides": 0},
  "macros_par_personne": {"kcal": 0, "proteines": 0, "glucides": 0, "lipides": 0},
  "macros_par_ingredient": [{"nom": "...", "kcal": 0, "proteines": 0, "glucides": 0, "lipides": 0}],
  "statut": "dans_la_cible | hors_cible",
  "ecart_pourcent": 0.0,
  "avertissement": null
}
```
`macros_par_ingredient` est calculé dès la V1 (utile pour la V2), même s'il n'est pas affiché.

## Règles métier
1. Le LLM propose, Python calcule. Jamais de macros inventées par le LLM.
2. Même état partout : poids cru + ligne Ciqual crue. Exception : un reste
   déjà cuit mentionné par l'utilisateur (poids cuit + ligne cuite).
3. Produits de base autorisés hors liste : huile, sel, poivre, épices, eau.
   L'huile (et tout ingrédient calorique) est comptée en grammes.
4. Tout autre ingrédient doit venir de la liste de l'utilisateur.
5. "poulet" seul = blanc de poulet cru (à confirmer sur le libellé exact Ciqual).
6. Cible : calories par personne = cible ±5 %.

## Pipeline
validation -> LLM (3 recettes) -> matching Ciqual -> calcul macros
-> vérification ±5 % -> correction si hors cible -> affichage

## Boucle de correction
- Pour chaque recette hors cible : redemande avec un message précis
  ("tu es à 820 kcal par personne, vise 700, réduis le riz").
- Maximum 3 essais par recette.
- Après 3 essais : on affiche la meilleure version avec un avertissement
  (décision par défaut, modifiable).
- Les retries réseau sont gérés par le SDK OpenAI, pas par cette boucle.

## Cas d'erreur
| Cas | Comportement |
|---|---|
| Entrée invalide | Message clair, pas d'appel LLM |
| Sortie LLM non conforme au schéma | 1 nouvel essai, puis erreur |
| Ingrédient sans match Ciqual | Recette rejetée, redemande avec un autre ingrédient |
| Ingrédient hors liste et hors produits de base | Recette rejetée, redemande |
| Hors cible après 3 essais | Meilleure recette + avertissement |
| Erreur API (réseau, quota) | Message clair à l'utilisateur |

## Critère de réussite V1
Avec 5 ingrédients et 700 kcal/personne, au moins 2 des 3 recettes ont entre
665 et 735 kcal par personne, avec macros calculées à partir de Ciqual.

## Contraintes
- Moins de 10 €/mois d'API OpenAI (modèle économique, à vérifier sur la grille de prix).
- Maximum d'appels LLM par demande : à fixer, et à afficher dans les logs.
- Python + Streamlit. Pas de FastAPI en V1.

## Hors périmètre V1
Photos, ajout/suppression/substitution d'ingrédients, correction d'erreurs
de cuisine, budget, stock, multi-agents, déploiement.

## Tests minimum
- Calculateur : cas connus calculés à la main (ex. 200 g d'un aliment).
- Matching : "poulet" -> blanc de poulet cru ; ingrédient inconnu -> erreur.
- Vérificateur : 665 et 735 acceptés, 660 et 740 refusés.
- Pipeline avec un faux LLM (réponses simulées), sans coût.