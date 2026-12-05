# Plan de la vidéo de démonstration (10 minutes)

Déroulé minuté de la vidéo individuelle demandée au § 7.2 du cahier des charges. Chaque séquence
couvre une puce du § 7.2, dans l'ordre. Pour chacune : **ce qu'on montre**, **la commande ou
l'écran**, **ce qu'on dit**. Le texte « ce qu'on dit » est un appui, pas un texte à lire mot à
mot.

Deux astuces pour tenir dans les 10 minutes avec une démonstration réelle :
- **le build Jenkins est lancé dès la première seconde**. Il dure environ 2 minutes et il est
  terminé quand on arrive à la séquence 4 ;
- **la panne Cassandra est lancée au début de la séquence 6**. Le nœud met environ une minute à
  être vu absent, et on l'explique pendant ce temps. On la retrouve dans Grafana à la séquence 7.

| # | Temps | Séquence (§ 7.2) | Durée |
|---|---|---|---|
| 1 | 0:00 – 0:50 | Projet et architecture | 0:50 |
| 2 | 0:50 – 2:50 | Dashboard métier, filtres, batterie < 20 % | 2:00 |
| 3 | 2:50 – 3:50 | Tests, couverture, Quality Gate SonarQube | 1:00 |
| 4 | 3:50 – 5:10 | Exécution Jenkins et publication Docker Hub | 1:20 |
| 5 | 5:10 – 6:10 | Application déployée sur le cluster Kubernetes | 1:00 |
| 6 | 6:10 – 8:40 | Cassandra : RF = 3 et tests ONE / QUORUM / ALL | 2:30 |
| 7 | 8:40 – 9:35 | Prometheus et Grafana | 0:55 |
| 8 | 9:35 – 10:00 | Conclusion | 0:25 |

## Avant d'enregistrer

**Le cluster et la chaîne** (dans Ubuntu) :

```bash
kubectl -n urban-mobility get pods                                  # tout Running, 1/1
kubectl -n urban-mobility exec cassandra-0 -- nodetool status urban_mobility   # 3 × UN
curl -s localhost:30800/api/health                                  # "status":"ok"
```

- Jenkins et SonarQube allumés (`docker compose` dans `jenkins/`), le dernier build vert.
- Une collecte de moins de 5 minutes : le dashboard affiche une « Dernière ingestion » récente.

**Les onglets du navigateur**, ouverts dans cet ordre, `<IP>` étant l'IP de l'Ubuntu (`hostname -I`) :

