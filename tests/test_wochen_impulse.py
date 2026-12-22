#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Selbsttest Region, Mindset und Ruhe der Wochenendausgabe (seit 2026-12-22). Ohne Netz."""
import os
import re
import sys
from datetime import datetime, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "..", "Signal-Hub", "src"))
import leitartikel
import schlagzeilen
import wochen_impulse as wi
import wochen_themen as wt

SEITE = open(os.path.join(HIER, "..", "wochen-dossier.html"), encoding="utf-8").read()


def e(titel, thema, quelle="A", zeit="2026-12-18T10:00Z"):
    return {"titel": titel, "thema": thema, "quelle": quelle, "zeit": zeit, "link": "https://example.org/"}


def test_impuls_wechselt_jede_woche_auch_ueber_den_jahreswechsel():
    kws = ["2026-KW51", "2026-KW52", "2026-KW53", "2027-KW01", "2027-KW02"]
    n = [wi.wochen_nummer(k) for k in kws]
    assert n == list(range(n[0], n[0] + 5))
    titel = [wi.impulse(k)["mindset"]["titel"] for k in kws]
    assert len(set(titel)) == 5
    assert wi.impulse("2026-KW52") == wi.impulse("2026-KW52")
    assert wi.impulse("kaputt") is None and wi.impulse(None) is None


def test_vorrat_vollstaendig_mit_quelle_und_ohne_empfehlung():
    assert [m["wer"] for m in wi.MINDSET] == ["Dieter Lange", "Tony Robbins"] * 4
    assert len({m["titel"] for m in wi.MINDSET}) == len(wi.MINDSET)
    for x in wi.MINDSET + wi.RUHE:
        assert all(x.values()) and x["link"].startswith("https://")
        text = " ".join(str(v) for v in x.values())
        assert "—" not in text and not leitartikel.VERBOTEN.search(text)


def test_wirtschaft_nord_braucht_ort_und_wirtschaft():
    W, K, P = wt.WIRTSCHAFT_NORD, *reversed(wt.REGION)
    alle = [e("Heide: Lyten übernimmt Northvolt-Baustelle", W), e("Kein Erdgas mehr aus Russland", W),
            e("Fähren nach Skandinavien weiter gefragt", K), e("Weihnachtsmarkt Kiel zufrieden", K),
            e("Rabatt beim Einkaufen im Kreis Plön", P), e("Aktuelle Baustellen im Kreis Plön, Hafen", P),
            e("Konzern meldet Insolvenz an", "Politik Deutschland")]
    assert {x["titel"][:5] for x in wt.wirtschaft_nord(alle)} == {"Heide", "Fähre", "Rabat"}


def test_region_ohne_dauerseiten_und_mit_quellenmischung():
    K = "Kiel und Schleswig-Holstein"
    alle = [e(f"Meldung Nummer {i} aus der Stadt", K, "KN", f"2026-12-18T1{i}:00Z") for i in range(6)]
    alle += [e("Klinik Helgoland bleibt bestehen", K, "NDR", "2026-12-16T10:00Z"),
             e("Kreis Plön", K, "NDR"), e("Benzinpreise Kiel aktuell: heute günstig tanken", K, "KN")]
    aus = wt.gemischt(alle, K, wt.REGION_RAUS)
    assert len(aus) == wt.JE_THEMA and "Klinik Helgoland bleibt bestehen" in [x["titel"] for x in aus]
    assert not any(wt.REGION_RAUS.search(x["titel"]) for x in aus)
    assert [x["zeit"] for x in aus] == sorted((x["zeit"] for x in aus), reverse=True)


def test_iso_zeit_wird_gelesen_und_altes_faellt_weg():
    def item(t, z):
        return f"<item><title>{t}</title><link>https://a.de/{t}</link><pubDate>{z}</pubDate></item>"
    xml = ("<rss><channel>" + item("Neu", "2026-12-18T10:00:00Z") + item("Alt", "2026-11-01T10:00:00Z") +
           "</channel></rss>").encode()
    aus = schlagzeilen.zerlege(xml, "x", "q", datetime(2026, 12, 19, tzinfo=timezone.utc))
    assert [(x["titel"], x["zeit"]) for x in aus] == [("Neu", "2026-12-18T10:00Z")]


def test_regionale_lichtblicke_auch_aus_dem_kreis_ploen():
    aus = leitartikel.region_liste([e("Gutes aus Plön", "Kreis Plön"), e("Bund", wt.WIRTSCHAFT_NORD)])
    assert [x["titel"] for x in aus] == ["Gutes aus Plön"]


def test_seite_kennt_die_rubriken_und_haelt_notizen_privat():
    themen = re.search(r"REGION_THEMEN = \[(.*?)\]", SEITE).group(1)
    assert set(re.findall(r"'([^']+)'", themen)) == set(wt.REGION) | {wt.WIRTSCHAFT_NORD}
    for i in ("region", "mindset", "ruhe"):
        assert f'id="{i}"' in SEITE and f"['{i}'," in SEITE
    assert "privat-impulse.daten.json" in SEITE
    for wurzel in ("src", ".github/workflows"):
        for name in os.listdir(os.path.join(HIER, "..", wurzel)):
            p = os.path.join(HIER, "..", wurzel, name)
            if os.path.isfile(p) and name != "wochen_impulse.py" and name.endswith((".py", ".yml")):
                assert "privat-impulse" not in open(p, encoding="utf-8").read()


def test_zitate_kommen_nur_aus_der_einen_sammlung():
    assert 'src="../assets/minervini-zitate.js"' in SEITE and "z.de" in SEITE
    quelle = open(os.path.join(HIER, "..", "src", "wochen_impulse.py"), encoding="utf-8").read()
    assert '_m("Mark Minervini"' not in quelle
    lauf = open(os.path.join(HIER, "..", ".github", "workflows", "wochenend-mail.yml"), encoding="utf-8").read()
    assert "-o assets/minervini-zitate.js" in lauf      # sonst fehlen die Zitate im PDF
