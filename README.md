# Grand Paris Express — Pipeline Data

**Problématique posée :** Le Grand Paris Express va-t-il réduire les inégalités de mobilité en banlieue ?

Ce projet mesure, commune par commune en Île-de-France, qui gagne en accessibilité avec le GPE —
et si ce sont bien les zones les plus précaires qui en bénéficient le plus.

---

## Architecture

```
Ingestion (Python)        Staging (dbt views)           Marts (dbt tables)
─────────────────         ───────────────────           ──────────────────
fetch_gtfs.py            →  stg_gtfs_stops             →  accessibilite_par_commune
fetch_insee.py           →  stg_insee_communes         →  gain_mobilite
fetch_gpe.py             →  stg_gpe_gares              →  precarite_vs_mobilite
```

Entre `stg_gtfs_stops` et `accessibilite_par_commune`, une couche **intermediate** (`int_gtfs_stops_geo`, une table) prépare les arrêts avec un index spatial : la jointure « arrêts à moins de 1 km » passe de 35 s à 0,1 s (détails dans [`db/performance_jointure_spatiale.md`](db/performance_jointure_spatiale.md)).

**Sources de données :**
- GTFS IDFM — réseau de transport actuel (arrêts, lignes)
- INSEE — dossier complet (Parquet, millésime 2023) : population, niveau de vie médian, chômage par commune IDF
- Shapefile SdGP — futures gares GPE (lignes 15/16/17/18)


---

## Structure du projet

```
gpe/
├── ingestion/        # Scripts Python de téléchargement et chargement
├── dbt/              # Transformations SQL (staging + intermediate + marts)
│   └── models/
│       ├── staging/      # Nettoyage et typage des données brutes
│       ├── intermediate/ # Préparations entre staging et marts (colonnes indexées)
│       └── marts/        # Modèles analytiques finaux
├── tests/
│   ├── unit/         # Tests unitaires (parsing, transformations)
│   └── integration/  # Tests d'intégration (données en base)
├── db/               # Fichiers DDL et scripts d'audit
│   ├── init.sql      # DDL : schémas, tables, extensions PostGIS
│   ├── health_check.sql  # Requêtes d'audit de la base
│   └── performance_jointure_spatiale.md  # Mesures avant/après de l'index spatial
├── grafana/          # Dashboards de visualisation
│   ├── dashboards/   # Fichiers JSON des dashboards Grafana
│   ├── provisioning/ # Configuration chargée automatiquement par Grafana
│   │   ├── datasources/  # Source de données PostgreSQL
│   │   └── dashboards/   # Chargement des dashboards du dossier dashboards/
│   └── queries/      # Requêtes SQL pour référence
├── docker-compose.yml
└── pytest.ini        # Configuration pytest
```

---

## Installation

### Prérequis
- Docker Desktop
- Python 3.11+
- Git
- Make (ou utiliser les commandes Docker directement)

### 1. Configurer l'environnement

```bash
cp .env.example .env
```

Ensuite, éditer `.env` pour ajouter la clé API IDFM :

```bash
nano .env
# Remplacer YOUR_API_KEY_HERE par la clé IDFM
```

**Obtenir les clés :**
- **IDFM_API_KEY** : Inscription sur https://prim.iledefrance-mobilites.fr/ (gratuit)
- **POSTGRES_PASSWORD** : Personnaliser si souhaité (défaut : `gpe`)
- **GRAFANA_ADMIN_PASSWORD** : Personnaliser si souhaité (défaut : `admin`)

Les autres valeurs (POSTGRES_USER, POSTGRES_DB, GRAFANA_ADMIN_USER) peuvent rester par défaut.

### 2. Installer les dépendances Python

```bash
python -m venv .venv
source .venv/bin/activate
pip install --upgrade pip setuptools   # versions à jour (failles corrigées)
pip install -r requirements.txt
pre-commit install
```

### 3. Démarrer les services

```bash
make docker-up
```

| Service    | URL                   |
|------------|-----------------------|
| Grafana    | http://localhost:3000 |
| PostgreSQL | localhost:5432        |

**Accès local uniquement :** les ports sont liés à `127.0.0.1` dans `docker-compose.yml`. PostgreSQL et Grafana
(mot de passe par défaut `admin`) ne sont joignables que depuis cette machine, pas depuis le réseau.

