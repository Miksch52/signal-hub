"""Liste "Stärkste Werte" (seit 2026-12-22): Anzeige und Forward-Test."""
import copy
import gzip
import json
import os
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import pfade  # noqa: E402
import staerkste as st  # noqa: E402


def uni(s, rs=97, tt=8, m="us", v50=10.0):
    return {"s": s, "m": m, "n": s + " AG", "rs": rs, "tt": tt, "v50": v50}


def sig(s, gew=1.5, ampel="gruen", **kw):
    return {"ticker": s, "yahoo_symbol": s, "markt": "USA", "rs_rating": 98, "rs_gewichtet": gew, "score": 50, "tier": "B",
            "trend_template": {"erfuellt": 8}, "marktampel": {"ampel": ampel, "faktor": 0.8 if ampel == "rot" else 1.0},
            "quellen": {"unabhaengig": ["trendscreener", "finviz"]}, "earnings": {"status": "kein_termin"},
            "canslim": {"buchstaben": {"C": {"ok": True}, "A": {"ok": None}, "L": {"ok": False}, "M": {"ok": ampel != "rot"}}}, **kw}


def piv(s, status="ARMED", dist=2.0, stop=5.0):
    return {"ticker": s, "pivot_status": status, "dist_pct": dist, "stop_pct": stop, "pivot": 10.0, "stop": 9.5}


def baue(u, s, p):
    return st.baue({"zeilen": u, "scan": {"us": "2026-12-21 23:23"}}, {"treffer": s, "erstellt": "T"},
                   {"treffer": p, "basis_signals": "T"})


def us(d):
    return {z["s"]: z for z in d["maerkte"]["us"]["liste"]}


# --- Liste -----------------------------------------------------------------

def test_aufnahme_nur_tt8_und_rs_ab_95():
    d = baue([uni("A", 95), uni("B", 94), uni("C", 99, tt=7), uni("D", None), uni("E", 99, m="eu")], [], [])
    assert set(us(d)) == {"A"} and [z["s"] for z in d["maerkte"]["eu"]["liste"]] == ["E"]


def test_rang_rs_dann_rs_gewichtet_dann_name():
    d = baue([uni("A", 96), uni("B", 98), uni("C", 98), uni("E", 98), uni("D", 98)],
             [sig("A", 9), sig("B", 1.2), sig("C", 2.0)], [])
    assert [z["s"] for z in d["maerkte"]["us"]["liste"]] == ["C", "B", "D", "E", "A"]
    assert [z["rang"] for z in d["maerkte"]["us"]["liste"]] == [1, 2, 3, 4, 5]


def test_status_und_vorrang():
    u = [uni("KAUF"), uni("LAUF", v50=25.0), uni("KNAPP", v50=24.9), uni("WATCH"), uni("NIX"), uni("FREMD"), uni("OHNE50", v50=None)]
    s = [sig(x["s"]) for x in u if x["s"] != "FREMD"]
    d = us(baue(u, s, [piv("KAUF"), piv("LAUF"), piv("KNAPP"), piv("WATCH", "WATCH"), piv("OHNE50")]))
    assert {k: v["status"] for k, v in d.items()} == {
        "KAUF": "kaufbereit", "LAUF": "gelaufen", "KNAPP": "kaufbereit", "WATCH": "basis",
        "NIX": "kein_setup", "FREMD": "unbekannt", "OHNE50": "unbekannt"}
    assert d["LAUF"]["pflicht_ok"] and d["LAUF"]["pivot"] == 10.0      # Marken bleiben sichtbar
    assert d["FREMD"]["quellen"] is None and d["FREMD"]["zahlen"]["status"] == "unbekannt" and d["FREMD"]["canslim"] is None


