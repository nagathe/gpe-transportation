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

## Limites de la mesure

- **Le temps dépend de la machine.** La base tourne dans Docker avec l'image
  `postgis/postgis:15-3.4`, publiée seulement pour amd64 : sur Mac Apple Silicon
  (arm64), elle est émulée, donc plus lente. Seul le rapport avant/après compte,
  pas la valeur absolue.
- **Une seule exécution par mesure**, données en mémoire (`Buffers: shared hit`,
  aucune lecture disque). Le départ de 35 s est stable : deux mesures
  (35,05 s et 34,97 s) sont à 0,2 % d'écart.
