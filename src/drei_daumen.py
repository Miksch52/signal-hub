#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Drei-Daumen-Regel nach André Stagge je Treffer (seit 2026-12-28).

  1. Fünf-Tage-Indikator: Schluss am 5. HANDELSTAG über dem Jahresschluss
     (gilt fest fürs ganze Jahr)
  2. 200-Tage-Linie: Kurs darüber
  3. Jahreslinie: Kurs über dem Jahresschluss

Anzeige und Listenfilter im Signal-Hub, nie Score, Tier oder Push. Rechnet nur
mit den Tageskursen, die der Scorer ohnehin hat. Doppelt mit
setup-detail.html::dreiDaumen (tests/test_regel_paritaet.py im Hauptrepo).
"""

from datetime import date, datetime, timezone

from ohlc_history import handelsschluss_mit_puffer


def _daumen(wert, basis):
    return 1 if wert > basis else -1 if wert < basis else 0


def _pct(wert, basis):
    return round((wert / basis - 1) * 100, 1)


def label(hand):
    if None in hand:
        return "unvollständig"
    hoch, runter = hand.count(1), hand.count(-1)
    return ("stark positiv" if hoch == 3 else "leicht positiv" if hoch == 2
            else "stark negativ" if runter == 3 else "leicht negativ" if runter == 2 else "gemischt")


def berechne(tage, kurse, laeuft=False):
    """-> {"hand": [1|0|-1|None x3], "pct": [...], "hoch", "runter", "label"} oder None.

    laeuft = der letzte Tag ist noch nicht geschlossen: Er zählt für Daumen 2 und 3,
    aber nie als 5. Handelstag."""
    # je Tag der letzte Kurs, wie in der Setup-Analyse
    reihe = sorted({t: k for t, k in zip(tage or [], kurse or []) if t and k and k > 0}.items())
    if not reihe:
        return None
    stand, jetzt = reihe[-1]
    jahr = int(stand[:4])
    vor = [x for x in reihe if int(x[0][:4]) < jahr]
    dies = [x for x in reihe if int(x[0][:4]) == jahr]
    # Ohne Kurs aus der zweiten Dezemberhälfte (Börsengang) kein Jahresschluss
    schluss = vor[-1][1] if vor and vor[-1][0] >= f"{jahr - 1}-12-15" else None
    fertig = dies[:-1] if laeuft else dies
    hand, pct = [None] * 3, [None] * 3
    if schluss and len(fertig) >= 5:
        hand[0], pct[0] = _daumen(fertig[4][1], schluss), _pct(fertig[4][1], schluss)
    if len(reihe) >= 200:
        linie = sum(k for _, k in reihe[-200:]) / 200
        hand[1], pct[1] = _daumen(jetzt, linie), _pct(jetzt, linie)
    if schluss:
        hand[2], pct[2] = _daumen(jetzt, schluss), _pct(jetzt, schluss)
    return {"hand": hand, "pct": pct, "hoch": hand.count(1), "runter": hand.count(-1), "label": label(hand)}


def aus_chart(symbol, markt, chart):
    """Wie berechne(), aus einem Chart von scorer.yahoo_chart. Wirft nie: Eine
    Zusatzanzeige darf den Lauf nicht abbrechen."""
    try:
        tage = chart.get("dates") or []
        laeuft = False
        if chart.get("abgerufen") and tage and tage[-1]:
            abg = datetime.strptime(chart["abgerufen"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            laeuft = abg < handelsschluss_mit_puffer(symbol, markt, date.fromisoformat(tage[-1]))
        return berechne(tage, chart.get("closes"), laeuft)
    except Exception as ex:
        print(f"Drei Daumen {symbol}: {ex.__class__.__name__}: {ex}")
        return None
