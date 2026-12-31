"""
Contrôles après chargement (#28), pour les tables INSEE, noms et GPE.

Base temporaire uniquement (fixture test_engine, voir conftest.py).
Le cas GTFS est dans test_gtfs_ingestion.py.
"""

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point
from sqlalchemy import text
from sqlalchemy.engine import Engine

from ingestion import fetch_gpe, fetch_insee
from ingestion.controles import VolumeAnormalError


def compter(engine: Engine, requete: str) -> int:
    """Exécute une requête COUNT et retourne le nombre."""
    with engine.connect() as conn:
        return int(conn.execute(text(requete)).scalar_one())


def gares(noms: list[str]) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {"nom_gare": noms},
        geometry=[Point(2.3, 48.8) for _ in noms],
        crs="EPSG:4326",
    )


# parametrize : le même test, une fois par table INSEE
@pytest.mark.parametrize("table", ["insee_communes", "commune_names"])
def test_volume_trop_faible_garde_les_anciennes_donnees(
    test_engine: Engine, table: str
) -> None:
    """Avec le minimum réel (1 200), une seule ligne est refusée."""
    with test_engine.begin() as conn:
        conn.execute(text(f"INSERT INTO raw.{table} (code_commune) VALUES ('ANCIEN')"))
    df = pd.DataFrame({"code_commune": ["75101"]})

    with pytest.raises(VolumeAnormalError):
        fetch_insee.load_to_postgres(df, table, test_engine)

    requete = f"SELECT COUNT(*) FROM raw.{table} WHERE code_commune = 'ANCIEN'"
    assert compter(test_engine, requete) == 1


def test_gpe_trop_peu_de_gares_est_refuse(test_engine: Engine) -> None:
    fetch_gpe.load_to_postgres(gares(["A", "B"]), test_engine, minimum=1)

    with pytest.raises(VolumeAnormalError):
        fetch_gpe.load_to_postgres(gares(["C"]), test_engine, minimum=2)

    assert compter(test_engine, "SELECT COUNT(*) FROM raw.gpe_gares") == 2


def test_loaded_at_est_rempli_pour_gpe_et_insee(test_engine: Engine) -> None:
    """Les deux autres façons de charger (géométrie, pandas) datent aussi."""
    fetch_gpe.load_to_postgres(gares(["A"]), test_engine, minimum=1)
    df = pd.DataFrame({"code_commune": ["75101"]})
    fetch_insee.load_to_postgres(df, "insee_communes", test_engine, minimum=1)

    for table in ["gpe_gares", "insee_communes"]:
        requete = f"SELECT COUNT(loaded_at) FROM raw.{table}"
        assert compter(test_engine, requete) == 1
