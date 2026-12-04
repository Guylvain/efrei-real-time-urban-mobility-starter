# Supervision : Prometheus et Grafana

La supervision dit **si l'application va bien** (API, bases, collecte, pods). Elle est distincte
du dashboard métier Streamlit, qui montre les véhicules.

Les manifests sont dans [`k8s/monitoring/`](../k8s/monitoring/) et le pipeline les déploie avec
le reste de l'application.

| Composant | Rôle | Accès depuis Windows |
|---|---|---|
| Prometheus | interroge les métriques toutes les 15 s, les garde 2 jours | `http://<IP Ubuntu>:30900` |
| kube-state-metrics | traduit l'état des objets Kubernetes en métriques (pod prêt, réplicas, CronJob) | interne |
| Grafana | affiche le tableau « Urban Mobility · supervision » | `http://<IP Ubuntu>:30300` |

`<IP Ubuntu>` : `hostname -I` dans Ubuntu, le premier nombre (par exemple `172.27.154.45`).

## 1. Ce qui est collecté

| Source | Métriques | D'où |
|---|---|---|
| API FastAPI (`/metrics`, les 2 pods) | `http_requests_total` (méthode, route, code), `http_request_duration_seconds` (histogramme), `urban_last_ingestion_timestamp_seconds`, `urban_database_up`, `urban_vehicles` | `backend/app/main.py` |
| kube-state-metrics | `kube_pod_status_ready`, `kube_deployment_status_replicas_available`, `kube_statefulset_status_replicas_ready`, `kube_cronjob_status_last_successful_time`, `kube_job_status_failed` | état du cluster |

Prometheus trouve les pods de l'API tout seul (découverte Kubernetes, `k8s/monitoring/prometheus.yml`).
Ses droits sont en lecture seule et limités au namespace `urban-mobility` (`k8s/monitoring/rbac.yaml`).

## 2. Lire le tableau Grafana

Ouvrir `http://<IP Ubuntu>:30300` : le tableau s'affiche directement, sans compte (rôle Viewer).
Il est versionné dans [`k8s/monitoring/grafana/urban-mobility.json`](../k8s/monitoring/grafana/urban-mobility.json)
et rechargé à chaque démarrage de Grafana. Rafraîchissement toutes les 30 s.

| Panneau | Question | Vert | Alerte |
|---|---|---|---|
| API : pods prêts | l'API répond-elle ? | 2 | 1 (orange), 0 (rouge) |
| Requêtes / s | combien de trafic ? | — | — |
| Latence p95 | l'API est-elle rapide ? | < 0,5 s | > 1 s |
| Taux d'erreurs 5xx | l'API plante-t-elle ? | < 1 % | > 5 % |
| Dernière collecte il y a | les données sont-elles fraîches ? | < 10 min | > 15 min |
| Cassandra : nœuds prêts | le cluster Cassandra est-il complet ? | 3 | 2 (orange : QUORUM tient encore), 1 ou 0 (rouge) |
| Requêtes / s par route, Latence p50/p95, Réponses en erreur par code | détail dans le temps | | |
| Bases vues par l'API | PostgreSQL et Cassandra joignables (1) ou non (0) | 1 | 0 |
| État des pods | chaque pod, prêt (OUI) ou non (NON) | OUI | NON |
| Réplicas disponibles | réplicas prêts par Deployment et StatefulSet | | une courbe qui baisse |
| Collecte : dernier succès, jobs en échec | le CronJob `etl` tourne-t-il ? | < 10 min, 0 | > 15 min, ≥ 1 |

**Voir une panne** : arrêter un nœud Cassandra
(`kubectl -n urban-mobility scale statefulset/cassandra --replicas=2`). En moins d'une minute,
« Cassandra : nœuds prêts » passe à 2 (orange), `cassandra-2` disparaît de « État des pods » et la
courbe du StatefulSet baisse. Remettre `--replicas=3` : tout repasse au vert en 2 à 3 minutes.
De même, `kubectl -n urban-mobility delete pod -l app=api` fait passer brièvement « API : pods
prêts » sous 2.

## 3. Prometheus directement

`http://<IP Ubuntu>:30900` :
- *Status → Targets* : les cibles `api` (2 pods), `kube-state-metrics` et `prometheus` doivent
  être `UP` ;
- l'onglet *Graph* accepte les requêtes des panneaux, par exemple
  `sum(rate(http_requests_total{job="api"}[5m]))`.

## 4. Compte admin de Grafana (facultatif)

Pour modifier des tableaux dans Grafana, il faut le compte `admin`. Son mot de passe se crée dans
Ubuntu, tapé sans écho, et va dans le Secret `grafana-admin` (jamais dans le dépôt) :

```bash
bash scripts/creer-secret-grafana.sh
```

Une modification faite dans l'interface n'est pas gardée au redémarrage : la référence reste le
fichier JSON du dépôt. Pour la garder, exporter le tableau (*Share → Export*) et remplacer ce fichier.
