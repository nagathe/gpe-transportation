-- Crée les schémas utilisés par le pipeline
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS mart;

-- Active PostGIS (nécessite superuser)
CREATE EXTENSION IF NOT EXISTS postgis CASCADE;
CREATE EXTENSION IF NOT EXISTS postgis_topology CASCADE;

-- ===== GTFS =====
CREATE TABLE IF NOT EXISTS raw.gtfs_stops (
    stop_id VARCHAR(50) PRIMARY KEY,
    stop_code VARCHAR(50),
    stop_name VARCHAR(255),
    stop_desc TEXT,
    stop_lat DECIMAL(10, 8),
    stop_lon DECIMAL(11, 8),
    location_type INT,
    parent_station VARCHAR(50),
    stop_timezone VARCHAR(50),
    wheelchair_boarding INT
);
-- routes, trips et stop_times ne sont pas chargés (inutilisés par dbt, #21).

-- ===== INSEE COMMUNES =====
CREATE TABLE IF NOT EXISTS raw.insee_communes (
    code_commune TEXT PRIMARY KEY,
    population DOUBLE PRECISION,
    revenu_median DOUBLE PRECISION,
    nb_chomeurs DOUBLE PRECISION,
    nb_actifs DOUBLE PRECISION,
    nb_menages DOUBLE PRECISION,
    taux_chomage DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    latitude DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_insee_communes_geo
    ON raw.insee_communes (latitude, longitude);

CREATE INDEX IF NOT EXISTS idx_insee_communes_revenu_median
    ON raw.insee_communes (revenu_median);

CREATE INDEX IF NOT EXISTS idx_insee_communes_taux_chomage
    ON raw.insee_communes (taux_chomage);

-- ===== COMMUNE NAMES =====
CREATE TABLE IF NOT EXISTS raw.commune_names (
    code_commune TEXT PRIMARY KEY,
    nom_commune TEXT
);

CREATE INDEX IF NOT EXISTS idx_commune_names_nom_commune
    ON raw.commune_names (nom_commune);

-- ===== GPE GARES =====
CREATE TABLE IF NOT EXISTS raw.gpe_gares (
    nom_gare TEXT,
    ligne_gpe TEXT,
    interconnexion TEXT,
    source TEXT,
    geometry GEOMETRY(Point, 4326)
);
CREATE INDEX IF NOT EXISTS idx_gpe_gares_geometry
    ON raw.gpe_gares USING GIST (geometry);

CREATE INDEX IF NOT EXISTS idx_gpe_gares_ligne_gpe
    ON raw.gpe_gares (ligne_gpe);

-- Les géométries analytiques GTFS sont construites dans dbt/models/staging.

-- ===== DATE DE CHARGEMENT (#28) =====
-- loaded_at : moment où la ligne a été chargée, rempli par PostgreSQL.
-- ALTER TABLE et non une colonne dans CREATE TABLE : « IF NOT EXISTS » ne
-- modifie pas une table déjà créée. La colonne est d'abord ajoutée SANS valeur
-- par défaut : les lignes déjà en base restent vides (date inconnue) au lieu de
-- recevoir une date fausse.
ALTER TABLE raw.gtfs_stops ADD COLUMN IF NOT EXISTS loaded_at TIMESTAMPTZ;
ALTER TABLE raw.gtfs_stops ALTER COLUMN loaded_at SET DEFAULT now();
ALTER TABLE raw.insee_communes ADD COLUMN IF NOT EXISTS loaded_at TIMESTAMPTZ;
ALTER TABLE raw.insee_communes ALTER COLUMN loaded_at SET DEFAULT now();
ALTER TABLE raw.commune_names ADD COLUMN IF NOT EXISTS loaded_at TIMESTAMPTZ;
ALTER TABLE raw.commune_names ALTER COLUMN loaded_at SET DEFAULT now();
ALTER TABLE raw.gpe_gares ADD COLUMN IF NOT EXISTS loaded_at TIMESTAMPTZ;
ALTER TABLE raw.gpe_gares ALTER COLUMN loaded_at SET DEFAULT now();
