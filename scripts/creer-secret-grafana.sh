#!/usr/bin/env bash
# Crée (ou remplace) le Secret « grafana-admin » : mot de passe du compte admin de Grafana.
# Facultatif : sans lui, le tableau de supervision reste consultable sans compte (lecture seule).
# Le mot de passe est tapé au clavier, sans écho, et n'est écrit ni dans le dépôt ni à l'écran.
#   bash scripts/creer-secret-grafana.sh
set -euo pipefail
NAMESPACE="${NAMESPACE:-urban-mobility}"

read -r -s -p "Mot de passe admin Grafana à créer (12 caractères min.) : " PASSWORD
echo
if [ "${#PASSWORD}" -lt 12 ]; then
  echo "Refusé : 12 caractères minimum." >&2
  exit 1
fi

kubectl -n "${NAMESPACE}" create secret generic grafana-admin \
  --from-literal=password="${PASSWORD}" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
unset PASSWORD
# Grafana lit le mot de passe au démarrage : on le redémarre s'il tourne déjà.
kubectl -n "${NAMESPACE}" rollout restart deployment/grafana >/dev/null 2>&1 || true
echo "Secret grafana-admin prêt. Compte : admin (http://<IP Ubuntu>:30300/login)."
