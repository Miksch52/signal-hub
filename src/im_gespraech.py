#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
"Im Gespraech" fuer die Wochenendausgabe (seit 2026-12-11): welche Aktien
gerade am meisten diskutiert und gelesen werden - abgeglichen mit dem System.

Quellen (am 2026-12-11 geprueft, beide kostenlos, ohne Schluessel):
  - ApeWisdom  https://apewisdom.io/api/  Erwaehnungen in Boersen-Foren auf
    Reddit (r/wallstreetbets, r/stocks, r/investing u. a.), Filter
    "all-stocks". Die Seite nennt keine Nutzungsbedingungen (weder Verbot
    noch Erlaubnis); deshalb nur ein Abruf je Ausgabe und Quellenangabe.
  - Yahoo Finance "Trending" (die meistaufgerufenen Ticker).
X/Twitter bewusst NICHT: die X-API kostet seit 2026 pro gelesenem Beitrag,
Auslesen ohne API verstoesst gegen deren Bedingungen.

Reine ANZEIGE: Rummel ist kein Minervini-Kriterium und fliesst weder in
Score noch Filter (CLAUDE.md, Backtest-Pflicht). Momentaufnahme beim Lauf,
kein Wochenschnitt. Namen sind Fremdinhalt -> scorer.fremdtext.
"""

import html
import json
import ssl
import urllib.request
from datetime import datetime, timezone

APEWISDOM = "https://apewisdom.io/api/v1.0/filter/all-stocks"
YAHOO = "https://query1.finance.yahoo.com/v1/finance/trending/US?count=25"
TOP_N = 10
AUFSTEIGER_RAENGE = 10       # mind. so viele Plaetze gegenueber dem Vortag gewonnen
AUFSTEIGER_FAKTOR = 2.0      # oder mindestens doppelt so viele Erwaehnungen ...
AUFSTEIGER_MIN = 50          # ... bei mindestens so vielen Erwaehnungen
TIMEOUT = 15

try:
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL = ssl.create_default_context()


def _fremd(t, laenge=80):
    from scorer import fremdtext
    return fremdtext(html.unescape(str(t or "")), laenge)


def _int(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


def hole_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; MTS-Wochenendausgabe)"})
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=_SSL) as r:
        return json.loads(r.read(2_000_000).decode("utf-8"))


def ist_aktie(sym):
    """Yahoo-Trends enthalten auch Futures (CL=F), Indizes (^GSPC), Krypto (BTC-USD)."""
    return bool(sym) and not any(z in sym for z in "=^") and not sym.endswith("-USD")


def system_lage(d):
    """ticker -> hoechste Stufe im System: kandidat > pivot > signal > universum."""
    lage = {}
    for z in ((d.get("universum") or {}).get("zeilen") or []):
        if z.get("s"):
            lage[z["s"]] = "universum"
    for t in ((d.get("signals") or {}).get("treffer") or []):
        lage[t.get("ticker")] = "signal"
    for t in ((d.get("pivot") or {}).get("treffer") or []):
        lage[t.get("ticker")] = "pivot"
    for s in ((d.get("top_setups") or {}).get("setups") or []):
        lage[s.get("ticker")] = "kandidat"
    lage.pop(None, None)
    return lage


def namen(d):
    n = {}
    for z in ((d.get("universum") or {}).get("zeilen") or []):
        if z.get("s") and z.get("n"):
            n[z["s"]] = z["n"]
    for t in ((d.get("signals") or {}).get("treffer") or []):
        if t.get("ticker") and t.get("name"):
            n[t["ticker"]] = t["name"]
    return n


def diskutiert(roh, lage):
    aus = []
    for r in sorted((roh or {}).get("results") or [], key=lambda r: _int(r.get("rank")) or 9999)[:TOP_N]:
        tk = str(r.get("ticker") or "").strip().upper()
        if not tk.replace(".", "").isalnum():
            continue
        rang, rang_vt = _int(r.get("rank")), _int(r.get("rank_24h_ago"))
        erw, erw_vt = _int(r.get("mentions")), _int(r.get("mentions_24h_ago"))
        auf = bool((rang and rang_vt and rang_vt - rang >= AUFSTEIGER_RAENGE)
                   or (erw and erw >= AUFSTEIGER_MIN and erw_vt is not None and erw >= AUFSTEIGER_FAKTOR * max(erw_vt, 1)))
        aus.append({"rang": rang, "ticker": tk, "name": _fremd(r.get("name")),
                    "erwaehnungen": erw, "erwaehnungen_vortag": erw_vt, "rang_vortag": rang_vt,
                    "aufsteiger": auf, "system": lage.get(tk)})
    return aus


def gelesen(roh, lage, namen_map):
    aus = []
    for res in ((roh or {}).get("finance") or {}).get("result") or []:
        for q in res.get("quotes") or []:
            sym = str(q.get("symbol") or "").strip().upper()
            if ist_aktie(sym) and sym not in {a["ticker"] for a in aus}:
                aus.append({"ticker": sym, "name": _fremd(namen_map.get(sym)) or None, "system": lage.get(sym)})
    return aus[:TOP_N]


def sammle(d, jetzt=None, abruf=hole_json):
    jetzt = jetzt or datetime.now(timezone.utc)
    lage, fehler = system_lage(d), []
    ape = yah = None
    try:
        ape = diskutiert(abruf(APEWISDOM), lage)
    except Exception as e:                    # Ausfall einer Quelle stoppt nie die Ausgabe
        print(f"Im Gespraech: ApeWisdom fehlgeschlagen: {e}")
        fehler.append("ApeWisdom")
    try:
        yah = gelesen(abruf(YAHOO), lage, namen(d))
    except Exception as e:
        print(f"Im Gespraech: Yahoo-Trends fehlgeschlagen: {e}")
        fehler.append("Yahoo Finance")
    return {"stand": jetzt.replace(microsecond=0).isoformat(),
            "diskutiert": ape or [], "gelesen": yah or [], "fehlgeschlagen": fehler,
            "quellen": {"diskutiert": "https://apewisdom.io/", "gelesen": "https://finance.yahoo.com/"}}


def im_system(g):
    """Ticker, die im Gespraech sind UND ein Setup haben (Pivot oder Kandidat).
    'signal' allein reicht nicht: dort stehen ~600 Werte, fast jede grosse Aktie."""
    tk = []
    for e in (g or {}).get("diskutiert", []) + (g or {}).get("gelesen", []):
        if e.get("system") in ("pivot", "kandidat") and e["ticker"] not in tk:
            tk.append(e["ticker"])
    return tk
