# Cadrage — Real-Time Urban Mobility Intelligence

*Cadrage du 2026-12-04. Projet individuel EFREI, M2 DE2, cours « Intégration continue et
déploiement continu » (formateur : A. Diallo).*

## 1. Le but

Rendre, **au plus tard le dimanche 6 décembre 2026 au soir**, un projet qui couvre tout le cahier
des charges : une plateforme de suivi des véhicules Dott en libre-service à Paris, et la chaîne
CI/CD complète qui la teste, l'analyse, la publie et la déploie sur Kubernetes.

Liam doit pouvoir expliquer seul chaque choix au formateur. La documentation dit donc aussi, pour
chaque partie, ce qu'il faut savoir expliquer.

## 2. Pour qui

- **Le formateur**, qui lit le fork, rejoue les étapes avec la documentation et regarde la vidéo.
- **L'utilisateur fictif** de l'application : l'opérateur d'une flotte Dott à Paris, qui veut voir
  l'état des véhicules et repérer vite ceux dont la batterie est sous 20 %.

## 3. Les contraintes

| Contrainte | Ce qu'on en fait |
|---|---|
| Délai : dimanche 6/12 au soir | un découpage en jours, pas en semaines ; rien hors cahier des charges avant la remise |
| Budget : zéro euro | aucun VPS payant ; le formateur accepte un déploiement sur une VM locale |
| Machine : PC Windows 11 Famille, Ryzen 7 7730U, 15 Go de RAM | la « VM serveur » est l'Ubuntu de WSL2 ; Cassandra tourne avec une mémoire réduite |
| Outils déjà là | Docker Desktop, WSL2 (Ubuntu), Git, Python, Node |
| Comptes | Docker Hub (existant) ; Jenkins et SonarQube sont à monter soi-même, en conteneurs |
| Dépôt | fork public `Guylvain/efrei-real-time-urban-mobility-starter`, branche de travail `dev` |
| Secrets | aucun mot de passe, jeton ou `.env` réel dans le dépôt, les images ou les logs ; les identifiants vivent dans Jenkins et dans les Secrets Kubernetes, saisis par Liam |

## 4. Les choix techniques

| Domaine | Choix | Pourquoi |
|---|---|---|
| Langage | Python 3.12 partout | un seul langage, une seule chaîne de tests et de couverture |
| Collecte et ETL | Python + Pandas, à partir des clients du `starter/` | demandé par le sujet ; les clients gèrent déjà les erreurs HTTP |
| Données courantes | PostgreSQL | état actuel des véhicules (une ligne par véhicule), météo, historique agrégé par collecte |
| Historique | Cassandra, keyspace en RF = 3 | un snapshot par véhicule et par collecte, partitionné par jour |
| API | FastAPI | demandé ; documentation OpenAPI automatique ; `/api/health` |
| Dashboard | **Streamlit** + Plotly + PyDeck | tout en Python, plus rapide à écrire que React, équivalent dans la notation ; PyDeck pour la carte en relief 3D (densité de véhicules) |
| Conteneurs | Docker, une image par composant (ETL, API, dashboard), Docker Compose en local | |
| Registre | Docker Hub, tags `<version>` et `<commit court>` | traçabilité demandée |
| CI | Jenkins (conteneur Docker Desktop), `Jenkinsfile` à la racine | demandé |
| Qualité | SonarQube (conteneur), Quality Gate : couverture ≥ 80 %, duplication < 3 % | demandé |
| Cluster | K3s dans l'Ubuntu de WSL2 | Kubernetes léger, accepté par le formateur, gratuit |
| Cassandra dans le cluster | StatefulSet de 3 pods, service headless, un volume par pod | demandé ; RF = 3 sur 3 nœuds réels |
| Supervision | Prometheus + Grafana dans le cluster | demandé ; distincte du dashboard métier |

### Règles métier retenues

- **Batterie** : `current_fuel_percent` × 100 quand la valeur source est entre 0 et 1 ; les valeurs
  hors de [0, 100] après conversion sont écartées.
- **Autonomie** : `current_range_meters` / 1000, en km.
- **Disponible** : `not is_disabled and not is_reserved`. C'est une estimation, pas une garantie de
  disponibilité commerciale.
- **Niveaux** : critique < 20 % (rouge), faible de 20 à moins de 40 % (orange), correct ≥ 40 %
  (vert).
- **Nettoyage** : types forcés, doublons de `bike_id` retirés (le plus récent gardé), coordonnées
  hors de la zone de Paris écartées, dates `last_reported` converties en UTC.

### Le périmètre de couverture

La couverture de 80 % se mesure sur l'ETL, les règles métier et l'API. Le code d'affichage
Streamlit et les scripts d'exploitation en sont exclus, et l'exclusion est écrite dans la
configuration SonarQube (le sujet l'autorise si elle est expliquée).

## 5. Ce que veut dire « V1 utilisable »

La V1, c'est la remise. Tout le cahier des charges est couvert et vérifiable :

1. une modification poussée sur `dev` déclenche Jenkins ;
2. le pipeline lance les tests (couverture ≥ 80 %), l'analyse SonarQube et bloque si le Quality
   Gate échoue ;
3. il construit et publie les images sur Docker Hub, puis met à jour le déploiement K3s et vérifie
   les pods ;
4. le dashboard affiche les données réelles de Dott et de la météo, avec les KPI, les graphiques,
   la carte, les filtres et la date de dernière collecte ; il montre en un clic les véhicules sous
   20 % ;
5. Cassandra tourne sur 3 nœuds en RF = 3, et les 5 scénarios ONE / QUORUM / ALL sont exécutés et
   consignés ;
6. Prometheus collecte des métriques et Grafana les affiche ;
7. la documentation permet à un tiers de tout rejouer, rollback compris ;
8. la vidéo de 10 minutes est enregistrée.

## 6. Les versions

| Version | Date | Contenu |
|---|---|---|
| V0 | samedi 5/12, midi | l'app tourne de bout en bout sur le PC avec `docker compose` : collecte réelle, PostgreSQL + Cassandra, API, dashboard complet, tests ≥ 80 % |
| V1 | dimanche 6/12, soir | la remise : CI/CD Jenkins + SonarQube + Docker Hub, déploiement K3s, Cassandra RF = 3 et ses tests, supervision, documentation, vidéo |
| V2, V3 | — | rien de prévu ; les pistes d'après-remise restent des idées dans le Sprint board |

Le détail des tickets vit dans le Sprint board Notion du projet (préfixe `URBAN-`).

## 7. Organisation du dépôt et du travail

- Branche de travail : `dev` (demandée par le sujet). On n'y pousse jamais directement : chaque
  ticket passe par une branche `feature/<sujet>` et une pull request vers `dev`, fusionnée après
  validation de Liam.
- Les commits sont signés au nom de Liam.
- Arborescence visée :

```text
starter/         clients Dott et Open-Meteo du kit (réutilisés par l'ETL)
data_pipeline/   collecte, nettoyage, transformation, chargement
backend/         API FastAPI
frontend/        dashboard Streamlit
database/        schémas PostgreSQL (SQL) et Cassandra (CQL)
tests/           tests pytest
k8s/             manifests Kubernetes (app, PostgreSQL, Cassandra, monitoring)
monitoring/      configuration Prometheus et tableaux Grafana
jenkins/         image et lancement local de Jenkins et SonarQube
docs/            cadrage, architecture, exploitation, tests Cassandra
Jenkinsfile
docker-compose.yml
```
