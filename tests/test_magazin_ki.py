"""Magazin-Kurzfassungen: Fundstellen-Prüfung, Fortschreiben, keine öffentliche Ablage."""
import json
import os
import sys
import urllib.error
from datetime import date

import pytest

WURZEL = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(WURZEL, "src"))
pytest.importorskip("pypdf")
import magazin_ki as KI  # noqa: E402

SEITEN = {3: "Die Muster AG (WKN A1B2C3) bleibt stark. Kauf über 1.234,50 Euro."}


def eintrag(**neu):
    return {"name": "Muster AG", "seite": 3, "haltung": "positiv", "these": "Stark.", **neu}


def test_nur_auf_der_seite_belegte_werte():
    roh = {"werte": [eintrag(), eintrag(name="Erfunden SE"), eintrag(seite=4)]}
    assert [w["name"] for w in KI.pruefe(roh, SEITEN)] == ["Muster AG"]


def test_erfundene_marke_faellt_weg():
    gut = KI.pruefe({"werte": [eintrag(marke="Kauf über 1.234,50 Euro")]}, SEITEN)
    schlecht = KI.pruefe({"werte": [eintrag(marke="Stop 999 Euro")]}, SEITEN)
    assert gut[0]["marke"] and schlecht[0]["marke"] == ""


def test_text_wird_entschaerft_und_gekuerzt():
    w = KI.pruefe({"werte": [eintrag(these="<img src=x>" + "a" * 999, haltung="wow")]}, SEITEN)[0]
    assert "<" not in w["these"] and len(w["these"]) <= 320 and w["haltung"] == "neutral"


def lauf(tmp_path, frage):
    return KI.lauf(str(tmp_path), str(tmp_path / "index.json"), frage,
                   heute=date(2026, 12, 19), seiten=lambda p: SEITEN)


def test_jede_ausgabe_nur_einmal(tmp_path):
    (tmp_path / "aktien-magazin-2026-12-14.pdf").write_bytes(b"x")
    (tmp_path / "aktien-magazin-2026-01-05.pdf").write_bytes(b"x")   # außerhalb des Fensters
    frage = lambda t: ({"werte": [eintrag()]}, {})
    assert lauf(tmp_path, frage) == (1, 0, 0)
    assert lauf(tmp_path, frage) == (0, 0, 0)


def test_zugangsfehler_verbraucht_keinen_versuch(tmp_path):
    (tmp_path / "aktien-magazin-2026-12-14.pdf").write_bytes(b"x")

    def gesperrt(t):
        raise urllib.error.HTTPError("u", 429, "voll", {}, None)

    assert lauf(tmp_path, gesperrt) == (0, 1, 0)
    assert json.loads((tmp_path / "index.json").read_text())["ausgaben"] == {}


def test_kaputter_stand_wird_nie_ueberschrieben(tmp_path):
    (tmp_path / "index.json").write_text("{kaputt")
    with pytest.raises(ValueError):
        lauf(tmp_path, lambda t: ({}, {}))
    assert (tmp_path / "index.json").read_text() == "{kaputt"


def test_ergebnis_bleibt_privat():
    with open(os.path.join(WURZEL, ".github/workflows/magazin-ki.yml"), encoding="utf-8") as f:
        text = f.read()
    assert "upload-artifact" not in text and "_deploy/" not in text.split("\non:")[1]
    with open(os.path.join(WURZEL, ".github/workflows/pipeline.yml"), encoding="utf-8") as f:
        assert '--exclude "magazin-ki/**"' in f.read()


def test_ueberlastung_wird_wiederholt():
    pausen, rufe = [], []

    def frage(t):
        rufe.append(t)
        if len(rufe) < 3:
            raise urllib.error.HTTPError("u", 503, "voll", {}, None)
        return "ok"

    assert KI.mit_wiederholung(frage, "x", warte=pausen.append) == "ok"
    assert pausen == [20, 60]


def test_kontingent_wird_nicht_wiederholt():
    def frage(t):
        raise urllib.error.HTTPError("u", 429, "leer", {}, None)

    with pytest.raises(urllib.error.HTTPError):
        KI.mit_wiederholung(frage, "x", warte=pytest.fail)


def test_gedruckte_seitenzahl_wird_auf_die_pdf_seite_abgebildet():
    seiten = {5: "8\nDie Muster AG wächst.", 9: "16\nAnderes Thema."}
    w = KI.pruefe({"werte": [eintrag(seite=8)]}, seiten)
    assert [x["seite"] for x in w] == [5]
    assert KI.pruefe({"werte": [eintrag(seite=16)]}, seiten) == []


def test_fehlerlog_nennt_nur_das_kontingent():
    import io
    koerper = b'{"error":{"message":"geheim","details":[{"violations":[{"quotaId":"RequestsPerDay-FreeTier"}]}]}}'
    e = urllib.error.HTTPError("u", 429, "voll", {}, io.BytesIO(koerper))
    assert KI.kontingent(e) == "RequestsPerDay-FreeTier"


def test_zeitueberschreitung_wird_wiederholt():
    rufe = []

    def frage(t):
        rufe.append(t)
        if len(rufe) < 2:
            raise TimeoutError("timed out")
        return "ok"

    assert KI.mit_wiederholung(frage, "x", warte=lambda s: None) == "ok"
    assert KI.voruebergehend(urllib.error.URLError(TimeoutError()))
    assert not KI.voruebergehend(ValueError("kaputt"))


def test_anhaltende_ueberlastung_verbraucht_keinen_versuch(tmp_path):
    (tmp_path / "aktien-magazin-2026-12-14.pdf").write_bytes(b"x")
    (tmp_path / "aktien-magazin-2026-12-15.pdf").write_bytes(b"x")
    rufe = []

    def ueberlastet(t):
        rufe.append(t)
        raise TimeoutError("timed out")

    erg = KI.lauf(str(tmp_path), str(tmp_path / "index.json"), ueberlastet,
                  heute=date(2026, 12, 19), seiten=lambda p: SEITEN, warte=lambda s: None)
    assert erg == (0, 0, 1)
    assert len(rufe) == len(KI.WARTEN_UEBERLASTET) + 1     # zweite Ausgabe nicht angefragt
    assert json.loads((tmp_path / "index.json").read_text())["ausgaben"] == {}


def test_lesefehler_zaehlt_weiter_als_versuch(tmp_path):
    (tmp_path / "aktien-magazin-2026-12-14.pdf").write_bytes(b"x")

    def kaputt(t):
        raise ValueError("kein JSON")

    assert lauf(tmp_path, kaputt) == (0, 1, 0)
    a = json.loads((tmp_path / "index.json").read_text())["ausgaben"]
    assert a["aktien-magazin-2026-12-14.pdf"]["versuche"] == 1
