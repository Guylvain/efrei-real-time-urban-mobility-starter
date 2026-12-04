# Kubernetes

Manifests de l'application pour K3s, assemblés par `kustomization.yaml` (namespace
`urban-mobility`) :

| Fichier | Contenu |
|---|---|
| `namespace.yaml` | le namespace |
| `configmap.yaml` | réglages non sensibles |
| `postgres.yaml` | PostgreSQL : StatefulSet + volume persistant + Service |
| `cassandra.yaml` | Cassandra : StatefulSet + Service headless |
| `api.yaml` | API : Deployment (2 répliques) + Service NodePort 30800 |
| `dashboard.yaml` | dashboard : Deployment + Service NodePort 30851 |
| `etl-cronjob.yaml` | collecte toutes les 5 minutes |

Le Secret `urban-secrets` n'est pas ici : il se crée avec `scripts/creer-secret-k8s.sh`.
Déploiement, mise à jour et retour arrière : [`docs/kubernetes.md`](../docs/kubernetes.md).
