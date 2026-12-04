#!/usr/bin/env bash
# Déploie (ou met à jour) l'application sur le cluster.
#   bash scripts/deploy-k8s.sh <compte Docker Hub> <tag>     ex. : liam 1.0.0-a1b2c3d
# Appelé par le stage « Déploiement K3s » de Jenkins ; utilisable à la main pour un rollback
# (redéployer le tag précédent, voir docs/kubernetes.md).
set -euo pipefail

USER_HUB="${1:?compte Docker Hub manquant}"
TAG="${2:?tag manquant}"
NAMESPACE="${NAMESPACE:-urban-mobility}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OVERLAY="${ROOT}/.deploy-k8s"

if ! kubectl get namespace "${NAMESPACE}" >/dev/null 2>&1 \
   || ! kubectl -n "${NAMESPACE}" get secret urban-secrets >/dev/null 2>&1; then
  echo "Secret urban-secrets absent : lancer d'abord scripts/creer-secret-k8s.sh" >&2
  exit 1
fi

# Surcouche temporaire : les manifests de k8s/ avec les images de cette version.
mkdir -p "${OVERLAY}"
cat > "${OVERLAY}/kustomization.yaml" <<YAML
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../k8s
images:
  - {name: urban-mobility-api, newName: docker.io/${USER_HUB}/urban-mobility-api, newTag: "${TAG}"}
  - {name: urban-mobility-dashboard, newName: docker.io/${USER_HUB}/urban-mobility-dashboard, newTag: "${TAG}"}
  - {name: urban-mobility-etl, newName: docker.io/${USER_HUB}/urban-mobility-etl, newTag: "${TAG}"}
YAML

echo "==> Application des manifests (version ${TAG})"
kubectl apply -k "${OVERLAY}"

# Version déployée, posée sur les objets eux-mêmes et non sur le modèle de leurs pods : un
# commonAnnotations de kustomize irait aussi dans les pods et ferait redémarrer à chaque build
# PostgreSQL et les 3 nœuds Cassandra, dont l'image ne change pourtant pas.
kubectl -n "${NAMESPACE}" annotate deployment,statefulset,cronjob --all   urban-mobility/version="${TAG}" --overwrite >/dev/null

# Le motif apparaît dans « kubectl rollout history ».
for d in api dashboard; do
  kubectl -n "${NAMESPACE}" annotate "deployment/${d}" \
    kubernetes.io/change-cause="version ${TAG}" --overwrite >/dev/null
done

echo "==> Attente des déploiements"
kubectl -n "${NAMESPACE}" rollout status statefulset/postgres --timeout=180s
kubectl -n "${NAMESPACE}" rollout status deployment/api --timeout=240s
kubectl -n "${NAMESPACE}" rollout status deployment/dashboard --timeout=240s
kubectl -n "${NAMESPACE}" get pods -o wide
