"""KI-Leitartikel der Wochenendausgabe (seit 2026-12-21, src/leitartikel.py).
Kein Netz: die KI-Antwort kommt aus einer Testfunktion."""
import os
import sys
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import leitartikel as la  # noqa: E402


def _dossier():
    m = lambda t, q="tagesschau": {"titel": t, "link": "https://example.org/" + str(abs(hash(t))), "quelle": q}
    return {
        "marktlage": {"maerkte": {"USA": {"ampel": "rot", "kaufpause": True}}},
        "wochenbilanz": [{"name": "S&P 500", "schluss": 7301.2, "woche_pct": 3.3}],
        "tickerleiste": [{"symbol": "^TNX", "name": "US-Rendite 10 J.", "art": "rendite", "schluss": 4.979, "woche_pp": 0.096}],
        "termine": {"kalender": [{"datum": "2026-12-23", "zeit": "14:30", "titel": "US-Konsumausgaben und PCE-Preise"}],
                    "wochenfokus": "Die PCE-Preisdaten am Mittwoch takten die Woche."},
        "schlagzeilen": {"themen": {"Märkte": [m("Dax schließt im Plus"), m("Fed hält still", "CNBC")]}},
        "themen": {"themen": {"Politik Deutschland": [m("Bundestag beschließt Haushalt")],
                              "Lichtblicke": [m("Gute Nachricht", "GNN")]}},
        "kandidaten": [{}, {}],
    }


def _region():
    return [{"titel": "Kieler Tafel bekommt neues Kühlhaus", "link": "https://ndr.de/a", "quelle": "NDR",
             "thema": la.REGION_THEMA, "zeit": "2026-12-18T10:00Z"},
            {"titel": "Unfall auf der B76", "link": "https://ndr.de/b", "quelle": "NDR",
             "thema": la.REGION_THEMA, "zeit": "2026-12-18T09:00Z"},
            {"titel": "Bundesliga-Spielplan", "link": "https://kicker.de/c", "thema": "Holstein Kiel und FC Bayern"}]


def _antwort(saetze, titel="Starke Woche bei roter Ampel", region=(1,)):
    return lambda text: {"titel": titel, "saetze": saetze, "region_lichtblicke": list(region)}


GUT = [{"text": "Der S&P 500 legte 3,3 % zu, die Ampel steht in den USA dennoch auf Rot.", "quellen": [1]},
       {"text": "Die Rendite zehnjähriger US-Anleihen stieg auf 4,98 %.", "quellen": [2]},
       {"text": "Am Mittwoch um 14:30 Uhr kommen die PCE-Preise.", "quellen": [2]},
       {"text": "In Berlin stand der Haushalt im Mittelpunkt.", "quellen": [3]}]


def test_gueltiger_leitartikel_mit_quellen_und_region():
    erg = la.erstelle(_dossier(), _region(), schluessel="x", frage=_antwort(GUT))
    l = erg["leitartikel"]
    assert l and len(l["saetze"]) == 4 and l["titel"].startswith("Starke Woche")
    assert l["saetze"][0]["quellen"][0]["quelle"] == "tagesschau"
    assert l["saetze"][1]["quellen"][0]["quelle"] == "CNBC"
    assert [r["titel"] for r in erg["region_lichtblicke"]] == ["Kieler Tafel bekommt neues Kühlhaus"]


def test_erfundene_zahl_empfehlung_und_fehlende_quelle_fallen_weg():
    schlecht = GUT[:3] + [
        {"text": "Der Nasdaq stieg um 7,8 %.", "quellen": [1]},             # 7,8 steht nirgends
        {"text": "Jetzt Tech-Aktien kaufen, das Kursziel liegt höher.", "quellen": [1]},
        {"text": "Die Lage bleibt angespannt.", "quellen": []},              # ohne Quelle
        {"text": "Erfundene Quelle.", "quellen": [99]}]
    l = la.erstelle(_dossier(), [], schluessel="x", frage=_antwort(schlecht))["leitartikel"]
    assert len(l["saetze"]) == 3 and l["verworfen"] == 4


