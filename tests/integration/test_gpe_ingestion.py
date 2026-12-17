# tests/integration/test_gpe_ingestion.py
"""
Tests d'intégration pour l'ingestion GPE (shapefile → raw.gpe_gares).
Vérifie que la table est bien chargée avec les bonnes colonnes et données.
"""

import os

import pytest
import sqlalchemy
from sqlalchemy import text

# Ces tests lisent les vraies données chargées en base : sans DATABASE_URL,
# on ignore le fichier au lieu de planter à la collecte (#18).
if "DATABASE_URL" not in os.environ:
    pytest.skip("DATABASE_URL absent : base non configurée", allow_module_level=True)

ENGINE = sqlalchemy.create_engine(os.environ["DATABASE_URL"])

# Colonnes produites par fetch_gpe.py (version shapefile)
EXPECTED_COLUMNS = {
    "nom_gare",
    "ligne_gpe",
    "interconnexion",
    "source",
    "geometry",
}
CRITICAL_COLUMNS = ["nom_gare", "ligne_gpe"]


def test_table_exists() -> None:
    """Vérifie que la table raw.gpe_gares existe."""
    with ENGINE.connect() as conn:
        result = conn.execute(
            text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'raw' AND table_name = 'gpe_gares'
                )
            """
            )
        )
        assert result.scalar() is True


def test_table_has_rows() -> None:
    """Vérifie que la table contient des données."""
    with ENGINE.connect() as conn:
        result = conn.execute(text("SELECT COUNT(*) FROM raw.gpe_gares"))
        count = result.scalar()
        assert count is not None and count > 0


def test_expected_columns_present() -> None:
    """Vérifie que toutes les colonnes attendues sont présentes."""
    with ENGINE.connect() as conn:
        result = conn.execute(
            text(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = 'raw' AND table_name = 'gpe_gares'
            """
            )
        )
        columns = {row[0] for row in result}
        assert EXPECTED_COLUMNS.issubset(
            columns
        ), f"Colonnes manquantes : {EXPECTED_COLUMNS - columns}"


@pytest.mark.parametrize("column", CRITICAL_COLUMNS)
def test_no_nulls_on_critical_columns(column: str) -> None:
    """Vérifie qu'il n'y a pas de NULLs dans les colonnes critiques."""
    with ENGINE.connect() as conn:
        result = conn.execute(
            text(f"SELECT COUNT(*) FROM raw.gpe_gares WHERE {column} IS NULL")
        )
        assert result.scalar() == 0, f"NULLs trouvés dans la colonne {column}"


def test_lignes_gpe_uniquement() -> None:
    """Vérifie que chaque gare dessert au moins une ligne GPE (L15-L18).

    Une gare d'interconnexion peut combiner plusieurs lignes (ex. 'L16/L17',
    'L14/L18') : elle est valide dès qu'une de ses lignes est une ligne GPE.
    """
    with ENGINE.connect() as conn:
        result = conn.execute(
            text(
                """
                SELECT DISTINCT ligne_gpe FROM raw.gpe_gares
                WHERE NOT (
                    string_to_array(ligne_gpe, '/')
                    && ARRAY['L15', 'L16', 'L17', 'L18']
                )
            """
            )
        )
        lignes_hors_gpe = [row[0] for row in result]
        msg = f"Lignes hors GPE trouvées : {lignes_hors_gpe}"
        assert lignes_hors_gpe == [], msg
