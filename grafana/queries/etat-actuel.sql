-- ============================================================================
-- État actuel des inégalités de mobilité en Île-de-France
-- ============================================================================
-- Analyse : Qui est mal desservi aujourd'hui ? Y a-t-il une corrélation
-- entre précarité et accessibilité ?
--
-- Les quartiles de revenu viennent de mart.precarite_vs_mobilite (quartiles
-- d'habitants calculés par dbt, #36) : aucun seuil de revenu n'est recopié ici.
-- Les 14 communes sans revenu diffusé n'ont pas de quartile et sont exclues
-- des requêtes qui en dépendent (voir conclusion.sql, Q0).
--
-- Les seuils de desserte (5 / 10 / 20 arrêts pour 10 000 habitants) restent ceux
-- d'origine : ils ne sont pas alignés sur ceux de dbt (traité dans #69).

-- Q1: Communes mal desservies (< 10 arrêts/10k hab)
SELECT
    code_commune,
    nom_commune,
    population,
    nb_arrets_actuels,
    ROUND(arrets_pour_10000_hab::numeric, 2) as arrets_par_10k,
    CASE
        WHEN arrets_pour_10000_hab < 5 THEN 'Très mal desservie'
        WHEN arrets_pour_10000_hab < 10 THEN 'Mal desservie'
        WHEN arrets_pour_10000_hab < 20 THEN 'Moyennement desservie'
        ELSE 'Bien desservie'
    END as categorie_desserte
FROM mart.accessibilite_par_commune
ORDER BY arrets_pour_10000_hab ASC;

-- Q2: Inégalité par quartile de revenu (du plus précaire au plus aisé)
SELECT
    quartile_revenu,
    COUNT(*) as nb_communes,
    ROUND(AVG(arrets_pour_10000_hab)::numeric, 2) as avg_arrets_par_10k,
    ROUND(AVG(population)::numeric, 0) as avg_population,
    MIN(arrets_pour_10000_hab) as min_arrets_par_10k,
    MAX(arrets_pour_10000_hab) as max_arrets_par_10k
FROM mart.precarite_vs_mobilite
GROUP BY quartile_revenu
ORDER BY quartile_revenu;

-- Q3: Communes du quartile le plus précaire ET mal desservies (cible du GPE ?)
SELECT
    code_commune,
    nom_commune,
    population,
    revenu_median,
    nb_arrets_actuels,
    ROUND(arrets_pour_10000_hab::numeric, 2) as arrets_par_10k,
    'Très précaire + Mal desservie' as situation
FROM mart.precarite_vs_mobilite
WHERE quartile_revenu = 'Q1 - Très précaire'
  AND arrets_pour_10000_hab < 10
ORDER BY revenu_median ASC, arrets_pour_10000_hab ASC;
