# -*- coding: utf-8 -*-
"""Abstand des Leitindex zu MA50/MA200/10-Monats-EMA in markt_regime() —
reine Anzeige, darf die Einstufung nicht beruehren."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import scorer  # noqa: E402


def test_abstand_vorzeichen_und_hoehe():
    closes = [100.0] * 250 + [110.0]
    r = scorer.markt_regime([(closes, None)], [[100.0] * 60 + [90.0]])
    a = r["abstand"]
    assert a["ma50"] == round((110 / 100.2 - 1) * 100, 1)
    assert a["ma200"] == round((110 / 100.05 - 1) * 100, 1)
    assert a["ema10m"] < 0


def test_ohne_monatsdaten_kein_ema_abstand():
    r = scorer.markt_regime([([100.0] * 250, None)])
    assert r["abstand"] == {"ma50": 0.0, "ma200": 0.0, "ema10m": None}


def test_usa_nimmt_den_ersten_index():
    a, b = [100.0] * 250 + [110.0], [100.0] * 250 + [90.0]
    assert scorer.markt_regime([(a, None), (b, None)])["abstand"]["ma50"] > 0
