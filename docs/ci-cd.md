# La chaîne CI/CD

Un commit poussé sur `dev` part tout seul jusqu'au cluster : Jenkins le teste, SonarQube le juge,
Docker construit et publie les images, K3s les déploie, puis Jenkins vérifie que l'application
répond. Si une étape échoue, la suite ne s'exécute pas et la version en ligne reste la précédente.

Installation sur le poste : [`installation-poste.md`](installation-poste.md).

## 1. Le pipeline (`Jenkinsfile`)

| Étape | Ce qu'elle fait | Elle échoue si |
|---|---|---|
| Checkout | récupère le commit, calcule le tag `<version>-<commit court>` (ex. `1.0.0-a1b2c3d`), la version venant du fichier `VERSION` | — |
| Préparation | crée un environnement Python et installe `requirements-dev.txt` | une dépendance ne s'installe pas |
| Tests | lance `pytest` : tests, couverture (`coverage.xml`), rapport JUnit affiché dans Jenkins | un test échoue |
| Analyse SonarQube | envoie le code et la couverture à SonarQube, **attend le verdict du Quality Gate** | le Quality Gate est rouge |
| Build Docker | construit les trois images (ETL, API, dashboard) | une image ne se construit pas |
| Publication Docker Hub | les envoie sur Docker Hub avec le tag de la version | Docker Hub refuse |
| Déploiement K3s | applique les manifests `k8s/` avec ces images, attend que tout soit prêt | un pod ne démarre pas à temps |
| Vérification | appelle `/api/health` et la santé du dashboard à travers le cluster, liste les images en service | l'API ou le dashboard ne répond pas |

Jenkins tourne en local, sans adresse publique : GitHub ne peut pas le prévenir d'un push. Le
pipeline regarde donc la branche toutes les 2 minutes (`pollSCM`). Pour la démonstration,
*Build Now* lance le pipeline tout de suite.

## 2. Le Quality Gate

Défini par `scripts/sonar-quality-gate.sh` et appliqué à chaque analyse :

| Condition | Seuil | Mesuré au 2026-12-04 (build n° 7) |
|---|---|---|
| Couverture des tests | ≥ 80 % | 99 % (137 tests, tous verts) |
| Lignes dupliquées | ≤ 3 % | 0 % |
| Problèmes bloquants | 0 | 0 |
| Fiabilité (bugs) | note A | A (0 bug) |
| Sécurité (vulnérabilités) | note A | A (0 vulnérabilité) |

Le scanner est lancé avec `sonar.qualitygate.wait=true` : il attend le verdict et sort en erreur si
le gate est rouge, ce qui arrête le pipeline avant toute image. Chaque analyse porte la version
construite (`sonar.projectVersion`), visible dans l'onglet *Activity* de SonarQube.

Ce que mesure la couverture est décrit dans `sonar-project.properties` et `.coveragerc` (mêmes
exclusions, pour la même raison) : l'écran Streamlit `frontend/app.py` est vérifié par la recette ;
sa logique, dans `frontend/api_client.py`, est testée.

Le premier essai du gate a trouvé 7 « bugs » : le test `v != v` utilisé pour repérer une valeur
manquante (NaN). Il a été remplacé par `rules.is_nan()`, plus lisible, et le gate est passé au vert.

## 3. Les images

| Image sur Docker Hub | Rôle | Fichier |
|---|---|---|
| [`liambatisse/urban-mobility-etl`](https://hub.docker.com/r/liambatisse/urban-mobility-etl/tags) | collecte (CronJob) | `data_pipeline/Dockerfile` |
| [`liambatisse/urban-mobility-api`](https://hub.docker.com/r/liambatisse/urban-mobility-api/tags) | API FastAPI | `backend/Dockerfile` |
| [`liambatisse/urban-mobility-dashboard`](https://hub.docker.com/r/liambatisse/urban-mobility-dashboard/tags) | dashboard Streamlit | `frontend/Dockerfile` |

Le compte vient du credential Jenkins `dockerhub`. Quelqu'un qui rejoue le projet avec son propre
compte obtient `<son compte>/urban-mobility-*`.

Un tag par build : on sait toujours quel commit tourne, et revenir en arrière revient à redéployer
un tag précédent ([`kubernetes.md`](kubernetes.md) § 4).

## 4. Les secrets

| Secret | Où il vit | Qui le saisit |
|---|---|---|
| Jeton d'analyse SonarQube | credential Jenkins `sonar-token` | l'utilisateur, dans Jenkins |
| Identifiant et jeton Docker Hub | credential Jenkins `dockerhub` | l'utilisateur, dans Jenkins |
| Accès au cluster (kubeconfig) | credential Jenkins `kubeconfig-k3s` | l'utilisateur, dans Jenkins |
| Mot de passe PostgreSQL du cluster | Secret Kubernetes `urban-secrets` | l'utilisateur, via `scripts/creer-secret-k8s.sh` (saisie sans écho) |

Ce qui les garde hors du dépôt et des logs :

- aucun fichier versionné ne contient de valeur : `.env` et `jenkins/.env` sont ignorés par Git ;
- Jenkins remplace par `****` toute valeur liée par `withCredentials` qui apparaîtrait dans un log ;
- aucune commande ne passe un secret en argument visible : le jeton SonarQube passe par la variable
  `SONAR_TOKEN`, le jeton Docker Hub par l'entrée standard (`--password-stdin`) ;
- la connexion Docker Hub s'écrit dans un dossier propre au build (`DOCKER_CONFIG`), effacé juste
  après l'envoi ;
- les images ne contiennent aucun identifiant : la configuration arrive à l'exécution, par le
  ConfigMap et le Secret de Kubernetes.
