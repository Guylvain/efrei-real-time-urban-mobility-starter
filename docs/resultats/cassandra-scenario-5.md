# Scénario 5 : sortie brute (RF = 3)

Exécutés le 2026-12-04 à 16:19 sur le cluster K3s, depuis le coordinateur cassandra-0.

## Scénario 5 : comparaison des lectures après écriture

Une ligne vaut « v1 » sur les 3 nœuds. Avec deux nœuds arrêtés, on la passe à « v2 » en ONE :
seul cassandra-0 a « v2 ». Le rattrapage automatique (hinted handoff) est coupé sur
cassandra-0 pour que les deux autres restent en retard à leur retour. On relit ensuite à
différents niveaux.

```
$ cqlsh cassandra-0  # CONSISTENCY ALL
INSERT INTO urban_mobility.scenario_demo (id, valeur, ecrit_a) VALUES ('s5', 'v1', toTimestamp(now()));
---
```
**Résultat : réussi**

`nodetool disablehandoff` sur cassandra-0, puis `scale --replicas=1`.

```
$ cqlsh cassandra-0  # CONSISTENCY ONE
UPDATE urban_mobility.scenario_demo SET valeur = 'v2', ecrit_a = toTimestamp(now()) WHERE id = 's5';
---
```
**Résultat : réussi**

`scale --replicas=3` : cassandra-1 et cassandra-2 reviennent sans « v2 ».

État des nœuds vu par cassandra-0 (`nodetool status urban_mobility`) :

```
--  Address     Load      Tokens  Owns (effective)  Host ID                               Rack 
UN  10.42.0.82  3.59 MiB  16      100.0%            2dd86062-8730-4cfb-a90a-d4d9d4e7d348  rack1
UN  10.42.0.71  3.17 MiB  16      100.0%            06c9fcd1-e668-4e47-9af7-9f1b6f20fd66  rack1
UN  10.42.0.81  4.25 MiB  16      100.0%            242ba60b-e21d-4d4b-bd66-6e8af939669b  rack1
```

Lecture en ONE depuis cassandra-1 : une seule copie est consultée, mais le coordinateur
choisit laquelle (la plus rapide selon lui, parfois celle de cassandra-0, à jour) :

```
$ cqlsh cassandra-1  # CONSISTENCY ONE
SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's5';
---
 id | valeur
----+--------
 s5 |     v2
(1 rows)
```
**Résultat : réussi**

Pour obtenir à coup sûr une lecture périmée, cassandra-0 (seul à avoir « v2 ») est isolé :
`nodetool disablegossip` sur cassandra-0 ; cassandra-1 le voit alors DN.

```
--  Address     Load      Tokens  Owns (effective)  Host ID                               Rack 
UN  10.42.0.82  3.55 MiB  16      100.0%            2dd86062-8730-4cfb-a90a-d4d9d4e7d348  rack1
DN  10.42.0.71  3.17 MiB  16      100.0%            06c9fcd1-e668-4e47-9af7-9f1b6f20fd66  rack1
UN  10.42.0.81  4.25 MiB  16      100.0%            242ba60b-e21d-4d4b-bd66-6e8af939669b  rack1
```

Lecture en ONE depuis cassandra-1, cassandra-0 isolé :

```
$ cqlsh cassandra-1  # CONSISTENCY ONE
SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's5';
---
 id | valeur
----+--------
 s5 |     v1
(1 rows)
```
**Résultat : réussi**

Lecture en QUORUM depuis cassandra-1, cassandra-0 isolé (les 2 copies joignables sont en retard) :

```
$ cqlsh cassandra-1  # CONSISTENCY QUORUM
SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's5';
---
 id | valeur
----+--------
 s5 |     v1
(1 rows)
```
**Résultat : réussi**

Lecture en ALL depuis cassandra-1, cassandra-0 isolé :

```
$ cqlsh cassandra-1  # CONSISTENCY ALL
SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's5';
---
<stdin>:1:NoHostAvailable: ('Unable to complete the operation against any hosts', {<Host: 127.0.0.1:9042 dc1>: Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level ALL" info={\'consistency\': \'ALL\', \'required_replicas\': 3, \'alive_replicas\': 2}')})
command terminated with exit code 2
```
**Résultat : échec**

`nodetool enablegossip` sur cassandra-0 : les 3 nœuds sont de nouveau UN.

Lecture en ALL depuis cassandra-2 (les 3 copies répondent, la plus récente gagne, et les
copies en retard sont corrigées au passage : read repair) :

```
$ cqlsh cassandra-2  # CONSISTENCY ALL
SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's5';
---
 id | valeur
----+--------
 s5 |     v2
(1 rows)
```
**Résultat : réussi**

Relecture en ONE depuis cassandra-1, cassandra-0 de nouveau isolé : sa copie est maintenant à jour.

```
$ cqlsh cassandra-1  # CONSISTENCY ONE
SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's5';
---
 id | valeur
----+--------
 s5 |     v2
(1 rows)
```
**Résultat : réussi**

## Fin

Hinted handoff réactivé, table `scenario_demo` effacée.

État des nœuds vu par cassandra-0 (`nodetool status urban_mobility`) :

```
--  Address     Load      Tokens  Owns (effective)  Host ID                               Rack 
UN  10.42.0.82  3.55 MiB  16      100.0%            2dd86062-8730-4cfb-a90a-d4d9d4e7d348  rack1
UN  10.42.0.71  3.79 MiB  16      100.0%            06c9fcd1-e668-4e47-9af7-9f1b6f20fd66  rack1
UN  10.42.0.81  4.25 MiB  16      100.0%            242ba60b-e21d-4d4b-bd66-6e8af939669b  rack1
```