def test_marktampel_und_score_aendern_nichts():
    u = [uni("A", 97), uni("B", 96), uni("C", 95)]
    gruen = baue(u, [sig("A"), sig("B"), sig("C")], [piv("A"), piv("C")])
    rot = baue(u, [dict(sig(x, ampel="rot"), score=99, tier="A") for x in "ABC"], [piv("A"), piv("C")])
    assert gruen["maerkte"]["us"]["liste"] == rot["maerkte"]["us"]["liste"]
    assert (gruen["maerkte"]["us"]["ampel"], rot["maerkte"]["us"]["ampel"]) == ("gruen", "rot")


def test_canslim_ohne_m_und_unbekanntes():
    assert us(baue([uni("A")], [sig("A")], []))["A"]["canslim"] == {
        "erfuellt": 1, "bekannt": 2, "gesamt": 3, "buchstaben": {"C": True, "A": None, "L": False}}


def test_quartalszahlen_grenze():
    f = lambda t: st.quartalszahlen({"earnings": {"status": "termin", "tage": t}})["nah"]
    assert [f(0), f(10), f(11), f(-1)] == [True, True, False, False]


@pytest.mark.parametrize("fehlt,name", [(0, "Trend-Screener"), (1, "Signal-Hub"), (2, "Pivot-Engine")])
def test_fehlende_quelle_wird_genannt_nie_als_verfehlt(fehlt, name):
    q = [{"zeilen": [uni("A")]}, {"treffer": [sig("A")], "erstellt": "T"}, {"treffer": [piv("A")], "basis_signals": "T"}]
    q[fehlt] = None
    d = st.baue(*q)
    assert name in d["fehlt"]
    assert all(z["status"] == "unbekannt" for z in d["maerkte"]["us"]["liste"])


def test_pivot_aus_altem_lauf_zaehlt_als_fehlend():
    d = st.baue({"zeilen": [uni("A")]}, {"treffer": [sig("A")], "erstellt": "NEU"}, {"treffer": [piv("A")], "basis_signals": "ALT"})
    assert d["fehlt"] == ["Pivot-Engine"] and us(d)["A"]["pivot"] is None


def test_nie_depotbezug():
    d = baue([uni("A")], [sig("A", im_depot=True, depot="x")], [piv("A")])
    assert "depot" not in json.dumps(d).lower()


# --- Forward-Test ----------------------------------------------------------

def test_hauptvergleich_ist_festgeschrieben():
    h = st.HAUPTVERGLEICH
    assert (h["gruppen"], h["start"], h["letzter_signaltag"], h["urteil_am"], h["bloecke"], h["block_tage"]) == (
        ["liste", "vergleich"], "2027-01-04", "2027-08-22", "2027-09-14", 11, 21)
    assert (st.MIN_RS, st.VERGLEICH_RS, st.PAUSE_TAGE) == (95, (80, 94), 30)
    start = date.fromisoformat(h["start"])
    assert start + timedelta(days=11 * 21 - 1) == date.fromisoformat(h["letzter_signaltag"])
    assert dict(st.index_vergleich.HORIZONTE_TAGE)[h["horizont"]] == h["block_tage"]


def tag(i):
    return (date.fromisoformat(st.HAUPTVERGLEICH["start"]) + timedelta(days=i)).isoformat()


def ein(i, liste=(), n=1500, vergleich=()):
    return {"handelstag": tag(i), "markt": "USA", "universum": n, "liste": {s: None for s in liste},
            "vergleich": list(vergleich), "top10": None}


def neu(lb):
    return [(s, t) for _, g, s, t in st.erstaufnahmen(lb) if g == "liste"]


def test_erstaufnahme_mit_pause_und_vorgeschichte():
    lb = [ein(-40, ["ALT"]), ein(-1, ["ALT"]), ein(0, ["ALT", "NEU"]), ein(1, ["NEU"]), ein(20, ["ALT", "NEU"]),
          ein(50, ["ALT", "NEU"])]
    assert neu(lb) == [("NEU", tag(0)), ("ALT", tag(50)), ("NEU", tag(50))]


def test_ohne_vorgeschichte_zaehlt_nichts():
    assert neu([ein(0, ["A"]), ein(29, ["B"]), ein(30, ["C"])]) == [("C", tag(30))]


