#!/usr/bin/env bash
# Crée le Quality Gate « Urban Mobility » dans SonarQube et en fait le gate par défaut.
#   bash scripts/sonar-quality-gate.sh
# Il demande un jeton d'administrateur SonarQube (tapé sans écho, jamais affiché ni enregistré).
# Seuils (cahier des charges) : couverture >= 80 %, duplication < 3 %, aucun problème bloquant,
# fiabilité (bugs) et sécurité (vulnérabilités) notées A.
set -euo pipefail

SONAR_URL="${SONAR_URL:-http://localhost:9000}"
GATE="${GATE:-Urban Mobility}"

if [ -z "${SONAR_ADMIN_TOKEN:-}" ]; then
  read -r -s -p "Jeton d'administrateur SonarQube : " SONAR_ADMIN_TOKEN
  echo
fi

api() {  # api <GET|POST> <chemin> [--data-urlencode k=v ...]
  local method="$1" path="$2"; shift 2
  curl -sS --fail-with-body -X "${method}" -u "${SONAR_ADMIN_TOKEN}:" "${SONAR_URL}${path}" "$@"
}

if api GET "/api/qualitygates/show" -G --data-urlencode "name=${GATE}" >/dev/null 2>&1; then
  echo "Le gate « ${GATE} » existe : ses conditions sont recréées."
  # SonarQube refuse d'effacer le gate par défaut : on repasse d'abord sur « Sonar way ».
  api POST "/api/qualitygates/set_as_default" --data-urlencode "name=Sonar way" >/dev/null
  api POST "/api/qualitygates/destroy" --data-urlencode "name=${GATE}" >/dev/null
fi
api POST "/api/qualitygates/create" --data-urlencode "name=${GATE}" >/dev/null

condition() {  # condition <métrique> <opérateur LT|GT> <seuil> [optionnelle]
  if api POST "/api/qualitygates/create_condition" \
      --data-urlencode "gateName=${GATE}" --data-urlencode "metric=$1" \
      --data-urlencode "op=$2" --data-urlencode "error=$3" >/dev/null 2>&1; then
    echo "  ok  $1 $2 $3"
  elif [ "${4:-}" = "optionnelle" ]; then
    echo "  --  $1 non disponible sur cette version de SonarQube (ignorée)"
  else
    echo "  ERREUR  impossible de créer la condition $1" >&2; exit 1
  fi
}

echo "Conditions du gate « ${GATE} » :"
condition coverage LT 80
condition duplicated_lines_density GT 3
condition blocker_violations GT 0
condition reliability_rating GT 1 optionnelle
condition security_rating GT 1 optionnelle

api POST "/api/qualitygates/set_as_default" --data-urlencode "name=${GATE}" >/dev/null
echo "« ${GATE} » est le Quality Gate par défaut."
