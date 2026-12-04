# Cassandra : 3 nœuds, RF = 3

Cassandra garde l'historique des véhicules : un snapshot par véhicule et par collecte (toutes les
5 minutes), conservé 14 jours. Le schéma est dans
[`database/cassandra/schema.cql`](../database/cassandra/schema.cql) ; l'ETL le crée lui-même au
démarrage (`data_pipeline/cassandra_store.py`).

## 1. Topologie

| Élément | Valeur | Où |
|---|---|---|
| Nœuds | 3 pods `cassandra-0`, `cassandra-1`, `cassandra-2` (StatefulSet) | [`k8s/cassandra.yaml`](../k8s/cassandra.yaml) |
| Données | un volume persistant de 2 Gi par pod (`data-cassandra-N`) | `volumeClaimTemplates` |
| Adresses | service headless `cassandra` : chaque nœud a un nom DNS stable, `cassandra-N.cassandra` | idem |
| Anneau | cluster `urban-k8s`, datacenter `dc1`, rack `rack1`, graine `cassandra-0` | variables `CASSANDRA_*` |
| Keyspace | `urban_mobility`, `SimpleStrategy`, **RF = 3** | `CASSANDRA_REPLICATION_FACTOR` dans [`k8s/configmap.yaml`](../k8s/configmap.yaml) |
| Mémoire | tas Java de 384 Mo, limite 1 Gi par nœud | pour tenir à 3 dans les 10 Go de WSL |

Les nœuds démarrent l'un après l'autre (`podManagementPolicy: OrderedReady`) : `cassandra-1`
attend que `cassandra-0` soit prêt, puis `cassandra-2` attend `cassandra-1`. Un nœud est « prêt »
quand `nodetool status` le montre `UN` (Up, Normal). Compter 2 à 3 minutes par nœud.

Avec 3 nœuds et RF = 3, **chaque nœud a une copie de toutes les lignes**.

## 2. Vérifier l'état du cluster

Dans Ubuntu :

```bash
kubectl -n urban-mobility get pods -l app=cassandra
kubectl -n urban-mobility exec cassandra-0 -- nodetool status urban_mobility
```

Lecture de `nodetool status urban_mobility` :

```
Datacenter: dc1
===============
Status=Up/Down
|/ State=Normal/Leaving/Joining/Moving
--  Address     Load     Tokens  Owns (effective)  Host ID   Rack
UN  10.42.0.21  1.2 MiB  16      100.0%            ...       rack1
UN  10.42.0.25  1.1 MiB  16      100.0%            ...       rack1
UN  10.42.0.28  1.1 MiB  16      100.0%            ...       rack1
```

- `UN` : le nœud est joignable (Up) et dans l'anneau (Normal). `DN` = Down.
- `Owns (effective)` : la part des données dont ce nœud a une copie, **en tenant compte du RF du
  keyspace**. Avec RF = 3 sur 3 nœuds : 100 % chacun. Sans nom de keyspace, la commande ne peut pas
  tenir compte du RF et affiche la part de l'anneau (environ 33 % chacun).
- Pour voir sur quels nœuds vit une ligne précise :
  `nodetool getendpoints urban_mobility vehicle_snapshots '<bike_id>:<AAAA-MM-JJ>'` (3 adresses).

## 3. Passage de 1 à 3 nœuds

Avant ce ticket, le keyspace avait été créé en RF = 1 sur un seul nœud. `CREATE KEYSPACE IF NOT
EXISTS` ne modifie pas un keyspace existant : l'ETL lit donc le RF actuel dans
`system_schema.keyspaces` et, s'il diffère de `CASSANDRA_REPLICATION_FACTOR`, lance une fois
`ALTER KEYSPACE ... 'replication_factor': 3` (rien à chaque collecte sinon).

L'`ALTER` vaut pour les nouvelles écritures. Pour recopier l'historique déjà écrit sur les deux
nouveaux nœuds, une fois les 3 nœuds `UN` :

```bash
kubectl -n urban-mobility exec cassandra-0 -- nodetool repair -full urban_mobility
```

## 4. RF et niveau de cohérence : deux réglages différents

| | **Facteur de réplication (RF)** | **Niveau de cohérence (CL)** |
|---|---|---|
| Question | Combien de copies de chaque ligne ? | Combien de copies doivent répondre pour cette requête ? |
| Réglé | une fois, sur le keyspace | à chaque requête, par le client (`CONSISTENCY` dans cqlsh) |
| Ici | 3 | `ONE`, `QUORUM` ou `ALL` |
| Effet | durabilité : combien de nœuds on peut perdre sans perdre de données | compromis entre disponibilité, latence et fraîcheur de la lecture |

Le RF dit **où sont les données** ; le CL dit **combien de réponses on attend** avant de répondre
au client. Une écriture part toujours vers les 3 réplicas, même en `ONE` : le CL fixe seulement le
nombre d'accusés de réception attendus.

Avec RF = 3 :

| CL | Réponses attendues | Nœuds qu'on peut perdre | Remarque |
|---|---|---|---|
| `ONE` | 1 | 2 | le plus disponible ; une lecture peut tomber sur une copie en retard |
| `QUORUM` | 2 (majorité de 3) | 1 | `QUORUM` en écriture + `QUORUM` en lecture : 2 + 2 > 3, la lecture voit toujours la dernière écriture |
| `ALL` | 3 | 0 | le plus strict : un seul nœud absent fait échouer la requête |

La règle à retenir : **lecture toujours à jour si CL écriture + CL lecture > RF**.

L'ETL écrit avec le niveau par défaut du driver Python (`LOCAL_ONE`) : la collecte continue même
avec deux nœuds absents, et les copies manquantes sont rattrapées ensuite (hinted handoff, repair).
Les cinq scénarios qui le démontrent sur le cluster, avec leurs résultats : [cassandra-scenarios.md](cassandra-scenarios.md).
