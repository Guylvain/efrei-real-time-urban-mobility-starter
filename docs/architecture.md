# Architecture et flux de données

Ce que fait réellement la plateforme, de la source de données jusqu'au cluster. Les choix
techniques et leurs raisons sont dans [cadrage.md](cadrage.md) § 4.

## 1. Vue d'ensemble

```mermaid
flowchart LR
  subgraph Sources
    GBFS[Dott GBFS Paris<br/>free_bike_status]
    OM[Open-Meteo<br/>météo courante]
  end

  subgraph K3s["Cluster K3s · namespace urban-mobility"]
    ETL[CronJob etl<br/>toutes les 5 min]
    PG[(PostgreSQL<br/>état courant)]
    CASS[(Cassandra · 3 nœuds<br/>RF = 3, historique)]
    API[API FastAPI<br/>2 pods · :30800]
    DASH[Dashboard Streamlit<br/>:30851]
    PROM[Prometheus<br/>:30900]
    KSM[kube-state-metrics]
    GRAF[Grafana<br/>:30300]
  end

  GBFS --> ETL
  OM --> ETL
  ETL -->|vehicles_current<br/>ingestion_runs| PG
  ETL -->|vehicle_snapshots| CASS
  PG --> API
  CASS -->|historique d'un véhicule| API
  API -->|JSON| DASH
  API -->|/metrics| PROM
  KSM --> PROM
  PROM --> GRAF
```

```mermaid
flowchart LR
  DEV[git push<br/>branche dev] --> GH[GitHub<br/>fork]
  GH -->|scrutation<br/>toutes les 2 min| J[Jenkins]
  J -->|tests + couverture| J
  J -->|analyse| SQ[SonarQube<br/>Quality Gate]
  SQ -->|vert| J
  J -->|3 images<br/>tag version-commit| DH[Docker Hub]
  J -->|kubectl apply| K[K3s]
  DH -->|pull| K
```

`docs/architecture.png` est le schéma conceptuel fourni avec le starter. Les deux schémas
ci-dessus montrent ce qui est réellement en place.

## 2. Les composants

| Composant | Code | Image Docker | Dans le cluster |
|---|---|---|---|
| Collecte et ETL | [`data_pipeline/`](../data_pipeline/), clients HTTP de [`starter/`](../starter/) | `urban-mobility-etl` | CronJob `etl`, une collecte (`--once`) toutes les 5 minutes |
| API | [`backend/app/`](../backend/app/) | `urban-mobility-api` | Deployment `api`, 2 pods, NodePort 30800 |
| Dashboard | [`frontend/`](../frontend/) | `urban-mobility-dashboard` | Deployment `dashboard`, NodePort 30851 |
| PostgreSQL 16 | schéma [`database/postgres/`](../database/postgres/) | image officielle | StatefulSet `postgres`, 1 pod, volume 2 Gi |
| Cassandra 4.1 | schéma [`database/cassandra/`](../database/cassandra/) | image officielle | StatefulSet `cassandra`, 3 pods, un volume de 2 Gi chacun |
| Supervision | [`k8s/monitoring/`](../k8s/monitoring/) | images officielles | Prometheus, kube-state-metrics, Grafana |
| CI | [`Jenkinsfile`](../Jenkinsfile), [`jenkins/`](../jenkins/) | Jenkins et SonarQube en conteneurs sur Docker Desktop | hors cluster |

## 3. Le parcours d'une donnée

1. **Collecte**, toutes les 5 minutes :
   - le CronJob lance `python -m data_pipeline.run --once` ;
   - l'ETL lit le flux Dott (environ 5 000 vélos) et la météo de Paris.
2. **Nettoyage** :
   - types forcés, doublons retirés, coordonnées hors de Paris écartées ;
   - batterie en %, autonomie en km, dates en UTC ;
   - statut « disponible » et niveau de batterie calculés.

   Le détail est dans [donnees.md](donnees.md) § 3.
3. **Chargement**, dans cet ordre :
   - PostgreSQL : `vehicles_current` est remplacée en une transaction ;
   - Cassandra : un snapshot par véhicule dans `vehicle_snapshots` ;
   - PostgreSQL : une ligne `ingestion_runs` avec le statut `ok`, `partiel` ou `erreur`.
4. **Lecture** :
   - l'API calcule les KPI, les filtres et les répartitions sur PostgreSQL ;
   - elle lit l'historique d'un véhicule dans Cassandra ;
   - elle expose tout en JSON, documenté sur `/docs`.
