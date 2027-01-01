-- =============================================================================
-- MART : accessibilite_par_commune
-- =============================================================================
-- Objectif : Calculer le niveau d'accessibilité actuel de chaque commune
--            en comptant le nombre de zones d'arrêt (stations) de transport
--            en commun dans un rayon de 1km autour du centre de la commune.
--
-- Sources   : staging.stg_insee_communes
--             intermediate.int_gtfs_stops_geo (arrêts GTFS, geography indexée)
--
-- Granularité : 1 ligne par commune INSEE
--
-- Modifications v2 :
--   - Ajout nom_commune (lisibilité des visu)
--   - Ajout latitude, longitude, geom (nécessaires pour les cartes)
--   - geom calculée ici une seule fois, propagée aux marts suivants
--
-- Notes métier :
--   - Le rayon de 1km est une convention standard pour l'accessibilité piétonne
--   - On utilise ::geography pour un calcul de distance en mètres (pas en degrés)
--   - arrets_pour_10000_hab permet de comparer des communes de tailles différentes
-- =============================================================================

with communes as (
    -- Toutes les communes Île-de-France avec leurs indicateurs socio-économiques
    select * from {{ ref('stg_insee_communes') }}
),

stops as (
    -- Zones d'arrêt actuelles du réseau IDFM (une station = un arrêt, cf. #6),
    -- avec leur position en geography déjà calculée et indexée (#38)
    select * from {{ ref('int_gtfs_stops_geo') }}
),

stops_par_commune as (
    select
        c.code_commune,
        c.nom_commune,        -- ajouté v2 : nom lisible pour les visu
        c.population,
        c.revenu_median,
        c.nb_chomeurs,
        c.nb_actifs,
        c.taux_chomage,       -- ratio 0-1 calculé à l'ingestion (#8)
        c.latitude,           -- ajouté v2 : coordonnées pour les cartes
        c.longitude,          -- ajouté v2 : coordonnées pour les cartes
        -- Jointure spatiale : on compte les arrêts dans un rayon de 1km
        -- autour du centroïde de chaque commune
        count(s.stop_id) as nb_arrets_actuels
    from communes c
    -- s.geog est une vraie colonne indexée (GiST) : PostGIS trouve les arrêts
    -- proches de chaque commune sans comparer les 15 472 arrêts un par un.
    -- Le point de la commune, lui, est calculé ici : c'est le côté qui n'a pas
    -- besoin d'index (une recherche par commune, 1 285 au total).
    left join stops s
        on st_dwithin(
            st_makepoint(c.longitude, c.latitude)::geography,
            s.geog,
            1000  -- 1000 mètres = seuil piéton standard
        )
    group by
        c.code_commune,
        c.nom_commune,
        c.population,
        c.revenu_median,
        c.nb_chomeurs,
        c.nb_actifs,
        c.taux_chomage,
        c.latitude,
        c.longitude
),

avec_indicateur as (
    select
        code_commune,
        nom_commune,
        population,
        revenu_median,
        nb_chomeurs,
        nb_actifs,
        taux_chomage,
        latitude,
        longitude,
        -- geom calculée une seule fois ici et propagée aux marts aval
        -- évite de recalculer st_makepoint à chaque jointure spatiale
        st_makepoint(longitude, latitude)::geometry as geom,
        nb_arrets_actuels,
        -- Indicateur normalisé pour comparer communes de tailles différentes
        -- Ex : une commune de 10 000 hab avec 5 arrêts = 5.0
        case
            when population > 0
            then round(((nb_arrets_actuels::numeric / population) * 10000)::numeric, 2)
            else 0
        end as arrets_pour_10000_hab
    from stops_par_commune
)

-- Ce CTE existe pour une raison de syntaxe SQL : un alias (arrets_pour_10000_hab)
-- ne peut pas être réutilisé dans le select qui le crée. On calcule donc
-- l'indicateur d'abord, puis le niveau de desserte juste après.
select
    *,
    -- Niveau de desserte : le SEUL endroit où l'indicateur est comparé aux seuils
    -- (variables de dbt_project.yml, #69). gain_mobilite, precarite_vs_mobilite,
    -- le dashboard Grafana et ses requêtes lisent cette colonne : ils ne
    -- recopient aucun seuil. Les seuils sont relatifs (voir dbt_project.yml).
    case
        when arrets_pour_10000_hab < {{ var('seuil_sous_desserte') }} then 'Sous-desservie'
        when arrets_pour_10000_hab < {{ var('seuil_gain_modere') }} then 'Moyennement desservie'
        else 'Bien desservie'
    end as niveau_desserte
from avec_indicateur
