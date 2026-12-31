# tests/unit/test_fetch_gpe.py
"""
Tests unitaires pour ingestion/fetch_gpe.py

On teste la logique pure (parsing shapefile, filtrage lignes GPE)
sans appel réseau ni base de données. Les dépendances externes sont mockées.
"""

import zipfile
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import geopandas as gpd
import pytest
from shapely.geometry import Point

from ingestion import fetch_gpe
from ingestion.fetch_gpe import download_gpe, est_gare_gpe, extract_gpe, parse_gpe

# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────


def make_shapefile(tmp_path: Path, rows: list[dict[str, Any]]) -> Path:
    """Crée un shapefile minimal dans tmp_path à partir d'une liste de dicts.

    Chaque dict doit contenir : LIBELLE, LIGNE, CONNEX, producteur, geometry.
    Retourne le dossier contenant le .shp.
    """
    gdf = gpd.GeoDataFrame(rows, crs="EPSG:4326")
    shp_dir = tmp_path / "shp"
    shp_dir.mkdir()
    gdf.to_file(shp_dir / "gpe.shp")
    return shp_dir


# ─────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────


@pytest.fixture
def shp_valide(tmp_path: Path) -> Path:
    """Shapefile minimal avec 2 gares GPE valides (L15 et L16)."""
    return make_shapefile(
        tmp_path,
        [
            {
                "LIBELLE": "Saint-Denis Pleyel",
                "LIGNE": "L15",
                "CONNEX": "Oui",
                "producteur": "SDGP",
                "geometry": Point(2.3536, 48.9236),
            },
            {
                "LIBELLE": "Noisy-Champs",
                "LIGNE": "L16",
                "CONNEX": "Non",
                "producteur": "SDGP",
                "geometry": Point(2.6478, 48.8402),
            },
        ],
    )


@pytest.fixture
def shp_avec_hors_gpe(tmp_path: Path) -> Path:
    """Shapefile avec 1 gare GPE et 1 hors GPE — hors GPE filtrée."""
    return make_shapefile(
        tmp_path,
        [
            {
                "LIBELLE": "Champigny Centre",
                "LIGNE": "L15",
                "CONNEX": "Non",
                "producteur": "SDGP",
                "geometry": Point(2.5149, 48.8167),
            },
            {
                "LIBELLE": "Gare du Nord",
                "LIGNE": "RER_B",  # hors GPE
                "CONNEX": "Oui",
                "producteur": "SNCF",
                "geometry": Point(2.3553, 48.8809),
            },
        ],
    )


@pytest.fixture
def shp_interconnexions(tmp_path: Path) -> Path:
    """Gares d'interconnexion : la colonne LIGNE combine plusieurs lignes."""
    return make_shapefile(
        tmp_path,
        [
            {
                "LIBELLE": "Le Bourget RER",
                "LIGNE": "L16/L17",  # deux lignes GPE
                "CONNEX": "Oui",
                "producteur": "SGP",
                "geometry": Point(2.4237, 48.9300),
            },
            {
                "LIBELLE": "Aéroport d'Orly",
                "LIGNE": "L14/L18",  # une ligne GPE sur deux
                "CONNEX": "Oui",
                "producteur": "SGP",
                "geometry": Point(2.3690, 48.7260),
            },
            {
                "LIBELLE": "Gare ligne 14 seule",
                "LIGNE": "L14",  # aucune ligne GPE
                "CONNEX": "Non",
                "producteur": "RATP",
                "geometry": Point(2.3300, 48.8800),
            },
            {
                "LIBELLE": "Champigny Centre",
                "LIGNE": "L15",
                "CONNEX": "Non",
                "producteur": "SGP",
                "geometry": Point(2.5149, 48.8167),
            },
        ],
    )


@pytest.fixture
def shp_vide(tmp_path: Path) -> Path:
    """Shapefile sans aucune gare GPE après filtrage."""
    return make_shapefile(
        tmp_path,
        [
            {
                "LIBELLE": "Gare du Nord",
                "LIGNE": "RER_B",
                "CONNEX": "Oui",
                "producteur": "SNCF",
                "geometry": Point(2.3553, 48.8809),
            }
        ],
    )


# ─────────────────────────────────────────────
# Tests parse_gpe
# ─────────────────────────────────────────────


