# -*- coding: utf-8 -*-
"""Narrative der Woche (seit 2026-12-12): Zuordnung Ticker/Stichwoerter, Rangliste, Ausfall."""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import narrative as nv  # noqa: E402

JETZT = datetime(2026, 12, 12, 7, 0, tzinfo=timezone.utc)


def seite(*eintraege):
    return {"results": [{"ticker": t, "mentions": n, "mentions_24h_ago": v} for t, n, v in eintraege]}


def test_foren_ordnet_ticker_zu_und_ignoriert_indizes():
    f = nv.foren([seite(("NVDA", 500, 900), ("SPY", 400, 300), ("MU", 100, 50), ("XYZ", 80, 0), ("IONQ", 20, 5))])
    assert f["KI & Rechenzentren"]["erwaehnungen"] == 600 and f["KI & Rechenzentren"]["vortag"] == 950
    assert f["Quantencomputing"]["erwaehnungen"] == 20
    assert all("SPY" not in [t for t, _ in e["ticker"]] for e in f.values())


def test_schlagzeilen_stichwoerter_deutsch_und_englisch():
    t = [{"titel": "Fed cuts rates again", "link": "https://a", "quelle": "CNBC"},
         {"titel": "EZB senkt den Leitzins", "link": "https://b", "quelle": "tagesschau"},
         {"titel": "Bitcoin fällt unter 80.000", "link": "https://c", "quelle": "Handelsblatt"},
         {"titel": "Handelskrieg mit China: neue Zölle", "link": "https://d", "quelle": "tagesschau"},
         {"titel": "Wetter am Wochenende", "link": "https://e", "quelle": "x"}]
    s = nv.schlagzeilen_treffer(t)
    assert len(s["Zinsen & Notenbanken"]) == 2 and len(s["Krypto"]) == 1
    assert len(s["Zölle & Handel"]) == 1 and "Rüstung & Geopolitik" not in s   # "Handelskrieg" ist kein Krieg


def test_verdichte_sortiert_nach_summe_der_anteile():
    f = nv.foren([seite(("NVDA", 900, 0), ("MSTR", 100, 0))])
    s = nv.schlagzeilen_treffer([{"titel": "Powell und die Fed", "link": "https://a", "quelle": "q"}] * 3)
    liste = nv.verdichte(f, s)
    assert [x["narrativ"] for x in liste] == ["Zinsen & Notenbanken", "KI & Rechenzentren", "Krypto"]
    assert liste[1]["foren_anteil"] == 90.0 and liste[1]["top_ticker"] == ["NVDA"]
    assert liste[0]["schlagzeilen_anteil"] == 100.0 and len(liste[0]["beispiele"]) == 2


def test_sammle_ausfall_apewisdom_nur_schlagzeilen():
    def kaputt(url):
        raise OSError("gesperrt")
    r = nv.sammle([{"titel": "Gold auf Rekord", "link": "https://g", "quelle": "q"}], JETZT, abruf=kaputt)
    assert r["fehlgeschlagen"] == ["ApeWisdom"]
    assert [x["narrativ"] for x in r["liste"]] == ["Gold & Edelmetalle"]


def test_sammle_liest_mehrere_seiten():
    urls = []

    def abruf(url):
        urls.append(url)
        return seite(("NVDA", 10, 5))
    r = nv.sammle([], JETZT, abruf=abruf)
    assert len(urls) == nv.SEITEN and urls[0].endswith("/page/1")
    assert r["liste"][0]["foren_erwaehnungen"] == 10 * nv.SEITEN


def test_ohne_zuordnung_zeigt_neue_themen():
    seiten = [{"results": [{"ticker": "NVDA", "mentions": 900}, {"ticker": "XYZQ", "mentions": 300},
                           {"ticker": "SPY", "mentions": 800}, {"ticker": "ABCD", "mentions": 50}]}]
    assert nv.ohne_zuordnung(seiten) == [{"ticker": "XYZQ", "erwaehnungen": 300},
                                                 {"ticker": "ABCD", "erwaehnungen": 50}]


def test_pflege_hinweis_nach_pruefzeit():
    from datetime import date, timedelta
    g = date(2026, 12, 12)
    assert nv.pflege_hinweis(g + timedelta(days=120), g) is None
    assert "12.12.2026" in nv.pflege_hinweis(g + timedelta(days=121), g)
