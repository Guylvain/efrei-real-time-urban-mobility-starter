#!/usr/bin/env bash
# Crée le Secret Kubernetes « urban-secrets » (mot de passe PostgreSQL de l'app).
# Le mot de passe est tapé au clavier, sans écho, et n'est écrit ni dans le dépôt ni à l'écran.
# À lancer une fois, dans Ubuntu :  bash scripts/creer-secret-k8s.sh
set -euo pipefail
NAMESPACE="${NAMESPACE:-urban-mobility}"

read -r -s -p "Mot de passe PostgreSQL à créer (lettres, chiffres, - ou _, 12 caractères min.) : " PASSWORD
echo
if ! [[ "${PASSWORD}" =~ ^[A-Za-z0-9_-]{12,}$ ]]; then
  # Il entre dans l'URL de connexion : on évite les caractères qu'il faudrait encoder.
  echo "Refusé : 12 caractères minimum, seulement lettres, chiffres, - et _." >&2
  exit 1
fi

kubectl create namespace "${NAMESPACE}" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n "${NAMESPACE}" create secret generic urban-secrets \
  --from-literal=postgres-password="${PASSWORD}" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
unset PASSWORD
echo "Secret urban-secrets prêt dans le namespace ${NAMESPACE}."