class TestParseGpe:
    def test_retourne_geodataframe(self, shp_valide: Path) -> None:
        """parse_gpe doit retourner un GeoDataFrame."""
        result = parse_gpe(shp_valide)
        assert isinstance(result, gpd.GeoDataFrame)

    def test_nombre_lignes(self, shp_valide: Path) -> None:
        """Doit avoir autant de lignes que de gares GPE."""
        result = parse_gpe(shp_valide)
        assert len(result) == 2

    def test_colonnes_presentes(self, shp_valide: Path) -> None:
        """Le GeoDataFrame doit contenir les colonnes métier attendues."""
        result = parse_gpe(shp_valide)
        colonnes_attendues = {
            "nom_gare",
            "ligne_gpe",
            "interconnexion",
            "source",
            "geometry",
        }
        assert colonnes_attendues.issubset(set(result.columns))

    def test_filtre_hors_gpe(self, shp_avec_hors_gpe: Path) -> None:
        """Gares hors GPE doivent être filtrées."""
        result = parse_gpe(shp_avec_hors_gpe)
        assert len(result) == 1
        assert result.iloc[0]["nom_gare"] == "Champigny Centre"

    def test_garde_les_gares_a_lignes_multiples(
        self, shp_interconnexions: Path
    ) -> None:
        """Une gare L16/L17 ou L14/L18 est une gare GPE : elle doit être gardée."""
        noms = set(parse_gpe(shp_interconnexions)["nom_gare"])
        assert noms == {"Le Bourget RER", "Aéroport d'Orly", "Champigny Centre"}

    def test_ecarte_la_ligne_14_seule(self, shp_interconnexions: Path) -> None:
        """Une gare de la ligne 14 seule n'appartient pas aux lignes 15 à 18."""
        noms = set(parse_gpe(shp_interconnexions)["nom_gare"])
        assert "Gare ligne 14 seule" not in noms

    def test_conserve_la_valeur_d_origine_de_la_ligne(
        self, shp_interconnexions: Path
    ) -> None:
        """La colonne ligne_gpe garde la combinaison source (ex. 'L16/L17')."""
        result = parse_gpe(shp_interconnexions)
        bourget = result[result["nom_gare"] == "Le Bourget RER"].iloc[0]
        assert bourget["ligne_gpe"] == "L16/L17"

    def test_valeurs_nom_gare(self, shp_valide: Path) -> None:
        """Les noms de gares doivent correspondre aux données source."""
        result = parse_gpe(shp_valide)
        noms = result["nom_gare"].tolist()
        assert "Saint-Denis Pleyel" in noms
        assert "Noisy-Champs" in noms

    def test_crs_est_wgs84(self, shp_valide: Path) -> None:
        """GeoDataFrame doit être en WGS84 (EPSG:4326)."""
        result = parse_gpe(shp_valide)
        assert result.crs.to_epsg() == 4326

    def test_shapefile_absent_leve_erreur(self, tmp_path: Path) -> None:
        """Un dossier sans .shp doit lever FileNotFoundError."""
        dossier_vide = tmp_path / "vide"
        dossier_vide.mkdir()
        with pytest.raises(FileNotFoundError, match="Aucun shapefile"):
            parse_gpe(dossier_vide)

    def test_toutes_lignes_hors_gpe_leve_erreur(self, shp_vide: Path) -> None:
        """Si aucune gare ne passe le filtre GPE, on doit avoir 0 lignes."""
        result = parse_gpe(shp_vide)
        assert len(result) == 0


# ─────────────────────────────────────────────
# Tests est_gare_gpe
# ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("ligne", "attendu"),
    [
        ("L15", True),
        ("L18", True),
        ("L16/L17", True),  # interconnexion entre deux lignes GPE
        ("L14/L18", True),  # une ligne GPE suffit
        ("L15/L14", True),
        ("L14/L15/L16/L17", True),
        (" L16 / L17 ", True),  # espaces tolérés
        ("L14", False),  # ligne 14 seule : hors périmètre
        ("RER_B", False),
        ("L150", False),  # pas de correspondance partielle
        ("", False),
        (None, False),  # valeur manquante
    ],
)
def test_est_gare_gpe(ligne: object, attendu: bool) -> None:
    assert est_gare_gpe(ligne) is attendu


