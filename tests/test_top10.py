"""Top-10-Rangliste (Paket C, seit 2026-12-12): reine Anzeige."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import top10  # noqa: E402


def sig(tk, score=70, tt=8, rs=90, ampel="gruen", **kw):
    s = {"ticker": tk, "name": tk, "markt": "Europa", "score": score, "rs_rating": rs,
         "trend_template": {"erfuellt": tt}, "marktampel": {"ampel": ampel},
         "canslim": {"erfuellt": 4, "bekannt": 5, "kurz": "··NSL·M", "buchstaben": {}},
         "quellen": {"unabhaengig": ["a"]}, "earnings": {"status": "kein_termin"}}
    s.update(kw)
    return s


def piv(tk, status="ARMED", dist=2.0, stop=6.0, q=50):
    return {"ticker": tk, "pivot_status": status, "dist_pct": dist, "stop_pct": stop, "pivot": 10, "stop": 9, "qualitaet": q}


def lauf(sigs, pivs, **kw):
    return top10.rangliste({"treffer": sigs}, {"treffer": pivs}, **kw)


def test_pflichtpunkte():
    e = lauf([sig("OK"), sig("TT", tt=7), sig("RS", rs=79), sig("WEIT"), sig("VERP"), sig("STOP"), sig("WATCH")],
             [piv("OK"), piv("TT"), piv("RS"), piv("WEIT", dist=8.5), piv("VERP", status="BREAKOUT", dist=5.5),
              piv("STOP", stop=10.5), piv("WATCH", status="WATCH")])
    assert [x["ticker"] for x in e["liste"]] == ["OK"]
    assert e["geprueft"] == 7 and e["bestanden"] == 1


def test_grenzen_zaehlen_noch():
    e = lauf([sig("A"), sig("B")], [piv("A", dist=8.0, stop=10.0), piv("B", status="BREAKOUT", dist=5.0)])
    assert {x["ticker"] for x in e["liste"]} == {"A", "B"}
    a = next(x for x in e["liste"] if x["ticker"] == "A")
    assert a["abstand_pct"] == -8.0 and "Stop 10,0 % (über 8 %)" in a["warnungen"]


def test_reihenfolge_score_dann_canslim_und_hoechstens_zehn():
    sigs = [sig(f"T{i}", score=50 + i) for i in range(12)]
    sigs.append(sig("GLEICH", score=61, canslim={"erfuellt": 6, "bekannt": 6, "kurz": "x", "buchstaben": {}}))
    e = lauf(sigs, [piv(s["ticker"]) for s in sigs])
    t = [x["ticker"] for x in e["liste"]]
    # GLEICH hat denselben Score wie T11 (61), aber mehr CAN-SLIM-Punkte -> davor
    assert len(t) == 10 and t[:3] == ["GLEICH", "T11", "T10"]


def test_warnungen_statt_ausschluss():
    e = lauf([sig("X", ampel="rot", im_depot=True, earnings={"status": "termin", "tage": 3})], [piv("X")])
    w = e["liste"][0]["warnungen"]
    assert "Zahlen in 3 Tagen" in w and "Marktampel rot – Kaufpause" in w
    assert not any("Depot" in x for x in w)   # oeffentlich: nie Depotbezug


def test_top_setup_und_crv_werden_markiert():
    e = lauf([sig("X")], [piv("X")], crv={"werte": {"X": {"crv": 3.2}}}, top_setups={"setups": [{"ticker": "X"}]})
    x = e["liste"][0]
    assert x["top_setup"] and x["crv"] == 3.2 and any("Top-Setups" in g for g in x["gruende"])


def test_nie_depotbezug():
    """top10.json ist oeffentlich: im_depot darf weder als Feld noch als Text auftauchen."""
    import json
    e = lauf([sig("X", im_depot=True)], [piv("X")])
    roh = json.dumps(e, ensure_ascii=False).lower()
    assert "depot" not in roh


def test_kein_negatives_null():
    e = lauf([sig("X")], [piv("X", dist=0.0)])
    assert str(e["liste"][0]["abstand_pct"]) == "0.0"


def test_log_felder_rang_und_pflicht():
    sigs = [sig("A", score=80), sig("B", score=70), sig("C", score=90, tt=7)]
    pivs = [piv("A"), piv("B"), piv("C"), piv("W", status="WATCH")]
    f = top10.log_felder({"treffer": sigs + [sig("W")]}, {"treffer": pivs})
    assert set(f) == {"A", "B", "C"}                       # WATCH wird nicht geloggt
    assert f["A"]["top10_rang"] == 1 and f["B"]["top10_rang"] == 2
    assert f["C"]["pflicht_ok"] is False and f["C"]["top10_rang"] is None and "Trend-Template 7/8" in f["C"]["pflicht_fehlt"]
    assert f["A"]["top10_bestanden_n"] == 2 and f["A"]["marktampel"] == "gruen"


def test_log_felder_rang_ueber_zehn():
    sigs = [sig(f"T{i:02d}", score=100 - i) for i in range(12)]
    f = top10.log_felder({"treffer": sigs}, {"treffer": [piv(s["ticker"]) for s in sigs]})
    assert f["T10"]["rang_unter_bestanden"] == 11 and f["T10"]["top10_rang"] is None
    assert f["T09"]["top10_rang"] == 10


def test_anzeigefelder_sektor_kennzahlen_canslim():
    p = piv("X")
    p.update(sektor_de="Basiskonsum", branche_de="Nahrungsmittel")
    bs = {"C": {"ok": None, "text": "keine Quartalszahlen"}, "L": {"ok": True, "text": "RS-Rating 90"}}
    e = lauf([sig("X", canslim={"erfuellt": 1, "bekannt": 1, "gesamt": 7, "kurz": "x", "buchstaben": bs},
                  code33={"verfuegbar": True, "anzahl_erfuellt": 1, "eps_yoy_pct": 17.8, "umsatz_yoy_pct": 8.8,
                          "marge_delta_pp": -0.1, "eps_ersatz": "nettogewinn"})], [p])["liste"][0]
    assert (e["sektor_de"], e["branche_de"]) == ("Basiskonsum", "Nahrungsmittel")
    assert e["canslim"]["buchstaben"] == bs and e["canslim"]["gesamt"] == 7
    k = {x["name"]: x for x in e["kennzahlen"]}
    assert all(k[n]["ok"] is True for n in ("Trend-Template", "RS", "Pivot", "Stop"))
    assert k["Code 33"]["ok"] is False and k["Code 33"]["detail"] == "Gewinn +17,8 %, Umsatz +8,8 %, Marge −0,1 Pp."


def test_code33_ohne_daten_ist_unbekannt_nicht_verfehlt():
    k = lauf([sig("X")], [piv("X")])["liste"][0]["kennzahlen"][-1]
    assert k["name"] == "Code 33" and k["ok"] is None


def test_ausloeser_offen_und_ausgeloest():
    b = piv("B", status="BREAKOUT")
    b["vol_surge"] = 2.21
    l = {x["ticker"]: x["ausloeser"] for x in lauf([sig("A", currency="EUR"), sig("B")], [piv("A"), b])["liste"]}
    assert l["A"]["ausgeloest"] is False and l["A"]["bis"] == 10.5
    assert l["A"]["text"].startswith("Noch offen: Ausbruch über 10,00 EUR mit mindestens 1,4-fachem Volumen")
    assert l["B"]["ausgeloest"] is True and "2,2-fachem" in l["B"]["text"]


def test_pivot_screener_liefert_deutsche_bezeichnungen(monkeypatch):
    import pivot_screener as ps
    monkeypatch.setattr(ps, "lade_signals", lambda: {"treffer": [
        {"ticker": "X", "chart": {"c": [1]}, "sektor": "Consumer Defensive", "branche": "Packaged Foods"},
        {"ticker": "Y", "chart": {"c": [1]}, "sektor": "Neuland", "branche": None}]})
    monkeypatch.setattr(ps.pivot, "klassifiziere", lambda *a, **k: {"status": "ARMED", "armed_score": 50})
    x, y = ps.auswerten()[0]
    assert (x["sektor_de"], x["branche_de"]) == ("Basiskonsum", "Nahrungsmittel")
    assert (y["sektor_de"], y["branche_de"]) == ("Neuland", None)


def test_stop_ab_einstieg_nur_bei_armed_und_ohne_einfluss_auf_auswahl():
    a, b = piv("A", stop=3.1), piv("B", status="BREAKOUT", stop=7.0)
    a.update(pivot=362.2, stop=343.6)
    c = piv("C", stop=9.9)
    c.update(pivot=100, stop=88)          # ab Einstieg 12 %: bleibt gelistet
    d = piv("D", stop=5.0)
    d.update(pivot=100, stop=91)
    w = {x["ticker"]: x for x in lauf([sig(t) for t in "ABCD"], [a, b, c, d])["liste"]}
    assert set(w) == set("ABCD")
    assert w["A"]["stop_ab_einstieg_pct"] == 5.1 and w["A"]["stop_pct"] == 3.1 and not w["A"]["warnungen"]
    assert w["A"]["kennzahlen"][3]["text"] == "3,1 % · ab Einstieg 5,1 %"
    assert w["B"]["stop_ab_einstieg_pct"] is None and w["B"]["kennzahlen"][3]["text"] == "7,0 %"
    assert w["C"]["warnungen"] == ["Stop 9,9 % (über 8 %)"]
    assert w["D"]["warnungen"] == ["Stop ab Einstieg 9,0 % (über 8 %)"]


def test_alle_bestandenen_fuer_die_hub_sortierung():
    erg = top10.rangliste({"treffer": [sig("A"), sig("B"), sig("C", rs_rating=50)]},
                          {"treffer": [piv("A"), piv("B"), piv("C")]}, anzahl=1)
    assert len(erg["liste"]) == 1 and sorted(erg["bestanden_ticker"]) == ["A", "B"]


def test_anzeige_ohne_ampel_abzug_forward_test_unveraendert():
    """Seit 2026-12-22: Anzeige rechnet den Ampel-Faktor heraus, der Forward-Test nicht."""
    sigs = [sig("EU", score=75), sig("US", score=64, markt="USA", marktampel={"ampel": "rot", "faktor": 0.8})]
    pivs = [piv("EU"), piv("US")]
    e = lauf(sigs, pivs)
    assert [x["ticker"] for x in e["liste"]] == ["US", "EU"]
    us = e["liste"][0]
    assert us["score"] == 64 and us["score_ohne_ampel"] == 80.0
    assert "Marktampel rot – Kaufpause" in us["warnungen"]
    f = top10.log_felder({"treffer": sigs}, {"treffer": pivs})
    assert f["EU"]["top10_rang"] == 1 and f["US"]["top10_rang"] == 2


def test_weitere_fuellt_die_top_10_je_markt():
    sigs = [sig(f"E{i:02d}", score=90 - i) for i in range(12)]
    sigs += [sig(f"U{i:02d}", score=50 - i, markt="USA") for i in range(12)]
    e = lauf(sigs, [piv(s["ticker"]) for s in sigs])
    assert all(x["markt"] == "Europa" for x in e["liste"]) and len(e["liste"]) == 10
    assert [x["ticker"] for x in e["weitere"]] == [f"U{i:02d}" for i in range(10)]


def test_score_ohne_ampel_ohne_faktor_bleibt_gleich():
    assert top10.score_ohne_ampel({"score": 70}) == 70
    assert top10.score_ohne_ampel({"score": 70, "marktampel": {"ampel": "gruen", "faktor": 1.0}}) == 70
    assert top10.score_ohne_ampel({"score": None, "marktampel": {"faktor": 0.8}}) is None


def test_warnung_bei_sehr_engem_stop_ab_einstieg():
    a, b, c = piv("A", stop=0.3), piv("B", status="BREAKOUT", stop=1.9), piv("C", stop=1.0)
    a.update(pivot=46.71, stop=46.53)
    c.update(pivot=100, stop=98)          # ab Kurs 1 %, ab Einstieg genau 2 %: keine Warnung
    w = {x["ticker"]: x["warnungen"] for x in lauf([sig(t) for t in "ABC"], [a, b, c])["liste"]}
    assert w["A"] == ["Stop sehr eng (0,4 %), CRV nicht aussagekräftig",
                      "Kurs direkt am Stop (0,3 %), Setup kurz vor dem Bruch"]
    assert w["B"] == ["Stop sehr eng (1,9 %), CRV nicht aussagekräftig"]
    assert w["C"] == []


def test_hinweis_kurs_direkt_am_stop_ab_kurs():
    p = {t: piv(t, stop=s) for t, s in (("A", 0.0), ("B", 0.9), ("C", 1.0), ("D", -0.5))}
    for x in p.values():
        x.update(pivot=100, stop=95)          # ab Einstieg 5 %: nicht "sehr eng"
    e = lauf([sig(t) for t in p], list(p.values()))
    w = {x["ticker"]: x["warnungen"] for x in e["liste"]}
    assert w["A"] == ["Kurs direkt am Stop (0,0 %), Setup kurz vor dem Bruch"]
    assert w["B"] == ["Kurs direkt am Stop (0,9 %), Setup kurz vor dem Bruch"]
    assert w["C"] == [] and w["D"] == ["Kurs unter dem Stop, Setup hinfällig"]
