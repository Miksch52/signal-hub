#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Signalgeber "Momentum oder Value" (seit 2026-12-26) - reine Anzeige.

Frage: Welche Aktiengattung wird gerade erfolgreicher gespielt? Verglichen
werden je Markt zwei ETFs desselben Anbieters (iShares/MSCI): Momentum gegen
Value (guenstig bewertet). Kein Score, kein Filter, kein Push, kein Einfluss
auf die Marktampel.

SCHIEDSRICHTER (Prospect Theory, Tversky/Kahneman 1992):
  Referenzpunkt  = geschaetzter Einstand der Halter: volumengewichteter
                   Durchschnittskurs von 252 Handelstagen, Halbwertszeit 126 Tage
                   (Grundgedanke von Grinblatt/Han 2005, vereinfacht)
  x              = Buchgewinn oder -verlust in % zum Einstand
  gefuehlt v(x)  = x^0,88 im Gewinn, -2,25 * |x|^0,88 im Verlust
  Urteil         = v(Momentum) - v(Value): > 3 Momentum, < -3 Value, sonst offen
Die Schwelle 3 ist gesetzt, nicht aus Daten optimiert.

Wochenurteil = letzter Schluss einer ABGESCHLOSSENEN Woche (das eigentliche
Signal). Der Tagesstand ist nur die Fruehwarnung.

FORWARD-TEST (HAUPTVERGLEICH, vor dem Start festgeschrieben, nicht aendern):
Laeuft die genannte Gattung in den vier Wochen NACH dem Urteil besser als die
andere? Bewertet wird jede vierte Woche (ueberlappungsfrei), USA und Europa
eines Termins zusammen als eine Beobachtung. Vor dem Urteilstag nur Fallzahlen.
Die Rueckrechnung (USA ab 2017, Europa ab 2018) zeigte KEINEN Vorhersagewert;
die Seite sagt das auch.

  python3 src/signalgeber.py              # data/signalgeber.json schreiben
  python3 src/signalgeber.py --log        # abgeschlossene Wochen ins Logbuch
  python3 src/signalgeber.py --evaluate   # gereifte Wochen ins Archiv, ggf. Urteil

