# Scénarios 1 à 4 : sortie brute (RF = 3)

Exécutés le 2026-12-04 à 16:05 sur le cluster K3s, depuis le coordinateur cassandra-0.

## Scénario 1 : cluster sain

État des nœuds vu par cassandra-0 (`nodetool status urban_mobility`) :

```
--  Address     Load      Tokens  Owns (effective)  Host ID                               Rack 
UN  10.42.0.71  3.81 MiB  16      100.0%            06c9fcd1-e668-4e47-9af7-9f1b6f20fd66  rack1
UN  10.42.0.67  3.15 MiB  16      100.0%            2dd86062-8730-4cfb-a90a-d4d9d4e7d348  rack1
UN  10.42.0.69  3.71 MiB  16      100.0%            242ba60b-e21d-4d4b-bd66-6e8af939669b  rack1
```

```
$ cqlsh cassandra-0  # CONSISTENCY ONE
INSERT INTO urban_mobility.scenario_demo (id, valeur, ecrit_a) VALUES ('s1-ONE', 'ONE', toTimestamp(now())); SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's1-ONE';
---
 id     | valeur
--------+--------
 s1-ONE |    ONE
(1 rows)
```
**Résultat : réussi**

```
$ cqlsh cassandra-0  # CONSISTENCY QUORUM
INSERT INTO urban_mobility.scenario_demo (id, valeur, ecrit_a) VALUES ('s1-QUORUM', 'QUORUM', toTimestamp(now())); SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's1-QUORUM';
---
 id        | valeur
-----------+--------
 s1-QUORUM | QUORUM
(1 rows)
```
**Résultat : réussi**

```
$ cqlsh cassandra-0  # CONSISTENCY ALL
INSERT INTO urban_mobility.scenario_demo (id, valeur, ecrit_a) VALUES ('s1-ALL', 'ALL', toTimestamp(now())); SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's1-ALL';
---
 id     | valeur
--------+--------
 s1-ALL |    ALL
(1 rows)
```
**Résultat : réussi**

## Scénario 2 : un nœud indisponible

