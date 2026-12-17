-- =============================================================================
-- JEU DE TEST MINIMAL pour la CI (#33)
-- =============================================================================
-- Remplit les 4 tables raw avec des données FICTIVES, juste assez pour que
-- `dbt build` (modèles + tests) passe sur une base vide.
--
-- ATTENTION : à charger uniquement sur une base jetable (CI, base de test).
-- Ne jamais le charger sur la vraie base : il ajouterait des communes fictives.
--
-- Chargement : psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/fixtures/raw_minimal.sql
-- (ON_ERROR_STOP=1 est nécessaire pour que le garde-fou ci-dessous arrête le script)
--
-- Ce que le jeu permet de vérifier :
--   - 12 communes de 10 000 habitants, revenus croissants : chaque quartile de
--     revenu en regroupe exactement 3 (25 % des habitants), comme le test
--     dbt/tests/assert_quartiles_revenu_equilibres.sql l'exige (20 à 30 %) ;
--   - T13 n'a pas de revenu : elle est exclue de precarite_vs_mobilite (comme
--     les 14 communes sans revenu des vraies données) ;
--   - les communes sont espacées d'environ 3,6 km : les rayons de 1 km (arrêts)
--     et de 2 km (gares GPE) ne touchent que la commune voisine immédiate ;
--   - T10 a 17 arrêts (> 16,37 pour 10 000 hab.) : "Gain faible" ;
--     T04 en a 3 : "Gain modéré" ; T02 et T07 en ont 1 et 2 : "Fort gain" ;
--   - une ligne GTFS hors zone d'arrêt (location_type = 0) et une gare sans
--     nom sont ignorées par le staging.
-- =============================================================================

-- Garde-fou : refuse toute base dont le nom ne finit pas par _test ou _ci
-- (la vraie base s'appelle gpe).
DO $$
BEGIN
    IF current_database() !~ '(_test|_ci)$' THEN
        RAISE EXCEPTION 'Refus : la base % ne finit pas par _test ou _ci',
            current_database();
    END IF;
END
$$;

-- ===== COMMUNES (INSEE) =====
INSERT INTO raw.insee_communes
    (code_commune, population, revenu_median, nb_chomeurs, nb_actifs,
     nb_menages, taux_chomage, longitude, latitude)
VALUES
    ('T01', 10000, 14000, 500, 5000, 4000, 0.10, 2.00, 48.80),
    ('T02', 10000, 16000, 500, 5000, 4000, 0.10, 2.05, 48.80),
    ('T03', 10000, 18000, 500, 5000, 4000, 0.10, 2.10, 48.80),
    ('T04', 10000, 20000, 450, 5000, 4000, 0.09, 2.15, 48.80),
    ('T05', 10000, 22000, 450, 5000, 4000, 0.09, 2.20, 48.80),
    ('T06', 10000, 24000, 450, 5000, 4000, 0.09, 2.25, 48.80),
    ('T07', 10000, 26000, 400, 5000, 4000, 0.08, 2.30, 48.80),
    ('T08', 10000, 28000, 400, 5000, 4000, 0.08, 2.35, 48.80),
    ('T09', 10000, 30000, 400, 5000, 4000, 0.08, 2.40, 48.80),
    ('T10', 10000, 32000, 350, 5000, 4000, 0.07, 2.45, 48.80),
    ('T11', 10000, 34000, 350, 5000, 4000, 0.07, 2.50, 48.80),
    ('T12', 10000, 36000, 350, 5000, 4000, 0.07, 2.55, 48.80),
    ('T13',  5000,  NULL, 250, 2500, 2000, 0.10, 2.60, 48.80);

INSERT INTO raw.commune_names (code_commune, nom_commune)
SELECT code_commune, 'Commune test ' || substr(code_commune, 2)
FROM raw.insee_communes;

-- ===== ARRÊTS (GTFS) =====
-- Zones d'arrêt (location_type = 1) posées au centre de la commune.
INSERT INTO raw.gtfs_stops
    (stop_id, stop_name, stop_lat, stop_lon, location_type)
SELECT
    'S' || a.code || '-' || n,
    'Arrêt ' || a.code || '-' || n,
    48.80,
    a.lon,
    1
FROM (VALUES
    ('T02', 2.05, 1),
    ('T03', 2.10, 2),
    ('T04', 2.15, 3),
    ('T05', 2.20, 3),
    ('T06', 2.25, 1),
    ('T07', 2.30, 2),
    ('T08', 2.35, 3),
    ('T09', 2.40, 1),
    ('T10', 2.45, 17),
    ('T11', 2.50, 2),
    ('T12', 2.55, 3)
) AS a(code, lon, nb)
CROSS JOIN LATERAL generate_series(1, a.nb) AS n;

-- Un quai (location_type = 0) : ignoré par stg_gtfs_stops.
INSERT INTO raw.gtfs_stops
    (stop_id, stop_name, stop_lat, stop_lon, location_type)
VALUES ('QUAI-T01', 'Quai test', 48.80, 2.00, 0);

-- ===== GARES GPE =====
INSERT INTO raw.gpe_gares (nom_gare, ligne_gpe, interconnexion, source, geometry)
VALUES
    ('Gare test T02', 'L15', 'oui', 'fixture', ST_SetSRID(ST_MakePoint(2.05, 48.80), 4326)),
    ('Gare test T04', 'L16', 'non', 'fixture', ST_SetSRID(ST_MakePoint(2.15, 48.80), 4326)),
    ('Gare test T07', 'L17', 'oui', 'fixture', ST_SetSRID(ST_MakePoint(2.30, 48.80), 4326)),
    ('Gare test T10', 'L18', 'non', 'fixture', ST_SetSRID(ST_MakePoint(2.45, 48.80), 4326)),
    (NULL, 'L15', 'non', 'fixture', ST_SetSRID(ST_MakePoint(2.00, 48.80), 4326));
