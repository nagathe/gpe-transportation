"""Contrôles après chargement des tables raw (#28).

Un chargement qui « réussit » avec 0 ligne, ou beaucoup moins que d'habitude,
est une panne silencieuse. Le contrôle est fait DANS la transaction du
chargement : s'il échoue, PostgreSQL annule tout (le « rollback ») et les
anciennes données restent en place.
"""

import logging

from sqlalchemy import text
from sqlalchemy.engine import Connection

logger = logging.getLogger(__name__)

# Minimum de lignes accepté par table, un peu sous les volumes observés le
# 31/12/2026 : 53 709 arrêts, 1 285 communes, 1 287 noms, 60 gares.
# À revoir si le périmètre change (ex. moins de départements).
MINIMUMS = {
    "gtfs_stops": 40_000,
    "insee_communes": 1_200,
    "commune_names": 1_200,
    "gpe_gares": 50,
}


class VolumeAnormalError(Exception):
    """La table chargée contient moins de lignes que le minimum attendu."""


def verifier_volume(conn: Connection, table: str, minimum: int) -> None:
    """Compte les lignes de raw.<table> et refuse un volume trop faible.

    À appeler à l'intérieur d'un bloc « with engine.begin() » : l'exception
    levée ici annule alors le chargement.

    Args:
        conn: Connexion de la transaction en cours.
        table: Nom de la table du schéma raw (jamais une saisie utilisateur :
            il est inséré tel quel dans la requête).
        minimum: Nombre de lignes en dessous duquel le chargement est refusé.

    Raises:
        VolumeAnormalError: Si la table a moins de lignes que le minimum.
    """
    nb = conn.execute(text(f"SELECT COUNT(*) FROM raw.{table}")).scalar_one()
    if nb < minimum:
        raise VolumeAnormalError(
            f"raw.{table} : {nb} lignes, au moins {minimum} attendues. "
            "Chargement annulé, les anciennes données sont conservées."
        )
    logger.info("raw.%s : %d lignes chargées (minimum %d)", table, nb, minimum)
