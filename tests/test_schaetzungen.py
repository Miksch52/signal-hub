"""Gewinnschaetzungen im Trend (seit 2026-12-27) und Quartalslage in CAN SLIM C."""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import canslim  # noqa: E402
import schaetzungen as sz  # noqa: E402
import scorer  # noqa: E402
import top10  # noqa: E402


def r(x):
    return {"raw": x} if x is not None else {}


def jahr(periode, ende, neu, vor90, n=10):
    return {"period": periode, "endDate": ende, "earningsEstimate": {"numberOfAnalysts": r(n)},
            "epsTrend": {"current": r(neu), "30daysAgo": r(neu), "90daysAgo": r(vor90), "epsTrendCurrency": "USD"},
            "epsRevisions": {"upLast30days": r(4), "downLast30days": r(1)}}


def antwort(*jahre, history=()):
    return {"earningsTrend": {"trend": list(jahre)},
            "earningsHistory": {"history": [{"quarter": {"fmt": q}, "epsActual": r(i), "epsEstimate": r(s)}
                                            for q, i, s in history]}}


def test_richtungen_und_verlustfaelle():
    assert sz.veraenderung(1.0, 1.1) == ("steigt", 10.0, "gewinn")
    assert sz.veraenderung(1.0, 0.9) == ("faellt", -10.0, "gewinn")
    assert sz.veraenderung(1.0, 1.01)[0] == "stabil"
    assert sz.veraenderung(-0.3, 0.6) == ("steigt", None, "verlust_zu_gewinn")
    assert sz.veraenderung(0.3, -0.1) == ("faellt", None, "gewinn_zu_verlust")
    assert sz.veraenderung(-1.0, -0.5) == ("steigt", None, "verlust")       # kleinerer Verlust
    assert sz.veraenderung(-0.5, -1.0) == ("faellt", None, "verlust")
    assert sz.veraenderung(0, 0)[0] == "stabil"
    assert sz.veraenderung(None, 1.0) == (None, None, None)


def test_leitjahr_ist_das_kommende_mit_rueckfall():
    s = sz.auswerten(antwort(jahr("0y", "2026-12-31", 2.0, 1.0), jahr("+1y", "2027-12-31", 3.0, 3.3)))
    assert sz.kurz(s)["gj"] == "2027-12-31" and sz.kurz(s)["richtung"] == "faellt"
    s = sz.auswerten(antwort(jahr("0y", "2026-12-31", 2.0, 1.0), jahr("+1y", "2027-12-31", 3.0, 3.3, n=2)))
    assert sz.kurz(s)["gj"] == "2026-12-31"                      # zu wenige Analysten
    s = sz.auswerten(antwort(jahr("+1y", "2027-12-31", 3.0, 3.3, n=1)))
    assert sz.kurz(s) is None and s["jahre"][0]["eps"] == 3.0     # Zahl bleibt, Richtung nicht


def test_leere_antworten():
    for x in (None, {}, antwort(), antwort(jahr("0y", None, None, None))):
        s = sz.auswerten(x)
        assert s["jahre"] == [] and s["quartale"] == [] and sz.kurz(s) is None


def test_quartale_sortiert_ohne_fehlende():
    s = sz.auswerten(antwort(history=[("2026-09-30", 0.47, -0.09), ("2026-03-31", -0.18, None), ("2026-06-30", None, 1)]))
    assert [q["quartal"] for q in s["quartale"]] == ["2026-03-31", "2026-09-30"]


def lauf(monkeypatch, tmp_path, treffer, abruf):
    monkeypatch.setattr(sz.pfade, "SCHAETZUNGEN_CACHE", str(tmp_path / "c.json"))
    sz.ergaenze(treffer, object(), "x", {}, 50, scorer.abruf_reihenfolge, abruf=abruf, pause=0)


def test_reine_anzeige_und_cache(monkeypatch, tmp_path):
    basis = [{"yahoo_symbol": "A", "score": 80.0, "tier": "A"}, {"yahoo_symbol": "B", "score": 40.0, "tier": "C"},
             {"yahoo_symbol": "F", "score": 60.0, "tier": "B"}]
    rufe = []

    def abruf(sym, *_):
        rufe.append(sym)
        return None if sym == "F" else sz.auswerten(antwort(jahr("+1y", "2027-12-31", 1.2, 1.0)))
    t = copy.deepcopy(basis)
    lauf(monkeypatch, tmp_path, t, abruf)
    assert rufe == ["A", "F"]                                    # unter der Schwelle kein Abruf
    assert t[0]["gewinn_trend"]["richtung"] == "steigt" and "gewinn_trend" not in t[2]
    for alt, neu in zip(basis, t):
        assert {k: neu[k] for k in alt} == alt                    # Score und Tier unveraendert
    rufe.clear()
    lauf(monkeypatch, tmp_path, copy.deepcopy(basis), abruf)
    assert rufe == ["F"]                                          # A aus dem Cache, Fehler erneut


def test_nur_details_fehlen_in_der_uebersicht():
    q = open(scorer.__file__, encoding="utf-8").read()
    block = q[q.index("_UEBERSICHT_AUSSCHLUSS = ("):]
    block = block[:block.index(")")]
    assert '"schaetzungen"' in block and "gewinn_trend" not in block


def test_messfeld_im_logbuch_ohne_einfluss_auf_den_rang():
    def sig(tk, score, richtung):
        return {"ticker": tk, "score": score, "rs_rating": 95, "gewinn_trend": {"richtung": richtung} if richtung else None}
    piv = [{"ticker": t, "pivot_status": "ARMED"} for t in ("A", "B")]
    f = top10.log_felder({"treffer": [sig("A", 90, "faellt"), sig("B", 80, "steigt")]}, {"treffer": piv})
    g = top10.log_felder({"treffer": [sig("A", 90, None), sig("B", 80, None)]}, {"treffer": piv})
    assert f["A"]["gewinn_trend"] == "faellt" and g["A"]["gewinn_trend"] is None
    for t in "AB":
        assert {k: v for k, v in f[t].items() if k != "gewinn_trend"} == {k: v for k, v in g[t].items() if k != "gewinn_trend"}


def test_canslim_c_verlust_und_turnaround():
    c = {"verfuegbar": True, "eps_yoy_pct": None, "quartal": "2026-09-30"}
    b = canslim.bewerte({"code33": dict(c, eps_erfuellt=True, marge_aktuell_pct=1.0)})["C"]
    assert b["ok"] is None and "Gewinn nach Verlust" in b["text"]
    b = canslim.bewerte({"code33": dict(c, eps_erfuellt=False, marge_aktuell_pct=-8.3)})["C"]
    assert b["ok"] is False and "Verlust im Quartal" in b["text"]
    b = canslim.bewerte({"code33": dict(c, eps_erfuellt=False, marge_aktuell_pct=5.0)})["C"]
    assert b["ok"] is None and b["text"] == "keine Quartalszahlen"   # Vorjahresquartal fehlt
