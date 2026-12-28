"""Drei-Daumen-Regel nach André Stagge im Scan (seit 2026-12-28)."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import drei_daumen as dd  # noqa: E402
import pivot_backtest  # noqa: E402
import scorer  # noqa: E402
import top10  # noqa: E402


def reihe(neu, n=250):
    """n Werktage bis 30.12.2025 zu 100, danach die Kurse ab 02.01.2026."""
    tage, d = [], dt.date(2025, 12, 30)
    while len(tage) < n:
        if d.weekday() < 5:
            tage.insert(0, d.isoformat())
        d -= dt.timedelta(days=1)
    d = dt.date(2026, 1, 2)
    kurse = [100.0] * n
    for k in neu:
        while d.weekday() > 4:
            d += dt.timedelta(days=1)
        tage.append(d.isoformat())
        kurse.append(k)
        d += dt.timedelta(days=1)
    return tage, kurse


def test_daumen_und_einordnung():
    r = dd.berechne(*reihe([101, 102, 103, 104, 105, 110]))
    assert r["hand"] == [1, 1, 1] and r["label"] == "stark positiv" and r["pct"][0] == 5.0 and r["pct"][2] == 10.0
    assert dd.berechne(*reihe([99, 98, 97, 96, 95, 90]))["label"] == "stark negativ"
    r = dd.berechne(*reihe([99, 101, 99, 99, 98, 110]))              # schwacher Start bleibt stehen
    assert r["hand"] == [-1, 1, 1] and (r["hoch"], r["runter"]) == (2, 1)


def test_fuenfter_handelstag_erst_nach_schluss():
    tage, kurse = reihe([101, 101, 101, 101, 99])
    assert tage[-1] == "2026-01-08"
    chart = {"dates": tage, "closes": kurse}
    vor = dd.aus_chart("SAP.DE", "Europa", dict(chart, abgerufen="2026-01-08T14:00Z"))
    nach = dd.aus_chart("SAP.DE", "Europa", dict(chart, abgerufen="2026-01-08T18:00Z"))
    assert vor["hand"][0] is None and vor["label"] == "unvollständig" and nach["hand"][0] == -1


def test_boersengang_und_fehlende_daten():
    r = dd.berechne(*reihe([101] * 60, n=0))
    assert r["hand"] == [None] * 3 and r["hoch"] == 0
    assert dd.berechne([], []) is None and dd.aus_chart("X", "USA", {}) is None
    assert dd.aus_chart("X", "USA", {"dates": ["kaputt"], "closes": [1.0], "abgerufen": "kaputt"}) is None


def test_messfeld_ohne_einfluss_auf_den_rang():
    def sig(tk, score, hand):
        return {"ticker": tk, "score": score, "rs_rating": 95,
                "drei_daumen": {"hand": hand, "hoch": hand.count(1)} if hand else None}
    piv = {"treffer": [{"ticker": t, "pivot_status": "ARMED"} for t in "ABC"]}
    f = top10.log_felder({"treffer": [sig("A", 90, [-1, -1, -1]), sig("B", 80, [1, 1, 1]), sig("C", 70, [None, 1, 1])]}, piv)
    g = top10.log_felder({"treffer": [sig("A", 90, None), sig("B", 80, None), sig("C", 70, None)]}, piv)
    assert [f[t]["drei_daumen"] for t in "ABC"] == [0, 3, None] and g["A"]["drei_daumen"] is None
    for t in "ABC":
        assert {k: v for k, v in f[t].items() if k != "drei_daumen"} == {k: v for k, v in g[t].items() if k != "drei_daumen"}


def test_feld_kommt_in_uebersicht_und_archiv():
    q = open(scorer.__file__, encoding="utf-8").read()
    block = q[q.index("_UEBERSICHT_AUSSCHLUSS = ("):]
    assert "drei_daumen" not in block[:block.index(")")]
    assert open(pivot_backtest.__file__, encoding="utf-8").read().count('"gewinn_trend", "drei_daumen")') == 2
