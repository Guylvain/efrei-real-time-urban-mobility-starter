# Real-Time Urban Mobility Intelligence

Projet individuel EFREI — M2 DE2, cours « Intégration continue et déploiement continu ».

Une plateforme qui collecte l'état des véhicules Dott en libre-service à Paris et la météo
(Open-Meteo), les stocke dans PostgreSQL et Cassandra, les expose par une API FastAPI et les
affiche dans un tableau de bord Streamlit. Une chaîne Jenkins teste le code, l'analyse avec
SonarQube, publie les images sur Docker Hub et déploie la version validée sur un cluster
Kubernetes (K3s).

Ce dépôt est un fork du starter kit du cours
([Santoudllo/efrei-real-time-urban-mobility-starter](https://github.com/Santoudllo/efrei-real-time-urban-mobility-starter)).
Le cadrage du projet est dans [`docs/cadrage.md`](docs/cadrage.md). **Toute la documentation,
dans l'ordre de lecture, est dans [`docs/README.md`](docs/README.md).**

## Lancer l'application en local

Prérequis : Git et Docker Desktop (allumé).

```bash
git clone https://github.com/Guylvain/efrei-real-time-urban-mobility-starter.git
cd efrei-real-time-urban-mobility-starter
docker compose up -d --build
```

Le premier lancement prend quelques minutes (construction des images, démarrage de Cassandra).
Ensuite :

- tableau de bord : http://localhost:8501
- documentation de l'API : http://localhost:8000/docs

La première collecte arrive une à deux minutes après le démarrage, une fois Cassandra prête, puis
toutes les 5 minutes. Pour arrêter : `docker compose down` (ajouter `-v` efface aussi les données).

### Lancer les tests

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows ; sous Linux/macOS : source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

Le rapport de couverture est écrit dans `coverage.xml` (pour SonarQube) et `htmlcov/index.html`.

## Chaîne CI/CD et Kubernetes

Un commit sur `dev` est testé, analysé par SonarQube (Quality Gate), construit en images Docker
publiées sur Docker Hub, puis déployé sur le cluster K3s par Jenkins.

- installer la chaîne sur le poste : [`docs/installation-poste.md`](docs/installation-poste.md)
- le pipeline, le Quality Gate et les secrets : [`docs/ci-cd.md`](docs/ci-cd.md)
- le déploiement, la mise à jour et le retour arrière : [`docs/kubernetes.md`](docs/kubernetes.md)
- Cassandra en 3 nœuds, RF = 3, et les scénarios ONE / QUORUM / ALL :
  [`docs/cassandra.md`](docs/cassandra.md), [`docs/cassandra-scenarios.md`](docs/cassandra-scenarios.md)
- la supervision Prometheus et Grafana : [`docs/supervision.md`](docs/supervision.md)

Images publiées sur Docker Hub, un tag `<version>-<commit>` par build :
[urban-mobility-etl](https://hub.docker.com/r/liambatisse/urban-mobility-etl/tags),
[urban-mobility-api](https://hub.docker.com/r/liambatisse/urban-mobility-api/tags),
[urban-mobility-dashboard](https://hub.docker.com/r/liambatisse/urban-mobility-dashboard/tags).

| Dans le cluster | Adresse depuis Windows |
|---|---|
| Dashboard | `http://<IP Ubuntu>:30851` |
| API (documentation) | `http://<IP Ubuntu>:30800/docs` |
| Grafana (supervision) | `http://<IP Ubuntu>:30300` |
| Prometheus | `http://<IP Ubuntu>:30900` |

`<IP Ubuntu>` : `hostname -I` dans Ubuntu, le premier nombre.

## Organisation

| Dossier | Contenu |
|---|---|
| `starter/` | clients Dott GBFS et Open-Meteo du starter kit |
| `data_pipeline/` | collecte, nettoyage, transformation, chargement |
| `backend/` | API FastAPI |
| `frontend/` | dashboard Streamlit |
| `database/` | schémas PostgreSQL et Cassandra |
| `tests/` | tests automatisés |
| `k8s/` | manifests Kubernetes |
| `jenkins/` | image et lancement local de Jenkins et SonarQube |
| `scripts/` | installation de K3s, Secret, déploiement, retour arrière, Quality Gate |
| `monitoring/` | renvoi vers `k8s/monitoring/` (Prometheus, Grafana) |
| `docs/` | cadrage, données, architecture, exploitation |

Branche de travail : `dev`. Chaque changement passe par une branche `feature/…` et une pull request
vers `dev`.
