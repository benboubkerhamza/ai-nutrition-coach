# SPEC V2 : AI Nutrition Coach

La V1 (SPEC.md) reste valable. La V2 ajoute un parcours en 3 temps :
**choisir un plat → voir le détail → ajuster les quantités**.

## Parcours utilisateur
1. Le formulaire génère 3 recettes (inchangé, voir SPEC.md).
2. **Écran des cartes** : 3 cartes côte à côte, une par recette.
3. Un clic sur « Voir ce plat » ouvre l'**écran de détail** de cette recette.
4. Dans le détail, des boutons **+ / −** ajustent chaque ingrédient ;
   les macros sont recalculées instantanément par Python.
5. Un bouton **« Analyser mes modifications »** demande l'avis du LLM
   sur la recette ajustée.
6. « ← Retour aux 3 plats » ramène aux cartes. Une nouvelle génération
   efface le choix et les ajustements.

## Écran des cartes
Chaque carte affiche uniquement des données déjà calculées (pas de nouvel appel LLM) :
- nom de la recette ;
- kcal par personne et statut (dans la cible / hors cible) ;
- protéines, glucides, lipides par personne ;
- les 3 premiers ingrédients ;
- bouton « Voir ce plat ».

Pas de description générée par le LLM en V2 (changerait le contrat `Recipe`).

## Écran de détail
- Ingrédients avec le bouton « Voir le détail nutritionnel » (macros par ingrédient).
- Étapes et bonnes pratiques.
- Boutons + / − par ingrédient, bouton « Réinitialiser », bouton « Analyser ».

## Ajustement des quantités (+ / −)
- Chaque aliment a un **pas** : quantité ajoutée ou retirée par clic
  (ex. œuf : 1 œuf ; huile : 5 g ; riz : 25 g).
- Les pas sont dans `data/food_steps.csv` (colonnes `nom,pas_grammes,unite`),
  séparé de la table nutritionnelle pour survivre au passage à Ciqual.
  Ce sont des ordres de grandeur de cuisine, pas des valeurs nutritionnelles.
- Aliment sans pas défini : pas par défaut de 10 g.
- `unite` (optionnelle) : affichage en unités (ex. « 3 œuf(s) ») au lieu de grammes.
- Limites : le − est bloqué au pas minimum (un ingrédient ne descend jamais à 0) ;
  le + est bloqué à 3000 g (`MAX_GRAMS`).
- Après chaque clic : recalcul **Python** des macros, du statut et de l'écart.
  **Aucun appel LLM.**
- Le recalcul a besoin du nombre de personnes et de la cible : `MealResult`
  contient désormais la demande d'origine (`demande: MealRequest`).
- La recette d'origine est conservée : « Réinitialiser » la restaure.

## Analyse des modifications (LLM)
- Déclenchée uniquement par le bouton (jamais à chaque clic) : 1 appel par analyse.
- Le LLM reçoit : la demande, les grammes d'origine et ajustés, et les macros
  par personne **déjà calculées par Python**.
- Sortie validée par Pydantic (aucune valeur nutritionnelle) :
```json
{
  "avis": "4 œufs pour 2 personnes, l'omelette sera dense mais réalisable.",
  "alertes": ["Beaucoup de lipides par rapport au reste du plat."],
  "etapes": ["Battre les 4 œufs...", "..."]
}
```
- `avis` : texte non vide. `alertes` : peut être vide. `etapes` : au moins 1,
  adaptées aux nouvelles quantités.
- Un nouvel ajustement efface l'analyse précédente (elle ne correspond plus).
- Erreurs : mêmes règles qu'en V1 (1 nouvel essai si format invalide,
  message clair si erreur API).

## Objectif nutritionnel (V2.1)

L'utilisateur choisit un objectif en plus des calories. Le principe reste celui des kcal :
**le prompt oriente, Python mesure, la boucle de correction corrige.**
Ce n'est pas un agent ni un appel LLM « juge » : les chiffres sont jugés par Python.

| Objectif | Consigne au LLM | Critère Python (% des calories du plat) |
|---|---|---|
| Équilibré (défaut) | assiette variée, légumes, féculents modérés | protéines 10-20 %, glucides 40-55 %, lipides ≤ 40 % |
| Riche en protéines | privilégie les sources de protéines | protéines ≥ 25 %, lipides ≤ 40 % |
| Gourmand | plat généreux et réconfortant | aucun (seules les kcal comptent) |

- Part d'un macronutriment = ses kcal / (4 × protéines + 4 × glucides + 9 × lipides),
  arrondie au pour cent : la même valeur sert à comparer et à afficher.
- Seuils « Équilibré » : repères ANSES 2016 pour l'adulte (protéines 10-20 % vérifié
  sur anses.fr ; glucides 40-55 % et lipides 35-40 % lus dans une source secondaire,
  **à confirmer**). Ce sont des repères **journaliers** appliqués à un repas : approximation.
  Le minimum de lipides (35 %) n'est pas imposé, pour ne pas pousser à ajouter de l'huile.
- Seuil « Riche en protéines » (25 %) : choix du projet, au-dessus du repère de 20 %.
- Tous les seuils sont des constantes à un seul endroit (`app/services/objectives.py`).
- Le catalogue envoyé au LLM donne aussi protéines, glucides et lipides pour 100 g
  (indicatifs), sinon il ne peut pas viser un objectif de protéines.

Règles :
- Une recette est acceptée si **kcal dans la cible ET objectif atteint**.
- Sinon, le message de correction contient les deux problèmes (kcal d'abord).
- Après 3 essais : meilleure version (kcal dans la cible d'abord, puis objectif,
  puis plus petit écart) avec un avertissement.
- Sortie finale : `objectif_atteint` (booléen) et `ecarts_objectif` (messages en français).
- Les + / − recalculent aussi l'objectif ; l'analyse LLM reçoit l'objectif choisi.
- Affichage : badge « 🎯 Objectif atteint » / « Objectif non atteint » sur les cartes
  et le détail, avec les écarts.

Tests minimum : parts en %, chaque objectif (atteint / non atteint), message de
correction combiné, boucle de correction sur l'objectif avec le faux LLM.

## Règles inchangées
Le LLM propose, Python calcule. Logique métier dans `app/`, jamais dans Streamlit.
Toute sortie du LLM est validée par Pydantic.

## Hors périmètre V2 (pour l'instant)
Ajout ou suppression d'ingrédients, restes déjà cuits, objectif « Léger »,
description LLM sur les cartes, API, déploiement.

## Tests minimum
- `next_quantity` : +1 pas, −1 pas, blocage au pas minimum, blocage à 3000 g.
- Pas par aliment : aliment connu, synonyme, aliment sans pas → 10 g.
- Recalcul : macros, statut et écart mis à jour après un ajustement.
- Analyse : sortie validée avec un faux LLM, sans coût.
- Streamlit : cartes → détail → retour ; + / − met à jour l'affichage.
