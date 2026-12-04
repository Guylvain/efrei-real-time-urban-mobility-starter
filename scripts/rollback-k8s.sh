#!/usr/bin/env bash
# Revient à la version précédente de l'API et du dashboard (historique des Deployments).
#   bash scripts/rollback-k8s.sh
# Pour revenir à une version précise, y compris pour la collecte (CronJob, sans historique) :
#   bash scripts/deploy-k8s.sh <compte Docker Hub> <tag voulu>
set -euo pipefail
NAMESPACE="${NAMESPACE:-urban-mobility}"
for d in api dashboard; do
  echo "==> ${d}"
  kubectl -n "${NAMESPACE}" rollout history "deployment/${d}" | tail -n 4
  kubectl -n "${NAMESPACE}" rollout undo "deployment/${d}"
  kubectl -n "${NAMESPACE}" rollout status "deployment/${d}" --timeout=240s
done
kubectl -n "${NAMESPACE}" get deployments -o custom-columns='NOM:.metadata.name,IMAGE:.spec.template.spec.containers[0].image'
