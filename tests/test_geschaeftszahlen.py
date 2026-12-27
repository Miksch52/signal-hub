"""Geschaeftszahlen vollstaendig nutzen (seit 2026-12-13).

Befund: die Cloud sicherte fundamental_cache/code33_cache nicht, jeder Lauf endete
an denselben 300 Abrufen - 80 von 109 Europa-Werten blieben dauerhaft ohne Zahlen.
"""
import io
import json
import os
import re
import sys
from datetime import datetime, timedelta

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "src"))
import canslim  # noqa: E402
import pfade  # noqa: E402
import scorer  # noqa: E402

SCHW = {"beobachten": 50, "kauf_kandidat": 70}


def treffer(sym, score=60.0, markt="Europa"):
    return {"yahoo_symbol": sym, "ticker": sym, "markt": markt, "score": score, "faktoren": {}}


def umgebung(tmp_path, monkeypatch, ts=None):
    monkeypatch.setattr(pfade, "FUNDAMENTAL_CACHE", str(tmp_path / "f.json"))
    monkeypatch.setattr(pfade, "CODE33_CACHE", str(tmp_path / "c.json"))
    monkeypatch.setattr(pfade, "LOKAL_TRENDSCREENER", str(tmp_path / "fehlt.json"))
    monkeypatch.setattr(pfade, "EXTERN_TRENDSCREENER", str(tmp_path / "ts.json"))
    (tmp_path / "ts.json").write_text(json.dumps({"markets": {"europe": {"rows": ts or []}}}))
    monkeypatch.setattr(scorer.time, "sleep", lambda s: None)


def test_zweiter_lauf_holt_den_rest(tmp_path, monkeypatch):
    umgebung(tmp_path, monkeypatch)
    monkeypatch.setattr(scorer, "FUND_MAX_ABRUFE", 2)
    geholt = []
    monkeypatch.setattr(scorer, "yahoo_fundamental", lambda s, o, c: geholt.append(s) or {"eps_g": 0.3, "rev_g": 0.1})
    for _ in range(2):
        e = [treffer("A", 60), treffer("B", 90), treffer("C", 80), treffer("D", 70)]
        scorer.f_fundamental(e, {"fundamental": 0}, 100, SCHW, "op", "crumb")
    assert geholt == ["B", "C", "D", "A"]                      # bester Score zuerst, nichts doppelt
    assert all(x["fundamental_zahlen"] for x in e)
    assert [x["ticker"] for x in e] == ["A", "B", "C", "D"]    # Ausgabereihenfolge bleibt


def test_trendscreener_als_ersatz(tmp_path, monkeypatch):
    umgebung(tmp_path, monkeypatch, [{"symbol": "A.PA", "eps_g": 0.4, "rev_g": None}, {"symbol": "B.PA", "eps_g": None}])
    monkeypatch.setattr(scorer, "yahoo_fundamental", lambda s, o, c: None)
    e = [treffer("A.PA"), treffer("B.PA")]
    scorer.f_fundamental(e, {"fundamental": 0}, 100, SCHW, "op", "crumb")
    assert e[0]["fundamental_zahlen"]["quelle"] == "trendscreener"
    assert "Trend-Screener" in e[0]["faktoren"]["fundamental"]["detail"] and e[0]["score"] == 60.0
    assert canslim.bewerte(e[0])["C"] == {"ok": True, "text": "EPS Quartal (Trend-Screener) +40 %"}
    assert e[1]["fundamental_zahlen"] is None
    assert json.load(open(pfade.FUNDAMENTAL_CACHE))["A.PA"]["eps_g"] is None   # Ersatz nie im Yahoo-Cache


def test_leere_antwort_sperrt_nur_einen_tag(tmp_path, monkeypatch):
    umgebung(tmp_path, monkeypatch)
    alt = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")
    leer = {"eps_g": None, "rev_g": None, "quelle": "yahoo", "stand": alt}
    json.dump({"A": leer, "B": dict(leer, eps_g=0.1)}, open(pfade.FUNDAMENTAL_CACHE, "w"))
    geholt = []
    monkeypatch.setattr(scorer, "yahoo_fundamental", lambda s, o, c: geholt.append(s))
    scorer.f_fundamental([treffer("A"), treffer("B")], {"fundamental": 0}, 100, SCHW, "op", "crumb")
    assert geholt == ["A"]


class Opener:
    def __init__(self, reihen):
        self.reihen = reihen

    def open(self, req, timeout=12):
        return io.BytesIO(json.dumps({"timeseries": {"result": [
            {k: [{"asOfDate": d, "reportedValue": {"raw": 1.0}} for d in v]} for k, v in self.reihen.items()]}}).encode())


