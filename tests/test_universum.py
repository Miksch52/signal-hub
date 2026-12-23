#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Stammdaten-Verzeichnis (Signal-Hub/src/universum.py, seit 2026-12-01).

Prueft ohne Netz und ohne echte Daten: Sektor-Zuordnung der drei Taxonomien,
TradingView-Symbole, Quellen-Vorrang, Fremdtext-Filter, Symbolpruefung und
den Nachhol-Cache (Fehlversuche sperren nur kurz).

  python3 -m pytest Signal-Hub/tests/test_universum.py
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "src"))
import universum  # noqa: E402
import scorer  # noqa: E402


def test_sektor_zuordnung_aller_taxonomien():
    assert universum.sektor_schluessel("Healthcare") == "XLV"        # Yahoo
    assert universum.sektor_schluessel("Health Care") == "XLV"       # Nasdaq
    assert universum.sektor_schluessel("Health Technology") == "XLV"  # TradingView
    assert universum.sektor_schluessel("consumer cyclical") == "XLY"  # Gross/Klein egal
    assert universum.sektor_schluessel("Real Estate") == "XLRE"
    assert universum.sektor_schluessel("Miscellaneous") is None
    assert universum.sektor_schluessel(None) is None
    # alle Ziele sind einer der elf ETFs
    assert set(universum._ZUORDNUNG.values()) <= set(universum.SEKTOREN)


def test_tradingview_symbole():
    assert universum.tv_symbol("AAPL", "us") == "AAPL"
    assert universum.tv_symbol("BRK-B", "us") == "BRK.B"
    assert universum.tv_symbol("BAYN.DE", "eu") == "XETR:BAYN"
    assert universum.tv_symbol("ENI.MI", "eu") == "MIL:ENI"
    assert universum.tv_symbol("GETI-B.ST", "eu") == "OMXSTO:GETI_B"
    assert universum.tv_symbol("XYZ.ZZ", "eu") is None     # unbekannte Endung: kein Link
    assert universum.tv_symbol("NOEXT", "eu") is None


def _zeile(sym, markt="us", **kw):
    r = {"symbol": sym, "rs": 90, "price": 110.0, "passed": 8, "leader": True,
         "sma50": 100.0, "below_high": 3.2, "above_low": 80.0, "sector": None}
    r.update(kw)
    return (markt, r)


def test_baue_vorrang_und_felder():
    ts = [_zeile("AAA", sector="Healthcare"), _zeile("BBB"), _zeile("CCC")]
    m360 = {"BBB": {"name": "Beta Corp", "sektor": "Retail Trade"},
            "CCC": {"name": "Gamma", "sektor": "Finance"}}
    sh = {"BBB": {"name": "Beta Inc.", "sektor": "Technology", "branche": "Software"}}
    profile = {"CCC": {"sektor": "Real Estate", "branche": "REIT"}}
    z = {x["s"]: x for x in universum.baue(ts, m360, sh, profile, scorer.fremdtext)}
    assert z["AAA"]["k"] == "XLV" and z["AAA"]["q"] == "yahoo"
    assert z["BBB"]["k"] == "XLK" and z["BBB"]["q"] == "yahoo"      # Yahoo vor TradingView
    assert z["BBB"]["n"] == "Beta Inc." and z["BBB"]["b"] == "Software"
    assert z["BBB"]["bg"] == "Software" and z["CCC"]["bg"] == "REITs"
    assert z["AAA"]["bg"] is None                                    # keine Branche
    assert z["CCC"]["k"] == "XLRE" and z["CCC"]["q"] == "profil"    # Profil vor TradingView
    assert z["AAA"]["v50"] == 10.0                                   # 110 / 100
    assert z["AAA"]["tt"] == 8 and z["AAA"]["l"] == 1


def test_abstand_zu_gd20_und_gd200():
    z = {x["s"]: x for x in universum.baue([_zeile("AAA", sma20=88.0, sma200=125.0), _zeile("BBB")],
                                           {}, {}, {}, scorer.fremdtext)}
    assert (z["AAA"]["v20"], z["AAA"]["v200"]) == (25.0, -12.0)
    assert z["BBB"]["v20"] is None and z["BBB"]["v200"] is None      # alter Scan ohne die Felder


