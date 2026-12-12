"""Depotbezug nie in oeffentlichen Dateien (seit 2026-12-12).

signals.json, pivot.json und top_setups.json liegen auf mts-hub.pages.dev. Bis
2026-12-12 trugen sie je Wert "im_depot" - jeder Besucher sah die offenen
Positionen. Jetzt schreibt der Scorer die Treffer nur nach pfade.DEPOT_INTERN
(ausserhalb von data/), das 📌 setzt der Browser aus dem Gist.
"""
import os
import re

HIER = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.normpath(os.path.join(HIER, "..", ".."))

OEFFENTLICHE_SCHREIBER = [
    "Signal-Hub/src/scorer.py",
    "Signal-Hub/src/pivot_screener.py",
    "Signal-Hub/src/top10.py",
    "Signal-Hub/src/wochen_dossier.py",
    "Price-Action-Hub/src/top_setups.py",
]


def test_kein_im_depot_feld_in_oeffentlichen_ausgaben():
    for rel in OEFFENTLICHE_SCHREIBER:
        p = os.path.join(WURZEL, rel)
        if not os.path.exists(p):          # Repo im Layout nicht vorhanden
            continue
        src = open(p, encoding="utf-8").read()
        assert not re.search(r"""["']im_depot["']\s*:""", src), f"{rel} schreibt im_depot"


def test_depot_intern_liegt_ausserhalb_von_data():
    import sys
    sys.path.insert(0, os.path.join(HIER, "..", "src"))
    import pfade
    assert not os.path.abspath(pfade.DEPOT_INTERN).startswith(os.path.abspath(pfade.DATA) + os.sep)
