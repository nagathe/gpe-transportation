{{
    config(
        materialized='table',
        indexes=[
            {'columns': ['geog'], 'type': 'gist'},
            {'columns': ['stop_id'], 'unique': True},
        ],
    )
}}

-- =============================================================================
-- INTERMEDIATE : int_gtfs_stops_geo
-- =============================================================================
-- Objectif : préparer les zones d'arrêt pour la jointure spatiale de
--            accessibilite_par_commune (« combien d'arrêts à moins de 1 km ? »).
--
-- Source    : staging.stg_gtfs_stops
--
-- Granularité : 1 ligne par zone d'arrêt (stop_id)
--
-- Pourquoi ce modèle existe (#38, mesures dans db/performance_jointure_spatiale.md) :
--   - Avant, la jointure construisait un point « geography » pour chaque paire
--     commune × arrêt : 19,9 millions de paires, 35 s, aucun index utilisable
--     (on ne peut pas indexer une expression calculée à la volée).
--   - Ici, la colonne geog est calculée UNE fois et indexée (GiST) : PostGIS ne
--     regarde plus que les arrêts proches de chaque commune.
--
-- Pourquoi une table et pas une vue : un index ne se pose que sur une table.
-- Pourquoi pas dans le staging : le staging nettoie la source (vues, sans
-- optimisation) ; préparer et indexer pour une jointure est un rôle de couche
-- intermédiaire (convention dbt : staging → intermediate → marts).
--
-- Notes techniques :
--   - geography calcule les distances en mètres sur la sphère terrestre : exact
--     partout, sans projection à choisir. Les points de stg_gtfs_stops sont en
--     WGS84 (SRID 4326, latitude/longitude), ce que geography attend.
--   - Index GiST : structure d'arbre sur les emplacements, faite pour les
--     recherches « ce qui est proche de ce point ». L'index est déclaré dans
--     config() : dbt le recrée à chaque exécution, il ne peut donc pas manquer.
--   - stop_id est unique (test dans schema.yml) ; l'index unique le garantit
--     aussi au niveau de la base.
-- =============================================================================

select
    stop_id,
    geom::geography as geog
from {{ ref('stg_gtfs_stops') }}
