"""CAN SLIM als reine Anzeige (Paket D, seit 2026-12-12)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import canslim  # noqa: E402
import scorer  # noqa: E402


def treffer(**kw):
    e = {
        "rs_rating": 92,
        "marktampel": {"ampel": "gruen"},
        "faktoren": {"naehe_52w_hoch": {"detail": "4% unter 52W-Hoch"},
                     "smart_money": {"detail": "U/D-Vol 1.52 (50T, >1=Akkumulation)"}},
        "institutional_trend": {"verfuegbar": True, "norm_pct": [-0.3, -5.3, 1.2]},
        "code33": {"verfuegbar": True, "eps_yoy_pct": 41.0, "quartal": "2026-09-30", "eps_ersatz": "nettogewinn"},
        "fundamental_zahlen": {"eps_g": 0.3, "rev_g": 0.2, "eps_g_prior": 0.28, "quelle": "yahoo"},
    }
    e.update(kw)
    return e


def test_alle_sieben_erfuellt():
    z = canslim.zusammenfassung(canslim.bewerte(treffer()))
    assert z["erfuellt"] == 7 and z["bekannt"] == 7 and z["kurz"] == "CANSLIM"
    assert "Nettogewinn" in z["buchstaben"]["C"]["text"]


def test_fehlende_daten_sind_unbekannt_nicht_verfehlt():
    e = treffer(code33={"verfuegbar": False}, fundamental_zahlen=None, institutional_trend={"verfuegbar": False})
    z = canslim.zusammenfassung(canslim.bewerte(e))
    b = z["buchstaben"]
    assert b["C"]["ok"] is None and b["A"]["ok"] is None and b["I"]["ok"] is None
    assert z["erfuellt"] == 4 and z["bekannt"] == 4 and z["kurz"] == "··NSL·M"


def test_schwellen():
    e = treffer(rs_rating=79, marktampel={"ampel": "rot"},
                faktoren={"naehe_52w_hoch": {"detail": "16% unter 52W-Hoch"},
                          "smart_money": {"detail": "U/D-Vol 0.90 (50T)"}},
                institutional_trend={"verfuegbar": True, "norm_pct": [1.0, None, -2.0]},
                code33={"verfuegbar": True, "eps_yoy_pct": 24.9, "quartal": "2026-09-30"})
    b = canslim.bewerte(e)
    assert [b[k]["ok"] for k in canslim.BUCHSTABEN] == [False, True, False, False, False, False, False]


def test_lueckenhafte_13f_reihe_bricht_nicht():
    e = treffer(institutional_trend={"verfuegbar": True, "norm_pct": [None, -12.4, None]})
    assert canslim.bewerte(e)["I"]["ok"] is None


def test_ergaenze_setzt_feld_und_aendert_keinen_score():
    e = treffer(score=71.3)
    canslim.ergaenze([e])
    assert e["canslim"]["gesamt"] == 7 and e["score"] == 71.3


def test_code33_zaehlt_nicht_im_score():
    # Paket D: Code 33 wieder befuellt, aber nur Anzeige - Score bleibt bei neutral 0.5
    assert scorer.CODE33_IM_SCORE is False


def test_befuelltes_code33_verschiebt_den_score_nicht(tmp_path, monkeypatch):
    import json
    import pfade
    from datetime import datetime
    cache = tmp_path / "code33.json"
    cache.write_text(json.dumps({"AAA": {"verfuegbar": True, "anzahl_erfuellt": 3, "eps_yoy_pct": 50.0,
                                         "quartal": "2026-09-30", "v": scorer.CODE33_CACHE_VERSION,
                                         "stand": datetime.now().strftime("%Y-%m-%d")}}))
    monkeypatch.setattr(pfade, "CODE33_CACHE", str(cache))
    e = {"yahoo_symbol": "AAA", "score": 70.0, "faktoren": {}}
    scorer.f_code33([e], None, None, {"beobachten": 60, "kauf_kandidat": 75}, {"code33": 6}, 100)
    assert e["code33"]["anzahl_erfuellt"] == 3
    assert e["score"] == 70.0 and e["faktoren"]["code33"]["wert"] == 0.5
