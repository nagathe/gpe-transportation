"""Chemins partagés par les scripts d'ingestion (#25).

Calculés à partir de l'emplacement de ce fichier, et non du dossier courant :
les scripts lisent et écrivent au même endroit d'où qu'on les lance. Le projet
doit être installé en mode éditable (pip install -r requirements.txt).
"""

from pathlib import Path

# parents[0] est le dossier ingestion/, parents[1] la racine du projet
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
