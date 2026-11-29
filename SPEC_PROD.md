# SPEC PROD : mise en production d'AI Nutrition Coach

SPEC.md et SPEC_V2.md restent valables. Cette spec ne change **aucune
fonctionnalité** : elle décrit comment tester, empaqueter, déployer et surveiller
l'application existante. Objectif principal : **apprendre** la mise en production.

## Objectif
Une version en ligne de l'app Streamlit, accessible à quelques personnes choisies,
construite et testée automatiquement, sans secret dans le code et avec un coût
OpenAI plafonné.

## Contexte et limites assumées
- Les données nutritionnelles sont **provisoires** (`data/foods_provisional.csv`)
  tant que Ciqual n'est pas intégré. La version en ligne l'affiche clairement.
- Usage personnel / démonstration : pas de comptes utilisateurs, pas de base
  de données, pas de haute disponibilité.
- Toujours pas de FastAPI : l'app reste Streamlit, dans **un seul conteneur**
  (un seul processus : l'interface importe `app/` directement).
  La séparation front / API en deux conteneurs est prévue pour une V3 architecture.

## Branches et versions
- `dev` : travail en cours. `main` : ce qui est déployé.
- On passe de `dev` à `main` par une **pull request** sur GitHub, fusionnée seulement
  si la CI est verte.
- Chaque mise en production reçoit un tag Git (`v1.0.0`, `v1.1.0`…).
  Version de départ : `v1.0.0` = V1 + V2 + V2.1.

## Étapes
| # | Étape | Livrable | Terminé quand |
|---|---|---|---|
| 0 | Spec + fusion `dev` → `main` | ce fichier, PR fusionnée, tag `v1.0.0` | `main` contient tout le travail |
| 1 | CI | `.github/workflows/ci.yml` | chaque push et PR lance ruff + pytest, ✅ visible sur GitHub |
| 2 | Préparation | dépendances figées, config par variables d'environnement, logs | l'app démarre avec seulement des variables d'environnement, sans `.env` |
| 3 | Docker | `Dockerfile`, `.dockerignore` | `docker run` lance l'app en local sur le port 8501 |
| 4 | Déploiement | app en ligne | URL accessible, protégée par mot de passe, budget OpenAI plafonné |
| 5 | Suivi | logs structurés | on peut lire, par demande : appels LLM, tokens, durée, erreurs |

## Exigences

### 1. Intégration continue (CI)
- GitHub Actions, déclenché sur push (`dev`, `main`) et pull request vers `main`.
- Même version de Python qu'en local, dépendances installées depuis le fichier figé.
- Étapes : lint (`ruff check`), puis `pytest`.
- **Aucun appel OpenAI en CI** : les tests utilisent déjà le faux LLM.
  Aucune clé API n'est donnée à la CI.

### 2. Préparation
- Dépendances : `requirements.txt` garde les plages, `requirements.lock`
  fige les versions exactes (installées en CI et dans Docker).
- Configuration uniquement par variables d'environnement :
  `OPENAI_API_KEY` (obligatoire), `OPENAI_MODEL` (optionnel), `APP_PASSWORD`,
  `LOG_LEVEL` (défaut `INFO`). `.env` reste un confort pour le développement local.
- Clé absente au démarrage : message clair en français, pas de trace Python.
- Avertissement « valeurs nutritionnelles approximatives » visible dans l'interface.

### 3. Docker
- Image basée sur une image Python officielle « slim », même version qu'en local.
- L'image ne contient ni `.env`, ni `.venv`, ni les tests, ni `.git` (`.dockerignore`).
- Le conteneur ne tourne pas en root.
- Les secrets sont passés au lancement (`-e` / `--env-file`), jamais copiés dans l'image.

### 4. Déploiement
- Hébergeur choisi à cette étape (comparatif à présenter) ; il doit accepter
  une image Docker et des secrets en variables d'environnement.
- Déploiement depuis `main` uniquement.
- **Accès protégé** : mot de passe (`APP_PASSWORD`) demandé avant tout appel LLM.
- **Coût plafonné** : clé API dédiée à la prod, dans un projet OpenAI avec une limite
  de budget mensuelle (≤ 10 €, voir SPEC.md). La limite par demande existe déjà
  (`MAX_LLM_CALLS`).
- HTTPS fourni par l'hébergeur.

### 5. Suivi
- Une ligne de log par demande : identifiant de demande, nombre d'appels LLM, tokens
  consommés, durée, statut (succès / erreur). Jamais la clé API ni le mot de passe.
- Les logs sont lisibles dans la console de l'hébergeur.

## Règles inchangées
Le LLM propose, Python calcule. Logique métier dans `app/`. Aucun secret dans le
code ni dans Git. Une étape à la fois, un commit par étape.

## Hors périmètre
Comptes utilisateurs, base de données, nom de domaine perso, montée en charge,
déploiement automatique à chaque push (CD), monitoring avancé (alertes, tableaux de bord).
Ces points pourront venir après une première mise en ligne réussie.

## Tests minimum
- CI verte sur `dev` et sur la PR vers `main`.
- Configuration : clé absente → message clair ; `LOG_LEVEL` pris en compte.
- Mot de passe : sans le bon mot de passe, aucun appel LLM (test avec le faux LLM).
- Docker : l'image se construit et l'app répond en local.
- Prod : une génération réelle réussie sur l'URL publique, visible dans les logs.
