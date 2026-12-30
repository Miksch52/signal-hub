#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Selbsttest Drei Warnzeichen der Wochenendausgabe (seit 2026-12-30). Ohne Netz."""
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "..", "Signal-Hub", "src"))
import leitartikel
import warnzeichen as wz
import wochen_dossier as wd

JETZT = datetime(2027, 1, 2, 8, 0, tzinfo=timezone.utc)
SEITE = open(os.path.join(HIER, "..", "wochen-dossier.html"), encoding="utf-8").read()


def quartale(vorjahr, jetzt):
    return [("2025-07-01", vorjahr), ("2026-07-01", jetzt)]


@pytest.mark.parametrize("prod,lohn,erreicht", [
    (101.9, 103.1, True), (102.0, 103.1, False), (101.9, 103.0, False), (102.4, 101.8, False)])
def test_signal_1_braucht_beide_marken(prod, lohn, erreicht):
    p = wz.produktivitaet(quartale(100, prod), quartale(100, lohn))
    assert p["erreicht"] is erreicht and p["stand"] == "Q3 2026"


def test_produktivitaet_nur_mit_gemeinsamem_quartal():
    assert wz.produktivitaet([("2025-07-01", 1.0)], quartale(100, 101)) is None
    assert wz.produktivitaet(None, None) is None


def test_oel_zaehlt_tage_und_nimmt_letzten_wert():
    r = [(f"2026-12-{t:02d}", 95.0) for t in range(1, 11)] + [("2026-12-11", 90.0)]
    o = wz.oel(r, None)
    assert o == {"brent": {"stand": "2026-12-11", "preis": 90.0, "ueber": False, "tage_ueber": 10, "tage": 11}}
    assert wz.oel(None, []) is None


