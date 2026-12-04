-- Schéma PostgreSQL (créé automatiquement par l'ETL et l'API au démarrage, via SQLAlchemy :
-- data_pipeline/storage.py). Ce fichier en donne l'équivalent SQL pour la lecture et les tests
-- manuels.

-- État courant : une ligne par véhicule, remplacée entièrement à chaque collecte réussie.
CREATE TABLE IF NOT EXISTS vehicles_current (
    bike_id        VARCHAR(64) PRIMARY KEY,
    vehicle_type   VARCHAR(64) NOT NULL,
    lat            DOUBLE PRECISION NOT NULL,
    lon            DOUBLE PRECISION NOT NULL,
    battery_pct    DOUBLE PRECISION,          -- 0 à 100
    range_km       DOUBLE PRECISION,          -- kilomètres
    is_disabled    BOOLEAN NOT NULL,
    is_reserved    BOOLEAN NOT NULL,
    is_available   BOOLEAN NOT NULL,          -- ni désactivé ni réservé
    battery_level  VARCHAR(16) NOT NULL,      -- critique / faible / correct / inconnu
    last_reported  TIMESTAMPTZ,
    ingested_at    TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_vehicles_current_vehicle_type ON vehicles_current (vehicle_type);
CREATE INDEX IF NOT EXISTS ix_vehicles_current_is_available ON vehicles_current (is_available);
CREATE INDEX IF NOT EXISTS ix_vehicles_current_battery_level ON vehicles_current (battery_level);

-- Historique agrégé : une ligne par collecte (réussie, partielle ou en erreur).
CREATE TABLE IF NOT EXISTS ingestion_runs (
    id             SERIAL PRIMARY KEY,
    ingested_at    TIMESTAMPTZ NOT NULL,
    status         VARCHAR(16) NOT NULL,      -- ok / partiel / erreur
    message        VARCHAR(500),
    received       INTEGER NOT NULL DEFAULT 0,
    rejected       INTEGER NOT NULL DEFAULT 0,
    total          INTEGER NOT NULL DEFAULT 0,
    available      INTEGER NOT NULL DEFAULT 0,
    disabled       INTEGER NOT NULL DEFAULT 0,
    reserved       INTEGER NOT NULL DEFAULT 0,
    critical       INTEGER NOT NULL DEFAULT 0,
    low            INTEGER NOT NULL DEFAULT 0,
    avg_battery    DOUBLE PRECISION,
    avg_range_km   DOUBLE PRECISION,
    temperature    DOUBLE PRECISION,
    humidity       DOUBLE PRECISION,
    precipitation  DOUBLE PRECISION,
    wind_speed     DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS ix_ingestion_runs_ingested_at ON ingestion_runs (ingested_at);
