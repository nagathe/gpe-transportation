"""
Les trois scripts d'ingestion suivent la même convention : main(database_url) (#26).
"""

import inspect
from types import ModuleType
from unittest.mock import patch

import pytest

from ingestion import fetch_gpe, fetch_gtfs, fetch_insee


# parametrize : le même test est lancé une fois par script
@pytest.mark.parametrize("module", [fetch_gtfs, fetch_insee, fetch_gpe])
def test_main_recoit_database_url(module: ModuleType) -> None:
    """main a un seul paramètre, nommé database_url."""
    # inspect.signature lit les paramètres sans exécuter la fonction
    assert list(inspect.signature(module.main).parameters) == ["database_url"]


def test_main_gtfs_utilise_l_url_recue(monkeypatch: pytest.MonkeyPatch) -> None:
    """main ne lit pas DATABASE_URL : seule l'URL reçue sert à se connecter."""
    # Retire DATABASE_URL le temps de ce test (raising=False : pas d'erreur
    # si elle n'existe pas)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    # patch.object remplace chaque fonction par un faux objet pendant le bloc :
    # aucun téléchargement ni accès à la base, et on peut vérifier les appels
    with (
        patch.object(fetch_gtfs, "create_engine") as mock_engine,
        patch.object(fetch_gtfs, "download_gtfs"),
        patch.object(fetch_gtfs, "extract_gtfs"),
        patch.object(fetch_gtfs, "load_to_postgres") as mock_load,
    ):
        fetch_gtfs.main("postgresql://exemple/base")

    mock_engine.assert_called_once_with("postgresql://exemple/base")
    # call_args.args[1] : 2e argument reçu par load_to_postgres, qui doit être
    # la connexion créée par le faux create_engine (return_value)
    assert mock_load.call_args.args[1] is mock_engine.return_value
