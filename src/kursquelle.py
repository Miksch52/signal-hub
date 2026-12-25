#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kursquelle: der Scorer liest seine Kurse aus dem Kursspeicher (seit 2026-12-25,
Schritt 3b des Kursspeicher-Plans). Der Eigenabruf bei Yahoo bleibt Rueckfall.

fuelle_cache() legt vor dem ersten Abruf alle TAUGLICHEN Reihen im Tages-Cache
des Scorers ab, im Format von scorer.yahoo_chart. Fuer alles, was hier fehlt,
holt der Scorer wie bisher selbst. Fehlt der Speicher ganz oder ist er kaputt,
laeuft der Scorer also unveraendert mit dem Eigenabruf.

Tauglich ist eine Reihe nur, wenn der Eigenabruf JETZT dasselbe liefern wuerde:
  1. Metadaten sind da (Name, Boerse, 52-Wochen-Marken).
  2. Der letzte Bar ist genau der letzte Handelstag, der beim Abruf schon
     abgeschlossen war. Yahoo haengt morgens manchmal einen Tag hinterher
     (Indizes am 16.12. und 23.12.2026); eine solche Reihe wuerde Handelstag
     und damit Logbuch-Schluessel den ganzen Tag lang verschieben.
  3. Seit dem Abruf hat die Boerse nicht wieder geoeffnet. Sonst fehlte der
     laufende Tag, den der Scorer nachmittags und abends braucht.
Folge: Der Speicher (Aufbau 07:37) traegt den Morgenlauf, US-Werte bis 15:30
und das ganze Wochenende. Feiertage kennt das Modul nicht, dort faellt es
einfach auf den Eigenabruf zurueck.
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import kursschatten
import kursspeicher
from ohlc_history import SPAETE_REGIONALBOERSEN, handelsschluss_mit_puffer

BERLIN = ZoneInfo("Europe/Berlin")
NEW_YORK = ZoneInfo("America/New_York")
MIN_BARS = 60               # wie scorer.yahoo_chart
NAME = "kursspeicher"       # Kennzeichen am Chart, siehe pivot_backtest.KURSQUELLE


def _markt(symbol, reihe):
    if symbol.startswith("^"):
        return "Europa" if symbol == "^STOXX" else "USA"
    return "USA" if "." not in symbol and reihe.get("w") == "USD" else "Europa"


def _eroeffnung(symbol, markt, tag):
    if markt == "USA":
        return datetime.combine(tag, time(9, 30), tzinfo=NEW_YORK)
    endung = symbol.rsplit(".", 1)[1] if "." in symbol else ""
    # Regionalboersen ab 07:30/08:00; Xetra, Paris, London 09:00 Berlin
    return datetime.combine(tag, time(7, 30) if endung in SPAETE_REGIONALBOERSEN else time(9, 0),
                            tzinfo=BERLIN)


def _werktage(start, schritt):
    tag = start
    while True:
        if tag.weekday() < 5:
            yield tag
        tag += timedelta(days=schritt)


def tauglich(symbol, reihe, jetzt):
    """True, wenn die Reihe zum Zeitpunkt jetzt so aktuell ist wie ein Eigenabruf."""
    if not reihe.get("m") or not reihe.get("d") or not reihe.get("abg"):
        return False
    abg = datetime.strptime(reihe["abg"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    if abg > jetzt:
        return False
    markt = _markt(symbol, reihe)
    letzter = next(t for t in _werktage(abg.date(), -1)
                   if handelsschluss_mit_puffer(symbol, markt, t) <= abg)
    if reihe["d"][-1] != letzter.isoformat():
        return False
    naechste = next(_eroeffnung(symbol, markt, t) for t in _werktage(letzter + timedelta(days=1), 1))
    return jetzt < naechste


def als_chart(symbol, reihe, heute):
    """Speicher-Reihe -> Chart wie scorer.yahoo_chart (gleiches 2-Jahres-Fenster,
    gleiche Luecken-Regeln). None bei weniger als MIN_BARS Bars."""
    # Yahoo zaehlt range=2y bei US-Werten ab heute, sonst ab dem letzten Bar
    # (am 25.12.2026 an 682 Werten abgeglichen).
    anker = heute if _markt(symbol, reihe) == "USA" else date.fromisoformat(reihe["d"][-1])
    try:
        ab = anker.replace(year=anker.year - 2).isoformat()
    except ValueError:                      # 29. Februar
        ab = (anker - timedelta(days=730)).isoformat()
    z = kursspeicher.f32
    out = {k: [] for k in ("closes", "volumes", "highs", "lows", "opens", "dates")}
    for d, o, h, l, c, v in zip(*(reihe[k] for k in "dohlcv")):
        if d < ab or c is None or v is None:
            continue
        c = z(c)
        out["dates"].append(d)
        out["closes"].append(c)
        out["volumes"].append(v)
        out["highs"].append(c if h is None else z(h))
        out["lows"].append(c if l is None else z(l))
        out["opens"].append(c if o is None else z(o))
    if len(out["closes"]) < MIN_BARS:
        return None
    return {"meta": dict(reihe["m"]), **out, "abgerufen": reihe["abg"], "quelle": NAME}


def fuelle_cache(cache, symbole, ordner=None, jetzt=None):
    """Ergaenzt cache["SYMBOL@heute"] fuer die angefragten Symbole (nicht den
    ganzen Speicher, der Cache wird danach mehrfach gelesen und geschrieben);
    vorhandene Eintraege bleiben. Liefert die Zahl der uebernommenen Werte und
    wirft nie."""
    try:
        jetzt = jetzt or datetime.now(timezone.utc)
        lokal = jetzt.astimezone()          # wie scorer: Ortszeit des Rechners
        speicher = kursschatten.lade_speicher(ordner or kursschatten.ORDNER)
        if not speicher:
            print("Kursquelle: kein Kursspeicher vorhanden, alles per Eigenabruf")
            return 0
        neu, symbole = {}, {s for s in symbole if s}
        for sym in sorted(symbole):
            key, reihe = f"{sym}@{lokal:%Y-%m-%d}", speicher.get(sym)
            if key in cache or not reihe or not tauglich(sym, reihe, jetzt):
                continue
            chart = als_chart(sym, reihe, lokal.date())
            if chart:
                neu[key] = chart
        cache.update(neu)
        print(f"Kursquelle: {len(neu)} von {len(symbole)} Reihen aus dem Kursspeicher, Rest per Eigenabruf")
        return len(neu)
    except Exception as ex:                 # Rueckfall: alles per Eigenabruf
        print(f"::warning title=Kursquelle::Kursspeicher nicht nutzbar "
              f"({ex.__class__.__name__}: {ex}) - Scorer holt alles selbst")
        return 0
