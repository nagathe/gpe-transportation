-- =============================================================================
-- TEST : l'index GiST des arrêts existe (#38)
-- =============================================================================
-- Sans cet index, la jointure de accessibilite_par_commune redevient lente (35 s
-- au lieu de 0,1 s, voir db/performance_jointure_spatiale.md) sans aucune
-- erreur : les résultats restent justes, seul le temps change. Rien d'autre ne
-- préviendrait de la régression.
-- Le test échoue (renvoie une ligne) si la base ne contient aucun index GiST sur
-- intermediate.int_gtfs_stops_geo, par exemple si l'option indexes de config()
-- était retirée du modèle.
--
-- Pourquoi ref() plus bas : ce test ne lit pas la table avec un select classique
-- (il interroge le catalogue pg_indexes). Sans ref(), dbt ne sait pas qu'il
-- dépend du modèle et, dans « dbt build », le lance AVANT la création de la
-- table : l'index « manque » alors à tort (échec vu en CI, #72). ref() déclare
-- la dépendance : le test passe après le modèle. Il donne aussi le schéma et le
-- nom de la table, qu'on n'écrit donc pas en dur.
-- =============================================================================

{% set stops = ref('int_gtfs_stops_geo') %}

select 'index GiST absent de {{ stops.identifier }}' as probleme
where not exists (
    select 1
    from pg_indexes
    where schemaname = '{{ stops.schema }}'
      and tablename = '{{ stops.identifier }}'
      and indexdef ilike '%using gist%'
)
