#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Selbsttest Kursspeicher (src/kursspeicher.py, seit 2026-12-11): Zerlegen der
Yahoo-Antwort, Nachtrag an den Bestand, Split-Waechter, Luecke, Notbremse,
Lesen/Schreiben. Kein Netz: Yahoo wird durch erfundene Kursreihen ersetzt.

  python3 -m pytest tests/test_kursspeicher.py
"""

import os
import re
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "src"))
import kursspeicher as ks  # noqa: E402

BASIS = date(2026, 1, 5)


def handelstage(n, start=BASIS):
    tage, d = [], start
    while len(tage) < n:
        if d.weekday() < 5:
            tage.append(d)
        d += timedelta(days=1)
    return tage


def yahoo_antwort(tage, kurse, offset=-18000, adj_faktor=0.98):
    """Erfundene Chart-API-Antwort; Zeitstempel 09:30 Boersenzeit."""
    ts = [int(datetime(d.year, d.month, d.day, 14, 30, tzinfo=timezone.utc).timestamp()) for d in tage]
    return {"chart": {"result": [{
        "meta": {"currency": "USD", "gmtoffset": offset, "exchangeName": "NMS", "longName": "Muster AG",
                 "chartPreviousClose": 1.0},
        "timestamp": ts,
        "indicators": {
            "quote": [{"open": kurse, "high": [k * 1.01 for k in kurse],
                       "low": [k * 0.99 for k in kurse], "close": kurse,
                       "volume": [1000] * len(kurse)}],
            "adjclose": [{"adjclose": [k * adj_faktor for k in kurse]}]}}]}}


ks.WIEDERHOL_PAUSE = 0


class FakeYahoo:
    """Liefert je Symbol eine feste 'Wahrheit'; range=1mo -> letzte 21 Bars."""

    def __init__(self, tage, kurse):
        self.tage, self.kurse, self.aufrufe = tage, kurse, []

    def __call__(self, url):
        self.aufrufe.append(url)
        n = 21 if "range=1mo" in url else len(self.tage)
        return yahoo_antwort(self.tage[-n:], self.kurse[-n:])


class Zerlegen(unittest.TestCase):
    def test_reihe_und_boersentag(self):
        tage = handelstage(3)
        r = ks.zerlege_chart(yahoo_antwort(tage, [10.0, 11.0, 12.0]))
        self.assertEqual(r["d"], [d.isoformat() for d in tage])
        self.assertEqual(r["c"], [10.0, 11.0, 12.0])
        self.assertEqual(r["a"], [9.8, 10.78, 11.76])   # dividendenbereinigt nur getrennt
        self.assertEqual(r["w"], "USD")

    def test_bars_ohne_schluss_fallen_weg(self):
        tage = handelstage(3)
        a = yahoo_antwort(tage, [10.0, 11.0, 12.0])
        a["chart"]["result"][0]["indicators"]["quote"][0]["close"][1] = None
        self.assertEqual(len(ks.zerlege_chart(a)["d"]), 2)

    def test_kurse_verlustfrei_auch_unter_einem_cent(self):
        # TIPS (OTC, um 0,001 $): 4 Nachkommastellen machten aus 0,00115 -> 0,0012 (4,2 %)
        for roh in (0.0011500000255182385, 36.005001068115234, 26.450000762939453, 812345.6875, 2624.0):
            self.assertEqual(ks.f32(ks._r(roh)), roh)
        self.assertEqual(ks._r(36.005001068115234), 36.005)      # bleibt kompakt
        self.assertIsNone(ks._r(None))

    def test_metadaten_nur_benoetigte_felder(self):
        r = ks.zerlege_chart(yahoo_antwort(handelstage(3), [10.0, 11.0, 12.0]))
        self.assertEqual(r["m"], {"currency": "USD", "exchangeName": "NMS", "longName": "Muster AG"})

    def test_leere_antwort(self):
        self.assertIsNone(ks.zerlege_chart({"chart": {"result": None}}))


class Aktualisieren(unittest.TestCase):
    def setUp(self):
        self.tage = handelstage(300)
        self.kurse = [100.0 + i * 0.1 for i in range(300)]

    def test_erster_abruf_ist_voll(self):
        y = FakeYahoo(self.tage, self.kurse)
        r, art = ks.aktualisiere("ABC", None, self.tage[-1], y)
        self.assertEqual(art, "voll")
        self.assertEqual(len(r["d"]), 300)
        self.assertIn("range=2y", y.aufrufe[0])

    def test_nachtrag_haengt_an(self):
        y = FakeYahoo(self.tage[:280], self.kurse[:280])
        alt, _ = ks.aktualisiere("ABC", None, self.tage[279], y)
        y2 = FakeYahoo(self.tage, self.kurse)
        r, art = ks.aktualisiere("ABC", alt, self.tage[279] + timedelta(days=2), y2)
        self.assertEqual(art, "nachtrag")
        self.assertEqual(r["d"][-1], self.tage[-1].isoformat())
        self.assertEqual(len(r["d"]), 300)
        self.assertEqual(r["voll"], alt["voll"])
        self.assertTrue(all("range=1mo" in u for u in y2.aufrufe))

    def test_altbestand_ohne_metadaten_wird_ganz_neu_geholt(self):
        y = FakeYahoo(self.tage, self.kurse)
        alt, _ = ks.aktualisiere("ABC", None, self.tage[-1], y)
        self.assertIn("m", ks.aktualisiere("ABC", alt, self.tage[-1], y)[0])   # Nachtrag behaelt sie
        del alt["m"]
        self.assertEqual(ks.aktualisiere("ABC", alt, self.tage[-1], y)[1], "voll")

    def test_split_erzwingt_vollen_abruf(self):
        y = FakeYahoo(self.tage[:280], self.kurse[:280])
        alt, _ = ks.aktualisiere("ABC", None, self.tage[279], y)
        geteilt = [k / 4 for k in self.kurse]          # 4:1-Split, Yahoo schreibt rueckwirkend um
        y2 = FakeYahoo(self.tage, geteilt)
        r, art = ks.aktualisiere("ABC", alt, self.tage[279] + timedelta(days=2), y2)
        self.assertEqual(art, "split")
        self.assertEqual(r["c"][0], ks._r(geteilt[0]))  # ganze Reihe neu, nicht gemischt
        self.assertIn("range=2y", y2.aufrufe[-1])

    def test_luecke_erzwingt_vollen_abruf(self):
        y = FakeYahoo(self.tage[:200], self.kurse[:200])
        alt, _ = ks.aktualisiere("ABC", None, self.tage[199], y)
        y2 = FakeYahoo(self.tage, self.kurse)           # 100 Tage spaeter, 1mo reicht nicht
        alt["voll"] = (self.tage[-1] - timedelta(days=2)).isoformat()
        r, art = ks.aktualisiere("ABC", alt, self.tage[-1], y2)
        self.assertEqual(art, "split")
        self.assertEqual(len(r["d"]), 300)

    def test_woechentlich_voller_abruf(self):
        y = FakeYahoo(self.tage, self.kurse)
        alt, _ = ks.aktualisiere("ABC", None, self.tage[-1], y)
        _, art = ks.aktualisiere("ABC", alt, self.tage[-1] + timedelta(days=ks.VOLL_TAGE), y)
        self.assertEqual(art, "voll")

    def test_fenster_gekappt(self):
        tage = handelstage(700)
        y = FakeYahoo(tage, [50.0] * 700)
        r, _ = ks.aktualisiere("ABC", None, tage[-1], y)
        self.assertEqual(len(r["d"]), ks.FENSTER_BARS)


class MarktUndNotbremse(unittest.TestCase):
    def test_abdeckung_und_ersetzen(self):
        tage = handelstage(100)
        y = FakeYahoo(tage, [20.0] * 100)
        neu = ks.baue_markt("us", ["A", "B", "C"], None, tage[-1], y, workers=2)
        self.assertEqual(neu["meta"]["ist"], 3)
        self.assertEqual(neu["meta"]["abdeckung"], 1.0)
        self.assertTrue(ks.notbremse(neu, None)[0])

    def test_notbremse_bei_ausfall(self):
        tage = handelstage(100)
        y = FakeYahoo(tage, [20.0] * 100)
        alt = ks.baue_markt("us", ["A", "B", "C"], None, tage[-1], y, workers=1)

        def kaputt(url):
            raise OSError("429 Too Many Requests")

        neu = ks.baue_markt("us", ["A", "B", "C"], alt, tage[-1] + timedelta(days=8), kaputt, workers=1)
        self.assertEqual(neu["meta"]["ist"], 0)                  # Altstand zaehlt nicht als aktuell
        self.assertEqual(neu["werte"]["A"], alt["werte"]["A"])  # aber er bleibt erhalten
        self.assertFalse(ks.notbremse(neu, alt)[0])

    def test_notbremse_regeln(self):
        def meta(soll, ist):
            return {"meta": {"soll": soll, "ist": ist, "abdeckung": ist / soll if soll else 0}}
        self.assertFalse(ks.notbremse(meta(100, 80), None)[0])
        self.assertTrue(ks.notbremse(meta(100, 95), None)[0])
        alt = {"werte": {str(i): {} for i in range(200)}}
        self.assertFalse(ks.notbremse(meta(100, 100), alt)[0])   # Universum halbiert
        self.assertFalse(ks.notbremse(meta(0, 0), None)[0])

    def test_schreiben_und_lesen(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "us.json.gz")
            ks.schreibe(p, {"meta": {"version": 1}, "werte": {}})
            self.assertEqual(ks.lies(p)["meta"]["version"], 1)
            self.assertIsNone(ks.lies(os.path.join(t, "fehlt.json.gz")))


class Pipeline(unittest.TestCase):
    """Reiner Text, kein PyYAML (im Test-Tor der Cloud nicht installiert)."""

    def setUp(self):
        with open(os.path.join(HIER, "..", ".github", "workflows", "pipeline.yml"), encoding="utf-8") as f:
            self.text = f.read()
        self.job = self.text.split("\n  kursspeicher:\n", 1)[1].split("\n  signal-hub:\n", 1)[0]

    def _kopf(self, job):
        return self.text.split(f"\n  {job}:\n", 1)[1].split("\n    steps:\n", 1)[0]

    def test_speicher_laeuft_vor_dem_scorer(self):
        self.assertIn("needs: [tests, kursspeicher]", self._kopf("signal-hub"))
        self.assertIn("needs: tests", self._kopf("kursspeicher"))
        self.assertNotIn("signal-hub-data", self.job)            # Artifact gibt es da noch nicht

    def test_ausfall_des_speichers_haelt_nichts_auf(self):
        # Ohne eigenes if ueberspringt GitHub auch indirekt abhaengige Jobs.
        self.assertIn("if: ${{ !cancelled() && needs.tests.result == 'success' }}", self._kopf("signal-hub"))
        for job in ("price-action-hub", "rotation-dashboard", "deploy"):
            self.assertIn("!cancelled() && needs.signal-hub.result == 'success'", self._kopf(job), job)
        self.assertIn("timeout-minutes", self._kopf("kursspeicher"))

    def test_deploy_wartet_nicht_auf_den_kursspeicher(self):
        deploy = self.text.split("\n  deploy:\n", 1)[1]
        needs = re.search(r"needs: \[([^\]]*)\]", deploy).group(1)
        self.assertNotIn("kursspeicher", needs)

    def test_magazin_download_laesst_kursspeicher_aus(self):
        self.assertIn('--exclude "kursspeicher/**"', self.text)

    def test_schreibt_nur_nach_kursspeicher(self):
        ziele = re.findall(r"rclone copy \S+ r2:signalhub-magazine/(\S*)", self.job)
        self.assertTrue(ziele)
        self.assertTrue(all(z.startswith("kursspeicher/") for z in ziele), ziele)
        self.assertNotIn("rclone sync", self.job)        # sync wuerde loeschen
        self.assertNotIn("rclone delete", self.job)


if __name__ == "__main__":
    unittest.main()