def test_unvollstaendiger_scan_und_universumssprung():
    lb = [ein(-40, ["A"]), ein(-2, ["A"]), ein(0, [], n=111), ein(1, ["A", "X"]), ein(2, ["A"], n=1900),
          ein(3, ["A", "SPRUNG"], n=2500), ein(4, ["A", "SPRUNG", "ECHT"], n=2500)]
    assert neu(lb) == [("X", tag(1)), ("ECHT", tag(4))]


def test_nur_signale_im_testzeitraum():
    lb = [ein(-60, []), ein(-1, ["VOR"]), ein(230, ["LETZTER"]), ein(231, ["DANACH"])]
    assert neu(lb) == [("LETZTER", tag(230))]


def test_logbuch_je_markt_und_handelstag_einmal_und_alterskappung():
    lb = st.ergaenze([ein(0, ["ERST"])], [ein(0, ["ZWEIT"]), ein(1, ["B"])], heute=tag(1))
    assert [list(e["liste"]) for e in lb] == [["ERST"], ["B"]]
    assert [e["handelstag"] for e in st.ergaenze(lb, [], heute=tag(121))] == [tag(1)]


def test_kaputtes_logbuch_bricht_ab_statt_neu_anzufangen(tmp_path):
    p = tmp_path / "x.json"
    p.write_text("{kaputt")
    with pytest.raises(ValueError):
        st._lade_zustand(str(p), list)
    assert st._lade_zustand(str(tmp_path / "fehlt.json"), list) == []


def test_history_fuellt_vorgeschichte_und_belegt_handelstag(tmp_path):
    (tmp_path / "_meta").mkdir()
    rows = [{"symbol": "A", "passed": 8, "rs": 99}, {"symbol": "B", "passed": 8, "rs": 85}, {"symbol": "C", "passed": 5, "rs": 99}]
    (tmp_path / "2026-12-21.json").write_text(json.dumps({"markets": {
        "us": {"generated": "2026-12-21 23:23", "rows": rows}, "europe": {"generated": "2026-12-21 23:23", "rows": rows[:1]}}}))
    (tmp_path / "_meta" / "2026-12-21.json").write_text(json.dumps({"us": {"handelstag": "2026-12-21"}, "eu": {"handelstag": "2026-12-18"}}))
    e = {x["markt"]: x for x in st.aus_history(str(tmp_path), heute="2026-12-22")}
    assert list(e["USA"]["liste"]) == ["A"] and e["USA"]["vergleich"] == ["B"] and e["USA"]["universum"] == 3
    assert e["Europa"]["handelstag"] == "2026-12-18"
    assert st.handelstag_aus_history("eu", "2026-12-21 23:23", str(tmp_path)) == "2026-12-18"
    assert st.handelstag_aus_history("us", "2026-12-22 23:23", str(tmp_path)) is None


def test_handelstag_ersatz_ueber_index():
    idx = {"USA": {"dates": ["2026-12-18", "2026-12-21", "2026-12-22"], "closes": [1, 1, 1]}}
    assert st.handelstag_aus_index("us", "2026-12-21 23:23", idx) == "2026-12-21"
    assert st.handelstag_aus_index("us", "2026-12-22 08:10", idx) == "2026-12-21"     # vor Börsenbeginn
    assert st.handelstag_aus_index("us", None, idx) is None


def test_scan_bei_offener_boerse_kommt_nie_ins_logbuch():
    """Fall vom 22.12.2026: Der Zusatzscan um 20:42 Uhr stand mit laufenden US-Kursen unter dem 21.12."""
    tage = {"dates": ["2026-12-18", "2026-12-21", "2026-12-22"], "closes": [1, 1, 1]}
    idx = {"USA": tage, "Europa": tage}
    for zeit in ("14:30", "20:42", "22:14"):
        assert st.handelstag_aus_index("us", f"2026-12-22 {zeit}", idx) is None
    assert st.handelstag_aus_index("us", "2026-12-22 22:15", idx) == "2026-12-22"
    assert st.handelstag_aus_index("eu", "2026-12-22 17:59", idx) is None
    assert st.handelstag_aus_index("eu", "2026-12-22 20:42", idx) == "2026-12-22"


