#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Feste Jahresliste der marktbewegenden Termine fuer die Wochenendausgabe
(seit 2026-12-11).

Warum eine von Hand gepflegte Liste statt eines taeglichen Abrufs: Notenbanken
und BLS veroeffentlichen ihre Termine einmal im Jahr im Voraus, die Seiten
sperren automatische Abrufe gelegentlich, und ein ausgefallener Abruf duerfte
nie eine leere Terminrubrik erzeugen, die wie "keine Termine" aussieht.

PFLEGE (einmal im Jahr, spaetestens wenn die Seite "Terminliste laeuft aus"
meldet): Termine an den QUELLEN pruefen und eintragen, GUELTIG_BIS und
GEPRUEFT setzen. Nichts schaetzen - nur, was die offizielle Seite nennt.

Stand: an den offiziellen Seiten geprueft am 2026-12-11
  Fed  https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
       (Seite "Last Update: December 09, 2026"; Termine gelten bis zur
       Bestaetigung in der jeweils vorherigen Sitzung als vorlaeufig)
  EZB  https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html
       (Entscheidungstag = Tag 2 mit Pressekonferenz)
  BLS  https://www.bls.gov/schedule/news_release/cpi.htm, empsit.htm, ppi.htm
       (Veroeffentlichung jeweils 08:30 US-Ostkuestenzeit)
Uhrzeit FOMC-Statement 14:00 US-Ostkuestenzeit: so im Fed-Presse-Feed
(press_monetary.xml, 09.12.2026 19:00 GMT) und im Handelswoche-Artifact
doppelt belegt. Fuer die EZB ist keine Uhrzeit geprueft -> keine Angabe.
"""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

GEPRUEFT = "2026-12-11"
GUELTIG_BIS = date(2027, 12, 17)       # letzter Tag, fuer den alle Quellen vollstaendig sind
WARNEN_TAGE = 60                       # so lange vorher meldet die Seite "laeuft aus"

US_OST = ZoneInfo("America/New_York")
BERLIN = ZoneInfo("Europe/Berlin")

QUELLEN = {
    "fed": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
    "ezb": "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html",
    "cpi": "https://www.bls.gov/schedule/news_release/cpi.htm",
    "jobs": "https://www.bls.gov/schedule/news_release/empsit.htm",
    "ppi": "https://www.bls.gov/schedule/news_release/ppi.htm",
}

# FOMC: (Tag 1, Tag 2 = Entscheid, mit Projektionen)
FOMC = [
    ("2026-12-08", "2026-12-09", True),
    ("2027-01-26", "2027-01-27", False),
    ("2027-03-16", "2027-03-17", True),
    ("2027-04-27", "2027-04-28", False),
    ("2027-06-08", "2027-06-09", True),
    ("2027-07-27", "2027-07-28", False),
    ("2027-09-14", "2027-09-15", True),
    ("2027-10-26", "2027-10-27", False),
    ("2027-11-16", "2027-11-17", True),
]

# EZB: Entscheidungstag (Tag 2, Pressekonferenz)
EZB = ["2026-12-17", "2027-02-04", "2027-03-18", "2027-04-29", "2027-06-10",
       "2027-07-22", "2027-09-09", "2027-10-28", "2027-12-16"]

# BLS: (Veroeffentlichung, Berichtsmonat)
CPI = [("2026-12-10", "11/2026"), ("2027-01-13", "12/2026"), ("2027-02-11", "01/2027"),
       ("2027-03-10", "02/2027"), ("2027-04-13", "03/2027"), ("2027-05-12", "04/2027"),
       ("2027-06-10", "05/2027"), ("2027-07-14", "06/2027"), ("2027-08-11", "07/2027"),
       ("2027-09-14", "08/2027"), ("2027-10-14", "09/2027"), ("2027-11-10", "10/2027"),
       ("2027-12-10", "11/2027")]
JOBS = [("2026-12-04", "11/2026"), ("2027-01-08", "12/2026"), ("2027-02-05", "01/2027"),
        ("2027-03-05", "02/2027"), ("2027-04-02", "03/2027"), ("2027-05-07", "04/2027"),
        ("2027-06-04", "05/2027"), ("2027-07-02", "06/2027"), ("2027-08-06", "07/2027"),
        ("2027-09-03", "08/2027"), ("2027-10-08", "09/2027"), ("2027-11-05", "10/2027"),
        ("2027-12-03", "11/2027")]
PPI = [("2026-12-15", "11/2026"), ("2027-01-14", "12/2026"), ("2027-02-12", "01/2027"),
       ("2027-03-12", "02/2027"), ("2027-04-14", "03/2027"), ("2027-05-13", "04/2027"),
       ("2027-06-11", "05/2027"), ("2027-07-15", "06/2027"), ("2027-08-10", "07/2027"),
       ("2027-09-10", "08/2027"), ("2027-10-15", "09/2027"), ("2027-11-12", "10/2027"),
       ("2027-12-15", "11/2027")]


def berlin_zeit(tag, us_uhrzeit):
    """US-Ostkuestenzeit -> Berliner Uhrzeit 'HH:MM' (beachtet, dass USA und
    Europa die Uhr an verschiedenen Tagen umstellen)."""
    d = datetime.combine(date.fromisoformat(tag), us_uhrzeit, tzinfo=US_OST)
    return d.astimezone(BERLIN).strftime("%H:%M")


def alle_termine():
    t = []
    for tag1, tag2, sep in FOMC:
        t.append({"datum": tag1, "zeit": None, "art": "notenbank", "region": "USA",
                  "titel": "FOMC-Sitzung, Tag 1", "quelle": QUELLEN["fed"]})
        t.append({"datum": tag2, "zeit": berlin_zeit(tag2, time(14, 0)), "art": "notenbank", "region": "USA",
                  "titel": "Fed-Zinsentscheid" + (" mit Projektionen" if sep else ""),
                  "hinweis": "Pressekonferenz 30 Min. später", "quelle": QUELLEN["fed"]})
    for tag in EZB:
        t.append({"datum": tag, "zeit": None, "art": "notenbank", "region": "Europa",
                  "titel": "EZB-Zinsentscheid", "hinweis": "mit Pressekonferenz", "quelle": QUELLEN["ezb"]})
    for liste, titel, q in ((CPI, "US-Verbraucherpreise (CPI)", "cpi"),
                            (JOBS, "US-Arbeitsmarktbericht", "jobs"),
                            (PPI, "US-Erzeugerpreise (PPI)", "ppi")):
        for tag, monat in liste:
            t.append({"datum": tag, "zeit": berlin_zeit(tag, time(8, 30)), "art": "konjunktur", "region": "USA",
                      "titel": f"{titel} für {monat}", "quelle": QUELLEN[q]})
    return sorted(t, key=lambda x: (x["datum"], x["zeit"] or "99"))


def termine_zwischen(von, bis):
    """Alle Termine mit von <= datum <= bis (date-Objekte)."""
    return [t for t in alle_termine() if von <= date.fromisoformat(t["datum"]) <= bis]


def laeuft_aus(bis):
    """Hinweistext, wenn die Liste bald endet, sonst None."""
    rest = (GUELTIG_BIS - bis).days
    if rest < 0:
        return f"Die Terminliste endet am {GUELTIG_BIS:%d.%m.%Y}; Termine danach fehlen. Bitte termin_kalender.py erneuern."
    if rest <= WARNEN_TAGE:
        return f"Die Terminliste läuft am {GUELTIG_BIS:%d.%m.%Y} aus. Bitte termin_kalender.py erneuern."
    return None
