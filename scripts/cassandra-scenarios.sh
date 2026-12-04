#!/usr/bin/env bash
# Rejoue les 5 scénarios de cohérence Cassandra (URBAN-17) sur le cluster K3s, avec RF = 3.
#   bash scripts/cassandra-scenarios.sh                  (sortie à l'écran)
#   bash scripts/cassandra-scenarios.sh | tee /tmp/scenarios.md
#   bash scripts/cassandra-scenarios.sh 5               (scénario 5 seul, environ 8 minutes)
#
# Un nœud est rendu indisponible en réduisant le StatefulSet (3 -> 2 : cassandra-2 s'arrête,
# 3 -> 1 : cassandra-1 et -2 s'arrêtent). Leurs volumes sont gardés : en remontant à 3, ils
# reviennent avec la même identité et rattrapent les écritures manquées.
# Les requêtes partent toujours de cassandra-0 (le coordinateur), qui reste en vie.
# Les données de test vont dans une table à part, urban_mobility.scenario_demo, effacée à la fin.
#
# Durée : 15 à 20 minutes (chaque nœud met 2 à 3 minutes à redémarrer).
# Pendant ce temps, ne lancez pas de build Jenkins : le déploiement remettrait 3 réplicas.
set -uo pipefail

NS="${NAMESPACE:-urban-mobility}"
KS="urban_mobility"
T="${KS}.scenario_demo"
COORD="cassandra-0"

k() { kubectl -n "${NS}" "$@"; }

# cql <pod> <niveau> <requêtes> : affiche la commande, puis la réponse (ou l'erreur).
cql() {
  local pod="$1" cl="$2" query="$3" out rc
  echo
  echo "\`\`\`"
  echo "$ cqlsh ${pod}  # CONSISTENCY ${cl}"
  echo "${query}"
  echo "---"
  out="$(k exec "${pod}" -- cqlsh -e "CONSISTENCY ${cl}; ${query}" 2>&1)"
  rc=$?
  echo "${out}" | grep -v -E "^(Consistency level set to|$)"
  echo "\`\`\`"
  if [ "${rc}" -eq 0 ]; then echo "**Résultat : réussi**"; else echo "**Résultat : échec**"; fi
}

ring() {
  echo
  echo "État des nœuds vu par ${COORD} (\`nodetool status ${KS}\`) :"
  echo
  echo "\`\`\`"
  k exec "${COORD}" -- nodetool status "${KS}" 2>&1 | grep -E "^(--|[UD][NJLM] )"
  echo "\`\`\`"
}

# Attend que <pod> (cassandra-0 par défaut) voie <n> nœuds DN (Down).
wait_down() {
  local n="$1" pod="${2:-${COORD}}"
  for _ in $(seq 1 60); do
    [ "$(k exec "${pod}" -- nodetool status 2>/dev/null | grep -c '^DN ')" -ge "${n}" ] && return
    sleep 5
  done
  echo "(attention : ${n} nœud(s) DN attendu(s), pas encore vus)"
}

# Attend que <pod> voie les 3 nœuds UN.
wait_up() {
  local pod="${1:-${COORD}}"
  for _ in $(seq 1 60); do
    [ "$(k exec "${pod}" -- nodetool status 2>/dev/null | grep -c '^UN ')" -eq 3 ] && return
    sleep 5
  done
}

scale() {  # scale <réplicas> : change le StatefulSet et attend la fin
  k scale statefulset/cassandra --replicas="$1" >/dev/null
  if [ "$1" -eq 3 ]; then
    k rollout status statefulset/cassandra --timeout=900s >/dev/null
    for _ in $(seq 1 60); do
      [ "$(k exec "${COORD}" -- nodetool status 2>/dev/null | grep -c '^UN ')" -eq 3 ] && return
      sleep 5
    done
  else
    k wait --for=delete pod -l app=cassandra --field-selector "metadata.name!=cassandra-0" \
      --timeout=300s >/dev/null 2>&1 || true
  fi
}

# Une écriture puis une lecture au même niveau de cohérence.
write_read() {
  local cl="$1" id="$2"
  cql "${COORD}" "${cl}" "INSERT INTO ${T} (id, valeur, ecrit_a) VALUES ('${id}', '${cl}', toTimestamp(now())); SELECT id, valeur FROM ${T} WHERE id = '${id}';"
}

if [ "$(k get statefulset cassandra -o jsonpath='{.status.readyReplicas}')" != "3" ]; then
  echo "Il faut 3 nœuds Cassandra prêts (kubectl -n ${NS} get pods -l app=cassandra)." >&2
  exit 1
fi

RF="$(k exec "${COORD}" -- cqlsh -e "SELECT replication FROM system_schema.keyspaces WHERE keyspace_name = '${KS}';" 2>/dev/null | grep -o "'replication_factor': '[0-9]*'" | grep -o "[0-9]*")"
if [ "${RF:-}" != "3" ]; then
  echo "Le keyspace ${KS} est en RF = ${RF:-?} : il faut RF = 3 (voir docs/cassandra.md, section 3)." >&2
  exit 1
fi

echo "# Scénarios de cohérence Cassandra (RF = 3)"
echo
echo "Exécutés le $(date '+%Y-%m-%d à %H:%M') sur le cluster K3s, depuis le coordinateur ${COORD}."

k exec "${COORD}" -- cqlsh -e "CREATE TABLE IF NOT EXISTS ${T} (id text PRIMARY KEY, valeur text, ecrit_a timestamp);" >/dev/null

