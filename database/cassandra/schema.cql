-- Schéma Cassandra (créé automatiquement par l'ETL au démarrage : data_pipeline/cassandra_store.py).
-- Le facteur de réplication vient de CASSANDRA_REPLICATION_FACTOR : 1 en local (un nœud),
-- 3 dans Kubernetes (StatefulSet de 3 nœuds). Version Kubernetes ci-dessous.

CREATE KEYSPACE IF NOT EXISTS urban_mobility
  WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 3};

-- Un snapshot par véhicule et par collecte.
-- Clé de partition (bike_id, day) : l'historique d'un véhicule sur une journée tient dans une
-- partition de taille bornée (288 lignes/jour à une collecte toutes les 5 minutes).
-- Clustering ingested_at DESC : « les dernières remontées d'un véhicule » se lisent sans tri.
-- TTL de 14 jours : l'historique ne grossit pas sans fin sur le poste de test.
CREATE TABLE IF NOT EXISTS urban_mobility.vehicle_snapshots (
    bike_id        text,
    day            date,
    ingested_at    timestamp,
    vehicle_type   text,
    lat            double,
    lon            double,
    battery_pct    double,
    range_km       double,
    is_disabled    boolean,
    is_reserved    boolean,
    is_available   boolean,
    battery_level  text,
    last_reported  timestamp,
    PRIMARY KEY ((bike_id, day), ingested_at)
) WITH CLUSTERING ORDER BY (ingested_at DESC)
  AND default_time_to_live = 1209600;
