-- =============================================================================
-- TEST : les niveaux de desserte sont bien ordonnés (#69)
-- =============================================================================
-- niveau_desserte découpe arrets_pour_10000_hab en trois tranches qui ne se
-- chevauchent pas : toute commune « Sous-desservie » a moins d'arrêts que toute
-- commune « Moyennement desservie », elle-même en dessous de toute commune
-- « Bien desservie ».
-- Le test ne recopie AUCUN seuil : il compare seulement les niveaux entre eux.
-- Il échoue (renvoie une ligne) si l'ordre est cassé, par exemple si les deux
-- variables seuil_* étaient inversées dans dbt_project.yml.
-- =============================================================================

with bornes as (
    select
        niveau_desserte,
        min(arrets_pour_10000_hab) as min_arrets,
        max(arrets_pour_10000_hab) as max_arrets
    from {{ ref('accessibilite_par_commune') }}
    group by niveau_desserte
)

select
    sous.max_arrets as max_sous_desservie,
    moyen.min_arrets as min_moyennement_desservie,
    moyen.max_arrets as max_moyennement_desservie,
    bien.min_arrets as min_bien_desservie
from bornes sous
cross join bornes moyen
cross join bornes bien
where sous.niveau_desserte = 'Sous-desservie'
  and moyen.niveau_desserte = 'Moyennement desservie'
  and bien.niveau_desserte = 'Bien desservie'
  and (
      sous.max_arrets >= moyen.min_arrets
      or moyen.max_arrets >= bien.min_arrets
  )