Test: tests/test_signalgeber.py
"""

import json
import math
import os
import sys
from datetime import date, datetime, timedelta, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
if HIER not in sys.path:
    sys.path.insert(0, HIER)
import index_vergleich  # noqa: E402
import kursspeicher  # noqa: E402
import pfade  # noqa: E402

AUSGABE = os.path.join(pfade.DATA, "signalgeber.json")

ALPHA = 0.88
LAMBDA = 2.25
SCHWELLE = 3.0
FENSTER = 252
HALBWERT = 126
ZEITRAEUME = {"1W": 5, "1M": 21, "3M": 63, "6M": 126}
TAGE_ANZEIGE = 126
WOCHEN_ANZEIGE = 52

# schluss = ab wann (UTC) der Tagesbar fertig ist, wie wochen_dossier.SCHLUSS_UTC
MAERKTE = {
    "us": {"name": "USA", "momentum": "MTUM", "value": "VLUE", "schluss": (21, 30)},
    "eu": {"name": "Europa", "momentum": "IEFM.L", "value": "IEFV.L", "schluss": (16, 45)},
}

# --- Forward-Test: vorab festgelegt, nicht nachtraeglich aendern -------------
HAUPTVERGLEICH = {
    "frage": "genannte Gattung gegen die andere", "horizont_wochen": 4,
    "erste_woche": "2026-12-21", "termine": 26, "urteil_am": "2029-01-08", "varianten": 1,
}
MIN_TERMINE = 12              # Termine mit klarem Urteil, sonst kein Ergebnis
LOGBUCH_TAGE = 120
T_KRITISCH = {11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101,
              19: 2.093, 20: 2.086, 21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060}   # zweiseitig 5 %


# ---------------------------------------------------------------------------
# Rechenkern (reine Funktionen)
# ---------------------------------------------------------------------------
def gefuehlt(x):
    return x ** ALPHA if x >= 0 else -LAMBDA * (-x) ** ALPHA


def einstand(kurse, volumen, i):
    """Geschaetzter Durchschnittseinstand am Bar i. None ohne Volumen."""
    summe = gewicht = 0.0
    for j in range(i - FENSTER + 1, i + 1):
        g = (volumen[j] or 0) * 0.5 ** ((i - j) / HALBWERT)
        summe += g * kurse[j]
        gewicht += g
    return summe / gewicht if gewicht else None


def urteil(abstand):
    return "momentum" if abstand > SCHWELLE else "value" if abstand < -SCHWELLE else "offen"


def montag(tag):
    d = date.fromisoformat(tag)
    return (d - timedelta(days=d.weekday())).isoformat()


def fertige_bars(reihe, schluss, jetzt):
    """{Tag: (bereinigter Kurs, Volumen)} ohne den laufenden Handelstag."""
    grenze = jetzt.date().isoformat()
    fertig = (jetzt.hour, jetzt.minute) >= schluss
    return {d: (a, v or 0) for d, a, v in zip(reihe["d"], reihe["a"], reihe["v"])
            if a and (d < grenze or (d == grenze and fertig))}


def tageswerte(mom, val):
    """Je gemeinsamem Handelstag ab dem ersten vollen Fenster ein Eintrag."""
    tage = sorted(set(mom) & set(val))
    m, w = [mom[t][0] for t in tage], [val[t][0] for t in tage]
    mv, wv = [mom[t][1] for t in tage], [val[t][1] for t in tage]
    aus = []
    for i in range(FENSTER - 1, len(tage)):
        em, ew = einstand(m, mv, i), einstand(w, wv, i)
        if em is None or ew is None:
            continue
        xm, xw = 100 * (m[i] / em - 1), 100 * (w[i] / ew - 1)
        a = gefuehlt(xm) - gefuehlt(xw)
        aus.append({"t": tage[i], "m": round(xm, 2), "v": round(xw, 2), "a": round(a, 2), "u": urteil(a)})
    return aus, {k: {"momentum": _rendite(m, n), "value": _rendite(w, n)} for k, n in ZEITRAEUME.items()}


def _rendite(k, n):
    return round(100 * (k[-1] / k[-1 - n] - 1), 2) if len(k) > n else None


def wochenwerte(tage, jetzt, schluss):
    """Letzter Tag jeder abgeschlossenen Woche. Die laufende Woche zaehlt erst,
    wenn der Freitag nach Boersenschluss vorbei ist (auch in Feiertagswochen)."""
    letzte = {}
    for e in tage:
        letzte[montag(e["t"])] = e
    aus = []
    for mo, e in sorted(letzte.items()):
        fr = date.fromisoformat(mo) + timedelta(days=4)
        if jetzt >= datetime(fr.year, fr.month, fr.day, *schluss, tzinfo=timezone.utc):
            aus.append(dict(e, w=mo))
    return aus


def seit(reihe):
    """(Datum des ersten Eintrags mit dem heutigen Urteil, True wenn der Beginn
    vor der Reihe liegen koennte)."""
    i = len(reihe) - 1
    while i > 0 and reihe[i - 1]["u"] == reihe[-1]["u"]:
        i -= 1
    return reihe[i]["t"], i == 0


def wechsel(wochen, anzahl=6):
    paare = [{"t": b["t"], "von": a["u"], "zu": b["u"]} for a, b in zip(wochen, wochen[1:]) if a["u"] != b["u"]]
    return paare[-anzahl:][::-1]


def baue_markt(cfg, reihe_m, reihe_v, jetzt):
    mom, val = (fertige_bars(r, cfg["schluss"], jetzt) for r in (reihe_m, reihe_v))
    tage, vorsprung = tageswerte(mom, val)
    wochen = wochenwerte(tage, jetzt, cfg["schluss"])
    if not wochen:
        return None
    ab, mindestens = seit(wochen)
    return {"name": cfg["name"], "etf": {"momentum": cfg["momentum"], "value": cfg["value"]},
            "stand": tage[-1]["t"], "woche": dict(wochen[-1], seit=ab, seit_mindestens=mindestens),
            "tag": tage[-1], "rendite": vorsprung, "wechsel": wechsel(wochen),
            "tage": tage[-TAGE_ANZEIGE:], "wochen": wochen[-WOCHEN_ANZEIGE:]}


def hole_reihen(abruf=None):
    """{Symbol: Reihe} oder None, sobald eine der vier Reihen fehlt oder zu kurz ist."""
    aus = {}
    for cfg in MAERKTE.values():
        for s in (cfg["momentum"], cfg["value"]):
            r = kursspeicher.hole(s, "5y", abruf)
            if not r or len(r["d"]) < FENSTER + ZEITRAEUME["6M"]:
                print(f"::warning::Signalgeber: Kursreihe {s} fehlt oder ist zu kurz - alter Stand bleibt.")
                return None
            aus[s] = r
    return aus


def baue(reihen, jetzt):
    maerkte = {k: baue_markt(c, reihen[c["momentum"]], reihen[c["value"]], jetzt) for k, c in MAERKTE.items()}
    if not all(maerkte.values()):
        return None
    return {"erstellt": jetzt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "regeln": {"alpha": ALPHA, "lambda": LAMBDA, "schwelle": SCHWELLE, "fenster": FENSTER, "halbwert": HALBWERT},
            "test": dict(HAUPTVERGLEICH, reif=0, urteil=None), "maerkte": maerkte}


# ---------------------------------------------------------------------------
# Logbuch und Forward-Test
# ---------------------------------------------------------------------------
def _lade(pfad, typ):
    """Fehlende Datei -> leer; eine vorhandene, aber kaputte bricht ab, statt
    still bei null anzufangen."""
    if not os.path.exists(pfad):
        return typ()
    with open(pfad, encoding="utf-8") as f:
        d = json.load(f)
    if not isinstance(d, typ):
        raise ValueError(f"{pfad}: unerwarteter Aufbau")
    return d


def _schreibe(pfad, d):
    pfade.schreibe_json_atomar(pfad, d, ensure_ascii=False, separators=(",", ":"))


def ergaenze(logbuch, ausgabe, heute):
    """Haengt abgeschlossene Wochen ab Teststart an (je Markt und Handelstag
    einmal, der erste Eintrag gilt) und kappt nach Alter."""
    bekannt = {index_vergleich.logbuch_schluessel(e, "markt") for e in logbuch}
    grenze = (date.fromisoformat(heute) - timedelta(days=LOGBUCH_TAGE)).isoformat()
    for d in ausgabe["maerkte"].values():
        for w in d["wochen"]:
            e = {"handelstag": w["t"], "datum": heute, "markt": d["name"], "woche": w["w"],
                 "urteil": w["u"], "abstand": w["a"], "momentum": w["m"], "value": w["v"]}
            k = index_vergleich.logbuch_schluessel(e, "markt")
            if w["w"] >= HAUPTVERGLEICH["erste_woche"] and k not in bekannt:
                bekannt.add(k)
                logbuch.append(e)
    return sorted((e for e in logbuch if e["handelstag"] >= grenze), key=lambda e: (e["handelstag"], e["markt"]))


def reife(archiv, logbuch, reihen, jetzt):
    """Legt jede Woche einmalig ab, sobald vier weitere Wochen abgeschlossen
    sind: Rendite Momentum minus Value von Wochenschluss zu Wochenschluss."""
    namen = {c["name"]: c for c in MAERKTE.values()}
    kurse = {}
    for name, c in namen.items():
        mom, val = (fertige_bars(reihen[c[g]], c["schluss"], jetzt) for g in ("momentum", "value"))
        kurse[name] = {t: (mom[t][0], val[t][0]) for t in sorted(set(mom) & set(val))}
    for e in logbuch:
        key, c = f"{e['woche']}|{e['markt']}", namen[e["markt"]]
        ziel = date.fromisoformat(e["woche"]) + timedelta(days=7 * HAUPTVERGLEICH["horizont_wochen"] + 4)
        if key in archiv or jetzt < datetime(ziel.year, ziel.month, ziel.day, *c["schluss"], tzinfo=timezone.utc):
            continue
        reihe = kurse[e["markt"]]
        ende = [t for t in reihe if t <= ziel.isoformat()]
        if e["handelstag"] not in reihe or not ende or montag(ende[-1]) != montag(ziel.isoformat()):
            continue                                    # Kurs fehlt noch - naechster Lauf
        (m0, v0), (m1, v1) = reihe[e["handelstag"]], reihe[ende[-1]]
        diff = 100 * (m1 / m0 - v1 / v0)
        archiv[key] = {"woche": e["woche"], "markt": e["markt"], "urteil": e["urteil"], "bis": ende[-1],
                       "momentum_minus_value": round(diff, 3),
                       "vorsprung": None if e["urteil"] == "offen" else round(diff if e["urteil"] == "momentum" else -diff, 3)}
    return archiv


def ist_termin(woche):
    n = (date.fromisoformat(woche) - date.fromisoformat(HAUPTVERGLEICH["erste_woche"])).days // 7
    return n % HAUPTVERGLEICH["horizont_wochen"] == 0 and 0 <= n // HAUPTVERGLEICH["horizont_wochen"] < HAUPTVERGLEICH["termine"]


def werte_aus(faelle):
    """Ein Wert je Termin (Mittel der Maerkte mit klarem Urteil), dann t-Test."""
    termine = {}
    for f in faelle:
        if ist_termin(f["woche"]) and f["vorsprung"] is not None:
            termine.setdefault(f["woche"], []).append(f["vorsprung"])
    x = [sum(v) / len(v) for _, v in sorted(termine.items())]
    n = len(x)
    erg = {"termine": n, "vorsprung_pp": round(sum(x) / n, 2) if n else None, "t": None, "belegt": False}
    if n < MIN_TERMINE:
        return dict(erg, grund=f"nur {n} Termine mit klarem Urteil (mindestens {MIN_TERMINE})")
    mu = sum(x) / n
    se = math.sqrt(sum((a - mu) ** 2 for a in x) / (n - 1) / n)
    t = mu / se if se else 0.0
    frueh, spaet = sum(x[:n // 2]) / (n // 2), sum(x[n // 2:]) / (n - n // 2)
    ok = t > T_KRITISCH[n - 1]
    return dict(erg, t=round(t, 2), schwelle_t=T_KRITISCH[n - 1], haelften_pp=[round(frueh, 2), round(spaet, 2)],
                belegt=bool(ok and frueh > 0 and spaet > 0),
                grund="t unter der Schwelle" if not ok else
                "t über der Schwelle, beide Zeithälften positiv" if frueh > 0 and spaet > 0 else
                "Vorsprung nicht in beiden Zeithälften")


def log_heute(jetzt):
    aus = _lade(AUSGABE, dict)
    if not aus:
        print("Signalgeber: keine Ausgabe dieses Laufs - nichts geloggt.")
        return
    lb = _lade(pfade.SIGNALGEBER_LOGBUCH, list)
    vorher = len(lb)
    lb = ergaenze(lb, aus, jetzt.date().isoformat())
    _schreibe(pfade.SIGNALGEBER_LOGBUCH, lb)
    print(f"Signalgeber: Logbuch {vorher} -> {len(lb)} Einträge (je Markt und Woche).")


def evaluate(jetzt, abruf=None):
    archiv = _lade(pfade.SIGNALGEBER_ARCHIV, dict)
    logbuch = _lade(pfade.SIGNALGEBER_LOGBUCH, list)
    heute = jetzt.date().isoformat()
    faellig = [e for e in logbuch if f"{e['woche']}|{e['markt']}" not in archiv
               and (jetzt.date() - date.fromisoformat(e["woche"])).days >= 7 * HAUPTVERGLEICH["horizont_wochen"] + 4]
    if faellig:
        reihen = hole_reihen(abruf)
        if reihen:
            reife(archiv, logbuch, reihen, jetzt)
    faelle = [v for k, v in archiv.items() if k != "_urteil"]
    if heute >= HAUPTVERGLEICH["urteil_am"] and "_urteil" not in archiv:
        archiv["_urteil"] = dict(werte_aus(faelle), datum=heute)
    _schreibe(pfade.SIGNALGEBER_ARCHIV, archiv)
    reif = len({f["woche"] for f in faelle if ist_termin(f["woche"])})
    aus = _lade(AUSGABE, dict)
    if aus:
        aus["test"].update(reif=reif, urteil=archiv.get("_urteil"))
        _schreibe(AUSGABE, aus)
    print(f"Signalgeber: {reif} von {HAUPTVERGLEICH['termine']} Terminen gereift; "
          + (f"Urteil: {archiv['_urteil']['grund']}." if "_urteil" in archiv
             else f"Urteil frühestens am {HAUPTVERGLEICH['urteil_am']}."))


def main(jetzt, abruf=None):
    reihen = hole_reihen(abruf)
    d = baue(reihen, jetzt) if reihen else None
    if not d:
        return
    _schreibe(AUSGABE, d)
    print("Signalgeber: " + ", ".join(
        f"{m['name']} Woche {m['woche']['u']} (seit {m['woche']['seit']}), Tag {m['tag']['u']}" for m in d["maerkte"].values()))


if __name__ == "__main__":
    JETZT = datetime.now(timezone.utc)
    if "--log" in sys.argv:
        log_heute(JETZT)
    elif "--evaluate" in sys.argv:
        evaluate(JETZT)
    else:
        main(JETZT)
