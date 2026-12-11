#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Schrumpf-Schutz fuer die Zustands-Uploads nach R2 _state/ (seit 2026-12-11).

Hintergrund: pipeline.yml holt die Forward-Logbuecher zu Laufbeginn mit
"rclone copy ... || true" aus R2 und schreibt sie am Ende ungeprueft zurueck.
Scheitert das Holen still (Netzfehler, umgebauter Pfad), beginnt die Engine
mit einem leeren Logbuch - und der Upload am Ende ueberschreibt den in
Monaten gesammelten Bestand. R2 hat keine Versionierung, der alte Stand waere
weg. Dieser Wächter steht deshalb vor jedem Zustands-Upload:

  1. lokale Datei fehlt          -> nichts hochladen (wie bisher: rclone-Fehler)
  2. lokale Datei kein JSON      -> BLOCKIERT
  3. R2-Stand fehlt/kein JSON    -> hochladen (erster Lauf, nichts zu schuetzen)
  4. wachsende Datei (Name mit logbuch/archiv/historie/profil) mit
     mindestens MIN_UMFANG Eintraegen in R2 und lokal weniger als
     SCHRUMPF_GRENZE davon       -> BLOCKIERT
  5. sonst                       -> hochladen

Logbuecher werden nach Alter gekappt (120 Tage, CLAUDE.md) und schrumpfen
dadurch nur langsam; ein Rueckgang auf unter die Haelfte in EINEM Lauf ist
immer ein Fehler. Kleine Anti-Spam-Zustaende (state.json, pivot_state.json)
duerfen sich frei aendern und werden nur auf lesbares JSON geprueft.

Blockierte Dateien landen mit Grund in der Markerdatei (Umgebungsvariable
ZUSTAND_BLOCKIERT); der deploy-Job faerbt den Lauf am Ende rot, NACHDEM die
Daten ausgeliefert sind - der Schutz soll den Bestand retten, nicht die
Tagesdaten aufhalten.

Aufruf (eine Datei je Aufruf, damit die Upload-Zeilen in pipeline.yml ihr
Format behalten, das tests/test_regel_paritaet.py liest):
  python3 src/zustand_waechter.py <lokale Datei> r2:signalhub-magazine/_state/
Exit: 0 hochgeladen, 1 lokale Datei fehlt / rclone-Fehler, 3 blockiert.
"""

import json
import os
import re
import subprocess
import sys
import tempfile

MIN_UMFANG = 20          # darunter ist ein Schrumpfen nicht aussagekraeftig
SCHRUMPF_GRENZE = 0.5    # lokal < 50 % des R2-Stands = Datenverlust
WACHSEND = re.compile(r"logbuch|archiv|historie|profil")


def umfang(daten):
    """Anzahl Eintraege: Laenge einer Liste; bei einem Woerterbuch die
    groesste Sammlung (eigene Laenge oder die laengste Liste/Woerterbuch
    eine Ebene tiefer, z. B. {"eintraege": [...]})."""
    if isinstance(daten, list):
        return len(daten)
    if isinstance(daten, dict):
        innen = [len(v) for v in daten.values() if isinstance(v, (list, dict))]
        return max([len(daten)] + innen)
    return 0


def lies_json(pfad):
    """(True, Daten) oder (False, Fehlertext)."""
    try:
        with open(pfad, encoding="utf-8") as f:
            return True, json.load(f)
    except FileNotFoundError:
        return False, "fehlt"
    except Exception as e:  # kaputtes oder abgeschnittenes JSON
        return False, f"kein gueltiges JSON ({e.__class__.__name__})"


def pruefe(name, lokal_pfad, r2_pfad):
    """(erlaubt, Grund). r2_pfad darf fehlen (erster Lauf)."""
    ok, lokal = lies_json(lokal_pfad)
    if not ok:
        return False, f"lokale Datei {lokal}"
    ok_r2, r2 = lies_json(r2_pfad) if r2_pfad else (False, "fehlt")
    if not ok_r2:
        return True, f"R2-Stand {r2} - erster Upload"
    if not WACHSEND.search(name):
        return True, "Zustandsdatei, nur Format geprueft"
    n_lokal, n_r2 = umfang(lokal), umfang(r2)
    if n_r2 >= MIN_UMFANG and n_lokal < n_r2 * SCHRUMPF_GRENZE:
        return False, (f"geschrumpft von {n_r2} auf {n_lokal} Eintraege "
                       f"(Grenze {int(SCHRUMPF_GRENZE * 100)} %) - R2-Bestand bleibt")
    return True, f"{n_r2} -> {n_lokal} Eintraege"


def _rclone(*args):
    return subprocess.run(["rclone", *args], capture_output=True, text=True)


def melde_blockiert(name, grund):
    print(f"::error title=Zustands-Waechter::{name} NICHT nach R2 geschrieben: {grund}")
    marker = os.environ.get("ZUSTAND_BLOCKIERT")
    if marker:
        os.makedirs(os.path.dirname(os.path.abspath(marker)), exist_ok=True)
        with open(marker, "a", encoding="utf-8") as f:
            f.write(f"{name}: {grund}\n")


def hochladen(lokal_pfad, ziel):
    name = os.path.basename(lokal_pfad)
    if not os.path.exists(lokal_pfad):
        print(f"Zustands-Waechter: {name} lokal nicht vorhanden - kein Upload.")
        return 1
    ziel = ziel if ziel.endswith("/") else ziel + "/"
    with tempfile.TemporaryDirectory() as tmp:
        r2_pfad = os.path.join(tmp, name)
        # Fehlt die Datei in R2, legt copyto nichts an -> "erster Upload".
        _rclone("copyto", ziel + name, r2_pfad)
        erlaubt, grund = pruefe(name, lokal_pfad,
                                r2_pfad if os.path.exists(r2_pfad) else None)
    if not erlaubt:
        melde_blockiert(name, grund)
        return 3
    r = _rclone("copy", lokal_pfad, ziel)
    if r.returncode != 0:
        print(f"Zustands-Waechter: Upload {name} fehlgeschlagen: {r.stderr.strip()}")
        return 1
    print(f"Zustands-Waechter: {name} gesichert ({grund}).")
    return 0


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    return hochladen(argv[1], argv[2])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
