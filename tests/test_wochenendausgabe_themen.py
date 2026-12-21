#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Selbsttest Wochenendausgabe, Rubriken aus Micksch-Kurier und Wochen-
Terminvorschau (seit 2026-12-21, src/wochen_themen.py). Ohne Netz.

  python3 -m pytest tests/test_wochenendausgabe_themen.py -q
"""
import os
import sys
from datetime import date, datetime, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "..", "Signal-Hub", "src"))
import termin_kalender as tk
import wochen_dossier as wd
import wochen_themen as wt

JETZT = datetime(2026, 12, 19, 7, 0, tzinfo=timezone.utc)


def _rss(*titel):
    items = "".join(f"<item><title>{t}</title><link>https://example.org/{i}</link>"
                    f"<pubDate>Fri, 18 Dec 2026 10:00:00 +0100</pubDate></item>" for i, t in enumerate(titel))
    return f'<?xml version="1.0"?><rss><channel>{items}</channel></rss>'.encode()


def test_themen_nur_bekannte_rubriken_und_lichtblicke_gefiltert():
    def abruf(url):
        if "goodnews" in url:
            return _rss("Good News in History, December 18", "Forscher heilen seltene Krankheit")
        if "kaputt" in url:
            raise OSError("weg")
        return _rss("Bundestag beschliesst Haushalt")
    feeds = [("Politik Deutschland", "A", "https://a/rss"), ("Lichtblicke", "GNN", "https://goodnews/rss"),
             ("Tech und KI", "K", "https://kaputt/rss")]
    t = wt.themen(JETZT, abruf=abruf, feeds=feeds)
    assert list(t["themen"]) == ["Politik Deutschland", "Lichtblicke"]
    assert [e["titel"] for e in t["themen"]["Lichtblicke"]] == ["Forscher heilen seltene Krankheit"]
    assert t["fehlgeschlagen"] == ["K"]
    assert all(set(e) == {"titel", "link", "quelle", "thema", "zeit"} for l in t["themen"].values() for e in l)


def test_alle_feeds_https_und_themen_bekannt():
    assert all(u.startswith("https://") for _, _, u in wt.FEEDS)
    assert {th for th, _, _ in wt.FEEDS} <= set(wt.THEMEN)


def test_aufzug_per_stichwort_ohne_dubletten():
    a = [{"titel": "Kone steigert Auftragseingang", "thema": "Wirtschaft", "zeit": "2026-12-17T10:00Z"},
         {"titel": "Dax schliesst fester", "thema": "Märkte Deutschland", "zeit": "2026-12-17T11:00Z"}]
    b = [{"titel": "kone steigert auftragseingang", "thema": "Wirtschaft", "zeit": "2026-12-17T10:00Z"},
         {"titel": "Neue Aufzüge für den Kieler Hauptbahnhof", "thema": "Kiel und Schleswig-Holstein", "zeit": "2026-12-18T09:00Z"},
         {"titel": "Otis-Aktie im Fokus", "thema": "Lichtblicke", "zeit": "2026-12-18T09:00Z"}]
    assert [e["titel"] for e in wt.aufzug(a, b)] == ["Neue Aufzüge für den Kieler Hauptbahnhof", "Kone steigert Auftragseingang"]


def test_wetter_zerlegt_open_meteo():
    j = {"daily": {"time": ["2026-12-19", "2026-12-20"], "weather_code": [61, 0],
                   "temperature_2m_max": [5.8, 3.1], "temperature_2m_min": [2.0, -1.0],
                   "precipitation_sum": [4.2, 0.0], "precipitation_probability_max": [80, 5],
                   "wind_speed_10m_max": [30.0, 12.0]}}
    w = wt.wetter(abruf=lambda url: j)
    assert w["tage"][0]["wort"] == "Regen" and w["tage"][1]["wort"] == "klar"
    assert "Open-Meteo" in w["lizenz"]
    assert wt.wetter(abruf=lambda url: (_ for _ in ()).throw(OSError("weg"))) is None


def test_earnings_nur_universum_und_ohne_dubletten():
    uni = {"zeilen": [{"s": "NVDA", "n": "NVIDIA"}, {"s": "PAYX", "n": "Paychex"}]}
    def abruf(url):
        tag = url.rsplit("=", 1)[1]
        rows = {"2026-12-22": [{"symbol": "PAYX", "time": "time-pre-market"}, {"symbol": "FREMD"}],
                "2026-12-23": [{"symbol": "payx"}, {"symbol": "NVDA", "time": "time-after-hours"}]}.get(tag, [])
        if tag == "2026-12-24":
            raise OSError("weg")
        return {"data": {"rows": rows}}
    e = wt.earnings_woche(date(2026, 12, 21), date(2026, 12, 25), uni, abruf=abruf, pause=0)
    assert [(x["ticker"], x["datum"], x["zeit"]) for x in e["liste"]] == [
        ("PAYX", "2026-12-22", "vor Börsenbeginn"), ("NVDA", "2026-12-23", "nach Börsenschluss")]
    assert e["fehlgeschlagene_tage"] == 1
    assert wt.earnings_woche(date(2026, 12, 21), date(2026, 12, 25), None, abruf=abruf) is None


def test_wochenfokus_rangfolge_und_ohne_prognose():
    kal = tk.termine_zwischen(date(2027, 1, 11), date(2027, 1, 15))     # CPI, PPI, Einzelhandel
    f = wt.wochenfokus(kal)
    assert f.startswith("Die US-Verbraucherpreise am Mittwoch, 13.01. um 14:30 Uhr, takten")
    assert "Berichtssaison" in wt.wochenfokus([], [{"ticker": "X"}])
    assert "Keine großen Termine" in wt.wochenfokus([], [])


def test_neue_kalenderlisten_reichen_bis_gueltigkeitsende():
    for liste in (tk.PCE, tk.RETAIL):
        assert liste == sorted(liste)
        assert (tk.GUELTIG_BIS - date.fromisoformat(liste[-1][0])).days <= 45


def test_erstantraege_donnerstags_vor_feiertag_mittwochs():
    assert tk.erstantraege_tag(date(2027, 1, 14)) == date(2027, 1, 14)
    assert tk.erstantraege_tag(date(2027, 11, 25)) == date(2027, 11, 24)      # Thanksgiving
    t = [x for x in tk.termine_zwischen(date(2027, 11, 22), date(2027, 11, 26)) if "Erstanträge" in x["titel"]]
    assert [x["datum"] for x in t] == ["2027-11-24"] and t[0]["regel"]


def test_dossier_traegt_neue_rubriken_ohne_watchlist():
    d = {"top_setups": {"erstellt": "2026-12-18T22:00:00+00:00", "setups": [], "marktregime": {}},
         "signals": {"treffer": []}}
    eu = {"liste": [{"datum": "2026-12-22", "ticker": "PAYX", "name": "Paychex", "zeit": None}],
          "fehlgeschlagene_tage": 0, "quelle": "https://www.nasdaq.com/market-activity/earnings"}
    x = wd.baue_dossier(d, jetzt=JETZT, themen={"themen": {}}, aufzug=[], wetter=None, earnings_universum=eu)
    assert x["termine"]["earnings_universum"] == eu
    assert x["termine"]["wochenfokus"].startswith("Die PCE-Preisdaten am Mittwoch, 23.12.")
    assert "themen" in x and "wetter" in x and "watchlist" not in x