5. **Affichage** :
   - le dashboard Streamlit appelle l'API et n'accède jamais aux bases directement ;
   - il affiche les KPI, les graphiques, la carte, les filtres, les véhicules sous 20 % et la
     date de dernière collecte.
6. **Supervision** :
   - Prometheus lit `/metrics` sur les 2 pods de l'API, et l'état des objets Kubernetes via
     kube-state-metrics ;
   - Grafana affiche le résultat.

## 4. L'API

| Route | Rôle | Lit |
|---|---|---|
| `GET /api/health` | état de l'API et des 2 bases ; 503 si PostgreSQL est perdu (readiness) | PostgreSQL, Cassandra |
| `GET /api/kpis` | total, disponibles, batterie moyenne, autonomie moyenne, sous 20 %, désactivés, réservés | PostgreSQL |
| `GET /api/vehicles` | véhicules filtrés (type, statut, batterie, autonomie), pour la carte et la liste | PostgreSQL |
| `GET /api/vehicles/{id}` | fiche d'un véhicule | PostgreSQL |
| `GET /api/vehicles/{id}/history` | dernières remontées d'un véhicule | Cassandra |
| `GET /api/vehicle-types` | types présents (pour les filtres) | PostgreSQL |
| `GET /api/stats/battery-levels`, `/statuses`, `/range-distribution` | répartitions pour les graphiques | PostgreSQL |
| `GET /api/stats/history` | évolution par collecte (moyennes, disponibles, météo) | PostgreSQL |
| `GET /api/ingestion/last` | dernière collecte et son statut | PostgreSQL |
| `GET /metrics` | métriques Prometheus (hors documentation OpenAPI) | — |

## 5. Les variables d'environnement

Aucune variable n'a de valeur secrète par défaut dans le code
([`data_pipeline/config.py`](../data_pipeline/config.py)).

| Variable | Lue par | Défaut dans le code | En local (`docker-compose.yml`) | Dans K3s |
|---|---|---|---|---|
| `DATABASE_URL` | ETL, API | `sqlite:///./urban_mobility.db` (tests) | `postgresql+psycopg://urban:…@postgres:5432/urban_mobility` | assemblée dans le pod à partir du ConfigMap et du Secret |
| `CASSANDRA_HOSTS` | ETL, API | vide (Cassandra désactivée) | `cassandra` | `cassandra` (ConfigMap) |
| `CASSANDRA_PORT` | ETL, API | `9042` | — | — |
| `CASSANDRA_KEYSPACE` | ETL, API | `urban_mobility` | `urban_mobility` | `urban_mobility` |
| `CASSANDRA_REPLICATION_FACTOR` | ETL | `1` | `1` (un seul nœud) | `3` |
| `CASSANDRA_USERNAME`, `CASSANDRA_PASSWORD` | ETL, API | aucun (pas d'authentification) | — | — |
| `COLLECT_INTERVAL_SECONDS` | ETL (mode boucle) | `300` | `300` | — (le CronJob fixe le rythme) |
| `WEATHER_LATITUDE`, `WEATHER_LONGITUDE` | ETL | Paris (48.8566, 2.3522) | idem | idem (ConfigMap) |
| `API_URL` | dashboard | `http://localhost:8000` | `http://api:8000` | `http://api:8000` |
| `POSTGRES_PASSWORD` | PostgreSQL, et `DATABASE_URL` | — | `.env`, sinon `urban_local_dev` (valeur de développement) | Secret `urban-secrets`, créé par `scripts/creer-secret-k8s.sh` |
| `DOCKERHUB_USER`, `IMAGE_TAG` | `docker-compose.yml` (noms d'images) | `local`, `dev` | `.env` | — (Jenkins fournit le tag) |

Pour changer une valeur en local : copier `.env.example` en `.env`, qui est ignoré par Git. Dans
K3s, les réglages non sensibles sont dans [`k8s/configmap.yaml`](../k8s/configmap.yaml).

## 6. Les ports

| Service | En local | Dans K3s, depuis Windows |
|---|---|---|
| Dashboard | http://localhost:8501 | `http://<IP Ubuntu>:30851` |
| API et sa doc | http://localhost:8000/docs | `http://<IP Ubuntu>:30800/docs` |
| Prometheus | — | `http://<IP Ubuntu>:30900` |
| Grafana | — | `http://<IP Ubuntu>:30300` |
| Jenkins | http://localhost:8080 | — |
| SonarQube | http://localhost:9000 | — |

`<IP Ubuntu>` : `hostname -I` dans Ubuntu, le premier nombre (sur le poste de test, `172.27.154.45`).
