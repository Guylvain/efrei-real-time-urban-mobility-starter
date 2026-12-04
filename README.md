# Real-Time Urban Mobility Intelligence

Projet individuel EFREI — M2 DE2, cours « Intégration continue et déploiement continu ».

Une plateforme qui collecte l'état des véhicules Dott en libre-service à Paris et la météo
(Open-Meteo), les stocke dans PostgreSQL et Cassandra, les expose par une API FastAPI et les
affiche dans un tableau de bord Streamlit. Une chaîne Jenkins teste le code, l'analyse avec
SonarQube, publie les images sur Docker Hub et déploie la version validée sur un cluster
Kubernetes (K3s).

Ce dépôt est un fork du starter kit du cours
([Santoudllo/efrei-real-time-urban-mobility-starter](https://github.com/Santoudllo/efrei-real-time-urban-mobility-starter)).
Le cadrage du projet est dans [`docs/cadrage.md`](docs/cadrage.md).

## Lancer l'application en local

Prérequis : Git et Docker Desktop (allumé).

```bash
git clone https://github.com/Guylvain/efrei-real-time-urban-mobility-starter.git
cd efrei-real-time-urban-mobility-starter
docker compose up -d --build
```

Puis ouvrir le tableau de bord sur http://localhost:8501 et la documentation de l'API sur
http://localhost:8000/docs.

> État au 2026-12-04 : l'application est en cours de construction. La commande ci-dessus marche à
> partir de la V0 (samedi 5/12). D'ici là, seul le programme de démonstration du starter kit tourne :
> `pip install -r requirements.txt` puis `python -m starter.main`.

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
| `monitoring/` | Prometheus et Grafana |
| `docs/` | cadrage, architecture, exploitation |

Branche de travail : `dev`. Chaque changement passe par une branche `feature/…` et une pull request
vers `dev`.
