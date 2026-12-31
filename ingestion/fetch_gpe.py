"""
Téléchargement et chargement des gares du Grand Paris Express en base raw.

Source  : Société du Grand Paris via data.gouv.fr — Shapefile EPSG:3949
Contenu : gares des lignes 15, 16, 17, 18 avec coordonnées GPS et métadonnées
"""

import logging
import os
import zipfile
from pathlib import Path

import geopandas as gpd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from ingestion.controles import MINIMUMS, verifier_volume
from ingestion.download import download_file, verifier_zip
from ingestion.paths import DATA_DIR

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

GPE_GARES_URL = (
    "https://static.data.gouv.fr/resources/"
    "point-de-localisation-des-gares-de-la-ligne-15-sud-et-ligne-16/"
    "20161219-110430/GPE_GARE_LOCALISATION.zip"
)

GPE_DATA_DIR = DATA_DIR / "raw" / "gpe"

# Lignes du Grand Paris Express (hors prolongements RER existants)
LIGNES_GPE = {"L15", "L16", "L17", "L18"}


def est_gare_gpe(ligne: object) -> bool:
    """Indique si une gare dessert au moins une ligne du GPE.

    Dans le shapefile, une gare d'interconnexion porte plusieurs lignes séparées
    par « / » (ex. « L16/L17 », « L14/L18 »). Elle est gardée dès qu'une de ses
    lignes est une ligne GPE ; une gare de la ligne 14 seule ne l'est pas.

    Args:
        ligne: Valeur de la colonne LIGNE du shapefile (peut être manquante).

    Returns:
        True si au moins une des lignes fait partie de LIGNES_GPE.
    """
    if not isinstance(ligne, str):
        return False
    return any(partie.strip() in LIGNES_GPE for partie in ligne.split("/"))


# ---------------------------------------------------------------------------
# Fonctions
# ---------------------------------------------------------------------------


def download_gpe(url: str, dest_dir: Path) -> Path:
    """Télécharge le ZIP des gares GPE (cache et essais : voir download.py).

    Args:
        url: URL du fichier ZIP sur data.gouv.fr.
        dest_dir: Dossier de destination.

    Returns:
        Chemin vers le ZIP.
    """
    return download_file(url, dest_dir / "gpe_gares.zip", verifier_zip, timeout=60)


def extract_gpe(zip_path: Path) -> Path:
    """Extrait le ZIP dans un sous-dossier et retourne son chemin.

    Args:
        zip_path: Chemin vers le ZIP téléchargé.

    Returns:
        Chemin vers le dossier d'extraction.
    """
    extract_dir = zip_path.parent / "extracted"
    extract_dir.mkdir(exist_ok=True)

    logger.info("Extraction du ZIP dans %s", extract_dir)
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(extract_dir)

    return extract_dir


def parse_gpe(extract_dir: Path) -> gpd.GeoDataFrame:
    """Lit le shapefile GPE, reprojette en WGS84 et filtre sur les lignes GPE.

    Args:
        extract_dir: Dossier contenant le shapefile extrait.

    Returns:
        GeoDataFrame nettoyé avec colonnes normalisées.

    Raises:
        FileNotFoundError: Si aucun .shp n'est trouvé dans le dossier.
    """
    shp_files = list(extract_dir.glob("**/*.shp"))
    if not shp_files:
        raise FileNotFoundError(f"Aucun shapefile trouvé dans {extract_dir}")

    shp_path = shp_files[0]
    logger.info("Lecture du shapefile : %s", shp_path)
    gdf = gpd.read_file(shp_path)
    logger.info("Colonnes shapefile : %s", gdf.columns.tolist())

    # Reprojection EPSG:3949 (Lambert-93 étendu) → EPSG:4326 (WGS84)
    if gdf.crs.to_epsg() != 4326:
        logger.info("Reprojection %s → EPSG:4326", gdf.crs.to_epsg())
        gdf = gdf.to_crs(epsg=4326)

    # Normalisation des colonnes
    gdf = gdf.rename(
        columns={
            "LIBELLE": "nom_gare",
            "LIGNE": "ligne_gpe",
            "CONNEX": "interconnexion",
            "producteur": "source",
        }
    )

    # Filtrage sur les lignes GPE uniquement
    avant = len(gdf)
    gdf = gdf[gdf["ligne_gpe"].map(est_gare_gpe)].copy()
    logger.info("Filtrage lignes GPE : %d → %d gares", avant, len(gdf))

    cols = ["nom_gare", "ligne_gpe", "interconnexion", "source", "geometry"]
    return gdf[cols]


def load_to_postgres(
    gdf: gpd.GeoDataFrame, engine: Engine, minimum: int = MINIMUMS["gpe_gares"]
) -> None:
    """Charge le GeoDataFrame en base dans raw.gpe_gares.
    Utilise TRUNCATE + INSERT pour préserver les vues dépendantes.
    Le chargement est atomique : en cas d'échec, les anciennes données
    restent en place.

    Args:
        gdf: GeoDataFrame des gares GPE nettoyé.
        engine: Connexion SQLAlchemy vers PostgreSQL/PostGIS.
        minimum: Nombre de gares en dessous duquel le chargement est annulé.

    Raises:
        VolumeAnormalError: Si trop peu de gares sont chargées.
    """
    logger.info("Chargement de %d gares dans raw.gpe_gares", len(gdf))
    # Une seule transaction : en cas d'échec, PostgreSQL annule aussi
    # le TRUNCATE et l'ancienne table reste intacte (#19).
    with engine.begin() as conn:
        exists = engine.dialect.has_table(conn, "gpe_gares", schema="raw")
        if exists:
            conn.execute(text("TRUNCATE TABLE raw.gpe_gares"))
        gdf.to_postgis(
            name="gpe_gares",
            con=conn,
            schema="raw",
            if_exists="append" if exists else "replace",
            index=False,
        )
        verifier_volume(conn, "gpe_gares", minimum)

    logger.info("Chargement terminé")


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------


def main(database_url: str) -> None:
    """Enchaîne téléchargement → extraction → transformation → chargement.

    Args:
        database_url: URL de connexion PostgreSQL (format SQLAlchemy).
    """
    logger.info("=== Début ingestion GPE ===")
    engine = create_engine(database_url)

    zip_path = download_gpe(GPE_GARES_URL, GPE_DATA_DIR)
    extract_dir = extract_gpe(zip_path)
    gdf = parse_gpe(extract_dir)
    load_to_postgres(gdf, engine)

    logger.info("=== Ingestion GPE terminée ===")


if __name__ == "__main__":
    main(os.environ["DATABASE_URL"])