def test_nur_jahreszahlen_wird_benannt(tmp_path, monkeypatch):
    jahr = {"annualOperatingRevenue": ["2024-12-31", "2025-12-31"]}
    assert scorer.yahoo_code33("X", Opener(jahr), "c") == {"verfuegbar": False, "grund": "nur_jahr", "jahr": None}
    assert scorer.yahoo_code33("X", Opener({}), "c") == {"verfuegbar": False, "grund": "luecke", "jahr": None}
    umgebung(tmp_path, monkeypatch)
    e = treffer("X")
    scorer.f_code33([e], Opener(jahr), "c", SCHW, {"code33": 6}, 100)
    assert e["code33_grund"] == "nur_jahr" and "code33" not in e and e["score"] == 60.0
    assert "Jahreszahlen" in e["faktoren"]["code33"]["detail"]
    assert canslim.bewerte(e)["C"] == {"ok": None, "text": "nur Halbjahres-/Jahreszahlen"}


def test_canslim_laeuft_nach_ampel_und_institutionen():
    # bis 13.12.2026 lief es davor: I und M waren bei ALLEN Werten unbekannt
    q = open(os.path.join(HIER, "..", "src", "scorer.py"), encoding="utf-8").read()
    pos = [m.start() for m in re.finditer(r"^    canslim\.ergaenze\(", q, re.M)]
    assert len(pos) == 1
    for davor in ("f_institutional_trend", "f_marktampel_dynamik", "f_code33", "f_fundamental"):
        assert re.search(rf"^    {davor}\(ergebnisse", q, re.M).start() < pos[0], davor


def test_caches_werden_in_der_cloud_gesichert():
    y = open(os.path.join(HIER, "..", ".github", "workflows", "pipeline.yml"), encoding="utf-8").read()
    for name in ("fundamental_cache.json", "code33_cache.json", "schaetzungen_cache.json"):
        assert f"rclone copy r2:signalhub-magazine/_state/{name}" in y
        assert re.search(rf"zustand_waechter\.py .*{name}\" r2:", y)


def jahr(*werte, key="annualNetIncomeCommonStockholders"):
    return [{key: [{"asOfDate": f"{2025 - len(werte) + 1 + i}-12-31", "reportedValue": {"raw": w}}
                   for i, w in enumerate(werte)]}]


def a(**kw):
    return canslim.bewerte(dict(treffer("X"), **kw))["A"]


def test_jahresgewinn_wachstum_und_a():
    j = scorer.jahresgewinn(jahr(100.0, 120.0, 156.0))
    assert j == {"gj": "2025-12-31", "g": 0.3, "g_vor": 0.2, "gewinn_verlust": False, "neues_hoch": True}
    assert a(jahresgewinn=j) == {"ok": True, "text": "Nettogewinn +30 %, davor +20 % (Geschäftsjahr bis 31.12.2025)"}
    assert a(jahresgewinn=scorer.jahresgewinn(jahr(100.0, 124.0)))["ok"] is False
    assert a(jahresgewinn=scorer.jahresgewinn(jahr(100.0, -5.0)))["ok"] is False


def test_erholung_nach_einbruch_ist_kein_wachstum():
    b = a(jahresgewinn=scorer.jahresgewinn(jahr(100.0, 1.0, 90.0)))
    assert b["ok"] is False and "über +999 %" in b["text"] and "nur Erholung" in b["text"]
    assert a(jahresgewinn=scorer.jahresgewinn(jahr(100.0, 80.0, 120.0)))["ok"] is True     # neues Hoch zaehlt


def test_jahresgewinn_nach_verlust():
    assert a(jahresgewinn=scorer.jahresgewinn(jahr(-10.0, 5.0)))["ok"] is None     # kein Prozentwert moeglich
    assert a(jahresgewinn=scorer.jahresgewinn(jahr(-10.0, -2.0))) == {"ok": False, "text": "Verlust (Geschäftsjahr bis 31.12.2025)"}


def test_jahresgewinn_luecken():
    assert scorer.jahresgewinn([]) is None and scorer.jahresgewinn(jahr(100.0)) is None
    luecke = jahr(1.0, 2.0, 3.0)
    del luecke[0]["annualNetIncomeCommonStockholders"][1]                            # 2023 -> 2025: kein Vorjahr
    assert scorer.jahresgewinn(luecke) is None
    assert scorer.jahresgewinn(jahr(100.0, 150.0, key="annualNetIncome"))["g"] == 0.5


def test_jahresgewinn_auch_fuer_halbjahresmelder_ohne_score(tmp_path, monkeypatch):
    umgebung(tmp_path, monkeypatch)
    e = treffer("X")
    scorer.f_code33([e], Opener({"annualOperatingRevenue": ["2024-12-31", "2025-12-31"],
                                 "annualNetIncome": ["2024-12-31", "2025-12-31"]}), "c", SCHW, {"code33": 6}, 100)
    assert e["code33_grund"] == "nur_jahr" and e["jahresgewinn"]["g"] == 0.0 and e["score"] == 60.0