def test_branchengruppe_vereint_yahoo_und_nasdaq():
    g = universum.branchengruppe
    # dieselbe Branche aus beiden Taxonomien -> eine Gruppe
    assert g("Biotechnology") == g("Biotechnology: Pharmaceutical Preparations") == "Biotechnologie"
    assert g("Software - Application") == g("Computer Software: Prepackaged Software") == "Software"
    assert g("Oil & Gas Integrated") == g("Integrated oil Companies") == "Öl & Gas – integriert"
    # Reihenfolge: speziell vor allgemein
    assert g("Biotechnology: Biological Products (No Diagnostic Substances") == "Biotechnologie"
    assert g("Biotechnology: In Vitro & In Vivo Diagnostic Substances") == "Diagnostik & Forschung"
    assert g("Biotechnology: Electromedical & Electrotherapeutic Apparatus") == "Medizintechnik"
    assert g("Semiconductor Equipment & Materials") == "Halbleiter-Ausrüstung"
    assert g("Semiconductors") == "Halbleiter"
    assert g("Banks - Regional") == "Regionalbanken" and g("Banks - Diversified") == "Banken"
    assert g("Investment Bankers/Brokers/Service") == "Kapitalmärkte & Broker"
    assert g("Insurance Brokers") == "Versicherungsmakler"
    assert g("RETAIL: Building Materials") == "Baumärkte" and g("Building Materials") == "Baustoffe"
    assert g("Utilities - Regulated Water") == "Wasserversorger"
    assert g("Radio And Television Broadcasting And Communications Equipme") == "Kommunikationstechnik"
    assert g("Finance: Consumer Services") == "Kreditdienste"
    assert g("Other Consumer Services") == "Verbraucherdienste"
    # unbekannt / leer -> None (Dashboard zeigt dann die Originalbranche)
    assert g("Voellig neue Branche") is None and g(None) is None and g("") is None


def test_markt_vergleich_zaehlt_fehlende_und_fuellt_stammdaten():
    def r(sym, name, preis="$20.00", sektor="Health Care", branche="Biotechnology"):
        return {"symbol": sym, "name": name, "lastsale": preis,
                "sector": sektor, "industry": branche}
    liste = [r("AAA", "Alpha Inc. Common Stock"),                 # im Universum
             r("BRK/B", "Berk Class B Common Stock", sektor="Finance"),
             r("NEU", "Neu Corp Common Stock", "$1,234.50"),      # fehlt, >= 10 $
             r("MINI", "Mini Inc. Common Stock", "$2.10"),        # fehlt, < 10 $
             r("ADR", "Adr plc American Depositary Shares"),
             r("MLP", "Pipe LP Common Units representing limited partner interests",
               sektor="Energy"),
             r("WWW", "Neu Corp Warrant"), r("UUU", "Spac Corp Units"),
             r("PPP", "Bank 6.5% Series A Preferred Stock"),
             r("SPAC", "Hülle Corp Class A Ordinary Shares", branche="Blank Checks"),
             r("ETF", "Fonds", sektor="")]
    z = [{"s": "AAA", "m": "us"}, {"s": "BRK-B", "m": "us"}, {"s": "NEU.DE", "m": "eu"}]
    m = universum.markt_vergleich(liste, z)
    assert m["sektoren"]["XLV"] == {"fehlt": 2, "klein": 1}          # NEU, ADR | MINI
    assert m["sektoren"]["XLE"] == {"fehlt": 1, "klein": 0}
    assert "XLF" not in m["sektoren"]
    assert m["stamm"]["AAA"] == {"name": "Alpha Inc.", "branche": "Biotechnology"}
    assert m["stamm"]["BRK-B"]["name"] == "Berk"
    # Name/Branche fuellen nur Luecken und nur bei US-Werten
    zeilen = universum.baue([_zeile("AAA"), ("eu", _zeile("BBB.DE")[1])], {}, {}, {},
                            scorer.fremdtext,
                            stamm={"AAA": m["stamm"]["AAA"],
                                   "BBB.DE": {"name": "X", "branche": "Y"}})
    assert zeilen[0]["n"] == "Alpha Inc." and zeilen[0]["bg"] == "Biotechnologie"
    assert zeilen[1]["n"] != "X" and zeilen[1]["b"] is None


