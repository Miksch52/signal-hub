#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Selbsttest Kursschatten (Signal-Hub/src/kursschatten.py, seit 2026-12-11).
Ohne Netz. Geprueft: Vergleich nur gemeinsamer, abgeschlossener Tage,
Schwelle 0,1 %, fehlende Werte, Verlauf gekappt, und vor allem: der
Schattenbetrieb wirft nie und veraendert den Scorer-Cache nicht.

  python3 -m pytest tests/test_kursschatten.py -q
"""
import copy
import gzip
import json
import os
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "..", "Signal-Hub", "src"))
import kursschatten as ks

TAGE = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]


def chart(closes, tage=TAGE):
    return {"dates": list(tage), "closes": list(closes)}


def reihe(closes, tage=TAGE):
    return {"d": list(tage), "c": list(closes)}


def test_gleiche_reihen_sauber_letzter_bar_zaehlt_nicht():
    # letzter Bar weicht ab (laufender Handelstag) -> egal
    n, g = ks.vergleiche_wert(chart([10, 11, 12, 13, 14.9]), reihe([10, 11, 12, 13, 14]))
    assert (n, g) == (4, 0.0)                    # 07.-10.12. gemeinsam, 11.12. bleibt draussen
    # Speicher einen Tag aelter (07:37 nach dem Scorer): Vergleich bis 09.12.
    n, g = ks.vergleiche_wert(chart([10, 11, 12, 13, 14.9]), reihe([10, 11, 12, 13], TAGE[:4]))
    assert (n, g) == (3, 0.0)


def test_abweichung_und_schwelle():
    sp = {"A": reihe([100, 100, 100, 100, 100]), "B": reihe([100, 100, 100, 100, 100])}
    e = ks.abgleich({"A": chart([100, 100.05, 100, 100, 100]),      # 0,05 % -> sauber
                     "B": chart([100, 101, 100, 100, 100]),         # 1 % -> nicht sauber
                     "C": chart([1, 2, 3, 4, 5]),                   # fehlt im Speicher
                     "D": None}, sp)                                # kein Chart -> nicht gezaehlt
    assert (e["geprueft"], e["im_speicher"], e["verglichen"], e["sauber"]) == (3, 2, 2, 1)
    assert e["fehlt"] == ["C"] and e["abdeckung"] == round(2 / 3, 4)
    assert [x["symbol"] for x in e["schlechteste"]] == ["B"] and e["schlechteste"][0]["abw_pct"] == 1.0


def test_verschobene_tage_ohne_gemeinsame():
    n, g = ks.vergleiche_wert(chart([1, 2, 3]), reihe([1, 2, 3], ["2025-01-01", "2025-01-02", "2025-01-03"]))
    assert (n, g) == (0, None)


def _speicher_schreiben(ordner, werte):
    with gzip.open(os.path.join(ordner, "us.json.gz"), "wt", encoding="utf-8") as f:
        json.dump({"meta": {}, "werte": werte}, f)


def test_schatten_lauf_veraendert_cache_nicht_und_kappt_verlauf(tmp_path, monkeypatch):
    monkeypatch.setattr(ks, "MAX_LAEUFE", 3)
    _speicher_schreiben(tmp_path, {"A": reihe([1, 2, 3, 4, 5])})
    cache = {"A@2026-12-11": chart([1, 2, 3, 4, 5]), "A@2026-12-10": chart([9, 9, 9, 9, 9]), "X@2026-12-11": None}
    vorher = copy.deepcopy(cache)
    for _ in range(5):
        e = ks.schatten_lauf(cache, "2026-12-11", ordner=str(tmp_path))
    assert cache == vorher                                   # Scorer-Daten unangetastet
    assert e["geprueft"] == 1 and e["sauber"] == 1           # nur heutige Cache-Eintraege
    verlauf = json.load(open(tmp_path / "schatten.json"))
    assert len(verlauf) == 3


def test_ohne_speicher_und_bei_fehler_kein_abbruch(tmp_path):
    assert ks.schatten_lauf({"A@2026-12-11": chart([1, 2])}, "2026-12-11", ordner=str(tmp_path)) is None
    (tmp_path / "us.json.gz").write_bytes(b"kaputt")
    assert ks.schatten_lauf({"A@2026-12-11": chart([1, 2])}, "2026-12-11", ordner=str(tmp_path)) is None


def test_werte_aus_dem_speicher_werden_nicht_mit_sich_selbst_verglichen():
    sp = {"A": reihe([1, 2, 3, 4, 5]), "B": reihe([1, 2, 3, 4, 5])}
    aus_speicher = chart([9, 9, 9, 9, 9]) | {"quelle": "kursspeicher"}
    e = ks.abgleich({"A": aus_speicher, "B": chart([1, 2, 3, 4, 5])}, sp)
    assert (e["geprueft"], e["im_speicher"], e["aus_speicher"], e["verglichen"], e["sauber"]) == (2, 2, 1, 1, 1)
    e = ks.abgleich({"A": aus_speicher}, sp)
    assert e["verglichen"] == 0 and e["anteil_sauber"] is None       # nichts verglichen, kein Urteil


def test_schatten_schreibt_nie_in_den_cache_des_scorers():
    quelle = open(os.path.join(HIER, "..", "src", "scorer.py"), encoding="utf-8").read()
    assert quelle.count("kursschatten.") == 1 and "lade_speicher" not in quelle
