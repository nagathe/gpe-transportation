"""
Tests des chemins de données (#25).

Les scripts sont importés depuis un autre dossier, dans un nouveau processus :
les chemins doivent rester ceux du dépôt.
"""

import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]

CODE = """
from ingestion import fetch_gpe, fetch_gtfs, fetch_insee

print(fetch_gtfs.RAW_DIR)
print(fetch_insee.INSEE_PATH)
print(fetch_gpe.GPE_DATA_DIR)
"""


def test_chemins_independants_du_dossier_courant(tmp_path: Path) -> None:
    """Lancés depuis un dossier temporaire, les chemins restent dans le dépôt."""
    resultat = subprocess.run(
        [sys.executable, "-c", CODE],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    # En cas d'échec, pytest affiche l'erreur du sous-processus
    assert resultat.returncode == 0, resultat.stderr

    raw = RACINE / "data" / "raw"
    assert resultat.stdout.splitlines() == [
        str(raw / "gtfs"),
        str(raw / "insee" / "dossier_complet.parquet"),
        str(raw / "gpe"),
    ]
