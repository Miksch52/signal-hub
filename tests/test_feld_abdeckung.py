"""Feld-Waechter (seit 2026-12-12): Fuellquoten aus signals.json-Treffern."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import feld_abdeckung as fa  # noqa: E402


def voll(markt="USA"):
    return {"markt": markt, "rs_rating": 90, "trend_template": {"erfuellt": 8}, "sektor": "Tech",
            "earnings": {"status": "termin"}, "code33": {"anzahl_erfuellt": 2},
            "canslim": {"bekannt": 6}, "gewinn_trend": {"richtung": "steigt"}, "drei_daumen": {"hoch": 0},
            "faktoren": {"volumen_bestaetigung": {"detail": "Vol 5T/50T 1.4x"},
                         "smart_money": {"detail": "U/D-Vol 1.3 (50T)"},
                         "fundamental": {"detail": "EPS 30% / Umsatz 20% (Quartal, YoY)"},
                         "institutional_trend": {"detail": "2 Quartal(e) in Folge steigend"},
                         "code33": {"detail": "nur Anzeige (2/3)"}}}


def leer(markt="USA"):
    return {"markt": markt, "faktoren": {
        "fundamental": {"detail": "keine Fundamentaldaten (leichter Malus)"},
        "institutional_trend": {"detail": "nicht in 13F gemeldet"},
        "code33": {"detail": "keine Quartalsreihe verfügbar (neutral gewertet, kein Malus)"}}}


def test_alles_gefuellt_meldet_nichts():
    r = fa.messen([voll(), voll("Europa")])
    assert r["unter"] == [] and r["quoten"]["code33"] == 100.0 and r["n"] == 2


def test_totes_feld_wird_gemeldet():
    # Lage bis 12.12.2026: Code 33 bei allen Werten leer
    t = [voll() for _ in range(9)]
    for e in t:
        e.pop("code33")
        e["faktoren"]["code33"]["detail"] = "keine Quartalsreihe verfügbar"
    r = fa.messen(t)
    assert [u["feld"] for u in r["unter"]] == ["code33"] and r["quoten"]["code33"] == 0.0


def test_institutionen_nur_us_basis():
    r = fa.messen([voll(), leer("Europa")])
    assert r["quoten"]["institutionen_us"] == 100.0


def test_leere_liste():
    assert fa.messen([]) == {"n": 0, "quoten": {}, "unter": []}


def test_leere_werte_fallen_unter_mindest():
    felder = {u["feld"] for u in fa.messen([leer()])["unter"]}
    assert {"rs", "fundamental", "institutionen_us", "code33", "canslim"} <= felder
