#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Gewinnschaetzungen der Analysten im Trend (seit 2026-12-27), reine Anzeige.

Frage: Heben die Analysten ihre Gewinnprognosen an oder senken sie sie? Quelle
ist Yahoo quoteSummary (earningsTrend, earningsHistory), derselbe Zugang wie im
Scorer. Gemessen am 27.12.2026: 70 von 70 Stichproben (40 USA, 30 Europa) mit
Schaetzung und Stand vor 90 Tagen.

KEIN Score, KEIN Filter, KEIN Push. Die Richtung laeuft als Messfeld
"gewinn_trend" im Pivot-Logbuch mit (top10.log_felder); erst ein "belegt" des
statistik-skeptikers rechtfertigt mehr.

Je Treffer entstehen zwei Felder:
  e["gewinn_trend"]  klein, fuer die Kartenliste: richtung, pct, lage, gj, ...
  e["schaetzungen"]  Einzelheiten fuer die Setup-Analyse (nicht in der Uebersicht)

Regeln:
  * Leitjahr ist das kommende Geschaeftsjahr (+1y), sonst das laufende (0y).
  * Unter MIN_ANALYSTEN Schaetzungen keine Richtung (ein Einzelner traegt nichts).
  * Veraenderung unter SCHWELLE_PCT in 90 Tagen gilt als stabil (Konvention,
    nicht aus Daten gewaehlt).
  * Prozent nur, wenn beide Schaetzungen im Gewinn liegen. Beim Wechsel aus dem
    oder in den Verlust steht stattdessen die Lage.

Test:  tests/test_schaetzungen.py
"""
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime

import pfade

MIN_ANALYSTEN = 3
SCHWELLE_PCT = 2.0
CACHE_TAGE = 3          # Schaetzungen aendern sich laufend, nicht nur je Quartal
MAX_ABRUFE = 300        # Deckel je Lauf; der Rest folgt beim naechsten Lauf
CACHE_VERSION = 1


def _roh(d, k):
    v = (d or {}).get(k)
    v = v.get("raw") if isinstance(v, dict) else v
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def veraenderung(alt, neu):
    """(richtung, pct, lage) der Schaetzung von alt nach neu."""
    if alt is None or neu is None:
        return None, None, None
    if alt > 0 and neu > 0:
        pct = (neu - alt) / alt * 100
        r = "steigt" if pct >= SCHWELLE_PCT else "faellt" if pct <= -SCHWELLE_PCT else "stabil"
        return r, round(pct, 1), "gewinn"
    if alt <= 0 < neu:
        return "steigt", None, "verlust_zu_gewinn"
    if alt > 0 >= neu:
        return "faellt", None, "gewinn_zu_verlust"
    diff = (neu - alt) / abs(alt) * 100 if alt else (-100.0 if neu < 0 else 0.0)
    r = "steigt" if diff >= SCHWELLE_PCT else "faellt" if diff <= -SCHWELLE_PCT else "stabil"
    return r, None, "verlust"


def _jahr(t):
    """Ein Geschaeftsjahr aus earningsTrend oder None ohne Schaetzung."""
    et, rv, es = t.get("epsTrend") or {}, t.get("epsRevisions") or {}, t.get("earningsEstimate") or {}
    eps = _roh(et, "current")
    if eps is None or not t.get("endDate"):
        return None
    vor30, vor90 = _roh(et, "30daysAgo"), _roh(et, "90daysAgo")
    r, pct, lage = veraenderung(vor90, eps)
    n = _roh(es, "numberOfAnalysts") or 0
    if n < MIN_ANALYSTEN:
        r = None
    return {"gj": t["endDate"], "eps": eps, "vor30": vor30, "vor90": vor90,
            "richtung": r, "pct": pct, "lage": lage, "analysten": int(n),
            "auf30": _roh(rv, "upLast30days"), "ab30": _roh(rv, "downLast30days")}


def auswerten(result):
    """quoteSummary-Ergebnis -> {"waehrung", "jahre": [laufend, kommend], "quartale"}."""
    trend = {t.get("period"): t for t in ((result or {}).get("earningsTrend") or {}).get("trend") or []}
    jahre = [j for j in (_jahr(trend[p]) for p in ("0y", "+1y") if p in trend) if j]
    waehrung = next((w for w in ((trend.get(p, {}).get("epsTrend") or {}).get("epsTrendCurrency")
                                 for p in ("+1y", "0y")) if isinstance(w, str)), None)
    quartale = []
    for h in ((result or {}).get("earningsHistory") or {}).get("history") or []:
        q = (h.get("quarter") or {}).get("fmt")
        ist = _roh(h, "epsActual")
        if q and ist is not None:
            quartale.append({"quartal": q, "ist": ist, "erwartet": _roh(h, "epsEstimate")})
    quartale.sort(key=lambda x: x["quartal"])
    return {"waehrung": waehrung, "jahre": jahre, "quartale": quartale}


def leitjahr(s):
    """Kommendes Jahr, wenn dort eine Richtung vorliegt, sonst das laufende."""
    for j in reversed((s or {}).get("jahre") or []):
        if j.get("richtung"):
            return j
    return None


def kurz(s):
    j = leitjahr(s)
    if not j:
        return None
    return {k: j[k] for k in ("richtung", "pct", "lage", "gj", "analysten", "auf30", "ab30")}


def hole(symbol, op, crumb, ua):
    """Rohabruf; None bei Fehler (dann wird nichts gecacht)."""
    try:
        u = (f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{urllib.parse.quote(symbol)}"
             f"?modules=earningsTrend,earningsHistory&crumb={urllib.parse.quote(crumb)}")
        with op.open(urllib.request.Request(u, headers=ua), timeout=12) as r:
            return auswerten(json.load(r)["quoteSummary"]["result"][0])
    except Exception:
        return None


def _frisch(c, heute):
    try:
        return (c.get("v") == CACHE_VERSION
                and (heute - datetime.strptime(c["stand"], "%Y-%m-%d").date()).days < CACHE_TAGE)
    except Exception:
        return False


def ergaenze(ergebnisse, op, crumb, ua, min_score, reihenfolge, abruf=hole, pause=0.15):
    """Setzt gewinn_trend/schaetzungen fuer Treffer ab min_score. Aendert sonst nichts."""
    cache = {}
    if os.path.exists(pfade.SCHAETZUNGEN_CACHE):
        try:
            with open(pfade.SCHAETZUNGEN_CACHE, encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            cache = {}
    heute = datetime.now().date()
    abrufe = fehler = mit = 0
    for e in reihenfolge([e for e in ergebnisse if e["score"] >= min_score], cache):
        sym = e["yahoo_symbol"]
        c = cache.get(sym) or {}
        if op and crumb and abrufe < MAX_ABRUFE and not _frisch(c, heute):
            d = abruf(sym, op, crumb, ua)
            abrufe += 1
            time.sleep(pause)
            if d is None:
                fehler += 1
            else:
                c = cache[sym] = dict(d, stand=heute.strftime("%Y-%m-%d"), v=CACHE_VERSION)
        if c.get("jahre") or c.get("quartale"):
            e["schaetzungen"] = {k: c.get(k) for k in ("waehrung", "jahre", "quartale", "stand")}
        k = kurz(c)
        if k:
            mit += 1
            e["gewinn_trend"] = k
    pfade.schreibe_json_atomar(pfade.SCHAETZUNGEN_CACHE, cache, ensure_ascii=False)
    print(f"Gewinnschaetzungen: {mit} mit Richtung, {abrufe} Abrufe ({fehler} Fehler)")
