# Documentation du projet

Pour rejouer tout le projet, lire dans cet ordre :

| # | Page | Ce qu'on y trouve |
|---|---|---|
| 1 | [cadrage.md](cadrage.md) | le but, les contraintes, **les choix techniques et pourquoi**, les règles métier |
| 2 | [architecture.md](architecture.md) | les flux de données réellement en place, les composants, l'API, **les variables d'environnement**, les ports |
| 3 | [donnees.md](donnees.md) | les sources, la collecte, le nettoyage, le stockage PostgreSQL et Cassandra |
| 4 | [installation-poste.md](installation-poste.md) | installer le poste : WSL, Docker Desktop, K3s, Jenkins, SonarQube, credentials |
| 5 | [ci-cd.md](ci-cd.md) | les étapes du pipeline Jenkins, le Quality Gate, les images Docker Hub, les secrets |
| 6 | [kubernetes.md](kubernetes.md) | les manifests, le déploiement, la mise à jour et **le retour arrière** |
| 7 | [cassandra.md](cassandra.md) | le keyspace, RF = 3, la topologie à 3 nœuds, RF et niveau de cohérence |
| 8 | [cassandra-scenarios.md](cassandra-scenarios.md) | **les 5 scénarios ONE / QUORUM / ALL exécutés et interprétés** ([sorties brutes](resultats/)) |
| 9 | [supervision.md](supervision.md) | accéder à Prometheus et Grafana, lire le tableau de supervision |
| 10 | [a-savoir-expliquer.md](a-savoir-expliquer.md) | les questions qu'on peut poser sur le projet, et les réponses |
| 11 | [video.md](video.md) | le plan minuté de la vidéo de 10 minutes |

Le lancement en local (`docker compose`) et les tests sont dans le [README](../README.md) à la
racine.

## Ce qui est en place

| Exigence | Où le voir |
|---|---|
| Collecte réelle Dott et Open-Meteo, toutes les 5 minutes | [donnees.md](donnees.md), CronJob `etl` |
| Stockage PostgreSQL (état courant) et Cassandra (historique) | [donnees.md](donnees.md) § 4 |
| API FastAPI documentée | `/docs` sur l'API, [architecture.md](architecture.md) § 4 |
| Dashboard Streamlit : KPI, graphiques, carte, filtres, véhicules sous 20 % | `:8501` en local, `:30851` dans K3s |
| Tests et couverture ≥ 80 % (mesurée : 99 %) | `pytest`, [ci-cd.md](ci-cd.md) § 2 |
| Pipeline Jenkins : tests, SonarQube et Quality Gate, Docker Hub, déploiement K3s, vérification | [ci-cd.md](ci-cd.md) |
| Déploiement Kubernetes et retour arrière | [kubernetes.md](kubernetes.md) |
| Cassandra en 3 nœuds, RF = 3, 5 scénarios de cohérence | [cassandra.md](cassandra.md), [cassandra-scenarios.md](cassandra-scenarios.md) |
| Supervision Prometheus et Grafana | [supervision.md](supervision.md) |

## Le choix du dashboard

Le sujet autorisait deux options : Python (Streamlit, Plotly, Folium ou PyDeck) ou JavaScript
(React, Recharts, React Leaflet). Le projet a pris **Streamlit**. Les raisons sont dans
[cadrage.md](cadrage.md) § 4.

`architecture.png` est le schéma conceptuel fourni avec le starter. Le schéma de ce qui tourne
réellement est dans [architecture.md](architecture.md).