def test_banken_vergleicht_denselben_tag():
    tage = [(datetime(2026, 9, 1) + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(100)]
    kbe = [(t, 100.0) for t in tage[:-1]] + [(tage[-1], 90.0)]
    spy = [(t, 200.0) for t in tage] + [("2026-12-31", 400.0)]      # einen Tag weiter als KBE
    b = wz.banken([(tage[0], 3.0), (tage[-1], 3.5)], kbe, spy)
    assert b["aktien"] == {"stand": tage[-1], "banken_pct": -10.0, "sp500_pct": 0.0, "abstand_pp": -10.0}
    assert b["aufschlag"]["diff_pp"] == 0.5
    assert wz.banken(None, kbe, None) is None


def test_zinsaufschlag_kurz_und_lang_koennen_gegenlaeufig_sein():
    tage = [(datetime(2026, 9, 1) + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(120)]
    reihe = [(t, 3.0) for t in tage[:60]] + [(t, 3.9) for t in tage[60:115]] + [(t, 3.5) for t in tage[115:]]
    a = wz.banken(reihe, None, None)["aufschlag"]
    assert (a["kurz_pp"], a["diff_pp"], a["start_pct"], a["pct"]) == (-0.4, 0.5, 3.0, 3.5)
    assert a["hoch_13w"]["pct"] == 3.9 and a["spanne"] == {"seit": tage[0], "tief": 3.0, "hoch": 3.9}
    assert wz.banken([("2026-12-28", 3.5)], None, None)["aufschlag"]["kurz_pp"] is None      # zu kurze Reihe


def modelle(n=60, **extra):
    m = [{"id": f"x/m{i}", "created": 0, "pricing": {"prompt": "0.000001", "completion": "0.000005"}} for i in range(n)]
    neu = int(JETZT.timestamp()) - 1000
    m += [{"id": "openai/neu", "created": neu, "pricing": {"prompt": "0.000004", "completion": "0.000008"}},
          {"id": "openai/neu:batch", "created": neu, "pricing": {"prompt": "9", "completion": "9"}},
          {"id": "~google/latest", "created": neu, "pricing": {"prompt": "9", "completion": "9"}},
          {"id": "openai/alt", "created": 0, "pricing": {"prompt": "9", "completion": "9"}},
          {"id": "x/frei", "created": neu, "pricing": {"prompt": "0", "completion": "0"}},
          {"id": "x/kaputt", "pricing": None}]
    return {"data": m}


def test_token_preis_mischung_und_ausschluesse():
    t = wz.token_preise(modelle(), JETZT)
    assert t == {"alle": 2.0, "n_alle": 62, "grosse": 5.0, "n_grosse": 1}
    assert wz.token_preise(modelle(5), JETZT) is None and wz.token_preise(None, JETZT) is None


def test_verlauf_waechst_und_ueberschreibt_nie():
    alt = {"warnzeichen": {"token_verlauf": [{"kw": "2026-KW52", "tag": "2026-12-26", "alle": 9.0, "grosse": 9.0}]}}
    a = wz.baue({"modelle": modelle()}, alt, "2026-KW53", JETZT)["token_verlauf"]
    assert [x["kw"] for x in a] == ["2026-KW52", "2026-KW53"] and a[0]["alle"] == 9.0
    # zweiter Lauf derselben Woche und Ausfall der Quelle lassen den Verlauf stehen
    assert wz.baue({"modelle": modelle()}, alt, "2026-KW52", JETZT)["token_verlauf"] == alt["warnzeichen"]["token_verlauf"]
    assert wz.baue({}, alt, "2026-KW53", JETZT)["token_verlauf"] == alt["warnzeichen"]["token_verlauf"]


def test_kaputte_quelle_kippt_die_ausgabe_nicht():
    w = wz.baue({"OPHNFB": "Unsinn", "ULCNFB": 3, "modelle": {"data": 7}}, None, "2026-KW53", JETZT)
    assert w["produktivitaet"] is None and w["token_verlauf"] == []


def test_fred_tabelle_mit_luecken():
    assert wz.lies_fred_csv("observation_date,X\n2026-12-24,3.5\n2026-12-25,\n2026-12-28,.\n") == [("2026-12-24", 3.5)]
    with pytest.raises(ValueError):
        wz.lies_fred_csv("<html>gesperrt</html>")


def test_reine_anzeige_ohne_push_und_empfehlung():
    w = wz.baue({}, None, "2026-KW53", JETZT)
    d = wd.baue_dossier({}, jetzt=JETZT, warnzeichen_daten=w)
    ohne = wd.baue_dossier({}, jetzt=JETZT)
    assert d["warnzeichen"] == w and wd.push_text(d) == wd.push_text(ohne)
    assert {k: v for k, v in d.items() if k != "warnzeichen"} == {k: v for k, v in ohne.items() if k != "warnzeichen"}
    assert not leitartikel.VERBOTEN.search(w["interview"]["text"])
    assert all(x["quelle"] for x in w["ki_umsatz"]) and w["ki_umsatz_link"].startswith("https://")


def test_seite_nennt_interview_und_grenzen():
    assert "warnzeichenHtml(d) +" in SEITE and "['warnzeichen', " in SEITE
    teil = SEITE[SEITE.index("function warnzeichenHtml"):SEITE.index("function wzEingabe")]
    assert "w.interview" in teil and "keine freie Datenreihe" in teil
    # der Hinweis steht auch im PDF, also ausserhalb des Aufklapptexts
    assert teil.index("keiner der Punkte historisch belegt") < teil.index("wz-mehr")
    assert "nicht belegt" in teil and "Historisch nicht geprüft" in teil and "Kein Verkaufssignal" in teil


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_eigene_eintraege_im_browser():
    js = SEITE[SEITE.index("function wzEintraege"):SEITE.index("function wzUmsatzHtml")]
    js += """
const e = wzEintraege('31.01.2027 | OpenAI | 55,5 | Zeitung\\n31.02.2027 | OpenAI | 5 | x\\n1.2.2027 | A | 5\\n30.11.2026|openai|51|neu');
console.log(JSON.stringify([e, wzUmsatz([{tag:'2026-11-30', anbieter:'OpenAI', mrd:50, quelle:'q'}], e.ok)]));"""
    e, u = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, timeout=20).stdout)
    assert [x["mrd"] for x in e["ok"]] == [55.5, 51] and len(e["fehler"]) == 2
    assert len(u) == 1 and u[0]["neu"]["tag"] == "2027-01-31" and u[0]["alt"]["mrd"] == 51


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_hintergrund_je_punkt_mit_links_und_ablaufenden_terminen():
    js = "const esc = s => String(s), zahlDe = (x, n) => x.toFixed(n || 0);\n"
    js += SEITE[SEITE.index("const wzTag"):SEITE.index("function wzEintraege")]
    js += SEITE[SEITE.index("const WZ_HINTERGRUND"):SEITE.index("function warnzeichenHtml")]
    js += """
const a = {kurz_pp:-0.4, kurz_tage:5, diff_pp:0.5, start_pct:3, pct:3.5, hoch_13w:{pct:3.9, tag:'2026-12-15'}, spanne:{seit:'2026-01-01', tief:3, hoch:3.9}};
console.log(JSON.stringify({h:WZ_HINTERGRUND, vor:wzHintergrund('oel', '2027-01-12'), nach:wzHintergrund('oel', '2027-01-13'),
  gegen:wzLesenAufschlag(a), gleich:wzLesenAufschlag({...a, kurz_pp:0.4}), leer:wzLesenAufschlag({}),
  schwach:wzLesenAktien({abstand_pp:-6.7}), stark:wzLesenAktien({abstand_pp:3}), wie:wzLesenAktien({abstand_pp:0.2})}));"""
    r = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, timeout=20).stdout)
    assert set(r["h"]) == {"produktivitaet", "ki", "banken", "oel"}
    for id_, h in r["h"].items():
        assert f"wzHintergrund('{id_}')" in SEITE and len(h["text"]) >= 3 and len(h["links"]) >= 3
        assert all(u.startswith("https://") or u == "../makro.html" for u, _ in h["links"])
        assert not re.search(r"kaufen|Kursziel|aussteigen|einsteigen", " ".join(h["text"]), re.I)
    assert "12.01.2027" in r["vor"] and "12.01.2027" not in r["nach"]
    assert "gefallen" in r["gegen"] and "gestiegen" in r["gegen"] and "mehr Anspannung." in r["gegen"]
    assert "Quartalssicht" not in r["gleich"] and r["leer"] == ""
    assert "6.7 Punkte schwächer" in r["schwach"] and "besser" in r["stark"] and "etwa wie" in r["wie"]


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_seitenskripte_sind_gueltiges_javascript(tmp_path):
    """Ein Klammerfehler legt die ganze Wochenendausgabe lahm (Fund 2026-12-30)."""
    skripte = re.findall(r"<script>(.*?)</script>", SEITE, re.S)
    assert skripte
    for i, s in enumerate(skripte):
        datei = tmp_path / f"s{i}.js"
        datei.write_text(s, encoding="utf-8")
        r = subprocess.run(["node", "--check", str(datei)], capture_output=True, text=True, timeout=20)
        assert r.returncode == 0, r.stderr[:500]
