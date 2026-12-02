#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CRV je Aktie, gerechnet wie im Setup-Check der Setup-Analyse (seit 2026-12-02).

Regel (muss mit setup-detail.html::skChart/skStandard uebereinstimmen, Test
tests/test_crv_setup.py):

  * Einstieg/Stop aus der Pivot-Engine (pivot.json), wenn sie einen Pivot hat.
  * Sonst nur im Aufwaertstrend (Kurs ueber SMA 50, Trend-Template ab 6/8):
    Einstieg = hoechstes Hoch der letzten 20 Tage, Stop = tiefstes Tief seither
    (weniger als 2 Tage seither: Tief der letzten 5 Tage).
  * Ziel einheitlich Einstieg +20 %.  CRV = (Ziel - Einstieg) / (Einstieg - Stop)

Ergebnis: data/crv.json, gelesen von Signal-Hub, Price-Action-Hub,
Trend-Screener und universum.py (Werteliste im Minervini Dashboard). Reine
Anzeige - Score, Filter und Top-Setups bleiben unberuehrt. Das CRV mit Ziel
+20 % ist etwas anderes als `chance_risiko` der Pivot-Engine (Measured Move).

Test:  python3 src/crv_setup.py
"""

import os
import sys
from datetime import datetime, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
if HIER not in sys.path:
    sys.path.insert(0, HIER)
import pfade
from universum import _json

CRV_JSON = os.path.join(pfade.DATA, "crv.json")
PIVOT_JSON = os.path.join(pfade.DATA, "pivot.json")
ZIEL_PCT = 20
MIN_TAGE = 30        # kuerzere Reihen: keine Ableitung
PIVOT_FENSTER = 20
MIN_TT = 6


def ableiten(hochs, tiefs, kurs, sma50, tt_erfuellt=None, tt_gesamt=None):
    """(Einstieg, Stop) aus der Kursreihe oder None (kein Aufwaertstrend)."""
    n = min(len(hochs or []), len(tiefs or []))
    if n < MIN_TAGE or kurs is None:
        return None
    if not kurs > (sma50 or 0):
        return None
    if tt_gesamt and not (tt_erfuellt or 0) >= MIN_TT:
        return None
    start = max(n - PIVOT_FENSTER, 0)
    i_hoch = start
    for i in range(start, n):
        if hochs[i] is not None and (hochs[i_hoch] is None or hochs[i] >= hochs[i_hoch]):
            i_hoch = i
    danach = [x for x in tiefs[i_hoch + 1:n] if x is not None]
    if len(danach) < 2:
        danach = [x for x in tiefs[max(n - 5, 0):n] if x is not None]
    if hochs[i_hoch] is None or not danach:
        return None
    return hochs[i_hoch], min(danach)


def rechne(einstieg, stop):
    """{e, s, crv, sp} oder None, wenn Einstieg/Stop nicht zusammenpassen."""
    if not einstieg or not stop or einstieg <= stop or stop < 0:
        return None
    risiko = einstieg - stop
    return {"e": round(einstieg, 4), "s": round(stop, 4),
            "crv": round(einstieg * ZIEL_PCT / 100 / risiko, 2),
            "sp": round(risiko / einstieg * 100, 2)}


def fuer_treffer(t, pivot_eintrag=None):
    """Eintrag eines Signal-Hub-Treffers. q: 'engine' | 'reihe' | 'kein'."""
    p = pivot_eintrag
    if p and p.get("pivot") is not None:
        r, quelle = rechne(p.get("pivot"), p.get("stop")), "engine"
    else:
        c = t.get("chart") or {}
        schluss = c.get("c") or []
        s50 = c.get("s50") or []
        tt = t.get("trend_template") or {}
        paar = None
        if len(schluss) >= MIN_TAGE:
            paar = ableiten(c.get("h"), c.get("l"), schluss[-1],
                            s50[-1] if s50 else None,
                            tt.get("erfuellt"), tt.get("gesamt"))
        r, quelle = (rechne(*paar) if paar else None), "reihe"
    return dict(r, q=quelle) if r else {"q": "kein"}


def baue(treffer, pivot_treffer):
    """{TICKER: Eintrag} - reine Funktion (testbar ohne Dateien)."""
    pivot = {p.get("ticker"): p for p in pivot_treffer or [] if p.get("ticker")}
    out = {}
    for t in treffer or []:
        sym = t.get("ticker")
        if sym:
            out[sym] = fuer_treffer(t, pivot.get(sym))
    return out


def lade_werte():
    """{TICKER: Eintrag} aus crv.json (leer, wenn die Datei fehlt)."""
    d = _json(CRV_JSON) or {}
    return d.get("werte") or {}


def main():
    signals = _json(pfade.SIGNALS_JSON)
    if not signals:
        print("signals.json fehlt - CRV uebersprungen.")
        return False
    pivot = _json(PIVOT_JSON) or {}
    werte = baue(signals.get("treffer"), pivot.get("treffer"))
    pfade.schreibe_json_atomar(CRV_JSON, {
        "erstellt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "basis_signals": signals.get("erstellt"),
        "ziel_pct": ZIEL_PCT,
        "werte": werte,
    }, ensure_ascii=False, separators=(",", ":"))
    mit = [w for w in werte.values() if w["q"] != "kein"]
    print(f"CRV: {len(mit)} von {len(werte)} Werten "
          f"({sum(w['q'] == 'engine' for w in mit)} aus der Pivot-Engine) -> {CRV_JSON}")
    return True


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
