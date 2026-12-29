#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Selbsttest fuer das Wochen-Dossier (Signal-Hub/src/wochen_dossier.py).

Konstruierte Minimaldaten statt echter Engine-Ausgaben - kein Netz, keine
Dateien. Geprueft werden die vier Dinge, bei denen ein stiller Fehler teuer
waere:

  1. Reihenfolge  Kern-Setup -> Konfluenz -> Abstand zum Pivot
  2. Markierungen dieselben Grenzen wie agenten/pre_trade_check.py, und sie
                  sortieren NIE etwas aus (MPC-Fall: Stop 16.5 % bleibt drin)
  3. Datenschutz  kein im_depot in der Ausgabe (das Dossier liegt oeffentlich)
  4. Datenstand   fehlende/veraltete Quellen werden gemeldet, und die KW
                  kommt vom belegten Datenstand, nicht vom Schreibtag

  python3 -m pytest tests/test_wochen_dossier.py -q
"""
import json
import os
import sys
from datetime import datetime, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "..", "Signal-Hub", "src"))
import wochen_dossier as wd

JETZT = datetime(2026, 9, 19, 22, 0, tzinfo=timezone.utc)   # Samstagfrueh Berlin
STAND = "2026-09-19T19:54:46+00:00"                          # Freitags-Schlusskurse


def top_setup(ticker, **kw):
    s = {"ticker": ticker, "name": f"{ticker} AG", "markt": "USA", "preis": 100.0,
         "score": 80.0, "pivot_status": "ARMED", "pivot": 101.0, "stop": 95.0,
         "qualitaet": 70.0, "earnings_tage": None, "im_depot": False,
         "quellen_unabhaengig": 1, "kern_setup": False, "pa_score": 1.0,
         "trend_template": {"stage2_trend": "gruen"},
         "backtest": {"win": 27.4, "n": 2290, "horizont": "4W", "reif": True}}
    s.update(kw)
    return s


def pivot(ticker, **kw):
    p = {"ticker": ticker, "dist_pct": 1.0, "stop_pct": 5.0, "stop_warnung": False,
         "chance_risiko": 2.0, "detail": "Basis 6 %"}
    p.update(kw)
    return p


def daten(setups, pivots=None, **rest):
    d = {
        "top_setups": {"erstellt": STAND, "setups": setups,
                       "marktregime": {"USA": {"ampel": "gruen", "hinweis": "Aufwärtstrend"}}},
        "signals": {"erstellt": STAND, "treffer": []},
        "pivot": {"erstellt": STAND, "treffer": pivots if pivots is not None else
                  [pivot(s["ticker"]) for s in setups], "zaehler": {"ARMED": 12}},
        "katalysator": {"erstellt": STAND, "katalysatoren": {}},
        "priceaction": {"erstellt": STAND, "treffer": []},
        "rotation": {"generated": "2026-09-19 21:54", "sectors": [], "leaders": [], "regime": {}},
    }
    d.update(rest)
    return d


# ------------------------------------------------------------ 1. Reihenfolge

def test_reihenfolge_kern_setup_vor_konfluenz_vor_pivotabstand():
    d = daten(
        [top_setup("AAA", quellen_unabhaengig=4), top_setup("BBB", quellen_unabhaengig=2),
         top_setup("CCC", quellen_unabhaengig=2), top_setup("DDD", quellen_unabhaengig=1, kern_setup=True)],
        [pivot("AAA", dist_pct=3.4), pivot("BBB", dist_pct=6.0),
         pivot("CCC", dist_pct=0.5), pivot("DDD", dist_pct=9.0)],
    )
    k, n = wd.kandidaten(d, warn_tage=7)
    assert [x["ticker"] for x in k] == ["DDD", "AAA", "CCC", "BBB"]
    assert n == 4


def test_hoechstens_acht_kandidaten():
    d = daten([top_setup(f"T{i:02d}") for i in range(12)])
    k, n = wd.kandidaten(d, warn_tage=7)
    assert len(k) == wd.MAX_KANDIDATEN == 8
    assert n == 12


def test_fehlender_pivot_eintrag_sortiert_nach_hinten_statt_zu_krachen():
    d = daten([top_setup("AAA"), top_setup("OHNE")], [pivot("AAA", dist_pct=5.0)])
    k, _ = wd.kandidaten(d, warn_tage=7)
    assert [x["ticker"] for x in k] == ["AAA", "OHNE"]
    assert k[1]["stop_pct"] is None and k[1]["warnungen"] == []


# ----------------------------------------------------------- 2. Markierungen

def test_stop_grenzen_wie_im_pre_trade_pruefer():
    d = daten([top_setup("WEIT"), top_setup("WARN"), top_setup("OK")],
              [pivot("WEIT", stop_pct=16.5), pivot("WARN", stop_pct=9.0), pivot("OK", stop_pct=5.0)])
    k = {x["ticker"]: x for x in wd.kandidaten(d, warn_tage=7)[0]}
    assert [w["stufe"] for w in k["WEIT"]["warnungen"]] == ["stop"]
    assert "über 10" in k["WEIT"]["warnungen"][0]["text"]
    assert [w["stufe"] for w in k["WARN"]["warnungen"]] == ["warn"]
    assert k["OK"]["warnungen"] == []


def test_markierung_sortiert_nie_aus():
    """Der MPC-Fall vom 19.09.: hoechste Konfluenz, aber 16.5 % Stop."""
    d = daten([top_setup("MPC", quellen_unabhaengig=4), top_setup("BRAV", quellen_unabhaengig=1)],
              [pivot("MPC", stop_pct=16.5, stop_warnung=True), pivot("BRAV")])
    k, _ = wd.kandidaten(d, warn_tage=7)
    assert k[0]["ticker"] == "MPC"
    assert len(k[0]["warnungen"]) == 2


def test_extended_und_earnings_markierung():
    d = daten([top_setup("EXT", earnings_tage=3)], [pivot("EXT", dist_pct=6.9)])
    texte = [w["text"] for w in wd.kandidaten(d, warn_tage=7)[0][0]["warnungen"]]
    assert any("über Pivot" in t for t in texte)
    assert any("Earnings in 3" in t for t in texte)
    # Grenze aus config.json: bei warn_tage=2 ist derselbe Termin keine Warnung
    texte2 = [w["text"] for w in wd.kandidaten(d, warn_tage=2)[0][0]["warnungen"]]
    assert not any("Earnings" in t for t in texte2)


def test_rote_ampel_markiert_kaufpause():
    d = daten([top_setup("AAA")])
    d["top_setups"]["marktregime"]["USA"] = {"ampel": "rot", "hinweis": "Abwärtstrend"}
    k, _ = wd.kandidaten(d, warn_tage=7)
    assert k[0]["warnungen"][0]["stufe"] == "stop"
    dossier = wd.baue_dossier(d, jetzt=JETZT)
    assert dossier["marktlage"]["maerkte"]["USA"]["kaufpause"] is True
    assert "Kaufpause" in wd.push_text(dossier)[1]


# ------------------------------------------------------------ 3. Datenschutz

def test_kein_depotfeld_in_der_ausgabe():
    d = daten([top_setup("AAA", im_depot=True)])
    d["signals"]["treffer"] = [{"ticker": "AAA", "im_depot": True, "sektor": "Tech"}]
    roh = json.dumps(wd.baue_dossier(d, jetzt=JETZT), ensure_ascii=False)
    assert "im_depot" not in roh
    assert "Tech" in roh          # uebrige Signal-Felder kommen weiterhin mit


def test_katalysator_bleibt_gekennzeichneter_fremdinhalt():
    d = daten([top_setup("AAA")])
    d["katalysator"]["katalysatoren"] = {"AAA": {
        "klasse": "uebernahme", "text": "X" * 400,
        "quellen": ["https://www.reuters.com/a", "javascript:boese"], "stand": STAND}}
    kat = wd.kandidaten(d, warn_tage=7)[0][0]["katalysator"]
    assert kat["fremdinhalt"] is True
    assert len(kat["text"]) == wd.MAX_TEXT_LAENGE == 280
    assert kat["quellen"] == ["https://www.reuters.com/a"]


# ------------------------------------------------------- 4. Stand & Vergleich

def test_kalenderwoche_kommt_vom_datenstand_nicht_vom_schreibtag():
    d = daten([top_setup("AAA")])
    # Schreibtag Montag der Folgewoche, Daten weiterhin von Freitag/KW38
    assert wd.baue_dossier(d, jetzt=datetime(2026, 9, 21, 6, 0, tzinfo=timezone.utc))["kw"] == "2026-KW38"


def test_datenstand_meldet_fehlende_und_veraltete_quellen():
    d = daten([top_setup("AAA")])
    d["rotation"] = None
    d["katalysator"]["erstellt"] = "2026-09-15T05:00:00+00:00"
    stand = wd.baue_dossier(d, jetzt=JETZT)["datenstand"]
    assert stand["rotation"]["fehlt"] is True
    assert stand["katalysator"]["veraltet"] is True
    assert stand["top_setups"]["veraltet"] is False


def test_vergleich_zur_vorwoche():
    d = daten([top_setup("NEU"), top_setup("BLEIBT")])
    vorwoche = {"kw": "2026-KW37", "kandidaten": [{"ticker": "BLEIBT", "name": "BLEIBT AG"},
                                                  {"ticker": "WEG", "name": "Weg AG"}]}
    v = wd.baue_dossier(d, vorwoche=vorwoche, jetzt=JETZT)["vergleich"]
    assert v["neu"] == ["NEU"] and v["geblieben"] == ["BLEIBT"]
    assert v["raus"] == [{"ticker": "WEG", "name": "Weg AG"}]
    assert v["vorwoche_kw"] == "2026-KW37"


def test_ohne_vorwoche_kein_vergleich():
    assert wd.baue_dossier(daten([top_setup("AAA")]), jetzt=JETZT)["vergleich"] is None


# ------------------------------------------------------------- Price-Action

def test_musternamen():
    d = daten([top_setup("AAA")])
    d["priceaction"]["treffer"] = [{"ticker": "AAA", "muster": {
        "status": "ok",
        "trend_bar": {"stark": True, "richtung": "bull"},
        "inside_bar": {"inside": True},
        "breakout": {"breakout_up": True, "failed": False},
        "gap": {"gap_up": True, "gap_pct": 1.23, "gefuellt": False},
        "bar_counting": {"typ": "High2", "zuverlaessig": True}}}]
    muster = wd.kandidaten(d, warn_tage=7)[0][0]["pa_muster"]
    assert muster == ["starke Trendbar ↑", "Inside Bar", "Breakout ↑", "Gap ↑ 1.2 %", "High2"]


def test_unzuverlaessiges_bar_counting_und_fehlerstatus():
    d = daten([top_setup("AAA"), top_setup("BBB")])
    d["priceaction"]["treffer"] = [
        {"ticker": "AAA", "muster": {"status": "ok", "bar_counting": {"typ": "High3+", "zuverlaessig": False}}},
        {"ticker": "BBB", "muster": {"status": "zu_wenig_daten"}}]
    k = {x["ticker"]: x for x in wd.kandidaten(d, warn_tage=7)[0]}
    assert k["AAA"]["pa_muster"] == [] and k["BBB"]["pa_muster"] == []


# ---------------------------------------------------------------- Wochenendausgabe (seit 2026-12-11)

def _reihe(tage, schluss, hoch=None):
    return {"d": tage, "c": schluss, "h": hoch or schluss}


def test_wochenbilanz_gegen_schluss_der_vorwoche():
    # Mo 07.12. bis Fr 11.12.2026 (KW 50), davor Do/Fr der KW 49
    tage = ["2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]
    schluss = [98.0, 100.0, 101.0, 99.0, 98.0, 97.0, 95.0]
    b = wd.wochenbilanz({"werte": {"^GSPC": _reihe(tage, schluss, [x + 10 for x in schluss])}})
    assert len(b) == 1 and b[0]["name"] == "S&P 500"
    assert b[0]["woche_pct"] == -5.0                       # 95 gegen Fr-Schluss 100
    assert b[0]["datum"] == "2026-12-11"
    assert b[0]["vier_wochen_pct"] is None                 # zu kurze Reihe
    assert b[0]["abstand_hoch_pct"] == round((95 / 111 - 1) * 100, 2)


def test_wochenbilanz_ohne_kursspeicher_entfaellt_nur_die_rubrik():
    d = daten([top_setup("AAA")])
    dossier = wd.baue_dossier(d, jetzt=JETZT)
    assert dossier["wochenbilanz"] == []
    assert dossier["system"]["kursspeicher"] is None
    assert len(dossier["kandidaten"]) == 1


def test_wochenbilanz_ueberspringt_kaputte_reihe():
    kaputt = {"d": ["2026-12-10", "2026-12-11"], "c": [1.0]}
    assert wd.wochenbilanz({"werte": {"^IXIC": kaputt}}) == []


def test_trichter_je_markt_macht_ausfall_sichtbar():
    d = daten([top_setup("AAA"), top_setup("BBB.DE", markt="Europa")])
    d["universum"] = {"abdeckung": {"us": {"gesamt": 1504}, "eu": {"gesamt": 111}}}
    d["signals"]["treffer"] = [{"ticker": "AAA", "markt": "USA"}, {"ticker": "BBB.DE", "markt": "Europa"},
                               {"ticker": "CCC", "markt": "USA"}]
    t = {s["stufe"]: s["je_markt"] for s in wd.baue_dossier(d, jetzt=JETZT)["trichter"]}
    assert t["Universum"] == {"USA": 1504, "Europa": 111}
    assert t["Signal-Hub"] == {"USA": 2, "Europa": 1}
    assert t["Top-Setups"] == {"USA": 1, "Europa": 1}


def test_systemstand_nimmt_letzten_kursspeicher_lauf():
    d = daten([])
    d["kursspeicher_status"] = [
        {"lauf": "2026-12-10T06:40Z", "maerkte": {"us": {"ist": 1, "soll": 2, "abdeckung": 0.5}}},
        {"lauf": "2026-12-11T06:40Z", "maerkte": {"us": {"ist": 2, "soll": 2, "abdeckung": 1.0,
                                                          "neuester_bar": "2026-12-10", "ersetzt": True}}},
    ]
    ks = wd.baue_dossier(d, jetzt=JETZT)["system"]["kursspeicher"]
    assert ks["lauf"] == "2026-12-11T06:40Z"
    assert ks["maerkte"]["us"] == {"ist": 2, "soll": 2, "abdeckung": 1.0, "neuester_bar": "2026-12-10"}


def test_lade_alle_liest_kursspeicher_gz(tmp_path):
    import gzip
    (tmp_path / "kursspeicher").mkdir()
    with gzip.open(tmp_path / "kursspeicher" / "index.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"werte": {"^STOXX": _reihe(["2026-12-04", "2026-12-11"], [100.0, 102.0])}}, f)
    d = wd.lade_alle(str(tmp_path))
    assert d["index_reihen"]["werte"]["^STOXX"]["c"] == [100.0, 102.0]
    assert d["kursspeicher_status"] is None
    assert wd.wochenbilanz(d["index_reihen"])[0]["woche_pct"] == 2.0


def test_push_nennt_wochenbilanz_und_ausgabe():
    d = daten([top_setup("AAA")])
    d["index_reihen"] = {"werte": {"^GSPC": _reihe(["2026-09-11", "2026-09-18"], [100.0, 98.0])}}
    titel, text = wd.push_text(wd.baue_dossier(d, jetzt=JETZT))
    assert titel.startswith("📰 Wochenendausgabe KW38")
    assert "S&P 500 -2.0 %" in text


def test_sektoren_staerkste_und_schwaechste_ueberschneiden_sich_nicht():
    d = daten([])
    d["rotation"]["sectors"] = [{"etf": f"E{i}", "theme": f"T{i}", "rs": i, "r1m": 0.0} for i in range(7)]
    r = wd.baue_dossier(d, jetzt=JETZT)["marktlage"]["rotation"]
    staerkste = {t["etf"] for t in r["themen"]}
    schwaechste = [t["etf"] for t in r["schwaechste"]]
    assert not staerkste & set(schwaechste)
    assert schwaechste == ["E0", "E1"]                      # 7 Themen: 5 stark, Rest schwach, schwaechstes zuerst


# ---------------------------------------------------------------- Bereitschaft (seit 2026-12-12)

def _bereit_daten(lauf, stand):
    d = daten([top_setup("AAA")])
    d["kursspeicher_status"] = [{"lauf": lauf, "maerkte": {}}] if lauf else None
    d["universum"] = {"stand": stand} if stand else None
    return d


def test_bereitschaft_kw50_fall_samstag_nacht_ist_nicht_bereit():
    # Sa 12.12.2026 00:55 Berlin: Kursspeicher Fr 18:12Z, Verzeichnis Fr 20:57Z
    jetzt = datetime(2026, 12, 11, 23, 55, tzinfo=timezone.utc)
    g = wd.bereitschaft(_bereit_daten("2026-12-11T18:12Z", "2026-12-11T20:57:28+00:00"), jetzt)
    assert len(g) == 2 and "Kursspeicher" in g[0] and "Stammdaten" in g[1]


def test_bereitschaft_nach_dem_0737_lauf():
    jetzt = datetime(2026, 12, 12, 7, 10, tzinfo=timezone.utc)
    assert wd.bereitschaft(_bereit_daten("2026-12-12T06:50Z", "2026-12-12T06:45:00+00:00"), jetzt) == []


def test_bereitschaft_ohne_kursspeicher_nicht_bereit():
    jetzt = datetime(2026, 12, 13, 7, 10, tzinfo=timezone.utc)   # Sonntag -> letzter Handelstag Fr
    g = wd.bereitschaft(_bereit_daten(None, "2026-12-12T06:45:00+00:00"), jetzt)
    assert g == ["Kursspeicher-Lauf fehlt liegt vor dem US-Schluss 2026-12-11"]


def test_wochenbilanz_wirft_offenen_us_bar_weg_stoxx_bleibt():
    tage = ["2026-12-04", "2026-12-10", "2026-12-11"]
    lauf = datetime(2026, 12, 11, 18, 12, tzinfo=timezone.utc)     # US offen, Europa zu
    b = {x["symbol"]: x for x in wd.wochenbilanz({"werte": {
        "^GSPC": _reihe(tage, [100.0, 97.0, 99.0]), "^STOXX": _reihe(tage, [100.0, 97.0, 98.0])}}, lauf)}
    assert b["^GSPC"]["datum"] == "2026-12-10" and b["^GSPC"]["woche_pct"] == -3.0
    assert b["^STOXX"]["datum"] == "2026-12-11" and b["^STOXX"]["woche_pct"] == -2.0


def test_berichtigung_im_titel():
    dossier = wd.baue_dossier(daten([top_setup("AAA")]), jetzt=JETZT)
    dossier["berichtigung"] = "Wochenbilanz mit Freitags-Schlusskursen"
    titel, text = wd.push_text(dossier)
    assert titel.startswith("Berichtigt: 📰") and text.startswith("Berichtigung: Wochenbilanz")


# ---------------------------------------------------------------- Teil 3 privat / Verlinkung (seit 2026-12-12)

def _seite():
    with open(os.path.join(os.path.dirname(__file__), "..", "wochen-dossier.html"), encoding="utf-8") as f:
        return f.read()


def test_top10_rubrik_ohne_depotbezug():
    """Die Top-10-Rubrik uebernimmt top10.json - auch dort nie ein Depothinweis."""
    import top10
    d = daten([top_setup("AAA", im_depot=True)])
    sig = {"ticker": "AAA", "name": "A", "score": 70, "rs_rating": 90, "im_depot": True,
           "trend_template": {"erfuellt": 8}, "marktampel": {"ampel": "gruen"}}
    pv = {"ticker": "AAA", "pivot_status": "ARMED", "dist_pct": 2.0, "stop_pct": 6.0}
    d["top10"] = top10.rangliste({"treffer": [sig]}, {"treffer": [pv]})
    roh = json.dumps(wd.baue_dossier(d), ensure_ascii=False).lower()
    assert "depot" not in roh and len(wd.baue_dossier(d)["top10"]["liste"]) == 1


def test_dossier_enthaelt_nie_private_felder():
    dossier = wd.baue_dossier(daten([top_setup("AAA")]), jetzt=JETZT)
    txt = json.dumps(dossier)
    for feld in ("trades", "watchlist", "planned", "lexikon", "eintraege", "gist"):
        assert f'"{feld}"' not in txt


def test_privater_teil_nur_im_browser_und_nicht_im_pdf():
    s = _seite()
    assert "../assets/gist-speicher.js" in s and "function ladePrivat" in s
    assert ".privat.ohne-anmeldung{display:none}" in s          # PDF-Lauf hat keinen Token -> Hinweiskarte weg
    assert "method:" not in s.split("function ladePrivat")[1].split("// PDF der Ausgabe")[0]   # liest nur


def test_jedes_kuerzel_bekommt_setup_knopf():
    s = _seite()
    assert "function tkKnopf" in s and 'class="sa" href="setup-detail.html?ticker=' in s
    # keine nackten Kuerzel mehr in Vergleich, Narrativen und Tabellen
    assert "esc(x.ticker)).join(', ')" not in s and "`<b>${esc(t)}</b>`" not in s


# ---------------------------------------------------------------- Zeitungsaufbau (seit 2026-12-21)

def test_zeitungsaufbau_deckblatt_und_zwei_buecher():
    """Deckblatt mit Inhaltsverzeichnis, Buch 1 Boerse vor Buch 2 Themen;
    im Druck steht das Deckblatt allein, Buch 2 beginnt auf neuer Seite."""
    s = _seite()
    assert 'class="deckblatt"' in s and "anreisserHtml(d) + '</div></div>' + inhaltHtml(d)" in s
    # seit 2026-12-29 steht der Leitartikel auf der Titelseite
    assert "leitartikelHtml(d) + '</div><div class=\"seite\">'" in s
    assert ".deckblatt{break-after:page}" in s and ".buchkopf.zwei{break-before:page}" in s
    zusammenbau = s[s.index("const buch2 = "):s.index("$('#inhalt').hidden = false")]
    assert zusammenbau.index("buchkopfHtml(d, 'eins')") < zusammenbau.index("termineHtml(d)") \
        < zusammenbau.index("kands") < zusammenbau.index("buchkopfHtml(d, 'zwei')")
    # Thementeil steht nur in Buch 2, Mein Teil bleibt im Boersenteil
    buch2 = s[s.index("const buch2 = "):s.index("\n", s.index("const buch2 = "))]
    assert "themenHtml(d)" in buch2 and "wetterHtml(d)" in buch2
    assert zusammenbau.index('id="privat"') < zusammenbau.index("buchkopfHtml(d, 'zwei')")
    # jeder Eintrag im Inhaltsverzeichnis hat ein Sprungziel auf der Seite
    import re
    for ziel in set(re.findall(r"\['([a-z0-9]+)', '[^']+', ", s[s.index("function buecher(d)"):s.index("function inhaltHtml(d)")])) - {"eins", "zwei"}:
        assert f'id="{ziel}"' in s, ziel


def test_traderfox_scan_nur_privat():
    """Der TraderFox-Scan (Abo-Inhalt) kommt nur mit Gist-Token vom Worker, nie aus einer Datei der Seite."""
    s = _seite()
    f = s[s.index("async function ladeTraderfoxScan(G)"):s.index("async function ladePrivat(d)")]
    assert "/magazin-ki?scan=1" in f and "G.token()" in f and "data/" not in f
    privat = s[s.index("async function ladePrivat(d)"):]
    assert privat.index("!G.token()") < privat.index("ladeTraderfoxScan(G)")
    assert '<section class="karte privat" id="traderfox" hidden></section>' in s
    for name in os.listdir(os.path.join(os.path.dirname(__file__), "..", "src")):
        if name.endswith(".py"):
            with open(os.path.join(os.path.dirname(__file__), "..", "src", name), encoding="utf-8") as q:
                assert "traderfox-scan" not in q.read(), name


# ---------------------------------------------------------------- Ticker-Leiste (seit 2026-12-21)

def test_tickerleiste_woche_und_rendite_in_prozentpunkten():
    tage = ["2026-12-10", "2026-12-11", "2026-12-14", "2026-12-18"]
    reihen = {"werte": {"^DJI": _reihe(tage, [100.0, 100.0, 101.0, 102.0]),
                        "^TNX": _reihe(tage, [4.10, 4.20, 4.25, 4.30])}}
    l = {x["symbol"]: x for x in wd.tickerleiste(reihen)}
    assert set(l) == {"^DJI", "^TNX"}                      # fehlende Werte entfallen still
    assert l["^DJI"]["woche_pct"] == 2.0 and l["^DJI"]["datum"] == "2026-12-18"
    assert l["^TNX"]["woche_pp"] == 0.1 and "woche_pct" not in l["^TNX"]


def test_tickerleiste_laesst_offenen_tagesbar_weg():
    """Sa-Lauf: der Montagsbar (laufender Handel) zaehlt nicht als Schluss."""
    tage = ["2026-12-11", "2026-12-18", "2026-12-21"]
    reihen = {"werte": {"^GDAXI": _reihe(tage, [100.0, 105.0, 90.0])}}
    lauf = datetime(2026, 12, 19, 6, 40, tzinfo=timezone.utc)
    l = wd.tickerleiste(reihen, lauf)
    assert l[0]["datum"] == "2026-12-18" and l[0]["woche_pct"] == 5.0
    # nach dem Xetra-Schluss am Montag zaehlt der Bar
    l = wd.tickerleiste(reihen, datetime(2026, 12, 21, 18, 0, tzinfo=timezone.utc))
    assert l[0]["datum"] == "2026-12-21" and l[0]["woche_pct"] == round((90 / 105 - 1) * 100, 2)


def test_tickerleiste_eigener_kursspeicher_markt():
    """Leiste in eigener Datei: ein Ausfall dort darf index.json.gz nie blockieren."""
    import kursspeicher as ks
    assert "leiste" in ks.MAERKTE and not set(ks.LEISTE) & set(ks.INDIZES)
    assert [s for s, _, _ in wd.LEISTE] == ks.LEISTE
    assert all(s in wd.SCHLUSS_UTC for s in ks.LEISTE)
    assert wd.KURSSPEICHER_LEISTE.endswith("leiste.json.gz")
    with open(os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "wochen-dossier.yml"), encoding="utf-8") as f:
        assert '--include "leiste.json.gz"' in f.read()


def test_druck_kandidaten_ganze_karten():
    """Im PDF darf die Kandidaten-Section umbrechen, jede Karte bleibt ganz
    (sonst landete ein Kartenrest allein auf einer Seite, Probe-PDF 21.12.2026)."""
    s = _seite()
    druck = s[s.index("@media print{\n    header{position:static}"):]
    assert "section#kandidaten{break-inside:auto}" in druck
    assert ".kandidaten > .karte{break-inside:avoid" in druck and "a.detail{display:none}" in druck