def test_gesamtmarkt_behaelt_letzten_stand_bei_ausfall():
    alt = universum.PROFIL_CACHE
    with tempfile.TemporaryDirectory() as ordner:
        universum.PROFIL_CACHE = os.path.join(ordner, "p.json")
        try:
            assert universum.gesamtmarkt([], abruf=lambda: []) is None
            liste = [{"symbol": f"S{i}", "name": "N Common Stock", "lastsale": "$50.00",
                      "sector": "Energy", "industry": ""}
                     for i in range(universum.MARKT_MIN_ZEILEN)]
            erst = universum.gesamtmarkt([], abruf=lambda: liste)
            assert erst["sektoren"]["XLE"]["fehlt"] == universum.MARKT_MIN_ZEILEN
            assert universum.gesamtmarkt([], abruf=lambda: [])["sektoren"] == erst["sektoren"]
            assert universum.lade_profile().get("_MARKT") is None
        finally:
            universum.PROFIL_CACHE = alt


def test_baue_filtert_fremdtext_und_ungueltige_symbole():
    ts = [_zeile("EVIL<img>"), _zeile("OK1"), _zeile("OK1"), _zeile("")]
    sh = {"OK1": {"name": 'Boese <script>alert("x")</script> AG',
                  "sektor": "Energy", "branche": "Oil <b>&</b> Gas"}}
    z = universum.baue(ts, {}, sh, {}, scorer.fremdtext)
    assert [x["s"] for x in z] == ["OK1"]                            # kein Duplikat, kein Muell
    for feld in ("n", "b"):
        assert "<" not in z[0][feld] and ">" not in z[0][feld] and '"' not in z[0][feld]


def test_scan_zeiten_sind_die_echten_laufzeiten():
    z = [{"symbol": "A"}]
    hub = {"markets": {"us": {"generated": "2026-12-15 23:22", "rows": z},
                       "eu_a": {"generated": "2026-12-15 23:30", "rows": z},
                       "eu_b": {"generated": "2026-12-11 23:30", "rows": z}}}
    assert universum.scan_zeiten(hub) == {"us": "2026-12-15 23:22", "eu": "2026-12-11 23:30"}
    # unbekannt bleibt unbekannt, nie die Schreibzeit als Ersatz
    assert universum.scan_zeiten({"markets": {"us": {"generated": "<b>", "rows": z}}}) == {}
    assert universum.scan_zeiten({"markets": {"us": {"generated": "2026-12-15 23:22", "rows": []}}}) == {}
    assert universum.scan_zeiten(None) == {}


def test_abdeckung_zaehlt_je_markt():
    z = [{"m": "us", "k": "XLK"}, {"m": "us", "k": None}, {"m": "eu", "k": "XLE"}]
    a = universum.abdeckung(z)
    assert a["us"] == {"gesamt": 2, "mit_sektor": 1}
    assert a["eu"] == {"gesamt": 1, "mit_sektor": 1}


def test_backfill_cache_und_kurze_sperre():
    with tempfile.TemporaryDirectory() as tmp:
        alt = universum.PROFIL_CACHE
        universum.PROFIL_CACHE = os.path.join(tmp, "universum_profil.json")
        try:
            aufrufe = []

            def fn(sym):
                aufrufe.append(sym)
                return {"sektor": "Energy", "branche": "Oil"} if sym == "GUT" else None

            assert universum.backfill_sektoren(["GUT", "LEER", "X3"], 2, fn, pause=0) == 2
            assert aufrufe == ["GUT", "LEER"]                        # Limit greift
            # zweiter Lauf: GUT und LEER (frischer Fehlversuch) ruhen, X3 kommt dran
            assert universum.backfill_sektoren(["GUT", "LEER", "X3"], 5, fn, pause=0) == 1
            assert aufrufe[-1] == "X3"
            # Fehlversuch aelter als die Sperrfrist wird erneut versucht
            cache = universum._json(universum.PROFIL_CACHE)
            alt_tag = (datetime.now() - timedelta(days=universum.NEGATIV_TTL_TAGE + 1)).strftime("%Y-%m-%d")
            cache["LEER"]["stand"] = alt_tag
            universum.pfade.schreibe_json_atomar(universum.PROFIL_CACHE, cache)
            assert universum.backfill_sektoren(["GUT", "LEER", "X3"], 5, fn, pause=0) == 1
            assert aufrufe[-1] == "LEER"
            assert universum.backfill_sektoren(["GUT"], 0, fn, pause=0) == 0   # limit 0 = aus
        finally:
            universum.PROFIL_CACHE = alt


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
