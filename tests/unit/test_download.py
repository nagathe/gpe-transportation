"""
Tests de ingestion/download.py (#27) : cache, nouveaux essais, intégrité.

Aucun accès à internet : requests.get est remplacé par un faux objet.
"""

import io
import os
import zipfile
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

from ingestion.download import (
    FichierInvalideError,
    download_file,
    get_json,
    verifier_parquet,
    verifier_zip,
)

URL = "http://fake-url.fr/fichier.zip"


def zip_en_octets(contenu: str = "bonjour") -> bytes:
    """Fabrique un ZIP valide en mémoire."""
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        z.writestr("a.txt", contenu)
    return tampon.getvalue()


def reponse(octets: bytes = b"", code: int = 200) -> MagicMock:
    """Fausse réponse HTTP, utilisable avec « with »."""
    r = MagicMock()
    r.__enter__.return_value = r
    r.iter_content.return_value = [octets]
    if code >= 400:
        erreur = requests.HTTPError(str(code), response=MagicMock(status_code=code))
        r.raise_for_status.side_effect = erreur
    return r


# autouse=True : appliqué à tous les tests du fichier sans avoir à le demander
@pytest.fixture(autouse=True)
def attente(monkeypatch: pytest.MonkeyPatch) -> Iterator[MagicMock]:
    """Remplace time.sleep (tests instantanés) et neutralise FORCE_DOWNLOAD."""
    monkeypatch.delenv("FORCE_DOWNLOAD", raising=False)
    with patch("ingestion.download.time.sleep") as mock_sleep:
        yield mock_sleep


def test_telecharge_et_ne_laisse_pas_de_part(tmp_path: Path) -> None:
    dest = tmp_path / "sous_dossier" / "f.zip"
    with patch(
        "ingestion.download.requests.get", return_value=reponse(zip_en_octets())
    ):
        download_file(URL, dest, verifier_zip, timeout=1)

    verifier_zip(dest)
    assert list(dest.parent.iterdir()) == [dest]


def test_reessaie_apres_des_pannes_momentanees(
    tmp_path: Path, attente: MagicMock
) -> None:
    """Critère de la carte : une panne courte ne casse plus l'ingestion."""
    # side_effect avec une liste : un élément par appel, dans l'ordre
    reponses = [
        requests.ConnectionError("réseau"),
        reponse(code=503),
        reponse(zip_en_octets()),
    ]
    with patch("ingestion.download.requests.get", side_effect=reponses):
        download_file(URL, tmp_path / "f.zip", verifier_zip, timeout=1)

    assert [appel.args[0] for appel in attente.call_args_list] == [2, 4]


def test_abandonne_apres_quatre_essais(tmp_path: Path) -> None:
    panne = requests.Timeout("trop long")
    with patch("ingestion.download.requests.get", side_effect=panne) as mock_get:
        with pytest.raises(requests.Timeout):
            download_file(URL, tmp_path / "f.zip", verifier_zip, timeout=1)

    assert mock_get.call_count == 4


def test_pas_de_nouvel_essai_sur_404(tmp_path: Path) -> None:
    with patch(
        "ingestion.download.requests.get", return_value=reponse(code=404)
    ) as mock_get:
        with pytest.raises(requests.HTTPError):
            download_file(URL, tmp_path / "f.zip", verifier_zip, timeout=1)

    assert mock_get.call_count == 1


def test_fichier_recu_abime_refuse(tmp_path: Path) -> None:
    dest = tmp_path / "f.zip"
    with patch("ingestion.download.requests.get", return_value=reponse(b"<html>")):
        with pytest.raises(FichierInvalideError):
            download_file(URL, dest, verifier_zip, timeout=1)

    assert list(tmp_path.iterdir()) == []


def test_cache_abime_est_retelecharge(tmp_path: Path) -> None:
    dest = tmp_path / "f.zip"
    dest.write_bytes(b"coupe en route")
    with patch(
        "ingestion.download.requests.get", return_value=reponse(zip_en_octets())
    ):
        download_file(URL, dest, verifier_zip, timeout=1)

    verifier_zip(dest)


def test_force_download_retelecharge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "f.zip"
    dest.write_bytes(zip_en_octets("ancien"))
    nouveau = zip_en_octets("nouveau")
    monkeypatch.setenv("FORCE_DOWNLOAD", "1")

    with patch("ingestion.download.requests.get", return_value=reponse(nouveau)):
        download_file(URL, dest, verifier_zip, timeout=1)

    assert dest.read_bytes() == nouveau


def test_echec_du_rafraichissement_garde_l_ancien_fichier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "f.zip"
    ancien = zip_en_octets("ancien")
    dest.write_bytes(ancien)
    monkeypatch.setenv("FORCE_DOWNLOAD", "1")

    with patch("ingestion.download.requests.get", return_value=reponse(code=500)):
        with pytest.raises(requests.HTTPError):
            download_file(URL, dest, verifier_zip, timeout=1)

    assert dest.read_bytes() == ancien


def test_get_json_reessaie(attente: MagicMock) -> None:
    ok = MagicMock()
    ok.json.return_value = [{"code": "92012"}]
    with patch(
        "ingestion.download.requests.get",
        side_effect=[requests.Timeout("GeoAPI"), ok],
    ):
        assert get_json(URL) == [{"code": "92012"}]

    assert attente.call_count == 1


def test_parquet_tronque_refuse(tmp_path: Path) -> None:
    path = tmp_path / "f.parquet"
    path.write_bytes(b"PAR1 debut sans la fin")
    with pytest.raises(FichierInvalideError):
        verifier_parquet(path)


def test_zip_abime_a_l_interieur_refuse(tmp_path: Path) -> None:
    """Le ZIP s'ouvre, mais ses données compressées sont illisibles."""
    path = tmp_path / "f.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("a.txt", "bonjour " * 1000)
    octets = bytearray(path.read_bytes())
    # Octets 35 à 44 : début des données compressées (après l'en-tête du fichier)
    octets[35:45] = b"\xff" * 10
    path.write_bytes(bytes(octets))

    with pytest.raises(FichierInvalideError):
        verifier_zip(path)


# caplog : fixture de pytest qui enregistre les messages de log du test
def test_message_apres_le_dernier_essai(caplog: pytest.LogCaptureFixture) -> None:
    with patch("ingestion.download.requests.get", side_effect=requests.Timeout("x")):
        with pytest.raises(requests.Timeout):
            get_json(URL)

    assert "toujours indisponible après 4 essais" in caplog.text


def test_message_du_cache_donne_la_date_du_fichier(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    dest = tmp_path / "f.zip"
    dest.write_bytes(zip_en_octets())
    # On antidate le fichier (date d'accès, date d'écriture)
    moment = datetime(2026, 3, 15, 12).timestamp()
    os.utime(dest, (moment, moment))
    caplog.set_level("INFO")

    download_file(URL, dest, verifier_zip, timeout=1)

    assert "Fichier du 15/03/2026 réutilisé" in caplog.text
