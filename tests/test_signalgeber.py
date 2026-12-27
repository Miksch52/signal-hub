#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Signalgeber "Momentum oder Value" (src/signalgeber.py): Rechenkern, Wochen-
abschluss, Logbuch und Forward-Test. Ohne Netz, nur Wegwerfverzeichnisse."""
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import signalgeber as s  # noqa: E402

UTC = timezone.utc
SAMSTAG = datetime(2026, 12, 26, 7, 0, tzinfo=UTC)


def werktage(ende, n):
    d, aus = date.fromisoformat(ende), []
    while len(aus) < n:
        if d.weekday() < 5:
            aus.append(d.isoformat())
        d -= timedelta(days=1)
    return aus[::-1]


def reihe(tage, schritt, start=100.0):
    k = [start * (1 + schritt) ** i for i in range(len(tage))]
    return {"d": tage, "a": k, "c": k, "v": [1000] * len(tage)}


def reihen(ende="2026-12-24", n=420, mom=0.001, val=-0.001):
    t = werktage(ende, n)
    return {c[g]: reihe(t, x) for c in s.MAERKTE.values() for g, x in (("momentum", mom), ("value", val))}


def test_wertfunktion_verluste_wiegen_staerker():
    assert s.gefuehlt(0) == 0
    assert s.gefuehlt(10) == pytest.approx(10 ** 0.88)
    assert s.gefuehlt(-10) == pytest.approx(-2.25 * s.gefuehlt(10))


def test_einstand_gewichtet_volumen_und_alter():
    n = s.FENSTER
    assert s.einstand([50.0] * n, [7] * n, n - 1) == pytest.approx(50)
    assert s.einstand([50.0] * n, [0] * n, n - 1) is None
    kurse = [10.0] * (n // 2) + [20.0] * (n // 2)
    assert s.einstand(kurse, [1] * n, n - 1) > 15          # juengere Tage zaehlen mehr
    assert s.einstand(kurse, [9] * (n // 2) + [1] * (n // 2), n - 1) < 15


def test_schwelle_ist_ausschliesslich():
    assert [s.urteil(x) for x in (3.01, 3, 0, -3, -3.01)] == ["momentum", "offen", "offen", "offen", "value"]


@pytest.mark.parametrize("mom,val,soll", [(0.001, -0.001, "momentum"), (-0.001, 0.001, "value"), (0.001, 0.001, "offen")])
def test_urteil_folgt_den_kursen(mom, val, soll):
    d = s.baue(reihen(mom=mom, val=val), SAMSTAG)
    assert {m["woche"]["u"] for m in d["maerkte"].values()} == {soll}


def test_laufender_handelstag_zaehlt_erst_nach_schluss():
    r = reihe(["2026-12-22", "2026-12-23"], 0.01)
    vor, nach = (datetime(2026, 12, 23, h, 31, tzinfo=UTC) for h in (20, 21))
    assert list(s.fertige_bars(r, (21, 30), vor)) == ["2026-12-22"]
    assert list(s.fertige_bars(r, (21, 30), nach)) == ["2026-12-22", "2026-12-23"]


def test_woche_gilt_erst_nach_freitagsschluss():
    tage = [{"t": t, "u": "offen"} for t in ("2026-12-18", "2026-12-23", "2026-12-24")]
    do = datetime(2026, 12, 24, 23, 0, tzinfo=UTC)
    assert [w["t"] for w in s.wochenwerte(tage, do, (21, 30))] == ["2026-12-18"]
    # Feiertagswoche: Donnerstag war der letzte Handelstag
    assert [w["t"] for w in s.wochenwerte(tage, SAMSTAG, (21, 30))] == ["2026-12-18", "2026-12-24"]


def test_seit_und_wechsel():
    w = [{"t": str(i), "u": u} for i, u in enumerate(["value", "offen", "momentum", "momentum"])]
    assert s.seit(w) == ("2", False)
    assert s.seit(w[2:]) == ("2", True)
    assert s.wechsel(w)[0] == {"t": "2", "von": "offen", "zu": "momentum"}


def test_fehlende_reihe_laesst_alten_stand_stehen(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "AUSGABE", str(tmp_path / "x.json"))
    monkeypatch.setattr(s.kursspeicher, "hole", lambda sym, spanne, abruf=None: None)
    s.main(SAMSTAG)
    assert not (tmp_path / "x.json").exists()


def test_logbuch_je_woche_einmal_und_erster_eintrag_gilt():
    d = s.baue(reihen(), SAMSTAG)
    lb = s.ergaenze([], d, "2026-12-26")
    assert [(e["markt"], e["woche"]) for e in lb] == [("Europa", "2026-12-21"), ("USA", "2026-12-21")]
    lb[0]["urteil"] = "value"
    lb2 = s.ergaenze(lb, d, "2026-12-27")
    assert len(lb2) == 2 and lb2[0]["urteil"] == "value" and lb2[0]["datum"] == "2026-12-26"
    assert s.ergaenze(lb2, d, "2027-06-01") == []          # nach Alter gekappt


def test_reife_erst_nach_vier_abgeschlossenen_wochen():
    lb = s.ergaenze([], s.baue(reihen(), SAMSTAG), "2026-12-26")
    r = reihen(ende="2027-01-22", n=440)
    assert s.reife({}, lb, r, datetime(2027, 1, 22, 12, 0, tzinfo=UTC)) == {}
    a = s.reife({}, lb, r, datetime(2027, 1, 23, 7, 0, tzinfo=UTC))
    f = a["2026-12-21|USA"]
    assert f["bis"] == "2027-01-22" and f["urteil"] == "momentum" and f["vorsprung"] > 0
    # Value-Urteil bei steigendem Momentum = negativer Vorsprung
    f2 = s.reife({}, [dict(e, urteil="value") for e in lb], r, datetime(2027, 1, 23, 7, 0, tzinfo=UTC))
    assert f2["2026-12-21|USA"]["vorsprung"] == -f["vorsprung"]


def test_termine_ueberlappungsfrei_und_urteil_liegt_dahinter():
    h = s.HAUPTVERGLEICH
    start = date.fromisoformat(h["erste_woche"])
    wochen = [(start + timedelta(days=7 * i)).isoformat() for i in range(200)]
    t = [w for w in wochen if s.ist_termin(w)]
    assert len(t) == h["termine"] and t[1] == "2027-01-18"
    assert date.fromisoformat(t[-1]) + timedelta(days=32) < date.fromisoformat(h["urteil_am"])
    assert set(range(s.MIN_TERMINE - 1, h["termine"])) <= set(s.T_KRITISCH)


def test_auswertung_belegt_nur_mit_klarem_vorsprung():
    start = date.fromisoformat(s.HAUPTVERGLEICH["erste_woche"])

    def faelle(werte):
        return [{"woche": (start + timedelta(days=28 * i)).isoformat(), "vorsprung": v} for i, v in enumerate(werte)]
    assert s.werte_aus(faelle([2.0, 1.0] * 10))["belegt"]
    assert not s.werte_aus(faelle([2.0, -2.0] * 10))["belegt"]
    assert not s.werte_aus(faelle([2.0, 1.0] * 3))["belegt"]
    assert not s.werte_aus(faelle([9.0, 8.0] * 6 + [-1.0, -0.5] * 6))["belegt"]


def test_kein_zwischenergebnis_vor_dem_urteilstag(tmp_path, monkeypatch):
    for n, p in (("SIGNALGEBER_LOGBUCH", "lb"), ("SIGNALGEBER_ARCHIV", "ar")):
        monkeypatch.setattr(s.pfade, n, str(tmp_path / p))
    monkeypatch.setattr(s, "AUSGABE", str(tmp_path / "aus"))
    s._schreibe(s.AUSGABE, s.baue(reihen(), SAMSTAG))
    s.log_heute(SAMSTAG)
    monkeypatch.setattr(s, "hole_reihen", lambda abruf=None: reihen(ende="2027-01-22", n=440))
    s.evaluate(datetime(2027, 1, 23, 7, 0, tzinfo=UTC))
    test = json.load(open(s.AUSGABE, encoding="utf-8"))["test"]
    assert test["reif"] == 1 and test["urteil"] is None
    assert "vorsprung" not in json.dumps(test)


def test_kaputtes_logbuch_bricht_ab(tmp_path):
    p = tmp_path / "lb.json"
    p.write_text("{}")
    with pytest.raises(ValueError):
        s._lade(str(p), list)
