-- ============================================================================
-- Impact du GPE : Avant vs Après
-- ============================================================================
-- Analyse : Le GPE va-t-il réduire les inégalités ?
-- Qui gagne le plus ? Les communes précaires sont-elles aidées ?
--
-- Les quartiles de revenu viennent de mart.precarite_vs_mobilite (quartiles
-- d'habitants calculés par dbt, #36) : aucun seuil de revenu n'est recopié ici.
-- Les 14 communes sans revenu diffusé n'ont pas de quartile et sont exclues
-- (voir conclusion.sql, Q0).
--
-- « Avec GPE » = au moins une gare GPE située dans la commune. Ce n'est pas un
-- gain de temps de trajet mesuré.

-- Q1: Gain d'accessibilité par commune (avant/après GPE)
SELECT
    code_commune,
    nom_commune,
    population,
    revenu_median,
    nb_arrets_actuels as arrets_avant,
    nb_gares_gpe_futures,
    CASE
        WHEN nb_gares_gpe_futures > 0 THEN 'Avec GPE'
        ELSE 'Sans GPE'
    END as situation_gpe,
    categorie_gain,
    ROUND(arrets_pour_10000_hab::numeric, 2) as arrets_par_10k_avant,
    quartile_revenu
FROM mart.precarite_vs_mobilite
ORDER BY nb_gares_gpe_futures DESC, arrets_pour_10000_hab ASC;

-- Q2: Impact du GPE par quartile de revenu
-- Montre si le GPE aide plus les communes précaires ou aisées
SELECT
    quartile_revenu,
    COUNT(*) as nb_communes,
    COUNT(*) FILTER (WHERE nb_gares_gpe_futures > 0) as communes_avec_gpe,
    ROUND(
        (100.0 * COUNT(*) FILTER (WHERE nb_gares_gpe_futures > 0) / COUNT(*))::numeric,
        2
    ) as pct_communes_avec_gpe,
    ROUND(AVG(nb_gares_gpe_futures)::numeric, 2) as avg_nb_gares_par_commune
FROM mart.precarite_vs_mobilite
GROUP BY quartile_revenu
ORDER BY quartile_revenu;

-- Q3: Top 20 communes avec le plus grand gain de mobilité
-- Qui gagne vraiment le plus ?
SELECT
    code_commune,
    nom_commune,
    population,
    revenu_median,
    quartile_revenu,
    nb_gares_gpe_futures,
    categorie_gain,
    ROUND(arrets_pour_10000_hab::numeric, 2) as arrets_actuels_par_10k
FROM mart.precarite_vs_mobilite
WHERE nb_gares_gpe_futures > 0
ORDER BY nb_gares_gpe_futures DESC
LIMIT 20;

-- Q4: Communes du quartile le plus précaire + mal desservies : vont-elles être aidées ?
-- (seuil « mal desservie » = 10 arrêts/10k hab, seuil d'origine : à aligner sur dbt, #69)
SELECT
    code_commune,
    nom_commune,
    population,
    revenu_median,
    nb_arrets_actuels,
    ROUND(arrets_pour_10000_hab::numeric, 2) as arrets_par_10k,
    nb_gares_gpe_futures,
    categorie_gain,
    CASE
        WHEN nb_gares_gpe_futures > 0 AND arrets_pour_10000_hab < 10 THEN 'OUI - Cible du GPE'
        WHEN nb_gares_gpe_futures = 0 AND arrets_pour_10000_hab < 10 THEN 'NON - Reste mal desservie'
        ELSE 'Autre'
    END as impact_gpe
FROM mart.precarite_vs_mobilite
WHERE quartile_revenu = 'Q1 - Très précaire'
  AND arrets_pour_10000_hab < 10  -- mal desservies
ORDER BY nb_gares_gpe_futures DESC;