def test_zu_wenig_uebrig_kein_leitartikel():
    erg = la.erstelle(_dossier(), _region(), schluessel="x",
                      frage=_antwort(GUT[:2] + [{"text": "Prognose: der Dax wird steigen.", "quellen": [1]}]))
    assert erg["leitartikel"] is None
    assert len(erg["region_lichtblicke"]) == 1          # Auswahl bleibt nutzbar


def test_ohne_schluessel_oder_bei_fehler_entfaellt_still(capsys):
    assert la.erstelle(_dossier(), [], schluessel="") == {"leitartikel": None, "region_lichtblicke": []}

    def kaputt(text):
        raise urllib.error.HTTPError("u", 403, "verboten", {}, None)
    assert la.erstelle(_dossier(), [], schluessel="x", frage=kaputt)["leitartikel"] is None
    aus = capsys.readouterr().out
    assert "HTTP 403" in aus and "Dax" not in aus             # Log ohne Inhalte


def test_ueberlastung_wird_wiederholt():
    versuche = []

    def frage(text):
        versuche.append(1)
        if len(versuche) == 1:
            raise urllib.error.HTTPError("u", 503, "ueberlastet", {}, None)
        return {"titel": "T", "saetze": GUT, "region_lichtblicke": []}
    assert la.erstelle(_dossier(), [], schluessel="x", frage=frage, warte=lambda s: None)["leitartikel"]
    assert len(versuche) == 2


def test_eingabe_nur_oeffentlich_und_html_bereinigt():
    d = _dossier()
    d["privat"] = {"depot": ["GEHEIM"]}                         # darf nie in die Eingabe
    q = la.quellen_liste(d)
    text = la.eingabe_text(d, q, la.region_liste(_region()))
    assert "GEHEIM" not in text and "Gute Nachricht" not in text   # Lichtblicke nicht als Quelle
    assert "[1] Dax schließt im Plus" in text and "Bundesliga" not in text
    l = la.erstelle(d, [], schluessel="x", frage=_antwort(
        [dict(s, text=s["text"] + " <script>") for s in GUT]))["leitartikel"]
    assert all("<" not in s["text"] for s in l["saetze"])


def test_zahlenvergleich_toleriert_schreibweisen():
    assert la.zahlen("+3,3 % und 7.301 Punkte") == {"33", "7301"}
    assert la.zahlen("4,98") <= la.zahlen("US-Rendite 10 J.: 4,98 %")


def test_datum_in_worten_ist_erlaubt():
    s = GUT[:2] + [{"text": "Am 23. Dezember um 14:30 Uhr kommen die PCE-Preise.", "quellen": [1]}]
    assert len(la.erstelle(_dossier(), [], schluessel="x", frage=_antwort(s))["leitartikel"]["saetze"]) == 3


def test_rendite_mit_einer_nachkommastelle_ist_erlaubt():
    s = GUT[:2] + [{"text": "Die Rendite stieg um 0,1 Prozentpunkte.", "quellen": [2]}]
    assert len(la.erstelle(_dossier(), [], schluessel="x", frage=_antwort(s))["leitartikel"]["saetze"]) == 3


def test_zeitueberschreitung_wird_einmal_wiederholt(capsys):
    versuche = []

    def frage(text):
        versuche.append(1)
        raise TimeoutError()
    assert la.erstelle(_dossier(), [], schluessel="x", frage=frage, warte=lambda s: None)["leitartikel"] is None
    assert len(versuche) == 2 and "TimeoutError" in capsys.readouterr().out


def test_quelle_null_sind_die_zahlen_der_ausgabe():
    s = [dict(x, quellen=[0]) for x in GUT[:3]]
    l = la.erstelle(_dossier(), [], schluessel="x", frage=_antwort(s))["leitartikel"]
    assert len(l["saetze"]) == 3 and l["saetze"][0]["quellen"] == [la.FAKTEN_QUELLE]
    assert la.FAKTEN_QUELLE["link"].startswith("#")        # interner Sprung, kein fremder Link
