#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Selbsttest Wochenendausgabe, Teil 2 (seit 2026-12-11): Terminliste
(termin_kalender.py), Schlagzeilen (schlagzeilen.py) und die Rubrik
"Termine" im Dossier. Ohne Netz.

  python3 -m pytest tests/test_wochenendausgabe_termine.py -q
"""
import os
import sys
from datetime import date, datetime, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "..", "Signal-Hub", "src"))
import schlagzeilen as sz
import termin_kalender as tk
import wochen_dossier as wd

JETZT = datetime(2026, 12, 12, 7, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------- Terminliste

def test_alle_termine_sortiert_und_mit_quelle():
    t = tk.alle_termine()
    assert t == sorted(t, key=lambda x: (x["datum"], x["zeit"] or "99"))
    assert all(x["quelle"].startswith("https://") for x in t)
    assert all(date.fromisoformat(x["datum"]) <= tk.GUELTIG_BIS for x in t)


def test_berliner_zeit_beachtet_unterschiedliche_zeitumstellung():
    assert tk.berlin_zeit("2026-12-15", tk.time(8, 30)) == "14:30"   # beide Normalzeit
    assert tk.berlin_zeit("2027-03-17", tk.time(14, 0)) == "19:00"   # USA schon Sommerzeit, Europa noch nicht
    assert tk.berlin_zeit("2027-06-09", tk.time(14, 0)) == "20:00"   # beide Sommerzeit
    assert tk.berlin_zeit("2027-11-03", tk.time(8, 30)) == "13:30"   # Europa schon zurueck, USA noch nicht


def test_dezember_2026_wie_im_handelswoche_artifact():
    t = {(x["datum"], x["titel"]) for x in tk.termine_zwischen(date(2026, 12, 7), date(2026, 12, 18))}
    assert ("2026-12-09", "Fed-Zinsentscheid mit Projektionen") in t
    assert ("2026-12-10", "US-Verbraucherpreise (CPI) für 11/2026") in t
    assert ("2026-12-15", "US-Erzeugerpreise (PPI) für 11/2026") in t
    assert ("2026-12-17", "EZB-Zinsentscheid") in t


def test_jede_liste_reicht_bis_zum_gueltigkeitsende():
    # Wer GUELTIG_BIS verschiebt, muss alle Listen nachtragen - sonst fehlen Termine still.
    letzte = [tk.FOMC[-1][1], tk.EZB[-1], tk.CPI[-1][0], tk.JOBS[-1][0], tk.PPI[-1][0]]
    assert all((tk.GUELTIG_BIS - date.fromisoformat(d)).days <= 45 for d in letzte), letzte


def test_hinweis_wenn_liste_auslaeuft():
    assert tk.laeuft_aus(date(2027, 6, 1)) is None
    assert "läuft" in tk.laeuft_aus(date(2027, 11, 1))
    assert "endet" in tk.laeuft_aus(date(2028, 1, 10))


# ---------------------------------------------------------------- Schlagzeilen

RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Dax schliesst <b>fester</b></title><link>https://example.org/a</link>
 <pubDate>Fri, 11 Dec 2026 17:00:00 +0100</pubDate></item>
<item><title>Alte Meldung</title><link>https://example.org/b</link>
 <pubDate>Mon, 30 Nov 2026 09:00:00 +0100</pubDate></item>
<item><title>Ohne https</title><link>http://example.org/c</link>
 <pubDate>Fri, 11 Dec 2026 10:00:00 +0100</pubDate></item>
<item><title>javascript</title><link>javascript:alert(1)</link></item>
</channel></rss>"""


def test_zerlege_nur_titel_link_quelle_der_letzten_woche():
    e = sz.zerlege(RSS, "Märkte Deutschland", "Testquelle", JETZT)
    assert [x["link"] for x in e] == ["https://example.org/a"]
    assert "<" not in e[0]["titel"] and ">" not in e[0]["titel"]
    assert set(e[0]) == {"titel", "link", "quelle", "thema", "zeit"}     # kein Artikeltext
    assert e[0]["zeit"] == "2026-12-11T16:00Z"


def test_zerlege_lehnt_entity_deklaration_ab():
    boese = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel></channel></rss>'
    try:
        sz.zerlege(boese, "x", "y", JETZT)
    except ValueError:
        return
    raise AssertionError("DOCTYPE/ENTITY haette abgelehnt werden muessen")


def test_sammle_uebersteht_ausfall_und_entfernt_dubletten():
    def abruf(url):
        if "kaputt" in url:
            raise OSError("Zeitueberschreitung")
        return RSS
    feeds = [("Märkte Deutschland", "A", "https://a/rss"), ("Märkte USA", "B", "https://b/rss"),
             ("Wirtschaft", "C", "https://kaputt/rss")]
    s = sz.sammle(JETZT, abruf=abruf, feeds=feeds)
    assert s["fehlgeschlagen"] == ["C"]
    assert sum(len(v) for v in s["themen"].values()) == 1             # gleiche Schlagzeile nur einmal


# ---------------------------------------------------------------- Rubrik im Dossier

def _daten(treffer, setups=()):
    return {"top_setups": {"erstellt": "2026-12-11T19:13:00+00:00", "setups": list(setups), "marktregime": {}},
            "signals": {"erstellt": "2026-12-11T19:00:00+00:00", "treffer": treffer},
            "pivot": {"treffer": [{"ticker": "PIV"}]}}


def _t(ticker, datum, status="termin"):
    return {"ticker": ticker, "name": ticker + " Inc.", "markt": "USA",
            "earnings": {"status": status, "datum": datum}}


def test_handelswoche_folgt_auf_den_datenstand():
    assert wd.handelswoche(_daten([]), JETZT) == (date(2026, 12, 14), date(2026, 12, 18))


def test_earnings_nur_in_der_woche_kandidaten_zuerst():
    tr = [_t("ZZZ", "2026-12-15"), _t("PIV", "2026-12-17"), _t("KAN", "2026-12-18"),
          _t("SPAET", "2026-12-21"), _t("UNKLAR", "2026-12-15", status="unbekannt")]
    t = wd.termine(_daten(tr, setups=[{"ticker": "KAN"}]), JETZT)
    assert [e["ticker"] for e in t["earnings"]] == ["KAN", "PIV", "ZZZ"]
    assert t["earnings"][0]["kandidat"] and t["earnings"][1]["pivot"]
    assert t["earnings_weitere"] == 0
    assert any(k["titel"] == "EZB-Zinsentscheid" for k in t["kalender"])


def test_earnings_werden_gekappt():
    tr = [_t(f"T{i:02d}", "2026-12-16") for i in range(wd.MAX_EARNINGS + 4)]
    t = wd.termine(_daten(tr), JETZT)
    assert len(t["earnings"]) == wd.MAX_EARNINGS and t["earnings_weitere"] == 4


def test_dossier_ohne_schlagzeilen_bleibt_gueltig():
    d = _daten([])
    d["top_setups"]["setups"] = []
    dossier = wd.baue_dossier(d, jetzt=JETZT)
    assert dossier["schlagzeilen"] is None and dossier["termine"]["von"] == "2026-12-14"
