#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Selbsttest Kursquelle (src/kursquelle.py, Kursspeicher-Schritt 3b, seit
2026-12-25). Ohne Netz. Geprueft: der Speicher liefert dem Scorer dasselbe wie
scorer.yahoo_chart, veraltete Reihen werden nie benutzt, Logbuch-Schluessel und
ohlc-history bleiben gleich, und jeder Ausfall endet im Eigenabruf.

  python3 -m pytest tests/test_kursquelle.py -q
"""
import datetime as dt
import os
import sys

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "src"))
import index_vergleich  # noqa: E402
import kursquelle as kq  # noqa: E402
import kursspeicher as ks  # noqa: E402
import ohlc_history  # noqa: E402
import pivot_backtest  # noqa: E402
import scorer  # noqa: E402

UTC = dt.timezone.utc
MITTWOCH = dt.date(2026, 12, 9)


def um(tag, stunde, minute=0):
    return dt.datetime(2026, 12, tag, stunde, minute, tzinfo=UTC)


def yahoo(bis=MITTWOCH, n=120, waehrung="USD", luecke=None):
    """Erfundene Chart-Antwort mit n Werktagen bis einschliesslich `bis`."""
    tage, t = [], bis
    while len(tage) < n:
        if t.weekday() < 5:
            tage.insert(0, t)
        t -= dt.timedelta(days=1)
    kurse = [ks.f32(20.005 + i * 0.137) for i in range(n)]
    vol = [1000 + i for i in range(n)]
    offen = list(kurse)
    if luecke is not None:
        vol[luecke], offen[luecke + 1] = None, None
    return {"chart": {"result": [{
        "meta": {"currency": waehrung, "gmtoffset": 0, "exchangeName": "NMS", "longName": "Muster",
                 "regularMarketPrice": kurse[-1], "fiftyTwoWeekHigh": 40.0, "fiftyTwoWeekLow": 10.0},
        "timestamp": [int(dt.datetime(d.year, d.month, d.day, 14, 30, tzinfo=UTC).timestamp()) for d in tage],
        "indicators": {"quote": [{"open": offen, "high": [ks.f32(k * 1.01) for k in kurse],
                                  "low": [ks.f32(k * 0.99) for k in kurse], "close": kurse, "volume": vol}]}}]}}


def reihe(abg="2026-12-10T06:45Z", **kw):
    return ks.zerlege_chart(yahoo(**kw)) | {"voll": "2026-12-10", "abg": abg}


def lege_ab(ordner, markt, werte):
    ks.schreibe(os.path.join(str(ordner), f"{markt}.json.gz"), {"meta": {}, "werte": werte})


@pytest.mark.parametrize("luecke", [None, 50])
def test_gleicher_chart_wie_der_eigenabruf(monkeypatch, luecke):
    antwort = yahoo(luecke=luecke)
    monkeypatch.setattr(scorer, "_http_json", lambda url: antwort)
    eigen = scorer.yahoo_chart("ABC")
    neu = kq.als_chart("ABC", reihe(luecke=luecke), dt.date(2026, 12, 10))
    for feld in ("dates", "closes", "opens", "highs", "lows", "volumes"):
        assert neu[feld] == eigen[feld], feld                    # bitgleich, nicht nur aehnlich
    assert neu["meta"] == {k: v for k, v in eigen["meta"].items() if k in ks.META_FELDER}
    assert set(eigen) | {"quelle"} == set(neu)


def test_scorer_metadaten_sind_alle_im_speicher():
    import re
    quelle = open(os.path.join(HIER, "..", "src", "scorer.py"), encoding="utf-8").read()
    gelesen = set(re.findall(r'\bmeta\.get\("(\w+)"\)', quelle))
    assert gelesen and gelesen <= set(ks.META_FELDER), gelesen - set(ks.META_FELDER)


def test_tauglich_nur_bis_zur_naechsten_eroeffnung():
    us, eu = reihe(), reihe(waehrung="EUR")
    assert kq.tauglich("ABC", us, um(10, 6, 50)) and kq.tauglich("SAP.DE", eu, um(10, 6, 50))
    assert not kq.tauglich("SAP.DE", eu, um(10, 8, 0))           # 09:00 Berlin: Xetra offen
    assert not kq.tauglich("R0P.MU", eu, um(10, 6, 50))          # Regionalboerse ab 07:30
    assert kq.tauglich("ABC", us, um(10, 14, 10))                # 15:10 Berlin: US noch zu
    assert not kq.tauglich("ABC", us, um(10, 16, 10))            # US offen -> laufender Bar noetig
    assert not kq.tauglich("ABC", us, um(11, 6, 50))             # Vortagesspeicher


def test_wochenende_traegt_bis_montag():
    r = reihe(abg="2026-12-12T06:45Z", bis=dt.date(2026, 12, 11))
    assert kq.tauglich("ABC", r, um(12, 20, 40)) and kq.tauglich("ABC", r, um(13, 16, 10))
    assert not kq.tauglich("ABC", r, um(14, 16, 10))


def test_yahoo_einen_tag_hinterher_ist_untauglich():
    # 16. und 23.12.2026: Index-Bar des Vortags fehlte morgens noch
    assert not kq.tauglich("^GSPC", reihe(bis=dt.date(2026, 12, 8)), um(10, 6, 50))


def test_laufender_bar_und_altbestand_sind_untauglich():
    assert not kq.tauglich("ABC", reihe(abg="2026-12-09T18:00Z"), um(9, 18, 5))   # US offen beim Abruf
    ohne = reihe()
    del ohne["m"]
    assert not kq.tauglich("ABC", ohne, um(10, 6, 50))


def test_fuelle_cache_nur_angefragte_und_nichts_ueberschreiben(tmp_path):
    lege_ab(tmp_path, "us", {"ABC": reihe(), "ALT": reihe(bis=dt.date(2026, 12, 1)), "DA": reihe(), "EXTRA": reihe()})
    jetzt = um(10, 6, 50)
    tag = jetzt.astimezone().strftime("%Y-%m-%d")
    cache = {f"DA@{tag}": {"closes": [1]}}
    assert kq.fuelle_cache(cache, ["ABC", "ALT", "DA", "FEHLT", None], str(tmp_path), jetzt) == 1
    assert set(cache) == {f"ABC@{tag}", f"DA@{tag}"} and cache[f"DA@{tag}"] == {"closes": [1]}
    assert cache[f"ABC@{tag}"]["quelle"] == pivot_backtest.KURSQUELLE == "kursspeicher"


def test_ohne_oder_mit_kaputtem_speicher_bleibt_der_eigenabruf(tmp_path):
    cache = {}
    assert kq.fuelle_cache(cache, ["ABC"], str(tmp_path), um(10, 6, 50)) == 0
    (tmp_path / "us.json.gz").write_bytes(b"kaputt")
    assert kq.fuelle_cache(cache, ["ABC"], str(tmp_path), um(10, 6, 50)) == 0
    lege_ab(tmp_path, "us", {"ABC": {"d": ["2026-12-09"], "m": {"x": 1}, "abg": "unlesbar"}})
    assert kq.fuelle_cache(cache, ["ABC"], str(tmp_path), um(10, 6, 50)) == 0
    assert cache == {}


def test_scorer_holt_nur_was_fehlt(monkeypatch, tmp_path):
    lege_ab(tmp_path, "us", {"ABC": reihe()})
    jetzt = um(10, 6, 50)
    tag = jetzt.astimezone().strftime("%Y-%m-%d")

    class Uhr(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return jetzt.astimezone(tz) if tz else jetzt.astimezone().replace(tzinfo=None)

    geholt = []
    monkeypatch.setattr(scorer, "datetime", Uhr)
    monkeypatch.setattr(scorer.time, "sleep", lambda s: None)
    monkeypatch.setattr(scorer, "yahoo_chart", lambda s: geholt.append(s) or {"closes": [1]})
    cache = {}
    kq.fuelle_cache(cache, ["ABC", "NEU"], str(tmp_path), jetzt)
    scorer.prefetch_charts_parallel(["ABC", "NEU"], cache)
    assert geholt == ["NEU"] and cache[f"NEU@{tag}"] == {"closes": [1]}


def test_logbuch_schluessel_und_ohlc_history_gleich(monkeypatch):
    antwort = yahoo()
    monkeypatch.setattr(scorer, "_http_json", lambda url: antwort)
    eigen = scorer.yahoo_chart("ABC") | {"abgerufen": "2026-12-10T06:50Z"}
    neu = kq.als_chart("ABC", reihe(), dt.date(2026, 12, 10))
    schluessel, zeilen = [], []
    for c in (eigen, neu):
        ht = index_vergleich.handelstag_fuer({"USA": c}, "USA", "ABC", vor_datum="2026-12-10")
        schluessel.append(index_vergleich.logbuch_schluessel(
            {"handelstag": ht, "datum": "2026-12-10", "ticker": "ABC", "status": "ARMED"}, "ticker", "status"))
        daten = scorer._chartdaten(c["closes"], c["volumes"], c["opens"], c["highs"], c["lows"],
                                   dates=c["dates"], abgerufen=c["abgerufen"])
        zeilen.append(ohlc_history.zeilen_nach_handelstag(
            {"treffer": [{"ticker": "ABC", "markt": "USA", "chart": daten}]}, um(10, 7)))
    assert schluessel[0] == schluessel[1] and schluessel[0][0] == ("HT", "2026-12-09")
    assert zeilen[0] == zeilen[1] and zeilen[0][0]["2026-12-09"][0]["ticker"] == "ABC"


def test_logbuch_nennt_die_tatsaechliche_quelle():
    cache = {"ABC@2026-12-10": {"quelle": "kursspeicher"}, "XYZ@2026-12-10": {"closes": [1]}}
    assert pivot_backtest._kursquelle(cache, "ABC", "2026-12-10") == "kursspeicher"
    assert pivot_backtest._kursquelle(cache, "XYZ", "2026-12-10") == "eigenabruf"
    assert pivot_backtest._kursquelle(None, "ABC", "2026-12-10") == "eigenabruf"