# ─────────────────────────────────────────────
# Tests download_gpe
# ─────────────────────────────────────────────


class TestDownloadGpe:
    def test_utilise_le_zip_en_cache(self, tmp_path: Path) -> None:
        """Un ZIP lisible déjà présent n'est pas retéléchargé."""
        zip_path = tmp_path / "gpe_gares.zip"
        with zipfile.ZipFile(zip_path, "w") as z:
            z.writestr("gpe.shp", b"fake shp")

        with patch("ingestion.download.requests.get") as mock_get:
            result = download_gpe("http://fake-url.com/gpe.zip", tmp_path)

        mock_get.assert_not_called()
        assert result == zip_path


# ─────────────────────────────────────────────
# Tests extract_gpe
# ─────────────────────────────────────────────


class TestExtractGpe:
    def test_retourne_path(self, tmp_path: Path) -> None:
        """extract_gpe doit retourner le chemin du dossier d'extraction."""
        zip_path = tmp_path / "test.zip"
        with zipfile.ZipFile(zip_path, "w") as z:
            z.writestr("gpe.shp", b"fake shp")

        result = extract_gpe(zip_path)
        assert isinstance(result, Path)
        assert result.exists()

    def test_fichiers_extraits(self, tmp_path: Path) -> None:
        """Fichiers du ZIP doivent être présents."""
        zip_path = tmp_path / "test.zip"
        with zipfile.ZipFile(zip_path, "w") as z:
            z.writestr("gpe.shp", b"fake shp")
            z.writestr("gpe.dbf", b"fake dbf")

        extract_dir = extract_gpe(zip_path)
        assert (extract_dir / "gpe.shp").exists()
        assert (extract_dir / "gpe.dbf").exists()


# ─────────────────────────────────────────────
# Reprojection et enchaînement (#41)
# ─────────────────────────────────────────────


def test_reprojette_les_coordonnees_en_wgs84(tmp_path: Path) -> None:
    """Le vrai shapefile est en EPSG:3949 (mètres) : il faut des degrés en sortie."""
    # Deux points : avec un seul, pyproj affiche un avertissement de dépréciation
    attendus = [Point(2.3536, 48.9236), Point(2.6478, 48.8402)]
    # On fabrique un fichier en 3949 à partir de points connus en degrés
    en_3949 = gpd.GeoSeries(attendus, crs="EPSG:4326").to_crs(epsg=3949)
    assert en_3949.iloc[0].x > 1000  # bien en mètres, pas en degrés
    gpd.GeoDataFrame(
        {
            "LIBELLE": ["Pleyel", "Noisy"],
            "LIGNE": ["L15", "L16"],
            "CONNEX": ["Oui", "Non"],
            "producteur": ["SGP", "SGP"],
        },
        geometry=en_3949,
    ).to_file(tmp_path / "gpe.shp")

    result = parse_gpe(tmp_path)

    assert result.crs.to_epsg() == 4326
    for obtenu, attendu in zip(result.geometry, attendus, strict=True):
        assert obtenu.x == pytest.approx(attendu.x, abs=1e-6)
        assert obtenu.y == pytest.approx(attendu.y, abs=1e-6)


def test_main_enchaine_les_etapes_dans_l_ordre() -> None:
    """Télécharger, extraire, lire, puis charger : chaque étape reçoit la précédente."""
    # Un seul faux objet « etapes » : il note tous les appels dans l'ordre
    etapes = MagicMock()
    with (
        patch.object(fetch_gpe, "create_engine", etapes.create_engine),
        patch.object(fetch_gpe, "download_gpe", etapes.download),
        patch.object(fetch_gpe, "extract_gpe", etapes.extract),
        patch.object(fetch_gpe, "parse_gpe", etapes.parse),
        patch.object(fetch_gpe, "load_to_postgres", etapes.load),
    ):
        fetch_gpe.main("postgresql://exemple/base")

    assert [appel[0] for appel in etapes.mock_calls] == [
        "create_engine",
        "download",
        "extract",
        "parse",
        "load",
    ]
    etapes.extract.assert_called_once_with(etapes.download.return_value)
    etapes.load.assert_called_once_with(
        etapes.parse.return_value, etapes.create_engine.return_value
    )