@pytest.mark.parametrize("scan, us_liste", [("2026-12-22 20:42", ["NACHT"]), ("2026-12-22 08:10", ["NACHT"]),
                                            ("2026-12-21 23:23", ["LAUF"])])
def test_belegter_nachtscan_geht_vor(tmp_path, monkeypatch, scan, us_liste):
    monkeypatch.setattr(pfade, "DATA", str(tmp_path))
    monkeypatch.setattr(pfade, "STAERKSTE_LOGBUCH", str(tmp_path / "lb.json"))
    monkeypatch.setattr(st, "AUSGABE", str(tmp_path / "aus.json"))
    monkeypatch.setattr(st.top10, "TOP10_JSON", str(tmp_path / "top10.json"))
    monkeypatch.setattr(st, "handelstag_aus_history", lambda m, s: "2026-12-21" if s == "2026-12-21 23:23" else None)
    monkeypatch.setattr(st, "aus_history", lambda: [st.eintrag("us", "2026-12-21", [uni("NACHT")], "history")])
    monkeypatch.setattr(st, "_index_charts", lambda: {"USA": {"dates": ["2026-12-21", "2026-12-22"], "closes": [1, 1]}})
    monkeypatch.setattr(st, "MAERKTE", {"us": "USA"})
    (tmp_path / "aus.json").write_text(json.dumps({"fehlt": [], "maerkte": {"us": {"liste": []}}}))
    (tmp_path / "universum.json").write_text(json.dumps({"scan": {"us": scan}, "zeilen": [uni("LAUF")]}))
    st.log_heute()
    lb = json.loads((tmp_path / "lb.json").read_text())
    assert [(e["handelstag"], list(e["liste"])) for e in lb] == [("2026-12-21", us_liste)]


def reihe(faktor):
    return {"dates": [tag(i) for i in range(0, 60)], "closes": [100.0] * 5 + [100.0 * faktor] * 55}


def test_reife_misst_ab_folgetag_gegen_index_und_nur_einmal():
    ep, idx = [("USA", "liste", "A", tag(0)), ("USA", "liste", "WEG", tag(0))], {"USA": reihe(1.02), "Europa": reihe(1)}
    a = st.reife({}, ep, {"A": reihe(1.10)}, idx, tag(20))
    assert a == {}                                                   # noch nicht reif
    a = st.reife({}, ep, {"A": reihe(1.10)}, idx, tag(30))
    assert [round(x["edge"], 4) for x in a.values()] == [0.08]
    vorher = copy.deepcopy(a)
    a = st.reife(a, ep, {"A": reihe(9)}, idx, tag(46))
    k = f"{tag(0)}|USA|liste|A"
    assert a[k] == vorher[k] and a[f"{tag(0)}|USA|liste|WEG"]["edge"] is None


def faelle(diffs, n=3):
    return [{"block": b, "markt": m, "gruppe": g, "edge": (d / 100 if g == "liste" else 0.0)}
            for b, d in enumerate(diffs) for m in ("USA", "Europa") for g in ("liste", "vergleich") for _ in range(n)]


def test_urteil():
    ja = st.urteile(faelle([3, 4, 5, 4, 3, 4, 5, 4, 3, 4, 5]))
    assert ja["belegt"] and ja["bloecke"] == 11 and ja["schwelle_t"] == 2.228 and ja["differenz_pp"] == 4.0
    assert not st.urteile(faelle([10, -11, -3, 8, 5, -6, 9, -4, 2, 1, -7]))["belegt"]     # Rauschen
    assert not st.urteile(faelle([-3, -4, -5, -4, -3, -4, -5, -4, -3, -4, -5]))["belegt"]  # klar, aber negativ
    assert "nur 5" in st.urteile(faelle([4, 5, 4, 5, 4]))["grund"]
    assert st.urteile(faelle([4, 5, 4, 5, 4, 5, 4], n=2))["bloecke"] == 0                 # zu wenige Fälle je Block


