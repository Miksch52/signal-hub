"""Feld-Waechter (seit 2026-12-12): Fuellquote wichtiger Felder je Scorer-Lauf.

Anlass: Yahoo lieferte die Quartalsreihen fuer Code 33 wochenlang leer, ohne dass
es auffiel - die Datei war frisch, nur das Feld darin tot. scorer.py schreibt das
Ergebnis von messen() als signals.json["feld_abdeckung"]; agenten/system_waechter.py
(privat, taeglich) meldet jedes Feld in "unter" per Push. Die Mindestwerte stehen
nur hier (eine Quelle), mit Abstand unter den Werten vom 12.12.2026.
"""

# Feld: (Anzeigename, Mindest-Fuellquote in %)
MINDEST = {
    "rs": ("RS-Rating", 95),
    "trend_template": ("Trend Template", 95),
    "volumen": ("Volumen", 95),
    "smart_money": ("Auf-/Ab-Volumen", 90),
    "fundamental": ("Fundamentaldaten", 25),
    "institutionen_us": ("Institutionen (USA, 13F)", 50),
    "code33": ("Code 33", 15),
    "gewinn_trend": ("Gewinnschätzungen", 25),
    "drei_daumen": ("Drei-Daumen-Regel", 95),
    "earnings": ("Zahlentermine", 80),
    "sektor": ("Sektor", 50),
    "canslim": ("CAN SLIM (mind. 4 Buchstaben bekannt)", 90),
}


def _detail(e, faktor):
    return str(((e.get("faktoren") or {}).get(faktor) or {}).get("detail") or "")


PRUEFUNG = {
    "rs": lambda e: isinstance(e.get("rs_rating"), (int, float)),
    "trend_template": lambda e: isinstance((e.get("trend_template") or {}).get("erfuellt"), int),
    "volumen": lambda e: _detail(e, "volumen_bestaetigung").startswith("Vol"),
    "smart_money": lambda e: "U/D" in _detail(e, "smart_money"),
    "fundamental": lambda e: bool(_detail(e, "fundamental")) and not _detail(e, "fundamental").startswith("keine"),
    "institutionen_us": lambda e: bool(_detail(e, "institutional_trend")) and not _detail(e, "institutional_trend").startswith("nicht"),
    "code33": lambda e: bool(e.get("code33")) or _detail(e, "code33").startswith("nur Anzeige"),
    "gewinn_trend": lambda e: bool(e.get("gewinn_trend")),
    "drei_daumen": lambda e: isinstance((e.get("drei_daumen") or {}).get("hoch"), int),
    "earnings": lambda e: (e.get("earnings") or {}).get("status") in ("termin", "kein_termin"),
    "sektor": lambda e: bool(e.get("sektor")),
    "canslim": lambda e: ((e.get("canslim") or {}).get("bekannt") or 0) >= 4,
}


def messen(treffer, mindest=MINDEST):
    """-> {"n", "quoten": {feld: %}, "unter": [{feld, name, quote, minimum}]}.

    institutionen_us zaehlt nur US-Werte (13F gibt es nur dort). Ohne Treffer
    wird nichts gemeldet - ein leerer Lauf ist Sache der uebrigen Waechter.
    """
    treffer = treffer or []
    quoten, unter = {}, []
    for feld, (name, minimum) in mindest.items():
        basis = [e for e in treffer if e.get("markt") == "USA"] if feld == "institutionen_us" else treffer
        if not basis:
            continue
        q = round(100 * sum(1 for e in basis if PRUEFUNG[feld](e)) / len(basis), 1)
        quoten[feld] = q
        if q < minimum:
            unter.append({"feld": feld, "name": name, "quote": q, "minimum": minimum})
    return {"n": len(treffer), "quoten": quoten, "unter": unter}
