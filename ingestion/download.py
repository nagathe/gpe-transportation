"""Téléchargements partagés par les scripts d'ingestion (#27).

Trois règles, les mêmes pour toutes les sources :

1. Cache : un fichier déjà présent et lisible est réutilisé. Pour le
   retélécharger : make ingest FORCE_DOWNLOAD=1
2. Nouvel essai : après une panne momentanée, on réessaie en attendant de
   plus en plus longtemps (2 s, 4 s, 8 s). C'est le « backoff ».
3. Intégrité : on télécharge dans un fichier temporaire « .part », on le
   vérifie, et seulement ensuite il remplace le fichier final.
"""

import logging
import os
import time
import zipfile
import zlib
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, TypeVar

import pyarrow.parquet as pq
import requests

logger = logging.getLogger(__name__)

# Attentes en secondes entre deux essais : 3 attentes = 4 essais au total
ATTENTES = (2, 4, 8)
CHUNK_SIZE = 1024 * 1024  # 1 Mo

# TypeVar : « avec_reessais renvoie le même type que la fonction reçue »
T = TypeVar("T")


class FichierInvalideError(Exception):
    """Le fichier téléchargé est abîmé ou n'est pas au format attendu."""


def _est_temporaire(erreur: Exception) -> bool:
    """Indique si réessayer a une chance de réussir.

    Une erreur 404 (adresse inexistante) reviendrait à l'identique : inutile
    d'insister. Une erreur 5xx (serveur en panne) ou 429 (trop de demandes)
    peut disparaître quelques secondes plus tard.
    """
    if isinstance(erreur, requests.HTTPError):
        if erreur.response is None:
            return False
        code = erreur.response.status_code
        return code == 429 or code >= 500
    # Les autres erreurs interceptées (réseau, délai, fichier abîmé) passent
    return True


def avec_reessais(action: Callable[[], T], description: str) -> T:
    """Exécute action, et la relance après une erreur momentanée.

    Args:
        action: Fonction sans argument à exécuter.
        description: Texte affiché dans les logs (souvent l'URL).

    Returns:
        Le résultat de action.

    Raises:
        requests.RequestException: Si la panne persiste après tous les essais,
            ou tout de suite si réessayer ne sert à rien (ex. 404).
        FichierInvalideError: Si le fichier reçu reste abîmé.
    """
    # None marque le dernier essai : plus d'attente après lui
    for essai, attente in enumerate((*ATTENTES, None), start=1):
        try:
            return action()
        except (requests.RequestException, FichierInvalideError) as erreur:
            if attente is None or not _est_temporaire(erreur):
                logger.error("Échec (%s) : %s", description, erreur)
                if _est_temporaire(erreur):
                    logger.error(
                        "Source toujours indisponible après %d essais. "
                        "Relance « make ingest » plus tard.",
                        essai,
                    )
                raise
            logger.warning(
                "Essai %d raté (%s) : %s. Nouvel essai dans %d s",
                essai,
                description,
                erreur,
                attente,
            )
            time.sleep(attente)
    raise AssertionError("inaccessible")  # pour mypy : la boucle sort toujours


def verifier_zip(path: Path) -> None:
    """Vérifie qu'un ZIP est lisible et que son contenu n'est pas abîmé.

    Raises:
        FichierInvalideError: Si le ZIP est illisible ou corrompu.
    """
    try:
        with zipfile.ZipFile(path) as z:
            # testzip relit chaque fichier et renvoie le premier abîmé
            abime = z.testzip()
    # zlib.error : données compressées abîmées ; EOFError : données coupées
    except (zipfile.BadZipFile, zlib.error, EOFError) as e:
        raise FichierInvalideError(f"ZIP illisible : {path.name}") from e
    if abime is not None:
        raise FichierInvalideError(f"ZIP abîmé : {abime} dans {path.name}")


def verifier_parquet(path: Path) -> None:
    """Vérifie qu'un fichier Parquet est complet.

    La description d'un Parquet est écrite à la FIN du fichier : la lire
    suffit à détecter un téléchargement coupé.

    Raises:
        FichierInvalideError: Si le fichier n'est pas un Parquet lisible.
    """
    try:
        pq.read_metadata(path)  # type: ignore[no-untyped-call]
    except (OSError, ValueError) as e:  # erreurs levées par pyarrow
        raise FichierInvalideError(f"Parquet illisible : {path.name}") from e


def download_file(
    url: str,
    dest: Path,
    verifier: Callable[[Path], None],
    timeout: int,
) -> Path:
    """Télécharge un fichier, sauf s'il est déjà là et lisible.

    En cas d'échec, l'ancien fichier (s'il existe) n'est pas touché.

    Args:
        url: Adresse du fichier.
        dest: Chemin final du fichier.
        verifier: Contrôle d'intégrité (verifier_zip ou verifier_parquet).
        timeout: Secondes sans réponse avant d'abandonner un essai.

    Returns:
        Le chemin du fichier (dest).
    """
    forcer = os.environ.get("FORCE_DOWNLOAD") == "1"
    if dest.exists() and not forcer:
        try:
            verifier(dest)
        except FichierInvalideError as e:
            logger.warning("Fichier en cache inutilisable, à reprendre : %s", e)
        else:
            # st_mtime : date de dernière écriture du fichier, donc de son
            # téléchargement
            logger.info(
                "Fichier du %s réutilisé : %s. Pour le rafraîchir : "
                "make ingest FORCE_DOWNLOAD=1",
                date.fromtimestamp(dest.stat().st_mtime).strftime("%d/%m/%Y"),
                dest,
            )
            return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_name(dest.name + ".part")

    def un_essai() -> None:
        # stream=True : le fichier arrive par morceaux, sans tout garder en mémoire
        with requests.get(url, stream=True, timeout=timeout) as response:
            response.raise_for_status()
            with tmp_path.open("wb") as f:
                for morceau in response.iter_content(chunk_size=CHUNK_SIZE):
                    f.write(morceau)
        verifier(tmp_path)

    logger.info("Téléchargement depuis %s", url)
    try:
        avec_reessais(un_essai, url)
        # replace renomme d'un seul coup : jamais de fichier final à moitié écrit
        tmp_path.replace(dest)
    finally:
        # Après un succès le .part n'existe plus ; après un échec, on le retire
        tmp_path.unlink(missing_ok=True)

    logger.info("Fichier sauvegardé : %s (%.1f Mo)", dest, dest.stat().st_size / 1e6)
    return dest


def get_json(url: str, timeout: int = 60) -> Any:
    """Appelle une API et retourne sa réponse JSON, avec nouveaux essais.

    Pas de cache ici : une panne plus longue que les essais arrête l'ingestion.
    """

    def un_essai() -> Any:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        return response.json()

    return avec_reessais(un_essai, url)
