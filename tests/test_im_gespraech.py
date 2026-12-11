#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Selbsttest "Im Gespraech" (Signal-Hub/src/im_gespraech.py, seit 2026-12-11).
Ohne Netz. Geprueft: Rangliste und Aufsteiger, Filter fuer Nicht-Aktien,
Abgleich mit dem System, Fremdtext-Bereinigung, Ausfall einer Quelle.

  python3 -m pytest tests/test_im_gespraech.py -q
"""
import os
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "..", "Signal-Hub", "src"))
import im_gespraech as ig

APE = {"results": [
    {"rank": "2", "ticker": "SPY", "name": "SPDR S&amp;P 500 ETF Trust", "mentions": "422",
     "upvotes": "1", "rank_24h_ago": "2", "mentions_24h_ago": "483"},
    {"rank": "1", "ticker": "NVDA", "name": "NVIDIA", "mentions": "896", "rank_24h_ago": "1", "mentions_24h_ago": "1233"},
    {"rank": "4", "ticker": "GOOG", "name": "Alphabet <script>", "mentions": "133", "rank_24h_ago": "10", "mentions_24h_ago": "60"},
    {"rank": "5", "ticker": "XYZ", "name": "Sprung", "mentions": "60", "rank_24h_ago": "40", "mentions_24h_ago": "5"},
    {"rank": "6", "ticker": "<b>", "name": "kaputt", "mentions": "1"},
]}
YAHOO = {"finance": {"result": [{"quotes": [{"symbol": "META"}, {"symbol": "CL=F"}, {"symbol": "^GSPC"},
                                            {"symbol": "BTC-USD"}, {"symbol": "KAND"}, {"symbol": "META"}]}]}}


def daten():
    return {"universum": {"zeilen": [{"s": "META", "n": "Meta Platforms, Inc."}, {"s": "NVDA"}, {"s": "GOOG"}]},
            "signals": {"treffer": [{"ticker": "NVDA", "name": "NVIDIA Corp"}, {"ticker": "KAND"}]},
            "pivot": {"treffer": [{"ticker": "GOOG"}]},
            "top_setups": {"setups": [{"ticker": "KAND"}]}}


def abruf(url):
    return APE if "apewisdom" in url else YAHOO


def test_rangliste_aufsteiger_und_systemlage():
    g = ig.sammle(daten(), abruf=abruf)
    d = {e["ticker"]: e for e in g["diskutiert"]}
    assert [e["ticker"] for e in g["diskutiert"]] == ["NVDA", "SPY", "GOOG", "XYZ"]      # kaputter Ticker raus
    assert d["SPY"]["name"] == "SPDR S&P 500 ETF Trust"                                   # HTML-Entity aufgeloest
    assert "<" not in d["GOOG"]["name"]                                                     # Fremdtext bereinigt
    assert d["GOOG"]["aufsteiger"] and d["XYZ"]["aufsteiger"] and not d["NVDA"]["aufsteiger"]
    assert d["NVDA"]["system"] == "signal" and d["GOOG"]["system"] == "pivot" and d["SPY"]["system"] is None


def test_meistgelesen_nur_aktien_ohne_dubletten():
    g = ig.sammle(daten(), abruf=abruf)
    assert [e["ticker"] for e in g["gelesen"]] == ["META", "KAND"]
    assert g["gelesen"][0]["name"] == "Meta Platforms, Inc." and g["gelesen"][1]["system"] == "kandidat"


def test_im_system_nur_mit_setup():
    g = ig.sammle(daten(), abruf=abruf)
    assert ig.im_system(g) == ["GOOG", "KAND"]       # NVDA nur Signal-Hub -> nicht hervorgehoben


def test_ausfall_einer_quelle_stoppt_nichts():
    def halb(url):
        if "apewisdom" in url:
            raise OSError("HTTP 503")
        return YAHOO
    g = ig.sammle(daten(), abruf=halb)
    assert g["fehlgeschlagen"] == ["ApeWisdom"] and g["diskutiert"] == [] and len(g["gelesen"]) == 2


def test_kein_x_und_nur_anzeige():
    # Die Quelle X ist bewusst nicht angebunden (kostenpflichtige API, Bedingungen).
    quelltext = open(ig.__file__, encoding="utf-8").read()
    assert "api.x.com" not in quelltext and "api.twitter.com" not in quelltext
    import wochen_dossier
    assert "im_gespraech" not in open(wochen_dossier.__file__, encoding="utf-8").read().split("def kandidaten")[1].split("def vergleich")[0]
