# Cassandra : scénarios de cohérence (URBAN-17)

Cinq scénarios joués le 4 décembre 2026 sur le cluster K3s : 3 nœuds, keyspace `urban_mobility`
en **RF = 3** (voir [cassandra.md](cassandra.md)). On y montre ce que chaque niveau de cohérence
(`ONE`, `QUORUM`, `ALL`) accepte ou refuse selon le nombre de nœuds disponibles.

- Script : [`scripts/cassandra-scenarios.sh`](../scripts/cassandra-scenarios.sh) (dans Ubuntu :
  `bash scripts/cassandra-scenarios.sh`, ou `bash scripts/cassandra-scenarios.sh 5` pour le 5 seul).
- Sorties brutes, avec chaque commande et chaque réponse :
  [scénarios 1 à 4](resultats/cassandra-scenarios-1-4.md), [scénario 5](resultats/cassandra-scenario-5.md).

**Méthode.**
- Toutes les requêtes passent par `cqlsh`, dans le pod d'un nœud, qui fait alors coordinateur.
- Pour rendre un nœud indisponible, on réduit le StatefulSet :
  - 3 → 2 : `cassandra-2` s'arrête ;
  - 3 → 1 : `cassandra-1` et `cassandra-2` s'arrêtent.
- Les volumes sont gardés : un nœud qui revient garde son identité et ses données.
- Les données de test vont dans une table à part, `urban_mobility.scenario_demo`, effacée à la fin.
- Avec RF = 3, chaque ligne a une copie sur chacun des 3 nœuds. `ONE` attend 1 réponse,
  `QUORUM` en attend 2 et `ALL` en attend 3.

## Synthèse

| # | Nœuds disponibles | Opération | `ONE` | `QUORUM` | `ALL` |
|---|---|---|---|---|---|
| 1 | 3 / 3 (`UN UN UN`) | écriture + lecture | réussi | réussi | réussi |
| 2 | 2 / 3 (`cassandra-2` DN) | écriture + lecture | réussi | réussi | **échec** : `Cannot achieve consistency level ALL`, 2 réplicas vivants sur 3 requis |
| 3 | 3 / 3 (retour de `cassandra-2`) | relecture des lignes écrites pendant l'absence | réussi (sur `cassandra-2`) | – | réussi : les 2 lignes sont là |
| 4 | 1 / 3 (`cassandra-1` et `-2` DN) | écriture + lecture | réussi | **échec** : 1 réplica vivant sur 2 requis | **échec** : 1 réplica vivant sur 3 requis |
| 5 | 2 / 3 (`cassandra-0`, seul à jour, isolé) | lecture d'une ligne écrite en `ONE` | **« v1 », périmé** | **« v1 », périmé** | **échec** |
| 5 | 3 / 3 | lecture de la même ligne | – | – | « v2 », à jour, et réparation des copies en retard |

La règle se vérifie dans les 5 scénarios : **une requête réussit si au moins CL réplicas sont
vivants**. Elle ne garantit une lecture à jour que si **CL écriture + CL lecture > RF**.

## Scénario 1 : cluster sain

- **Commande** : pour chaque niveau, `INSERT` puis `SELECT` de la même ligne depuis `cassandra-0`.
- **CL** : `ONE`, `QUORUM`, `ALL`.
- **État des nœuds** : `UN UN UN`, chacun `Owns (effective) 100 %` (RF = 3 : tout le monde a tout).
- **Résultat** : les 3 écritures et les 3 lectures réussissent.
- **Interprétation** : avec les 3 réplicas joignables, tous les niveaux sont atteignables. La
  différence entre eux est le nombre de réponses attendues avant de répondre au client, et donc
  la latence. Elle ne se voit pas ici, sur un seul poste.

## Scénario 2 : un nœud indisponible

- **Commande** : `kubectl -n urban-mobility scale statefulset/cassandra --replicas=2`, puis
  `INSERT` + `SELECT` aux 3 niveaux.
- **État des nœuds** : `UN DN UN`. `cassandra-0` voit `cassandra-2` Down.
- **Résultat** :
  - `ONE` et `QUORUM` réussissent ;
  - `ALL` échoue avant même d'écrire : `Unavailable ... 'required_replicas': 3, 'alive_replicas': 2`.
- **Interprétation** :
  - Le coordinateur sait d'avance, par le gossip, qu'un réplica est absent : il refuse la requête
    tout de suite (`Unavailable`) au lieu d'attendre un délai d'expiration.
  - `QUORUM` (2 sur 3) supporte la perte d'un nœud. C'est le compromis habituel en production.
  - `ALL` ne supporte aucune panne.
  - Les écritures `ONE` et `QUORUM` sont quand même parties vers les 2 nœuds vivants.
    `cassandra-0` garde un *hint* (une note de rattrapage) pour `cassandra-2`.

## Scénario 3 : retour du nœud et convergence

- **Commande** : `scale --replicas=3`. Une fois `cassandra-2` de nouveau `UN`, on relit en `ALL`
  les lignes `s2-ONE` et `s2-QUORUM`, écrites pendant son absence. Puis on les relit directement
  sur `cassandra-2`, en `ONE`.
