# Performance des jointures spatiales (#13, #38)

Ce fichier garde la trace des mesures : pourquoi on a modifié les jointures
spatiales, ce qui a été mesuré avant et après, et ce que la mesure ne dit pas.

## Contexte

Deux modèles dbt comptent les points proches du centre de chaque commune avec
`st_dwithin` :

| Modèle | Jointure | Rayon |
|--------|----------|-------|
| `accessibilite_par_commune` | 1 285 communes × 15 472 zones d'arrêt GTFS | 1 km |
| `gain_mobilite` | 1 285 communes × 60 gares GPE | 2 km |

## Comment reproduire la mesure

`EXPLAIN ANALYZE` exécute vraiment la requête et affiche le plan choisi par
PostgreSQL avec les temps réels. Depuis la racine du projet, avec `.env` chargé :

```bash
psql "$DATABASE_URL" -c "EXPLAIN (ANALYZE, BUFFERS) <requête>"
```

La requête mesurée est la jointure seule (sans le reste du modèle).

## Mesure de départ (#13)

Données : 1 285 communes, 15 472 zones d'arrêt (`location_type = 1`), 60 gares.

### `accessibilite_par_commune` : 35 s

```
Nested Loop Left Join  (actual time=920..34822 rows=8559 loops=1)
  Join Filter: st_dwithin((st_makepoint(c.longitude, c.latitude))::geography,
                          (st_makepoint(s.stop_lon, s.stop_lat))::geography, 1000)
  Rows Removed by Join Filter: 19873087
  -> Seq Scan on insee_communes               (rows=1285)
  -> Materialize
       -> Seq Scan on gtfs_stops              (rows=15472 par boucle, 1285 boucles)
Execution Time: 34970 ms
```

Lecture :

- **19,9 millions de paires testées** (1 285 × 15 472) pour n'en garder que 8 559.
- **Aucun index utilisé.** `st_dwithin` porte sur `st_makepoint(...)::geography`,
  une expression calculée à la volée pour chaque paire : un index ne peut pas
  la servir, puisqu'il n'existe pas de colonne à indexer.
- Le `dbt run` de ce modèle prend 33 s : la jointure est presque tout le temps.

### `gain_mobilite` : 1,1 s

Même forme (Nested Loop, cast `geography` à la volée), mais 1 285 × 60 = 77 100
paires seulement. `raw.gpe_gares` a bien un index GiST sur `geometry`, mais la
jointure fait un cast en `geography` : il n'est pas utilisé. À 1 s, cela ne
justifie aucune modification.

## Modification (#38)

Un nouveau modèle dbt, `int_gtfs_stops_geo` (couche `intermediate`), lit
`stg_gtfs_stops` et expose deux colonnes : `stop_id` et `geog` (position en
`geography`, calculée une seule fois). C'est une **table** avec un **index GiST**
sur `geog`, déclaré dans le `config()` du modèle : dbt le recrée à chaque
exécution. `accessibilite_par_commune` joint sur cette colonne.

Choix de conception :

- **Pourquoi une table** : un index ne se pose pas sur une vue.
- **Pourquoi pas dans le staging** : le staging reste des vues qui nettoient la
  source. Préparer et indexer pour une jointure est le rôle de la couche
  intermédiaire (convention dbt : staging, puis intermediate, puis marts).
- **Pourquoi `geography` et pas une projection plane** (Lambert-93) : `geography`
  donne des distances exactes en mètres sans choisir de projection. Une
  projection plane serait un peu plus rapide, mais 0,1 s suffit largement : on
  choisit l'exactitude, puis on n'optimise que si la mesure l'exige.
- **Pas d'index sur les communes** : une seule recherche par commune (1 285 au
  total), l'index ne servirait à rien.
- **`gain_mobilite` n'est pas modifié** : 1,1 s pour 77 100 paires, aucun gain
  mesurable à attendre.

## Mesure après (#38)

### `accessibilite_par_commune` : 0,11 s (35 s avant)

```
Nested Loop Left Join  (actual time=64..103 rows=8559 loops=1)
  -> Seq Scan on insee_communes                       (rows=1285)
  -> Index Scan using <index GiST> on int_gtfs_stops_geo s
       (rows=7 par boucle, 1285 boucles)
       Index Cond: geog && _st_expand(<point de la commune>, 1000)
       Filter: st_dwithin(<point de la commune>, geog, 1000)
Execution Time: 109 ms
```