1. GitHub : `docs/architecture.md` du fork, branche `dev` (les schémas s'affichent)
2. Dashboard : `http://<IP>:30851`
3. SonarQube : `http://localhost:9000`, projet `urban-mobility`
4. Jenkins : `http://localhost:8080/job/urban-mobility/`
5. Docker Hub : `https://hub.docker.com/r/liambatisse/urban-mobility-api/tags`
6. API : `http://<IP>:30800/docs`
7. GitHub : `docs/cassandra-scenarios.md`
8. Grafana : `http://<IP>:30300`
9. Prometheus : `http://<IP>:30900/targets`

**Un terminal Ubuntu**, police agrandie, dans le dossier du dépôt.

**À ne pas montrer à l'écran** :
- la page *Credentials* de Jenkins ;
- un fichier `.env` ;
- un kubeconfig (`~/.kube/config`, `/etc/rancher/k3s/k3s.yaml`) ;
- la sortie d'un `kubectl get secret -o yaml`.

## 1. Projet et architecture (0:00 – 0:50)

| | |
|---|---|
| **On montre** | le lancement d'un build, puis le schéma d'architecture |
| **Écran** | 0:00 : onglet Jenkins, **Build Now**. Puis onglet GitHub `docs/architecture.md`, les deux schémas |
| **On dit** | « Je lance tout de suite un build Jenkins : on le retrouvera terminé dans trois minutes. Le projet suit en temps réel les quelque 5 000 vélos Dott de Paris. Toutes les 5 minutes, un CronJob Kubernetes collecte le flux GBFS de Dott et la météo d'Open-Meteo, nettoie les données avec Pandas et les écrit : l'état courant dans PostgreSQL, l'historique dans Cassandra, répliqué sur 3 nœuds. Une API FastAPI expose ces données à un dashboard Streamlit. Côté chaîne : chaque commit sur `dev` est testé par Jenkins, analysé par SonarQube, publié sur Docker Hub et déployé sur un cluster K3s. Prometheus et Grafana surveillent l'ensemble. » |

## 2. Dashboard métier, filtres, batterie < 20 % (0:50 – 2:50)

| | |
|---|---|
| **On montre** | les KPI, la date de dernière collecte, le bouton des véhicules critiques, les filtres, la carte, la fiche d'un véhicule, les graphiques |
| **Écran** | onglet Dashboard (`:30851`, servi par le cluster) |
| **Actions** | 1. survoler la rangée de KPI et le bandeau « Dernière ingestion » + météo<br>2. barre latérale : **Véhicules critiques (< 20 %)**. Les KPI, la carte et le tableau « Véhicules à recharger » ne gardent que les vélos sous 20 %<br>3. **Voir toute la flotte**, puis filtres « Autonomie (km) » et « Disponibilité »<br>4. carte : passer de « Points » à « Relief 3D »<br>5. cliquer un vélo : « Fiche du véhicule » et « Historique de la batterie » (lu dans Cassandra)<br>6. descendre aux graphiques : niveaux de batterie, distribution des autonomies, statuts, évolution dans le temps |
| **On dit** | « En haut, les indicateurs de la flotte : nombre de vélos, disponibles, batterie et autonomie moyennes, et les critiques sous 20 %. Le bandeau donne l'heure de la dernière collecte et la météo à Paris. Le besoin principal de l'opérateur, c'est de retrouver les vélos à recharger : un clic sur "Véhicules critiques", et tout le tableau de bord se restreint aux batteries sous 20 %, avec la liste à recharger. On peut aussi filtrer par autonomie, disponibilité, type. La carte montre chaque vélo, ou la densité en relief 3D. Au clic, la fiche du véhicule et l'historique de sa batterie : celui-là vient de Cassandra. Le dashboard ne touche jamais les bases : il ne parle qu'à l'API. Et "disponible" est une estimation, définie comme ni désactivé ni réservé. » |

## 3. Tests, couverture, Quality Gate SonarQube (2:50 – 3:50)

| | |
|---|---|
| **On montre** | le Quality Gate « Passed », la couverture, les conditions du gate |
| **Écran** | onglet SonarQube : la page du projet (Passed, Coverage 99 %, Duplications 0 %), puis *Project Settings → Quality Gate* ou la liste des conditions |
| **On dit** | « 137 tests pytest couvrent l'ETL, les règles métier, le stockage et l'API : 99 % de couverture. Les bases sont simulées pour que les tests tournent en quelques secondes, sans Docker. SonarQube analyse le code à chaque build, avec un Quality Gate : couverture d'au moins 80 %, duplication sous 3 %, aucun problème bloquant, fiabilité et sécurité notées A. Le pipeline attend son verdict : s'il est rouge, rien n'est construit ni déployé. Seul l'écran Streamlit est exclu de la couverture, comme le sujet l'autorise : sa logique est dans un module testé. » |

## 4. Exécution Jenkins et publication Docker Hub (3:50 – 5:10)

| | |
|---|---|
| **On montre** | le build lancé à 0:00, vert, étape par étape ; le tag publié sur Docker Hub |
| **Écran** | onglet Jenkins : **Stage View** du build, puis la console du stage *Publication Docker Hub* (la ligne `docker push …:1.0.0-<commit>`), puis l'onglet Docker Hub |
| **On dit** | « Voilà le build lancé au début. Les étapes : checkout et calcul du tag, préparation, tests, analyse SonarQube avec le Quality Gate, construction des trois images, publication sur Docker Hub, déploiement sur K3s, puis vérification de l'API et du dashboard dans le cluster. Chaque image porte le tag version-commit, ici `1.0.0-<commit>` : on sait toujours quel commit tourne, et revenir en arrière, c'est redéployer un tag précédent. Jenkins tourne en local, sans adresse publique : il scrute `dev` toutes les 2 minutes au lieu d'un webhook. Les secrets, jeton SonarQube, Docker Hub et kubeconfig, sont des credentials Jenkins, masqués dans les logs. » |

## 5. Application déployée sur le cluster Kubernetes (5:10 – 6:10)

| | |
|---|---|
| **On montre** | les pods, l'image en service, l'historique des versions, l'API dans le cluster |
| **Commandes** | `kubectl -n urban-mobility get pods -o wide`<br>`kubectl -n urban-mobility get deploy -o wide`<br>`kubectl -n urban-mobility rollout history deployment/api`<br>puis l'onglet API `:30800/docs`, `GET /api/health` → *Try it out* |
| **On dit** | « Le cluster est un K3s dans l'Ubuntu de WSL, la VM serveur acceptée pour le projet. Dans le namespace `urban-mobility` : PostgreSQL et Cassandra en StatefulSet, pour garder leur nom et leur disque ; l'API en 2 répliques et le dashboard en Deployment, sans état ; la collecte en CronJob. Les images sont bien celles du build qu'on vient de voir. Chaque déploiement crée une révision : la mise à jour est progressive, sans coupure, et `scripts/rollback-k8s.sh` revient à la précédente en une trentaine de secondes. Le health check vérifie les deux bases ; s'il échoue, le pod sort du trafic. » |

## 6. Cassandra : RF = 3 et tests ONE / QUORUM / ALL (6:10 – 8:40)

| | |
|---|---|
| **On montre** | 3 nœuds et leurs volumes, RF = 3, une vraie panne en direct, puis le tableau des 5 scénarios |
| **Commandes** | 6:10 : `kubectl -n urban-mobility get statefulset cassandra` et `kubectl -n urban-mobility get pvc`<br>`kubectl -n urban-mobility exec cassandra-0 -- nodetool status urban_mobility` (3 × UN, 100 %)<br>6:40 : **`kubectl -n urban-mobility scale statefulset/cassandra --replicas=2`**<br>~7:40 : `nodetool status` (un nœud DN), puis :<br>`kubectl -n urban-mobility exec cassandra-0 -- cqlsh -e "CONSISTENCY QUORUM; SELECT bike_id, ingested_at, battery_pct FROM urban_mobility.vehicle_snapshots LIMIT 3;"` → réussi<br>la même avec `CONSISTENCY ALL` → `Cannot achieve consistency level ALL`<br>8:10 : onglet `docs/cassandra-scenarios.md`, tableau de synthèse |
| **On dit** (pendant que le nœud s'arrête) | « Cassandra tourne en StatefulSet de 3 nœuds, chacun avec son volume persistant. Le keyspace est en `SimpleStrategy` avec un facteur de réplication de 3 : chaque ligne a trois copies, une par nœud, d'où les 100 % dans `nodetool status`. Il ne faut pas confondre ce RF avec le niveau de cohérence, choisi à chaque requête : ONE attend une réponse, QUORUM deux, ALL les trois. J'arrête un nœud. » |
| **On dit** (après les deux requêtes) | « Avec un nœud absent, QUORUM passe et ALL est refusé tout de suite. La règle : une requête passe si au moins CL réplicas sont vivants. J'ai joué les 5 scénarios, consignés ici. Avec deux nœuds absents, seul ONE passe. Le scénario 5 montre la fraîcheur : une écriture en ONE, puis une lecture en QUORUM sur les deux copies en retard, renvoie l'ancienne valeur, car 1 + 2 n'est pas supérieur à 3. Une lecture est toujours à jour seulement si CL écriture + CL lecture > RF. Au retour du nœud, Cassandra rattrape seule : hinted handoff, read repair, et `nodetool repair` pour le reste. » |

Laisser le nœud arrêté : on le retrouve dans Grafana à la séquence suivante.

## 7. Prometheus et Grafana (8:40 – 9:35)

| | |
|---|---|
| **On montre** | les cibles Prometheus UP ; le tableau Grafana, avec la panne Cassandra visible |
| **Écran** | onglet Prometheus *Targets* (api ×2, kube-state-metrics, prometheus : UP), puis onglet Grafana, tableau « Urban Mobility · supervision » |
| **Commande** | à la fin : `kubectl -n urban-mobility scale statefulset/cassandra --replicas=3` |
| **On dit** | « La supervision est distincte du dashboard métier : elle dit si l'application va bien. Prometheus découvre seul les pods de l'API et lit leurs métriques, et kube-state-metrics lui donne l'état des objets Kubernetes. Grafana affiche les signaux essentiels : pods prêts, requêtes par seconde, latence p95, taux d'erreurs, âge de la dernière collecte, bases joignables. Et on voit la panne de tout à l'heure : "Cassandra : nœuds prêts" est passé à 2, en orange, car QUORUM tient encore. Je remets le troisième nœud : il revient avec son volume et rattrape ce qu'il a manqué. » |

## 8. Conclusion (9:35 – 10:00)

| | |
|---|---|
| **Écran** | retour sur l'onglet GitHub (README) |
| **On dit** | « En résumé : du commit à l'application déployée, testée à 99 %, analysée, publiée sur Docker Hub et déployée sur Kubernetes, avec une base Cassandra répliquée sur 3 nœuds et des tests de cohérence réellement exécutés, et une supervision Prometheus et Grafana. Toute la procédure, le rollback compris, est dans la documentation du dépôt. Merci. » |

## Si quelque chose déraille

| Problème | Que faire |
|---|---|
| Le build n'est pas fini en séquence 4 | montrer le build précédent (vert) et revenir au nouveau en séquence 5 |
| Le nœud Cassandra n'apparaît pas encore DN à 7:40 | relancer `nodetool status` après 15 secondes ; au pire, lancer la requête ALL : elle échoue dès que le nœud est vu absent |
| Le dashboard affiche « pas encore relevée » | une collecte vient d'échouer ou va passer : actualiser après la prochaine (toutes les 5 minutes) |
| Le troisième nœud ne revient pas après l'enregistrement | `kubectl -n urban-mobility get pods -l app=cassandra -w` : il met 2 à 3 minutes |
