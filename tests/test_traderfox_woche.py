"""TraderFox-Themen: nur belegte Aktien und Zahlen, keine Empfehlung, nie öffentlich."""
import json
import os
import sys
import urllib.error
from datetime import date

import pytest

WURZEL = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(WURZEL, "src"))
pytest.importorskip("pypdf")
import traderfox_woche as TW  # noqa: E402

HEUTE = date(2026, 12, 27)
INDEX = {"ausgaben": {
    "a.pdf": {"datum": "2026-12-20", "magazin": "megatrend", "werte": [
        {"name": "Alpha AG", "ticker": "", "these": "Profitiert vom Netzausbau, Umsatz +12 %."},
        {"name": "Beta Inc", "ticker": "BET", "these": "Liefert Kabel für Stromnetze."}]},
    "alt.pdf": {"datum": "2026-11-01", "magazin": "growth", "werte": [{"name": "Uralt SE", "ticker": "", "these": "Alt."}]},
    "offen.pdf": {"datum": "2026-12-26", "versuche": 1}}}


def thema(**neu):
    return {"titel": "Netzausbau", "kern": "Beide verdienen am Ausbau der Stromnetze.", "nummern": [1, 2], **neu}


def antwort(*themen):
    return lambda text: ({"themen": list(themen)}, {})


def test_fenster_und_belege():
    liste = TW.thesen(INDEX, HEUTE)
    assert [w["name"] for w in liste] == ["Beta Inc", "Alpha AG"]
    gut = TW.pruefe({"themen": [thema()]}, liste)[0]
    assert gut["magazine"] == ["megatrend"] and gut["nennungen"] == 2


@pytest.mark.parametrize("schlecht", [
    {"nummern": [1]}, {"nummern": [1, 99]}, {"kern": "Umsatz wächst um 77 %."},
    {"kern": "Jetzt einsteigen."}, {"titel": ""}])
def test_unbelegtes_faellt_weg(schlecht):
    assert TW.pruefe({"themen": [thema(**schlecht)]}, TW.thesen(INDEX, HEUTE)) == []


def test_nur_bei_neuen_thesen_und_seit_bleibt(tmp_path):
    p = str(tmp_path / "themen.json")
    assert TW.lauf(INDEX, p, antwort(thema()), heute=date(2026, 12, 20))[0] == 1

    def nie(text):
        raise AssertionError("gleiche Thesen dürfen nicht erneut angefragt werden")
    TW.lauf(INDEX, p, nie, heute=date(2026, 12, 20))
    TW.lauf(INDEX, p, antwort(thema()), heute=HEUTE)
    w = json.load(open(p, encoding="utf-8"))["wochen"]
    assert sorted(w) == ["2026-KW51", "2026-KW52"] and w["2026-KW52"]["themen"][0]["seit"] == "2026-KW51"


def test_leere_antwort_und_mail_ausfall_loeschen_nichts(tmp_path):
    p = str(tmp_path / "themen.json")
    mail = [{"fund_art": "mail_betreff", "name": "Alpha AG", "quelle_typ": "mail:jahreshoch", "datum": d}
            for d in ("2026-12-20", "2026-12-24", "2026-11-01")]
    assert TW.lauf(INDEX, p, antwort(thema()), mail, HEUTE) == (1, 1)
    assert json.load(open(p, encoding="utf-8"))["mails"][0] == {
        "name": "Alpha AG", "art": "jahreshoch", "datum": "2026-12-24", "anzahl": 2}
    INDEX2 = json.loads(json.dumps(INDEX))
    INDEX2["ausgaben"]["a.pdf"]["werte"][0]["these"] = "Neu."
    assert TW.lauf(INDEX2, p, antwort(), None, HEUTE) == (1, 1)


def http_fehler(code):
    def frage(text):
        raise urllib.error.HTTPError("https://x", code, "geheimer Text", {}, None)
    return frage


def test_ueberlastung_sichert_mails_und_fragt_spaeter_erneut(tmp_path, capsys):
    p = str(tmp_path / "themen.json")
    mail = [{"fund_art": "mail_betreff", "name": "Alpha AG", "quelle_typ": "mail:jahreshoch", "datum": "2026-12-24"}]
    TW.lauf(INDEX, p, antwort(thema()), heute=HEUTE)
    neu = json.loads(json.dumps(INDEX))
    neu["ausgaben"]["a.pdf"]["werte"][0]["these"] = "Neu."
    assert TW.lauf(neu, p, http_fehler(503), mail, HEUTE) == (1, 1)
    assert "HTTP 503" in capsys.readouterr().out
    TW.lauf(neu, p, antwort(thema(titel="Stromnetze")), heute=HEUTE)
    woche = json.load(open(p, encoding="utf-8"))["wochen"]["2026-KW52"]
    assert [t["titel"] for t in woche["themen"]] == ["Stromnetze"]


def test_echter_fehler_bleibt_rot(tmp_path):
    p = tmp_path / "themen.json"
    with pytest.raises(urllib.error.HTTPError) as e:
        TW.lauf(INDEX, str(p), http_fehler(403), [], HEUTE)
    assert not p.exists() and TW.fehlertext(e.value) == "HTTP 403"


def test_kaputter_stand_bricht_ab(tmp_path):
    p = tmp_path / "themen.json"
    p.write_text("{kaputt")
    with pytest.raises(ValueError):
        TW.lauf(INDEX, str(p), antwort(thema()), heute=HEUTE)
    assert p.read_text() == "{kaputt"


def test_ablage_nur_privat():
    ablauf = open(os.path.join(WURZEL, ".github", "workflows", "magazin-ki.yml"), encoding="utf-8").read()
    assert "r2:signalhub-magazine/magazin-ki/themen.json" in ablauf
    assert "upload-artifact" not in ablauf and "r2:signalhub-magazine/_deploy" not in ablauf