if [ "${1:-tout}" != "5" ]; then
echo
echo "## Scénario 1 : cluster sain"
ring
for cl in ONE QUORUM ALL; do write_read "${cl}" "s1-${cl}"; done

echo
echo "## Scénario 2 : un nœud indisponible"
echo
echo "\`kubectl -n ${NS} scale statefulset/cassandra --replicas=2\` (cassandra-2 s'arrête)."
scale 2; wait_down 1
ring
for cl in ONE QUORUM ALL; do write_read "${cl}" "s2-${cl}"; done

echo
echo "## Scénario 3 : retour du nœud et convergence"
echo
echo "\`kubectl -n ${NS} scale statefulset/cassandra --replicas=3\` (cassandra-2 revient avec son volume)."
scale 3
ring
echo
echo "Les lignes écrites pendant l'absence de cassandra-2, relues en ALL (les 3 copies doivent répondre) :"
cql "${COORD}" ALL "SELECT id, valeur FROM ${T} WHERE id IN ('s2-ONE', 's2-QUORUM');"
echo
echo "Et lues directement sur cassandra-2, en ONE :"
cql cassandra-2 ONE "SELECT id, valeur FROM ${T} WHERE id IN ('s2-ONE', 's2-QUORUM');"

echo
echo "## Scénario 4 : deux nœuds indisponibles"
echo
echo "\`kubectl -n ${NS} scale statefulset/cassandra --replicas=1\` (cassandra-1 et cassandra-2 s'arrêtent)."
scale 1; wait_down 2
ring
for cl in ONE QUORUM ALL; do write_read "${cl}" "s4-${cl}"; done
fi

echo
echo "## Scénario 5 : comparaison des lectures après écriture"
echo
echo "Une ligne vaut « v1 » sur les 3 nœuds. Avec deux nœuds arrêtés, on la passe à « v2 » en ONE :"
echo "seul cassandra-0 a « v2 ». Le rattrapage automatique (hinted handoff) est coupé sur"
echo "cassandra-0 pour que les deux autres restent en retard à leur retour. On relit ensuite à"
echo "différents niveaux."
scale 3
cql "${COORD}" ALL "INSERT INTO ${T} (id, valeur, ecrit_a) VALUES ('s5', 'v1', toTimestamp(now()));"
k exec "${COORD}" -- nodetool disablehandoff
echo
echo "\`nodetool disablehandoff\` sur ${COORD}, puis \`scale --replicas=1\`."
scale 1; wait_down 2
cql "${COORD}" ONE "UPDATE ${T} SET valeur = 'v2', ecrit_a = toTimestamp(now()) WHERE id = 's5';"
echo
echo "\`scale --replicas=3\` : cassandra-1 et cassandra-2 reviennent sans « v2 »."
scale 3
ring
echo
echo "Lecture en ONE depuis cassandra-1 : une seule copie est consultée, mais le coordinateur"
echo "choisit laquelle (la plus rapide selon lui, parfois celle de cassandra-0, à jour) :"
cql cassandra-1 ONE "SELECT id, valeur FROM ${T} WHERE id = 's5';"
echo
echo "Pour obtenir à coup sûr une lecture périmée, cassandra-0 (seul à avoir « v2 ») est isolé :"
echo "\`nodetool disablegossip\` sur cassandra-0 ; cassandra-1 le voit alors DN."
k exec "${COORD}" -- nodetool disablegossip
wait_down 1 cassandra-1
echo
echo "\`\`\`"
k exec cassandra-1 -- nodetool status "${KS}" 2>&1 | grep -E "^(--|[UD][NJLM] )"
echo "\`\`\`"
echo
echo "Lecture en ONE depuis cassandra-1, cassandra-0 isolé :"
cql cassandra-1 ONE "SELECT id, valeur FROM ${T} WHERE id = 's5';"
echo
echo "Lecture en QUORUM depuis cassandra-1, cassandra-0 isolé (les 2 copies joignables sont en retard) :"
cql cassandra-1 QUORUM "SELECT id, valeur FROM ${T} WHERE id = 's5';"
echo
echo "Lecture en ALL depuis cassandra-1, cassandra-0 isolé :"
cql cassandra-1 ALL "SELECT id, valeur FROM ${T} WHERE id = 's5';"
echo
echo "\`nodetool enablegossip\` sur cassandra-0 : les 3 nœuds sont de nouveau UN."
k exec "${COORD}" -- nodetool enablegossip
wait_up cassandra-1
echo
echo "Lecture en ALL depuis cassandra-2 (les 3 copies répondent, la plus récente gagne, et les"
echo "copies en retard sont corrigées au passage : read repair) :"
cql cassandra-2 ALL "SELECT id, valeur FROM ${T} WHERE id = 's5';"
echo
echo "Relecture en ONE depuis cassandra-1, cassandra-0 de nouveau isolé : sa copie est maintenant à jour."
k exec "${COORD}" -- nodetool disablegossip
wait_down 1 cassandra-1
cql cassandra-1 ONE "SELECT id, valeur FROM ${T} WHERE id = 's5';"
k exec "${COORD}" -- nodetool enablegossip
wait_up cassandra-1

# Remise en état : rattrapage réactivé, table de test effacée.
k exec "${COORD}" -- nodetool enablehandoff
k exec "${COORD}" -- cqlsh -e "DROP TABLE IF EXISTS ${T};" >/dev/null
echo
echo "## Fin"
echo
echo "Hinted handoff réactivé, table \`scenario_demo\` effacée."
ring
