# Le déploiement Kubernetes (K3s)

Le cluster est un K3s à un nœud dans l'Ubuntu de WSL2, la « VM serveur » acceptée par le formateur.
Tous les objets de l'application vivent dans le namespace `urban-mobility`.

## 1. Ce qui tourne

| Objet | Type | Rôle | Accès |
|---|---|---|---|
| `postgres` | StatefulSet (1) + Service | état courant et historique agrégé | interne, `postgres:5432` |
| `cassandra` | StatefulSet (3 nœuds) + Service headless | snapshots historiques, RF = 3 | interne, `cassandra:9042` |
| `api` | Deployment (2 répliques) + Service NodePort | API FastAPI | `http://<IP Ubuntu>:30800/docs` |
| `dashboard` | Deployment (1) + Service NodePort | dashboard Streamlit | `http://<IP Ubuntu>:30851` |
| `etl` | CronJob, toutes les 5 minutes | une collecte (`--once`) puis s'arrête | — |
| `prometheus`, `kube-state-metrics`, `grafana` | Deployments + Services | supervision ([supervision.md](supervision.md)) | Prometheus `:30900`, Grafana `:30300` |
| `urban-config` | ConfigMap | réglages non sensibles | — |
| `urban-secrets` | Secret (hors Git) | mot de passe PostgreSQL | — |

Cassandra tourne sur 3 nœuds avec un keyspace en RF = 3 : voir [cassandra.md](cassandra.md).

Les fichiers sont dans [`k8s/`](../k8s/), assemblés par `k8s/kustomization.yaml`.

## 2. Les choix

- **StatefulSet pour les bases** : chaque pod garde son nom (`postgres-0`, `cassandra-0`) et son
  volume (`volumeClaimTemplates`, StorageClass `local-path` de K3s). Un redémarrage retrouve les
  données.
- **Deployment pour l'API et le dashboard** : sans état, ils se remplacent librement. Mise à jour
  progressive (`maxUnavailable: 0`, `maxSurge: 1`) : l'ancien pod ne s'arrête que quand le nouveau
  est prêt, donc pas de coupure.
- **CronJob pour la collecte** : une collecte toutes les 5 minutes, le rythme du flux Dott.
  `concurrencyPolicy: Forbid` empêche deux collectes en même temps ; `activeDeadlineSeconds: 280`
  coupe une collecte bloquée avant la suivante.
- **Probes** :

  | Pod | readiness (reçoit du trafic ?) | liveness (à redémarrer ?) |
  |---|---|---|
  | api | `GET /api/health` (répond 503 si PostgreSQL est perdu : le pod sort du Service) | le port 8000 répond |
  | dashboard | `GET /_stcore/health` | idem |
  | postgres | `pg_isready` | `pg_isready` |
  | cassandra | `nodetool status` montre le nœud `UN` (Up, Normal) | le port 9042 répond |

  La liveness de l'API teste seulement le port : une panne de PostgreSQL ne doit pas faire
  redémarrer l'API en boucle, seulement la retirer du trafic.
- **Ressources** : chaque conteneur déclare ses requests et limits CPU/mémoire (Cassandra :
  768 Mi à 1 Gi par nœud, tas Java de 384 Mo). L'ensemble tient dans les 10 Go donnés à WSL.
- **Redémarrage** : `restartPolicy: Always` pour les services, `Never` pour la collecte (le
  CronJob relance au passage suivant ; `backoffLimit: 1` permet un second essai).
- **Configuration** : le ConfigMap porte les réglages. Le mot de passe vient du Secret, et l'URL de
  connexion est assemblée dans le pod (`$(POSTGRES_PASSWORD)`). Aucune valeur sensible dans Git.
- **NodePort plutôt qu'Ingress** : Traefik et le load balancer de K3s sont désactivés pour
  économiser la mémoire. Windows atteint directement l'IP de l'Ubuntu.

## 3. Déployer

Normalement, c'est Jenkins qui déploie (stage *Déploiement K3s*). À la main, dans Ubuntu :

```bash
bash scripts/deploy-k8s.sh <compte Docker Hub> <tag>
```

Le script crée une surcouche temporaire (`.deploy-k8s/`, ignorée par Git) qui remplace les noms
d'images par `docker.io/<compte>/urban-mobility-<composant>:<tag>`, applique le tout, note la
version dans l'historique des Deployments, puis attend que PostgreSQL, l'API et le dashboard soient
prêts.

État du cluster :

```bash
kubectl -n urban-mobility get pods
kubectl -n urban-mobility get deployments -o wide
kubectl -n urban-mobility get cronjob,jobs
kubectl -n urban-mobility logs job/<nom du dernier job>      # une collecte
```

## 4. Mettre à jour et revenir en arrière

**Mettre à jour** : pousser sur `dev`. Le pipeline construit un nouveau tag et le déploie en
mise à jour progressive.

**Revenir à la version précédente**, tout de suite :

```bash
bash scripts/rollback-k8s.sh
```

Le script fait `kubectl rollout undo` sur l'API et le dashboard, et affiche les images en service.
L'historique se lit avec `kubectl -n urban-mobility rollout history deployment/api` : chaque
révision porte sa version (`version 1.0.0-a1b2c3d`).

**Revenir à une version précise**, collecte comprise (le CronJob n'a pas d'historique) :

```bash
bash scripts/deploy-k8s.sh <compte Docker Hub> <tag voulu>
```

Les tags disponibles sont sur Docker Hub et dans l'historique des builds Jenkins.

Essai du 2026-12-04 sur le cluster du poste. Point de départ : la version `1.0.0-7f14062`,
déployée par le build Jenkins n° 7.

| Action | Durée | Résultat |
|---|---|---|
| `bash scripts/rollback-k8s.sh` | 35 s | API et dashboard revenus en `1.0.0-abf17dc` (la version précédente), mise à jour progressive sans coupure, `/api/health` à `ok`, nouvelle révision 9 « version 1.0.0-abf17dc » |
| `bash scripts/deploy-k8s.sh liambatisse 1.0.0-7f14062` | 26 s | retour en `1.0.0-7f14062`, révision 10, `/api/health` à `ok` |

Dans les deux cas, PostgreSQL et les 3 nœuds Cassandra ne redémarrent pas : un déploiement ne
change que ce qui a changé. La version déployée est notée en annotation sur chaque objet, et non
dans le modèle des pods, pour que les bases ne soient pas recréées à chaque build.

`kubectl rollout undo` affiche un avertissement sur l'annotation `last-applied-configuration`.
Il est sans conséquence ici : le déploiement suivant repart toujours des manifests du dépôt
(`kubectl apply`).