`kubectl -n urban-mobility scale statefulset/cassandra --replicas=2` (cassandra-2 s'arrête).

État des nœuds vu par cassandra-0 (`nodetool status urban_mobility`) :

```
--  Address     Load      Tokens  Owns (effective)  Host ID                               Rack 
UN  10.42.0.71  3.81 MiB  16      100.0%            06c9fcd1-e668-4e47-9af7-9f1b6f20fd66  rack1
DN  10.42.0.67  3.03 MiB  16      100.0%            2dd86062-8730-4cfb-a90a-d4d9d4e7d348  rack1
UN  10.42.0.69  3.6 MiB   16      100.0%            242ba60b-e21d-4d4b-bd66-6e8af939669b  rack1
```

```
$ cqlsh cassandra-0  # CONSISTENCY ONE
INSERT INTO urban_mobility.scenario_demo (id, valeur, ecrit_a) VALUES ('s2-ONE', 'ONE', toTimestamp(now())); SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's2-ONE';
---
 id     | valeur
--------+--------
 s2-ONE |    ONE
(1 rows)
```
**Résultat : réussi**

```
$ cqlsh cassandra-0  # CONSISTENCY QUORUM
INSERT INTO urban_mobility.scenario_demo (id, valeur, ecrit_a) VALUES ('s2-QUORUM', 'QUORUM', toTimestamp(now())); SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's2-QUORUM';
---
 id        | valeur
-----------+--------
 s2-QUORUM | QUORUM
(1 rows)
```
**Résultat : réussi**

```
$ cqlsh cassandra-0  # CONSISTENCY ALL
INSERT INTO urban_mobility.scenario_demo (id, valeur, ecrit_a) VALUES ('s2-ALL', 'ALL', toTimestamp(now())); SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's2-ALL';
---
<stdin>:1:NoHostAvailable: ('Unable to complete the operation against any hosts', {<Host: 127.0.0.1:9042 dc1>: Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level ALL" info={\'consistency\': \'ALL\', \'required_replicas\': 3, \'alive_replicas\': 2}')})
<stdin>:1:NoHostAvailable: ('Unable to complete the operation against any hosts', {<Host: 127.0.0.1:9042 dc1>: Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level ALL" info={\'consistency\': \'ALL\', \'required_replicas\': 3, \'alive_replicas\': 2}')})
command terminated with exit code 2
```
**Résultat : échec**

## Scénario 3 : retour du nœud et convergence

`kubectl -n urban-mobility scale statefulset/cassandra --replicas=3` (cassandra-2 revient avec son volume).

État des nœuds vu par cassandra-0 (`nodetool status urban_mobility`) :

```
--  Address     Load      Tokens  Owns (effective)  Host ID                               Rack 
UN  10.42.0.71  3.82 MiB  16      100.0%            06c9fcd1-e668-4e47-9af7-9f1b6f20fd66  rack1
UN  10.42.0.74  3.91 MiB  16      100.0%            2dd86062-8730-4cfb-a90a-d4d9d4e7d348  rack1
UN  10.42.0.69  3.62 MiB  16      100.0%            242ba60b-e21d-4d4b-bd66-6e8af939669b  rack1
```

Les lignes écrites pendant l'absence de cassandra-2, relues en ALL (les 3 copies doivent répondre) :

```
$ cqlsh cassandra-0  # CONSISTENCY ALL
SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id IN ('s2-ONE', 's2-QUORUM');
---
 id        | valeur
-----------+--------
    s2-ONE |    ONE
 s2-QUORUM | QUORUM
(2 rows)
```
**Résultat : réussi**

Et lues directement sur cassandra-2, en ONE :

```
$ cqlsh cassandra-2  # CONSISTENCY ONE
SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id IN ('s2-ONE', 's2-QUORUM');
---
 id        | valeur
-----------+--------
    s2-ONE |    ONE
 s2-QUORUM | QUORUM
(2 rows)
```
**Résultat : réussi**

## Scénario 4 : deux nœuds indisponibles

`kubectl -n urban-mobility scale statefulset/cassandra --replicas=1` (cassandra-1 et cassandra-2 s'arrêtent).

État des nœuds vu par cassandra-0 (`nodetool status urban_mobility`) :

```
--  Address     Load      Tokens  Owns (effective)  Host ID                               Rack 
UN  10.42.0.71  3.82 MiB  16      100.0%            06c9fcd1-e668-4e47-9af7-9f1b6f20fd66  rack1
DN  10.42.0.74  3.91 MiB  16      100.0%            2dd86062-8730-4cfb-a90a-d4d9d4e7d348  rack1
DN  10.42.0.69  3.62 MiB  16      100.0%            242ba60b-e21d-4d4b-bd66-6e8af939669b  rack1
```

```
$ cqlsh cassandra-0  # CONSISTENCY ONE
INSERT INTO urban_mobility.scenario_demo (id, valeur, ecrit_a) VALUES ('s4-ONE', 'ONE', toTimestamp(now())); SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's4-ONE';
---
 id     | valeur
--------+--------
 s4-ONE |    ONE
(1 rows)
```
**Résultat : réussi**

```
$ cqlsh cassandra-0  # CONSISTENCY QUORUM
INSERT INTO urban_mobility.scenario_demo (id, valeur, ecrit_a) VALUES ('s4-QUORUM', 'QUORUM', toTimestamp(now())); SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's4-QUORUM';
---
<stdin>:1:NoHostAvailable: ('Unable to complete the operation against any hosts', {<Host: 127.0.0.1:9042 dc1>: Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level QUORUM" info={\'consistency\': \'QUORUM\', \'required_replicas\': 2, \'alive_replicas\': 1}')})
<stdin>:1:NoHostAvailable: ('Unable to complete the operation against any hosts', {<Host: 127.0.0.1:9042 dc1>: Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level QUORUM" info={\'consistency\': \'QUORUM\', \'required_replicas\': 2, \'alive_replicas\': 1}')})
command terminated with exit code 2
```
**Résultat : échec**

```
$ cqlsh cassandra-0  # CONSISTENCY ALL
INSERT INTO urban_mobility.scenario_demo (id, valeur, ecrit_a) VALUES ('s4-ALL', 'ALL', toTimestamp(now())); SELECT id, valeur FROM urban_mobility.scenario_demo WHERE id = 's4-ALL';
---
<stdin>:1:NoHostAvailable: ('Unable to complete the operation against any hosts', {<Host: 127.0.0.1:9042 dc1>: Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level ALL" info={\'consistency\': \'ALL\', \'required_replicas\': 3, \'alive_replicas\': 1}')})
<stdin>:1:NoHostAvailable: ('Unable to complete the operation against any hosts', {<Host: 127.0.0.1:9042 dc1>: Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level ALL" info={\'consistency\': \'ALL\', \'required_replicas\': 3, \'alive_replicas\': 1}')})
command terminated with exit code 2
```
**Résultat : échec**

Le scénario 5 a été rejoué seul, avec une étape de plus : voir [cassandra-scenario-5.md](cassandra-scenario-5.md).