| | Avant | Après |
|---|---|---|
| Temps de la jointure (`EXPLAIN ANALYZE`) | 34 970 ms | 110 ms |
| Temps du modèle dans `dbt run` | 33,5 s | 0,26 s |
| Accès aux arrêts | Seq Scan, 19,9 M de paires testées | Index Scan, environ 11 arrêts examinés par commune |

Lecture : **environ 320 fois plus rapide** sur la jointure. PostGIS ne teste plus
tous les arrêts : l'index (`Index Cond`, une comparaison de rectangles) garde
les arrêts proches, puis `st_dwithin` vérifie la distance exacte sur ce petit
groupe (`Filter`).

### Les résultats n'ont pas changé

Comparaison ligne à ligne de `mart.accessibilite_par_commune` avant et après
(code, nombre d'arrêts, arrêts pour 10 000 habitants, niveau de desserte) :
**aucune différence**, sur les 1 285 communes.

## Suivre le temps dans la durée

Rien n'alerte si une jointure ralentit. Deux garde-fous, volontairement simples :

- **`dbt run` affiche le temps de chaque modèle.** Valeurs attendues après
  cette modification : `int_gtfs_stops_geo` environ 0,3 s,
  `accessibilite_par_commune` environ 0,3 s, `gain_mobilite` environ 1,4 s.
  Un `accessibilite_par_commune` à plusieurs secondes est un signal d'alerte.
- **Le test dbt `assert_index_gist_stops_present`** échoue si l'index n'existe
  plus. Sans lui, la perte de l'index ne ferait aucune erreur : les résultats
  resteraient justes, seul le temps changerait.

Le temps de chaque modèle est aussi dans `dbt/target/run_results.json` après
chaque exécution.

## Limites de la mesure

- **Le temps dépend de la machine.** La base tourne dans Docker avec l'image
  `postgis/postgis:15-3.4`, publiée seulement pour amd64 : sur Mac Apple Silicon
  (arm64), elle est émulée, donc plus lente. Seul le rapport avant/après compte,
  pas la valeur absolue.
- **Une seule exécution par mesure**, données en mémoire (`Buffers: shared hit`,
  aucune lecture disque). Le départ de 35 s est stable : deux mesures
  (35,05 s et 34,97 s) sont à 0,2 % d'écart.

## Limites connues et pistes

Ce qui n'a pas été fait, et pourquoi. Utile pour un relecteur, ou pour revenir sur
le projet plus tard.

- **Pas d'alerte automatique de performance.** Un test dbt vérifie qu'un index
  existe, pas qu'une requête reste rapide. Piste : une commande `make perf` qui
  lit `dbt/target/run_results.json` et signale un modèle au-dessus d'un seuil.
  Un vrai suivi dans le temps demanderait un outil dédié, hors de proportion
  pour ce projet.
- **Tout est recalculé à chaque `dbt run`** (pas de modèle incrémental). Choix
  volontaire : 15 472 arrêts se reconstruisent en 0,3 s, et le GTFS est
  remplacé en bloc à chaque ingestion (pas de date de modification fiable pour
  ne traiter que les lignes changées). L'incrémental deviendrait utile avec
  plusieurs millions de lignes.
- **Le format de la source n'est que partiellement contrôlé.** À l'ingestion,
  `ingestion/controles.py` refuse un chargement avec trop peu de lignes (40 000
  minimum pour le GTFS) et `fetch_gtfs.py` vérifie la présence de `stop_id`. Un
  changement de format qui garde le même volume (colonne renommée, unité
  modifiée) ne serait détecté que par les tests dbt, après coup.
- **Le nom de l'index est un code généré par dbt** (une suite de caractères), pas
  un nom lisible. C'est pourquoi le test ne le cherche pas par son nom, mais par
  son type (GiST) sur la table.
- **Mesure sur un jeu de données unique** (les données GTFS du chargement
  actuel). Le gain dépend du nombre d'arrêts : la version sans index compare
  toutes les paires, donc son temps croît avec le nombre d'arrêts, alors que la
  version indexée ne regarde que les arrêts proches. Ce raisonnement n'a pas été
  mesuré sur un volume plus grand.