def test_vor_dem_urteilstag_keine_zwischenergebnisse(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pfade, "STAERKSTE_LOGBUCH", str(tmp_path / "lb.json"))
    monkeypatch.setattr(pfade, "STAERKSTE_ARCHIV", str(tmp_path / "ar.json"))
    monkeypatch.setattr(st, "AUSGABE", str(tmp_path / "aus.json"))
    monkeypatch.setenv("KURSSPEICHER_DIR", str(tmp_path))
    (tmp_path / "lb.json").write_text(json.dumps([ein(-40), ein(-1), ein(0, ["A"])]))
    (tmp_path / "aus.json").write_text(json.dumps(baue([uni("A")], [], [])))
    w = lambda r: {"d": r["dates"], "c": r["closes"]}
    for n, d in (("us", {"A": w(reihe(1.1))}), ("eu", {}), ("index", {"^GSPC": w(reihe(1)), "^STOXX": w(reihe(1))})):
        with gzip.open(tmp_path / f"{n}.json.gz", "wt") as f:
            json.dump({"werte": d}, f)
    st.evaluate(heute=tag(30))
    test = json.loads((tmp_path / "aus.json").read_text())["test"]
    assert test["faelle"] == {"USA": {"liste": {"reif": 1, "ohne_kurs": 0}}} and test["urteil"] is None
    assert "pp" not in capsys.readouterr().out
    # Urteilstag erreicht, aber der Kursspeicher endet zu früh -> noch kein Urteil
    st.evaluate(heute=st.HAUPTVERGLEICH["urteil_am"])
    assert "_urteil" not in json.loads((tmp_path / "ar.json").read_text())


def test_fehlender_kursspeicher_ist_kein_absturz(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pfade, "STAERKSTE_LOGBUCH", str(tmp_path / "lb.json"))
    monkeypatch.setattr(pfade, "STAERKSTE_ARCHIV", str(tmp_path / "ar.json"))
    monkeypatch.setattr(st, "AUSGABE", str(tmp_path / "aus.json"))
    monkeypatch.delenv("KURSSPEICHER_DIR", raising=False)
    st.evaluate(heute=tag(30))
    assert "Kursspeicher nicht lesbar" in capsys.readouterr().out and not (tmp_path / "ar.json").exists()


def test_seite_filtert_nach_genau_den_status_des_moduls():
    """Der Statusfilter (seit 2026-12-23) baut seine Knoepfe aus STATUS der Seite."""
    import re
    basis = os.path.join(os.path.dirname(__file__), "..")
    with open(os.path.join(basis, "staerkste.html"), encoding="utf-8") as f:
        seite = f.read()
    with open(os.path.join(basis, "src", "staerkste.py"), encoding="utf-8") as f:
        funktion = re.search(r"def status\w*\(.*?(?=\ndef )", f.read(), re.S).group(0)
    knoepfe = set(re.findall(r"(\w+):'", re.search(r"const STATUS=\{(.*?)\};", seite).group(1)))
    assert knoepfe == set(re.findall(r'(?:return|else) "(\w+)"', funktion))
    assert "Object.entries(STATUS)" in seite


def test_kennzahlen_sind_reine_anzeige_und_fehlendes_bleibt_unbekannt():
    werte = {"p": 50.0, "h": 3.0, "t": 120.0, "v20": 2.5, "v200": 40.0}
    mit, ohne = (us(baue([dict(uni("A"), **w)], [sig("A")], [piv("A")]))["A"] for w in (werte, {}))
    felder = ("kurs", "unter_hoch", "ueber_tief", "v20", "v200")
    assert [mit[f] for f in felder] == [50.0, 3.0, 120.0, 2.5, 40.0]
    assert [ohne[f] for f in felder] == [None] * 5
    assert (mit["rang"], mit["status"], mit["tt"]) == (ohne["rang"], ohne["status"], 8)
