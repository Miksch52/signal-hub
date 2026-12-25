#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kursschatten: Abgleich Eigenabruf gegen Kursspeicher im Scorer (seit
2026-12-11, Schritt 3 des Kursspeicher-Plans).

Seit Schritt 3b (2026-12-25) liest der Scorer taugliche Reihen aus dem Speicher
(kursquelle.py) und holt nur den Rest selbst. Dieses Modul vergleicht weiter
die Schlusskurse jedes SELBST geholten Werts (nachmittags und abends fast alle)
mit dem Kursspeicher (R2 kursspeicher/<markt>.json.gz) und schreibt das
Ergebnis nach data/kursspeicher/schatten.json (die letzten 120 Laeufe).
Signale, Scores, Logbuecher und ohlc-history bleiben unberuehrt - das Modul
liest nur und schreibt nur seine eigene Datei. Jeder Fehler hier wird
geschluckt (der Scorer darf daran nie scheitern).

Umschaltkriterium war: an 5 Handelstagen in Folge Abdeckung >= 95 % und
hoechstens 0,1 % Abweichung (SCHWELLE_PCT) bei >= 99 % der verglichenen Werte;
erfuellt vom 17. bis 24.12.2026. Werte aus dem Speicher zaehlen als
"aus_speicher" und werden nicht mit sich selbst verglichen; anteil_sauber ist
None, wenn nichts zu vergleichen war.

Verglichen werden nur gemeinsame Handelstage der letzten VERGLEICH_BARS
Bars, ohne den jeweils letzten Bar (kann noch laufen). Der Speicher entsteht im
07:37-Lauf vor dem Scorer; ein spaeterer Intraday-Bar des Scorers hat kein
Gegenstueck.
"""

import gzip
import json
import os
from datetime import datetime, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
ORDNER = os.environ.get("KURSSPEICHER_DIR", os.path.join(HIER, "..", "data", "kursspeicher"))
MAERKTE = ("us", "eu", "index")
VERGLEICH_BARS = 260
SCHWELLE_PCT = 0.1
MAX_LAEUFE = 120
SCHLECHTESTE = 10


def lade_speicher(ordner=ORDNER):
    """{SYMBOL: reihe} aus allen vorhandenen Maerkten; {} wenn nichts da ist."""
    werte = {}
    for m in MAERKTE:
        pfad = os.path.join(ordner, f"{m}.json.gz")
        if not os.path.exists(pfad):
            continue
        with gzip.open(pfad, "rt", encoding="utf-8") as f:
            werte.update((json.load(f).get("werte") or {}))
    return werte


def vergleiche_wert(chart, reihe, bars=VERGLEICH_BARS):
    """Scorer-Chart (dates/closes) gegen Speicher-Reihe (d/c).
    -> (gemeinsame Tage, groesste Abweichung in %) oder (0, None)."""
    # Der jeweils letzte Bar beider Seiten kann ein laufender Handelstag sein
    # (Scorer-Slots tagsueber, Speicher bei Handstart) -> nie vergleichen.
    dates, closes = (chart.get("dates") or [])[:-1], (chart.get("closes") or [])[:-1]
    speicher = {d: c for d, c in zip((reihe.get("d") or [])[:-1], (reihe.get("c") or [])[:-1]) if c}
    n, groesste = 0, 0.0
    for d, c in list(zip(dates, closes))[-bars:]:
        s = speicher.get(d)
        if not d or not c or s is None:
            continue
        n += 1
        groesste = max(groesste, abs(c - s) / s * 100)
    return (n, round(groesste, 4)) if n else (0, None)


def abgleich(charts, speicher, jetzt=None):
    """charts = {symbol: scorer-chart}. -> ein Laufeintrag."""
    jetzt = jetzt or datetime.now(timezone.utc)
    geprueft, aus_speicher, fehlt, ohne_tage, abw = 0, 0, [], [], []
    for sym, ch in sorted(charts.items()):
        if not ch or not ch.get("closes"):
            continue
        geprueft += 1
        reihe = speicher.get(sym)
        if reihe is None:
            fehlt.append(sym)
            continue
        if ch.get("quelle") == "kursspeicher":
            aus_speicher += 1
            continue
        n, groesste = vergleiche_wert(ch, reihe)
        if not n:
            ohne_tage.append(sym)
        else:
            abw.append((groesste, sym, n))
    verglichen = len(abw)
    sauber = sum(1 for g, _, _ in abw if g <= SCHWELLE_PCT)
    return {
        "lauf": jetzt.strftime("%Y-%m-%dT%H:%MZ"),
        "geprueft": geprueft,
        "im_speicher": geprueft - len(fehlt),
        "abdeckung": round((geprueft - len(fehlt)) / geprueft, 4) if geprueft else 0.0,
        "aus_speicher": aus_speicher,
        "verglichen": verglichen,
        "sauber": sauber,
        "anteil_sauber": round(sauber / verglichen, 4) if verglichen else None,
        "schwelle_pct": SCHWELLE_PCT,
        "fehlt": fehlt[:30],
        "fehlt_anzahl": len(fehlt),
        "ohne_gemeinsame_tage": ohne_tage[:30],
        "schlechteste": [{"symbol": s, "abw_pct": g, "tage": n}
                         for g, s, n in sorted(abw, reverse=True)[:SCHLECHTESTE] if g > SCHWELLE_PCT],
    }


def fortschreiben(eintrag, ordner=ORDNER):
    pfad = os.path.join(ordner, "schatten.json")
    try:
        with open(pfad, encoding="utf-8") as f:
            verlauf = json.load(f)
        if not isinstance(verlauf, list):
            verlauf = []
    except (FileNotFoundError, ValueError):
        verlauf = []
    verlauf = (verlauf + [eintrag])[-MAX_LAEUFE:]
    tmp = pfad + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(verlauf, f, ensure_ascii=False, indent=1)
    os.replace(tmp, pfad)
    return verlauf


def schatten_lauf(cache, heute, ordner=ORDNER):
    """Aus dem Scorer aufgerufen. Liefert den Eintrag oder None; wirft nie."""
    try:
        speicher = lade_speicher(ordner)
        if not speicher:
            return None
        endung = f"@{heute}"
        charts = {k[: -len(endung)]: v for k, v in cache.items() if k.endswith(endung) and isinstance(v, dict)}
        e = abgleich(charts, speicher)
        fortschreiben(e, ordner)
        print(f"Kursschatten: {e['im_speicher']}/{e['geprueft']} im Speicher "
              f"({e['abdeckung']:.1%}), {e['aus_speicher']} daraus gelesen, "
              f"{e['sauber']}/{e['verglichen']} Eigenabrufe ohne Abweichung > {SCHWELLE_PCT} %")
        return e
    except Exception as ex:  # Schattenbetrieb darf den Scorer nie stoppen
        print(f"Kursschatten uebersprungen: {ex.__class__.__name__}: {ex}")
        return None
