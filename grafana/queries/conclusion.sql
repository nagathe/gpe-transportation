-- ============================================================================
-- Conclusion : Le GPE réduit-il les inégalités ?
-- ============================================================================
-- Synthèse des impacts du GPE sur les inégalités de mobilité.
--
-- Source unique : mart.precarite_vs_mobilite. Le quartile de revenu y est
-- calculé par dbt (quartiles d'HABITANTS : chaque groupe compte environ le même
-- nombre de Franciliens, #36). Les requêtes ne recopient donc aucun seuil de
-- revenu : elles lisent la colonne quartile_revenu.
--
-- Attention : « commune avec gare GPE » veut dire qu'au moins une gare est
-- située DANS la commune. Ce n'est pas un gain de temps de trajet, et pour une
-- grande commune la gare peut être loin de la plupart des habitants.

-- Q0: Communes hors analyse
-- Le revenu médian de 14 petites communes n'est pas diffusé par l'INSEE
-- (secret statistique) : elles n'ont pas de quartile et sont exclues des
-- requêtes suivantes. On affiche leur poids pour que l'exclusion soit visible.
SELECT
    COUNT(*) AS communes_exclues,
    SUM(population)::bigint AS habitants_exclus
FROM mart.accessibilite_par_commune
WHERE revenu_median IS NULL;

-- Q1: Vue synthétique par quartile de revenu
SELECT
    quartile_revenu,
    COUNT(*) AS nb_communes,
    SUM(population)::bigint AS habitants,
    ROUND(AVG(arrets_pour_10000_hab)::numeric, 2) AS avg_arrets_avant,
    COUNT(*) FILTER (WHERE nb_gares_gpe_futures > 0) AS communes_gpe,
    ROUND(
        (100.0 * COUNT(*) FILTER (WHERE categorie_gain = 'Fort gain') / COUNT(*))::numeric,
        2
    ) AS pct_fort_gain
FROM mart.precarite_vs_mobilite
GROUP BY quartile_revenu
ORDER BY quartile_revenu;

-- Q2: Part de communes avec gare GPE, quartile le plus précaire vs le plus aisé
SELECT
    quartile_revenu AS groupe,
    COUNT(*) AS nb_communes,
    COUNT(*) FILTER (WHERE nb_gares_gpe_futures > 0) AS communes_avec_gpe,
    ROUND(
        (100.0 * COUNT(*) FILTER (WHERE nb_gares_gpe_futures > 0) / COUNT(*))::numeric,
        2
    ) AS pct_aidees
FROM mart.precarite_vs_mobilite
WHERE quartile_revenu IN ('Q1 - Très précaire', 'Q4 - Aisé')
GROUP BY quartile_revenu
ORDER BY quartile_revenu;

-- Q3: Bilan final - qui a une gare GPE dans sa commune ?
-- Mesure : part des HABITANTS de chaque quartile qui vivent dans une commune
-- avec au moins une gare GPE. Les quartiles ayant le même nombre d'habitants,
-- les pourcentages se comparent directement (pas de mélange d'unités).
-- Hypothèse : tous les habitants d'une commune avec gare sont comptés comme
-- concernés, quelle que soit la distance réelle à la gare.
SELECT
    quartile_revenu,
    SUM(population)::bigint AS habitants,
    SUM(population) FILTER (WHERE nb_gares_gpe_futures > 0)::bigint AS habitants_commune_avec_gpe,
    ROUND(
        (100.0 * SUM(population) FILTER (WHERE nb_gares_gpe_futures > 0) / SUM(population))::numeric,
        2
    ) AS pct_habitants_avec_gpe
FROM mart.precarite_vs_mobilite
GROUP BY quartile_revenu
ORDER BY quartile_revenu;

-- Q4: Profils de territoire (calculés par dbt)
-- « Territoire oublié » = précaire, mal desservi, sans gare GPE.
SELECT
    profil_territoire,
    COUNT(*) AS nb_communes,
    SUM(population)::bigint AS habitants
FROM mart.precarite_vs_mobilite
GROUP BY profil_territoire
ORDER BY nb_communes DESC;
