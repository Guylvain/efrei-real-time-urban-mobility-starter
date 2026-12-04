# Données : collecte, transformations et stockage

## 1. Les sources

| Source | Flux utilisé | Ce qu'on en garde |
|---|---|---|
| Dott GBFS Paris (v2.3) | `free_bike_status`, découvert via `gbfs.json` | `bike_id`, `vehicle_type_id`, `lat`, `lon`, `current_fuel_percent`, `current_range_meters`, `is_disabled`, `is_reserved`, `last_reported` |
| Open-Meteo | `/v1/forecast?current=…` sur Paris (48.8566, 2.3522) | température, humidité, précipitations, vent |

Structure réelle observée le 2026-12-04 (relevé du flux public) :

- environ 5 000 véhicules, tous de type `dott_bicycle` (vélos à assistance électrique) ;
- `current_fuel_percent` est une fraction entre 0 et 1 (de 0,09 à 1 ce jour-là) ;
- `current_range_meters` en mètres (de 2 400 à 77 330) ;
- `last_reported` en secondes POSIX ;
- aucun véhicule n'était `is_disabled` ou `is_reserved` : le flux public semble masquer les
  véhicules indisponibles. Les KPI « désactivés » et « réservés » sont donc souvent à 0, ce qui
  reflète la source et non un défaut du pipeline.
- `station_information` / `station_status` décrivent des points virtuels, pas des stations
  physiques : ils ne sont pas utilisés.

Les clients HTTP sont ceux du starter kit (`starter/api/`). Ils lèvent `GBFSError` ou
`WeatherAPIError` sur une erreur réseau, un statut HTTP en erreur, un JSON invalide ou une structure
inattendue.

## 2. La collecte périodique

`data_pipeline/run.py` enchaîne extraction, transformation et chargement.

- En local (`docker compose`), le service `etl` boucle : une collecte toutes les
  `COLLECT_INTERVAL_SECONDS` secondes (300 par défaut, le `ttl` du flux Dott).
- Dans Kubernetes, un CronJob lance `python -m data_pipeline.run --once` toutes les 5 minutes.

Une collecte ne plante jamais le service. Elle se termine avec un statut écrit dans
`ingestion_runs` :

| Statut | Quand |
|---|---|
| `ok` | véhicules et météo collectés, PostgreSQL et Cassandra écrits |
| `partiel` | véhicules écrits dans PostgreSQL, mais la météo ou Cassandra a échoué |
| `erreur` | le flux Dott est inaccessible ou invalide : rien n'est remplacé, l'état précédent reste affiché |

Au démarrage, l'ETL attend PostgreSQL et Cassandra (essais répétés), puis crée les tables et le
keyspace s'ils n'existent pas.

## 3. Les transformations (`data_pipeline/transform.py`, `data_pipeline/rules.py`)

| Règle | Détail |
|---|---|
| Identifiant | un enregistrement sans `bike_id` est écarté |
| Coordonnées | absentes, non numériques ou hors de la zone de Paris (lat 48,70–49,05, lon 2,10–2,60) : écarté |
| Indicateurs | `is_disabled` / `is_reserved` absents : faux ; illisibles : écarté |
| Batterie | `current_fuel_percent` × 100 si la valeur est entre 0 et 1 ; gardée telle quelle entre 1 et 100 ; vide sinon |
| Autonomie | `current_range_meters` / 1000, en km ; vide si négative ou illisible |
| Dates | `last_reported` (secondes POSIX ou date ISO) converti en UTC ; vide si invalide |
| Doublons | pour un même `bike_id`, on garde la remontée la plus récente |
| Disponible | `not is_disabled and not is_reserved` : **une estimation**, pas une garantie de disponibilité commerciale (le véhicule peut être hors service sans que le flux le dise) |
| Niveau | critique < 20 %, faible de 20 à moins de 40 %, correct ≥ 40 %, inconnu sans batterie |
| Météo | valeurs hors bornes physiques (ex. température hors de −50…60 °C) : vides |

Chaque collecte journalise le nombre d'enregistrements reçus, gardés et écartés par motif.

## 4. Le stockage

### PostgreSQL : l'état courant et l'historique agrégé

| Table | Contenu | Qui l'écrit / la lit |
|---|---|---|
| `vehicles_current` | une ligne par véhicule, **remplacée entièrement** à chaque collecte réussie (une transaction : suppression puis insertion) | écrite par l'ETL ; lue par l'API pour les KPI, la carte, les filtres et les répartitions |
| `ingestion_runs` | une ligne par collecte : statut, compteurs, moyennes, météo | écrite par l'ETL ; lue par l'API pour les courbes d'évolution et la date de dernière ingestion |

Pourquoi PostgreSQL ici : les requêtes du dashboard sont des filtres et des agrégats sur l'état
présent (≈ 5 000 lignes), exactement ce que fait bien une base relationnelle avec index.

Schéma : `database/postgres/schema.sql` (créé automatiquement par SQLAlchemy au démarrage).

### Cassandra : les snapshots historiques

| Table | Clé | Contenu |
|---|---|---|
| `urban_mobility.vehicle_snapshots` | partition `(bike_id, day)`, clustering `ingested_at DESC` | l'état de chaque véhicule à chaque collecte |

- **Clé de partition `(bike_id, day)`** : l'historique d'un véhicule sur une journée tient dans une
  seule partition, de taille bornée (288 lignes par jour à une collecte toutes les 5 minutes). Sans
  le jour, la partition d'un véhicule grossirait sans fin.
- **Clustering `ingested_at DESC`** : « les dernières remontées de ce véhicule » se lisent dans
  l'ordre, sans tri.
- **TTL de 14 jours** : l'historique ne remplit pas le disque du poste de test.
- Lu par l'API pour la fiche d'un véhicule (`/api/vehicles/{id}/history`), affichée au clic sur la
  carte.

Pourquoi Cassandra ici : beaucoup d'écritures (≈ 5 000 lignes toutes les 5 minutes, soit environ
1,4 million par jour), toujours en ajout, et une lecture par clé connue. C'est le cas d'usage de
Cassandra, qui réplique en plus chaque ligne sur plusieurs nœuds (RF = 3 dans le cluster).

Schéma : `database/cassandra/schema.cql`.

### La stratégie d'alimentation

Il n'y a pas de réplication entre PostgreSQL et Cassandra : **c'est l'ETL qui écrit dans les deux**,
à chaque collecte, à partir du même tableau nettoyé.

1. PostgreSQL d'abord (`vehicles_current`), parce que c'est ce que montre le dashboard.
2. Cassandra ensuite (`vehicle_snapshots`), écritures parallèles avec une requête préparée.
3. La ligne `ingestion_runs` en dernier, avec le statut final (`partiel` si Cassandra a échoué).

Si Cassandra est indisponible, le dashboard continue d'afficher l'état courant : seul l'historique
d'un véhicule répond « indisponible ».