**Base neuve :** les tables sont créées automatiquement au premier démarrage (`db/init.sql`). `make db-init` reste utile pour appliquer ce script à une base qui existe déjà (par exemple pour ajouter la colonne `loaded_at`, date de chargement des tables `raw`).

Grafana est préconfiguré (source de données et dashboard), voir [Visualisation](#visualisation--dashboard-grafana).

### 4. Vérifier l'installation

```bash
# Vérifier que PostgreSQL est accessible
psql -h localhost -U gpe -d gpe -c "SELECT version();"

# Vérifier que Grafana répond
curl http://localhost:3000/api/health
```

Si tout fonctionne :
- PostgreSQL affiche sa version
- Grafana répond avec `{"status":"ok"}`

### Commandes Makefile

| Commande | Effet |
|----------|-------|
| `make all` | Lance tout le pipeline (init + ingest + dbt) |
| `make db-init` | Initialise les schémas et tables |
| `make ingest` | Télécharge et charge les données brutes |
| `make dbt-run` | Exécute les transformations dbt |
| `make dbt-test` | Valide les données dbt |
| `make test` | Lance tous les tests (unit + integration) |
| `make lint` | Vérifie le style du code |
| `make format` | Formate automatiquement le code |
| `make docker-up` | Démarre PostgreSQL + Grafana |
| `make docker-down` | Arrête les services |

### Architecture Docker

Le projet utilise Docker Compose pour isoler et versioner les dépendances d'infrastructure :

- **PostgreSQL 15 + PostGIS** : Base de données avec extension géospatiale (pour les coordonnées des gares/communes)
- **Grafana 10.3.1** : Dashboards de visualisation des données


**Commandes utiles :**
```bash
make docker-up       # Démarre PostgreSQL + Grafana
make docker-down     # Arrête les services (conserve les données)
make docker-clean    # Supprime les volumes (⚠️ perte de données)
docker ps            # Vérifie les services actifs
docker logs postgres # Logs PostgreSQL
docker logs grafana  # Logs Grafana
```

---

## Lancer le pipeline

`DATABASE_URL` est lue depuis `.env` (à ajouter si elle est absente, modèle dans `.env.example`).

```bash
make db-init       # Crée les schémas et tables
make ingest        # Télécharge et charge les données brutes
make dbt-run       # Transforme raw → staging → mart
make dbt-test      # Vérifie la qualité des données
```

Ou tout en une commande :

```bash
make all
```

**⚠️ Note sur l'ingestion :** Les téléchargements externes (INSEE, GTFS, GPE) prennent au premier lancement **environ 10 à 12 minutes** (mesuré : GTFS ≈ 8 min, INSEE ≈ 2 min dont ≈ 100 s de téléchargement), selon la connexion. Les trois fichiers téléchargés sont conservés dans `data/raw/` et réutilisés aux exécutions suivantes. Pour avoir des données à jour (le GTFS change souvent) :

```bash
make ingest FORCE_DOWNLOAD=1
```

---

## Tests

```bash
make test              # Tous les tests
make test-unit         # Tests unitaires uniquement
make test-integration  # Tests d'intégration uniquement
make coverage          # Tests unitaires + couverture (échec sous 80 %)
```

---

## Visualisation : Dashboard Grafana

**URL :** http://localhost:3000  
Connexion par défaut : `admin` / `admin`

### Configuration automatique (provisioning)

Au démarrage, Grafana lit les fichiers de `grafana/provisioning/` (montés par `docker-compose.yml`) :

| Fichier | Rôle |
|---------|------|
| `provisioning/datasources/postgres.yml` | Crée la source `PostgreSQL` (hôte `postgres:5432`, utilisateur, mot de passe et base lus dans `.env`) |
| `provisioning/dashboards/dashboards.yml` | Charge les dashboards JSON du dossier `grafana/dashboards/` |

Conséquences :
- La source et le dashboard sont en **lecture seule** dans l'interface : pour les modifier, éditer les fichiers du dépôt puis relancer Grafana (`docker compose restart grafana`).
- Le dashboard désigne la source par son nom `PostgreSQL` : ne pas renommer la source, Grafana ne démarrerait plus.

### Dashboard : "GPE — Les inégalités de mobilité vont-elles diminuer ?"

**Question centrale répondue :** Le GPE aide-t-il plus les communes pauvres que les riches ?

**7 panels — ce qu'ils montrent :**

| Panel | Visualisation | Question répondue | Données clés |
|-------|---------------|-------------------|--------------|
| **Distribution par desserte** | Pie chart | Quelle est la situation actuelle ? | Communes classées en 3 niveaux (sous-desservies / moyennement desservies / bien desservies), voir [Niveaux de desserte](#niveaux-de-desserte) |
| **Accessibilité par revenu** | Bar chart | Y a-t-il une inégalité actuelle ? | Moyenne d'arrêts/10k hab par quartile (Q1=très précaire→7.45, Q4=aisé→24.37) |
| **Communes et habitants avec une gare GPE** | Bar chart | Qui bénéficie le plus ? | Communes avec future gare GPE : Q1=27.78%, Q4=9.43% ; habitants de ces communes : Q1=45.6%, Q4=34.03% |
| **Très précaires (Q1)** | Stat | Combien de communes pauvres gagnent ? | 27.78% des communes Q1 auront une gare GPE |
| **Aisés (Q4)** | Stat | Combien de communes riches gagnent ? | 9.43% des communes Q4 auront une gare GPE |
| **Écart d'aide Q1 − Q4** | Stat | Le GPE cible-t-il plus les plus précaires ? | 27.78% - 9.43% = **+18.35 points** en faveur des plus précaires (mais voir les limites ci-dessous) |
| **Conclusion et limites** | Texte | Que conclure, et avec quelles réserves ? | Résumé nuancé, repris ci-dessous |

Les quartiles sont des **quartiles d'habitants** calculés par dbt (`quartile_revenu`, modèle `precarite_vs_mobilite`) : chaque groupe compte environ 3,1 millions d'habitants, et le dashboard ne recopie aucun seuil de revenu. Les 14 communes dont l'INSEE ne diffuse pas le revenu (857 habitants) n'ont pas de quartile et sont exclues. Les requêtes de `grafana/queries/` donnent les mêmes chiffres que le dashboard.

### Niveaux de desserte

dbt classe chaque commune (colonne `niveau_desserte` de `accessibilite_par_commune`) d'après le nombre de zones d'arrêt pour 10 000 habitants :

| Niveau | Zones d'arrêt pour 10 000 hab. | Communes |
|--------|-------------------------------|----------|
| Sous-desservie | moins de 2,76 | 172 |
| Moyennement desservie | de 2,76 à moins de 16,37 | 485 |
| Bien desservie | 16,37 et plus | 628 |

Effectifs mesurés avec le GTFS téléchargé au moment de l'analyse : ils varient un peu à chaque mise à jour du GTFS (les seuils, eux, restent fixes).

Les deux seuils sont définis **une seule fois**, dans `dbt/dbt_project.yml` ; le dashboard et les requêtes de `grafana/queries/` lisent la colonne et ne recopient aucun seuil.

**D'où viennent ces seuils ?** Ils sont **relatifs** : il n'existe pas de norme officielle. Le projet avait d'abord utilisé 10 et 50 arrêts (chiffres ronds, sans source). Quand les doublons de stations ont été supprimés (chaque station comptait environ 3,6 fois), toutes les valeurs ont baissé, et les seuils ont été recalculés pour garder **la même part de communes** dans chaque niveau (environ 13 % de sous-desservies). « Sous-desservie » veut donc dire « parmi les moins bien desservies d'Île-de-France », pas « mal desservie au sens absolu ». Les seuils sont fixes : si les données GTFS changent, les effectifs bougent un peu.

**Résultat :** le GPE **cible en priorité les communes les plus précaires** : 27,8 % des communes du quartile Q1 auront une gare, contre 9,4 % chez les plus aisées (Q4). Mais il **ne réduit pas les inégalités de façon démontrée** : les quartiles du milieu sont les moins servis (Q2 : 5,4 %, Q3 : 1,6 %), et les plus aisés (Q4) sont mieux servis qu'eux.

**Limites de l'analyse :**

- On mesure la **présence d'une gare GPE dans la commune**, pas le temps de trajet gagné ni la fréquence des trains (nous n'avons pas ces données).
- Une gare dans la commune n'est pas forcément proche de tous ses habitants.
- Les arrêts actuels sont comptés dans 1 km autour du centre de la commune : c'est une approximation.
- 50 communes très précaires et mal desservies restent sans gare GPE, contre 42 ciblées.
- On constate une corrélation, pas un effet prouvé du GPE.

---

## Qualité du code

```bash
make lint       # Vérifie black, isort, flake8
make format     # Formate le code automatiquement
make typecheck  # Vérifie les types avec mypy
make audit      # Cherche les failles connues dans les dépendances (internet requis)
```

Les hooks pre-commit s'exécutent automatiquement à chaque `git commit`.

---

## CI/CD

**GitHub Actions** s'exécute automatiquement sur chaque push/PR vers `master`.

### Pipeline

| Étape | Commande | Objectif |
|-------|----------|----------|
| **black** | Formatage du code | Vérifie que le code suit les règles de style |
| **isort** | Tri des imports | Organise les imports automatiquement |
| **mypy** | Typage statique | Détecte les erreurs de types |
| **pytest (unit + couverture)** | Tests unitaires, couverture de `ingestion/` ≥ 80 % | Valide les transformations, parsing, etc. |

### Tests d'intégration

Les tests d'intégration (qui nécessitent une vraie DB PostgreSQL) s'exécutent **localement** avant merge :

```bash
make test-integration
```

Raison : les tests d'intégration dépendent de téléchargements externes (INSEE, GTFS, GPE) qui sont fragiles en CI.

---

## Limites connues et pistes d'évolution

- **Gares de la ligne 14 non incluses** : le périmètre « GPE » est limité aux lignes 15, 16, 17 et 18. Les 9 gares du fichier source étiquetées « L14 » seule (prolongements de la ligne 14, maîtrise d'ouvrage RATP) sont écartées. Les gares d'interconnexion qui combinent plusieurs lignes (ex. `L16/L17`, `L14/L18`) sont, elles, incluses dès qu'une de leurs lignes est une ligne GPE. Évolution possible : intégrer la ligne 14 au périmètre, ce qui changerait les résultats.
- **Performance : pas de suivi automatique.** Rien n'alerte si une jointure ralentit ; seuls un test dbt (l'index spatial existe) et les temps affichés par `dbt run` servent de garde-fous. Tout est recalculé à chaque exécution (pas d'incrémental), ce qui convient à ce volume. Le format de la source GTFS n'est contrôlé que par son volume de lignes à l'ingestion. Détails et pistes dans `db/performance_jointure_spatiale.md`.
- **Source des gares GPE datée** : le shapefile de la Société du Grand Paris date du 15/12/2016 ; il n'a pas été comparé à une source plus récente.
- **Paris représentée par ses 20 arrondissements** : la commune 75056 est exclue pour ne pas compter deux fois les mêmes habitants ; chaque arrondissement est localisé par son centre (GeoAPI). L'accessibilité est mesurée à 1 km du centre de chaque commune ou arrondissement, ce qui reste une approximation pour les grandes communes.

---

## Troubleshooting

### ❌ Le port 5432 est déjà utilisé

```bash
# Trouver le processus qui occupe le port
lsof -i :5432

# Ou utiliser un port différent
docker-compose -f docker-compose.yml up -d postgres -e POSTGRES_PORT=5433
```

### ❌ PostgreSQL ne démarre pas

```bash
# Voir les logs
docker logs postgres

# Supprimer le volume et relancer
make docker-clean
make docker-up
```

### ❌ "Cannot connect to database"

```bash
# Vérifier que PostgreSQL est running
docker ps | grep postgres

# Vérifier la connexion
psql -h localhost -U gpe -d gpe -c "SELECT 1"
```

### ❌ Ingest échoue (téléchargements bloqués)

- Une panne courte est gérée automatiquement : 4 essais, avec 2, 4 puis 8 s d'attente
- Si la panne dure, relancer `make ingest` après quelques minutes : les fichiers déjà téléchargés sont réutilisés (sauf les communes de GeoAPI, redemandées à chaque fois)
- Avec `FORCE_DOWNLOAD=1`, un échec laisse l'ancien fichier en place : relancer sans l'option pour l'utiliser
- Vérifier la connexion internet

### ❌ Chargement annulé (« au moins N attendues »)

- La source a renvoyé beaucoup moins de lignes que d'habitude : les anciennes données sont conservées
- Vérifier la source, puis relancer avec `make ingest FORCE_DOWNLOAD=1`
- Les minimums sont dans `ingestion/controles.py`

### ❌ dbt échoue

```bash
# Réinstaller les dépendances
pip install -r requirements.txt --force-reinstall

# Relancer dbt
make dbt-run
```

---