- **État des nœuds** : `UN UN UN` (`cassandra-2` revient avec une nouvelle adresse IP, mais le même
  Host ID : c'est le même nœud, avec son volume).
- **Résultat** : les 2 lectures renvoient les 2 lignes.
- **Interprétation** :
  - La lecture en `ALL` montre que les 3 copies répondent. Si celle de `cassandra-2` est en
    retard, la plus récente gagne et le coordinateur la corrige au passage (*read repair*).
  - Le rattrapage des écritures manquées passe par 3 mécanismes :
    - le **hinted handoff** : `cassandra-0` rejoue ses hints dès qu'il voit `cassandra-2` revenir ;
    - le **read repair**, à la lecture ;
    - le **repair** complet (`nodetool repair`), pour tout le reste.
  - Le cluster converge sans intervention : c'est la cohérence *à terme* (eventual consistency).

## Scénario 4 : deux nœuds indisponibles

- **Commande** : `scale --replicas=1`, puis `INSERT` + `SELECT` aux 3 niveaux.
- **État des nœuds** : `UN DN DN`. Seul `cassandra-0` reste.
- **Résultat** :
  - `ONE` réussit ;
  - `QUORUM` échoue : `'required_replicas': 2, 'alive_replicas': 1` ;
  - `ALL` échoue : `'required_replicas': 3, 'alive_replicas': 1`.
- **Interprétation** :
  - Avec un seul nœud, seul `ONE` fonctionne. Le service reste disponible, mais une écriture
    acceptée n'existe qu'en un exemplaire jusqu'au retour des autres.
  - C'est le choix de l'ETL du projet : il écrit au niveau par défaut du driver (`LOCAL_ONE`), donc
    la collecte continue même avec deux nœuds en panne.
  - Une API qui lirait en `QUORUM` serait, elle, en erreur dans cette situation.

## Scénario 5 : lectures après une écriture en `ONE`

- **Commande** :
  - une ligne `s5` est écrite en `ALL` (« v1 » sur les 3 nœuds) ;
  - le rattrapage automatique est coupé sur `cassandra-0` (`nodetool disablehandoff`) ;
  - on passe à 1 nœud, puis on écrit `v2` en `ONE` : **seul `cassandra-0` a « v2 »** ;
  - on remonte à 3 nœuds : `cassandra-1` et `cassandra-2` reviennent avec « v1 ».
- **Première lecture**, en `ONE` depuis `cassandra-1`, les 3 nœuds `UN` : **« v2 »**.
  - Le coordinateur ne lit pas forcément sa propre copie : il demande au réplica qu'il juge le plus
    rapide (*dynamic snitch*), ici `cassandra-0`.
  - Une lecture en `ONE` *peut* donc être périmée, sans l'être à chaque fois. Pour le montrer à
    coup sûr, on isole `cassandra-0`.
- **Isolement** : `nodetool disablegossip` sur `cassandra-0`. Vu de `cassandra-1` : `UN DN UN`.
  Le processus de `cassandra-0` tourne toujours, mais les autres nœuds ne le contactent plus.

| Lecture depuis `cassandra-1`, `cassandra-0` isolé | Réponse | Pourquoi |
|---|---|---|
| `ONE` | **« v1 »** | la seule copie consultée est en retard : **lecture périmée** |
| `QUORUM` | **« v1 »** | les 2 copies joignables sont en retard ; écriture `ONE` + lecture `QUORUM` = 1 + 2 = 3, pas > 3 : rien ne garantit qu'une copie lue a la dernière écriture |
| `ALL` | **échec** | 2 réplicas vivants sur 3 requis |

- **Retour** : `nodetool enablegossip`, `UN UN UN`. Lecture en `ALL` depuis `cassandra-2` : **« v2 »**.
  - Les 3 copies répondent et la plus récente gagne : chaque écriture porte un horodatage, et la
    règle est *last write wins*.
  - Les copies en retard sont réécrites au passage (*read repair*).
- **Preuve de la réparation** : on isole de nouveau `cassandra-0` et on relit en `ONE` depuis
  `cassandra-1` : **« v2 »**. Sa copie a bien été corrigée par la lecture `ALL`.
- **Fin** : hinted handoff réactivé, table de test effacée, `UN UN UN`.
- **Interprétation** :
  - Un `QUORUM` en lecture ne suffit pas, à lui seul, à lire à jour : il faut que les quorums
    d'écriture et de lecture se recouvrent (CL écriture + CL lecture > RF).
  - Avec une écriture et une lecture en `QUORUM` (2 + 2 = 4 > 3), au moins une des 2 copies lues
    a forcément reçu la dernière écriture : la lecture aurait renvoyé « v2 ».
  - Écrire en `ONE` achète de la disponibilité (scénario 4) au prix de lectures possiblement
    périmées, jusqu'à ce que le rattrapage passe.

## Ce que montrent ces scénarios

1. **RF et CL sont deux réglages différents.**
   - Le RF (3) fixe le nombre de copies : il est réglé une fois, sur le keyspace.
   - Le CL fixe combien de copies doivent répondre : il est choisi à chaque requête.
2. **Disponibilité : une requête passe si au moins CL réplicas sont vivants.**
   - `ONE` tolère 2 pannes, `QUORUM` 1, `ALL` aucune (scénarios 2 et 4).
   - Le refus est immédiat (`Unavailable`), sans attente.
3. **Fraîcheur : une lecture est à jour si CL écriture + CL lecture > RF.**
   - `ONE` + `ONE`, ou `ONE` + `QUORUM`, peuvent rendre une valeur périmée (scénario 5).
   - `QUORUM` + `QUORUM`, ou n'importe quoi combiné avec `ALL`, ne le peuvent pas.
4. **Le cluster converge seul (cohérence à terme).**
   - Mécanismes : hinted handoff, read repair à la lecture, `nodetool repair` pour le reste
     (scénarios 3 et 5).
   - Après le passage de 1 à 3 nœuds, `nodetool repair -full urban_mobility` a recopié tout
     l'historique en 31 secondes.
5. **Le choix du projet** : l'ETL écrit en `LOCAL_ONE`. La collecte toutes les 5 minutes compte
   plus qu'une lecture à la seconde près de l'historique, et une valeur périmée quelques minutes
   n'a pas de conséquence sur un tableau de bord de vélos en libre-service.
