#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Narrative der Woche fuer die Wochenendausgabe (seit 2026-12-12, Wunsch des
Nutzers): welche Erzaehlungen den Markt gerade praegen - in den Foren und in
den Schlagzeilen.

Woher (alles kostenlos, ohne Schluessel):
  - Foren: ApeWisdom (Erwaehnungen in Reddit-Boersenforen, siehe
    im_gespraech.py), die ersten Seiten der Rangliste. Jeder Ticker zaehlt
    fuer das Narrativ, dem er in NARRATIVE fest zugeordnet ist; Indizes
    (SPY, QQQ ...) zaehlen nicht.
  - Schlagzeilen: alle Titel der Woche aus schlagzeilen.py (nicht nur die
    angezeigten), gezaehlt ueber feste Stichwoerter je Narrativ.
Reddit direkt (RSS/JSON) blockiert automatische Abrufe, X/Twitter kostet
(siehe im_gespraech.py) - beide bewusst nicht.

Feste Themenliste statt KI-Zusammenfassung: nachvollziehbar und ohne
Claude. Neue Narrative hier ergaenzen (Ticker und Stichwoerter). Reine
ANZEIGE, fliesst in keinen Score und keinen Filter.
"""

import re
from datetime import date

from im_gespraech import APEWISDOM, _int, hole_json

SEITEN = 3                    # ApeWisdom: je Seite 100 Ticker
TOP_N = 8
BEISPIELE = 2                 # Schlagzeilen je Narrativ
TOP_TICKER = 3
# Pflege (seit 2026-12-12, Rat des Beraters): die feste Liste veraltet still.
# GEPRUEFT nach jeder Durchsicht neu setzen; nach PRUEF_TAGE zeigt die Seite einen Hinweis.
GEPRUEFT = date(2026, 12, 12)
PRUEF_TAGE = 120
OHNE_ZUORDNUNG_N = 5          # meistdiskutierte Ticker ohne Narrativ (Hinweis auf neue Themen)

INDEX_TICKER = {"SPY", "QQQ", "IWM", "VOO", "SPX", "DIA", "VTI", "SQQQ", "TQQQ", "SPXL", "SPXU", "UVXY", "VIX"}

# (Name, Ticker, Stichwoerter als Regex, gross/klein egal; \b = Wortgrenze)
NARRATIVE = [
    ("KI & Rechenzentren",
     {"NVDA", "AMD", "AVGO", "MU", "TSM", "SMCI", "ARM", "MRVL", "ORCL", "PLTR", "DELL", "CRWV", "ANET", "VRT",
      "INTC", "QCOM", "ASML", "NBIS", "SOUN", "AI"},
     r"\bki\b|künstliche intelligenz|\bai\b|artificial intelligence|openai|chatgpt|rechenzentr|data ?cent|"
     r"halbleiter|semiconductor|\bchips?\b|nvidia"),
    ("Zinsen & Notenbanken", {"TLT"},
     r"\bfed\b|fomc|\bzins|rate cut|rate hike|interest rate|\bezb\b|\becb\b|powell|lagarde|leitzins|"
     r"notenbank|central bank|treasury|anleihe|rendite|\byields?\b"),
    ("Inflation & Konjunktur", set(),
     r"inflation|\bcpi\b|\bppi\b|verbraucherpreis|rezession|recession|arbeitsmarkt|jobs report|payroll|"
     r"arbeitslos|unemployment|\bgdp\b|\bbip\b|konjunktur|wachstum|economy|wirtschaftsleistung"),
    ("Zölle & Handel", set(),
     r"\bzoll|zölle|tariff|handelsstreit|handelskrieg|trade war|trade deal|handelsabkommen|export"),
    ("Krypto", {"MSTR", "COIN", "IBIT", "HOOD", "MARA", "RIOT", "CLSK", "CRCL", "BMNR", "GLXY"},
     r"bitcoin|krypto|crypto|\bether|ethereum|stablecoin|\bbtc\b"),
    ("Quantencomputing", {"IONQ", "RGTI", "QBTS", "QUBT"}, r"quant(um|en)"),
    ("Energie, Öl & Atomkraft", {"OKLO", "SMR", "CCJ", "NNE", "LEU", "XOM", "CVX", "OXY", "CEG", "VST", "UUUU"},
     r"\böl\b|ölpreis|\boil\b|opec|erdgas|natural gas|\buran|nuclear|atomkraft|kernkraft|energiepreis"),
    ("Rüstung & Geopolitik", {"LMT", "RTX", "NOC", "GD", "KTOS", "RHM.DE", "AVAV"},
     r"rüstung|defen[cs]e|verteidigung|ukraine|russland|russia|israel|\biran|taiwan|\bnato\b|\bkrieg|\bwar\b|"
     r"sanktion|sanction"),
    ("Pharma & Abnehmspritzen", {"LLY", "NVO", "HIMS", "PFE", "MRNA", "VKTX"},
     r"\bglp|abnehm|weight[- ]loss|ozempic|wegovy|mounjaro|zepbound|\bpharma|\bfda\b"),
    ("Gold & Edelmetalle", {"GLD", "SLV", "NEM", "GDX", "AEM"}, r"\bgold|silber|silver|edelmetall"),
    ("Raumfahrt", {"RKLB", "ASTS", "LUNR", "SPCE", "PL"}, r"raumfahrt|\bspace|rakete|rocket|satellit"),
    ("Elektroautos & Robotik", {"TSLA", "RIVN", "LCID", "NIO", "SERV"},
     r"tesla|robotaxi|elektroauto|e-auto|\bevs?\b|electric vehicle|roboter|robot|humanoid"),
    ("Big Tech", {"AAPL", "MSFT", "GOOG", "GOOGL", "AMZN", "META", "NFLX"},
     r"\bapple\b|microsoft|google|alphabet|amazon|\bmeta\b|netflix|big tech"),
    ("Banken & Finanzen", {"JPM", "GS", "BAC", "MS", "C", "WFC", "SOFI", "SCHW"},
     r"\bbank|jpmorgan|goldman|morgan stanley|kredit|credit|private credit"),
    ("Meme & Short-Squeeze", {"GME", "AMC", "BB", "KSS", "OPEN"}, r"\bmeme|short squeeze|squeeze|gamestop"),
]
_MUSTER = [(name, tk, re.compile(rx, re.IGNORECASE)) for name, tk, rx in NARRATIVE]


def foren(seiten):
    """ApeWisdom-Seiten -> {Narrativ: {erwaehnungen, vortag, ticker:[(tk, n)]}}"""
    zu = {tk: name for name, tks, _ in _MUSTER for tk in tks}
    aus = {}
    for roh in seiten:
        for r in (roh or {}).get("results") or []:
            tk = str(r.get("ticker") or "").strip().upper()
            name = zu.get(tk)
            if not name or tk in INDEX_TICKER:
                continue
            e = aus.setdefault(name, {"erwaehnungen": 0, "vortag": 0, "ticker": []})
            n, v = _int(r.get("mentions")) or 0, _int(r.get("mentions_24h_ago")) or 0
            e["erwaehnungen"] += n
            e["vortag"] += v
            e["ticker"].append((tk, n))
    return aus


def ohne_zuordnung(seiten, n=OHNE_ZUORDNUNG_N):
    """Die n meisterwaehnten Foren-Ticker, die keinem Narrativ zugeordnet sind."""
    zu = {tk for _, tks, _ in _MUSTER for tk in tks}
    roh = []
    for s in seiten:
        for r in (s or {}).get("results") or []:
            tk = str(r.get("ticker") or "").strip().upper()
            if tk and tk not in zu and tk not in INDEX_TICKER:
                roh.append({"ticker": tk, "erwaehnungen": _int(r.get("mentions")) or 0})
    return sorted(roh, key=lambda x: -x["erwaehnungen"])[:n]


def pflege_hinweis(heute, geprueft=GEPRUEFT, tage=PRUEF_TAGE):
    alter = (heute - geprueft).days
    if alter > tage:
        return (f"Die Themenliste der Narrative wurde zuletzt am {geprueft:%d.%m.%Y} durchgesehen. "
                "Bitte narrative.py prüfen (neue Themen, veraltete Ticker).")
    return None


def schlagzeilen_treffer(titel):
    """[{titel, link, quelle}] -> {Narrativ: [Eintraege]}; ein Titel darf mehreren Narrativen zaehlen."""
    aus = {}
    for t in titel or []:
        text = t.get("titel") or ""
        for name, _, rx in _MUSTER:
            if rx.search(text):
                aus.setdefault(name, []).append(t)
    return aus


def verdichte(f, s):
    """Rangliste: Anteil an allen Foren-Erwaehnungen + Anteil an allen
    Schlagzeilen-Treffern (beides 0-100 %), absteigend."""
    summe_f = sum(e["erwaehnungen"] for e in f.values()) or 1
    summe_s = sum(len(v) for v in s.values()) or 1
    aus = []
    for name, _, _ in _MUSTER:
        fe, st = f.get(name), s.get(name) or []
        if not fe and not st:
            continue
        anteil_f = round(100 * (fe or {}).get("erwaehnungen", 0) / summe_f, 1)
        anteil_s = round(100 * len(st) / summe_s, 1)
        top = sorted((fe or {}).get("ticker", []), key=lambda x: -x[1])[:TOP_TICKER]
        aus.append({
            "narrativ": name,
            "foren_erwaehnungen": (fe or {}).get("erwaehnungen", 0),
            "foren_vortag": (fe or {}).get("vortag", 0),
            "foren_anteil": anteil_f,
            "top_ticker": [tk for tk, _ in top],
            "schlagzeilen": len(st),
            "schlagzeilen_anteil": anteil_s,
            "beispiele": [{"titel": x["titel"], "link": x["link"], "quelle": x.get("quelle")} for x in st[:BEISPIELE]],
            "gewicht": round(anteil_f + anteil_s, 1),
        })
    aus.sort(key=lambda x: -x["gewicht"])
    return aus[:TOP_N]


def sammle(alle_titel, jetzt, abruf=hole_json):
    fehler, seiten = [], []
    for nr in range(1, SEITEN + 1):
        try:
            seiten.append(abruf(f"{APEWISDOM}/page/{nr}"))
        except Exception as e:            # Ausfall stoppt nie die Ausgabe
            print(f"Narrative: ApeWisdom Seite {nr} fehlgeschlagen: {e}")
            if nr == 1:
                fehler.append("ApeWisdom")
            break
    return {"stand": jetzt.replace(microsecond=0).isoformat(),
            "liste": verdichte(foren(seiten), schlagzeilen_treffer(alle_titel)),
            "schlagzeilen_gesamt": len(alle_titel or []),
            "ohne_zuordnung": ohne_zuordnung(seiten),
            "pflege_hinweis": pflege_hinweis(jetzt.date()),
            "fehlgeschlagen": fehler}
