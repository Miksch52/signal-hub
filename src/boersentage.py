#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Boersenfreie Tage: wann lohnt ein Datenlauf nicht? (seit 2026-12-26)

Frei ist ein Tag nur, wenn US-Boersen UND Xetra/Euronext geschlossen haben:
Samstag, Sonntag, 1. Januar, Karfreitag, 25. Dezember. An allen anderen
Feiertagen handelt mindestens eine Seite (Ostermontag, 1. Mai und 26.12.: USA;
Thanksgiving, 4. Juli: Europa) - dort laeuft alles weiter. Ungeplante
Schliessungen fehlen bewusst: im Zweifel laufen, nie einen Handelstag auslassen.

Wortgleich doppelt: Signal-Hub/src/boersentage.py <-> agenten/boersentage.py
(tests/test_boersentage_kopie.py). Die Nachtscans in den privaten Repos laden
diese Datei aus dem oeffentlichen signal-hub und rufen sie so auf:

  python3 boersentage.py --stunden-zurueck 24    -> "ja" (Handelstag) / "nein"
"""

import argparse
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def karfreitag(jahr):
    """Karfreitag nach der gregorianischen Osterformel (Meeus/Jones/Butcher)."""
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = divmod(b, 4)
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    monat, tag = divmod(h + l - 7 * m + 114, 31)
    return date(jahr, monat, tag + 1) - timedelta(days=2)


def ist_handelstag(tag):
    """True, wenn mindestens eine Seite (USA oder Europa) handelt."""
    if tag.weekday() >= 5 or (tag.month, tag.day) in ((1, 1), (12, 25)):
        return False
    return tag != karfreitag(tag.year)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Handelstag? Antwort: ja/nein")
    ap.add_argument("--stunden-zurueck", type=int, default=0,
                    help="Zeitpunkt vor so vielen Stunden pruefen (Berliner Datum)")
    a = ap.parse_args(argv)
    t = datetime.now(ZoneInfo("Europe/Berlin")) - timedelta(hours=a.stunden_zurueck)
    print("ja" if ist_handelstag(t.date()) else "nein")


if __name__ == "__main__":
    main()
