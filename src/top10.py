#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Top-10-Rangliste (Paket C, seit 2026-12-12) - reine Anzeige.

Beantwortet: "Welche zehn Werte erfuellen heute die Minervini-Pflichtpunkte und
stehen am aussichtsreichsten an einem Pivot?" Keine neue Gewichtung: die
Reihenfolge ist der vorhandene Signal-Hub-Score, die Auswahl nur harte
Minervini-Punkte. Kein Kaufsignal, kein Filter fuer andere Engines; die harte
Schnittmenge bleibt top_setups.py (Price-Action-Hub).

Pflichtpunkte (alle muessen erfuellt sein):
  * Trend-Template 8/8
  * RS-Rating >= 80
  * Pivot-Setup der Pivot-Engine: ARMED hoechstens 8 % unter dem Pivot,
    BREAKOUT hoechstens 5 % ueber dem Pivot (sonst verpasst)
  * Stop hoechstens 10 % unter dem Einstieg (Minervini: 8-10 %)
Reihenfolge: Score OHNE Ampel-Daempfung absteigend, bei Gleichstand mehr
CAN-SLIM-Punkte, dann hoehere Pivot-Qualitaet.

Ampel-unabhaengig (seit 2026-12-22, Nutzerwunsch): der Scorer multipliziert den
Score bei gelber/roter Marktampel (scorer.py::f_marktampel_dynamik, rot 0,8).
Damit verschwand bei roter US-Ampel jeder US-Wert aus der Liste, obwohl er alle
Pflichtpunkte erfuellt. Fuer die Anzeige wird dieser Faktor herausgerechnet
(score_ohne_ampel); die Ampel bleibt als Warnung am Wert. "weitere" enthaelt die
Werte, die nur in der Top 10 ihres eigenen Marktes stehen (Umschalter USA/Europa).
NUR Anzeige: Score, Push, Top-Setups und log_felder() rechnen unveraendert mit
der Daempfung, der laufende Forward-Test behaelt seine Rangfolge.
Warnungen (kein Ausschluss): Quartalszahlen in <= 10 Tagen, Marktampel nicht
gruen (Kaufpause), Stop ueber 8 % ab Kurs oder ab Einstieg, Stop unter 2 % ab
Einstieg (sehr eng), Kurs unter 1 % ueber dem Stop (beide seit 2026-12-22) (kein Depothinweis: die Datei ist oeffentlich).

Anzeigefelder seit 2026-12-13: sektor_de/branche_de (aus pivot.json), kennzahlen
(Pflichtpunkte + Code 33 mit ok True/False/None), canslim.buchstaben und
ausloeser (was den Einstieg ausloest). Alles nur Darstellung vorhandener Werte,
Auswahl und Reihenfolge bleiben unveraendert. News kommen nicht von hier,
sondern aus Price-Action-Hub/src/katalysator.py (top_setups_katalysator.js).

Forward-Test (seit 2026-12-12): log_felder() liefert je Pivot-Wert die Felder,
die pivot_backtest.py --log mitschreibt; ausgewertet in pivot_backtest.evaluate
(Kohorten TOP10_*). Design mit dem statistik-skeptiker abgestimmt, siehe dort.

Ergebnis: data/top10.json (+ .js fuer file://). Test: tests/test_top10.py
"""

import json
import os
import sys
from datetime import datetime, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
if HIER not in sys.path:
    sys.path.insert(0, HIER)
import pfade  # noqa: E402
import pivot  # noqa: E402

TOP10_JSON = os.path.join(pfade.DATA, "top10.json")
TOP10_JS = os.path.join(pfade.DATA, "top10.js")
ANZAHL = 10
MIN_TT = 8
MIN_RS = 80
MAX_UNTER_PIVOT = 8.0      # ARMED: dist_pct = % unter dem Pivot
MAX_UEBER_PIVOT = 5.0      # BREAKOUT: dist_pct = % ueber dem Pivot
MAX_STOP = 10.0
WARN_STOP = 8.0
WARN_STOP_ENG = 2.0        # darunter ist das CRV nur rechnerisch hoch (Anzeige, keine belegte Schwelle)
WARN_KURS_AM_STOP = 1.0    # Kurs weniger als 1 % ueber dem Stop: Setup kurz vor dem Bruch (Anzeige)
WARN_EARNINGS_TAGE = 10


def _z(x, n=1):
    return f"{x:.{n}f}".replace(".", ",")


def _lade(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def score_ohne_ampel(sig):
    """Score vor der Marktampel-Daempfung (scorer.py::f_marktampel_dynamik)."""
    s, f = sig.get("score"), (sig.get("marktampel") or {}).get("faktor")
    if not isinstance(s, (int, float)) or not isinstance(f, (int, float)) or not 0 < f < 1:
        return s
    return round(s / f, 1)


def abstand_zum_pivot(pv):
    """Abstand in % mit Vorzeichen: negativ = unter dem Pivot, positiv = darueber."""
    d = pv.get("dist_pct")
    if not isinstance(d, (int, float)):
        return None
    ab = -d if pv.get("pivot_status") == "ARMED" else d
    return ab + 0.0          # -0.0 vermeiden


def stop_ab_einstieg(pv):
    """Stop-Abstand in % ab dem Pivot, nur bei ARMED (seit 2026-12-13).

    stop_pct der Pivot-Engine misst ab dem aktuellen Kurs. Wer bei ARMED erst den
    Ausbruch kauft, steigt am Pivot ein und hat den groesseren Abstand (so rechnet
    auch das CRV). Bei BREAKOUT ist der aktuelle Kurs der Einstieg -> None.
    Reine Anzeige: pruefe() und log_felder() bleiben bei stop_pct.
    """
    p, s = pv.get("pivot"), pv.get("stop")
    if pv.get("pivot_status") != "ARMED" or not all(isinstance(x, (int, float)) for x in (p, s)) or not 0 < s < p:
        return None
    return round((p - s) / p * 100, 1)


def pruefe(sig, pv):
    """Liste der verfehlten Pflichtpunkte (leer = bestanden)."""
    fehlt = []
    tt = (sig.get("trend_template") or {}).get("erfuellt")
    if tt != MIN_TT:
        fehlt.append(f"Trend-Template {tt if tt is not None else '?'}/8")
    rs = sig.get("rs_rating")
    if not isinstance(rs, (int, float)) or rs < MIN_RS:
        fehlt.append(f"RS {rs if rs is not None else '?'}")
    st = pv.get("pivot_status")
    ab = abstand_zum_pivot(pv)
    if st not in ("ARMED", "BREAKOUT") or ab is None:
        fehlt.append("kein Pivot-Setup")
    elif st == "ARMED" and -ab > MAX_UNTER_PIVOT:
        fehlt.append(f"{_z(-ab)} % unter dem Pivot")
    elif st == "BREAKOUT" and ab > MAX_UEBER_PIVOT:
        fehlt.append(f"{_z(ab)} % über dem Pivot (verpasst)")
    sp = pv.get("stop_pct")
    if not isinstance(sp, (int, float)) or sp > MAX_STOP:
        fehlt.append(f"Stop {sp if sp is not None else '?'} %")
    return fehlt


def ausloeser(pv, waehrung):
    """Was den Einstieg ausloest: die Ausbruch-Bedingung der Pivot-Engine
    (pivot.BREAKOUT_VOL) und das obere Ende der Kaufzone (MAX_UEBER_PIVOT)."""
    p = pv.get("pivot")
    if not isinstance(p, (int, float)) or p <= 0:
        return None
    w = f" {waehrung}" if waehrung else ""
    bis = round(p * (1 + MAX_UEBER_PIVOT / 100), 2)
    vol = pv.get("vol_surge")
    if pv.get("pivot_status") == "BREAKOUT":
        mit = f" mit {_z(vol)}-fachem Volumen" if isinstance(vol, (int, float)) else ""
        text = f"Ausgelöst: Ausbruch über {_z(p, 2)}{w}{mit}. Kaufzone bis {_z(bis, 2)}{w}"
    else:
        text = (f"Noch offen: Ausbruch über {_z(p, 2)}{w} mit mindestens {_z(pivot.BREAKOUT_VOL)}-fachem "
                f"Volumen. Kaufzone bis {_z(bis, 2)}{w}")
    return {"ausgeloest": pv.get("pivot_status") == "BREAKOUT", "ab": p, "bis": bis,
            "volumen": vol, "volumen_min": pivot.BREAKOUT_VOL, "text": text}


def kennzahlen(sig, pv):
    """Pflichtpunkte (in der Liste immer erfuellt) und Code 33 (None = keine Daten)."""
    ab = abstand_zum_pivot(pv)
    ae = stop_ab_einstieg(pv)
    aus = [
        {"name": "Trend-Template", "ok": True, "text": f"{MIN_TT}/{MIN_TT}"},
        {"name": "RS", "ok": True, "text": str(sig.get("rs_rating"))},
        {"name": "Pivot", "ok": True, "text": f"{_z(abs(ab))} % {'unter' if ab < 0 else 'über'}"},
        {"name": "Stop", "ok": True, "text": f"{_z(pv.get('stop_pct'))} %" + (f" · ab Einstieg {_z(ae)} %" if ae is not None else "")},
    ]
    c = sig.get("code33") or {}
    if c.get("verfuegbar") and isinstance(c.get("anzahl_erfuellt"), int):
        teile = [f"{n} {'+' if c[k] >= 0 else '−'}{_z(abs(c[k]))} {e}" for n, k, e in
                 (("Gewinn" if c.get("eps_ersatz") else "EPS", "eps_yoy_pct", "%"),
                  ("Umsatz", "umsatz_yoy_pct", "%"), ("Marge", "marge_delta_pp", "Pp."))
                 if isinstance(c.get(k), (int, float))]
        aus.append({"name": "Code 33", "ok": c["anzahl_erfuellt"] == 3,
                    "text": f"{c['anzahl_erfuellt']}/3", "detail": ", ".join(teile)})
    else:
        aus.append({"name": "Code 33", "ok": None, "text": "keine Daten"})
    return aus


def eintrag(sig, pv, crv, top_setup):
    cs = sig.get("canslim") or {}
    earn = sig.get("earnings") or pv.get("earnings") or {}
    et = earn.get("tage") if earn.get("status") == "termin" else None
    ampel = (sig.get("marktampel") or {}).get("ampel")
    ab = abstand_zum_pivot(pv)
    sp = pv.get("stop_pct")
    ae = stop_ab_einstieg(pv)
    warn = []
    if isinstance(et, (int, float)) and 0 <= et <= WARN_EARNINGS_TAGE:
        warn.append(f"Zahlen in {et} Tagen")
    if ampel and ampel != "gruen":
        warn.append(f"Marktampel {ampel} – Kaufpause")
    if isinstance(sp, (int, float)) and sp > WARN_STOP:
        warn.append(f"Stop {_z(sp)} % (über 8 %)")
    elif ae is not None and ae > WARN_STOP:
        warn.append(f"Stop ab Einstieg {_z(ae)} % (über 8 %)")
    eng = ae if ae is not None else sp          # wie das CRV: ab Einstieg
    if isinstance(eng, (int, float)) and eng < WARN_STOP_ENG:
        warn.append(f"Stop sehr eng ({_z(eng)} %), CRV nicht aussagekräftig")
    if isinstance(sp, (int, float)) and sp < WARN_KURS_AM_STOP:      # ab Kurs, nicht ab Einstieg
        warn.append("Kurs unter dem Stop, Setup hinfällig" if sp < 0 else
                    f"Kurs direkt am Stop ({_z(sp + 0.0)} %), Setup kurz vor dem Bruch")
    # Bewusst KEIN Depot-Hinweis: top10.json liegt oeffentlich auf Pages und in der
    # Wochenendausgabe ("nie Depotdaten auf oeffentlichen Seiten"). Eigene Positionen
    # zeigt nur der private Teil im Browser (Test test_top10.py::test_nie_depotbezug).
    gruende = [f"Trend-Template 8/8, RS {sig.get('rs_rating')}",
               f"{pv.get('pivot_status')} {_z(abs(ab))} % {'unter' if ab < 0 else 'über'} dem Pivot, Stop {_z(sp)} %"]
    if cs.get("buchstaben"):
        gruende.append(f"CAN SLIM {cs.get('erfuellt')}/{cs.get('bekannt')} ({cs.get('kurz')})")
    unabh = (sig.get("quellen") or {}).get("unabhaengig") or []
    if len(unabh) > 1:
        gruende.append(f"{len(unabh)} unabhängige Quellen")
    if top_setup:
        gruende.append("auch in den Top-Setups (Schnittmenge aller Screener)")
    return {
        "ticker": sig.get("ticker"),
        "name": sig.get("name"),
        "markt": sig.get("markt"),
        "sektor": sig.get("sektor"),
        "sektor_de": pv.get("sektor_de") or sig.get("sektor"),
        "branche_de": pv.get("branche_de") or sig.get("branche"),
        "preis": sig.get("preis"),
        "waehrung": sig.get("currency"),
        "score": sig.get("score"),
        "score_ohne_ampel": score_ohne_ampel(sig),
        "rs_rating": sig.get("rs_rating"),
        "pivot_status": pv.get("pivot_status"),
        "pivot": pv.get("pivot"),
        "abstand_pct": ab,
        "stop": pv.get("stop"),
        "stop_pct": sp,
        "stop_ab_einstieg_pct": ae,
        "qualitaet": pv.get("qualitaet"),
        "crv": (crv or {}).get("crv"),
        "canslim": ({"erfuellt": cs.get("erfuellt"), "bekannt": cs.get("bekannt"), "kurz": cs.get("kurz"),
                     "gesamt": cs.get("gesamt"), "buchstaben": cs.get("buchstaben")}
                    if cs.get("buchstaben") else None),
        "kennzahlen": kennzahlen(sig, pv),
        "ausloeser": ausloeser(pv, sig.get("currency")),
        "konfluenz": len(unabh),
        "top_setup": bool(top_setup),
        "earnings_tage": et,
        "marktampel": ampel,
        "gruende": gruende,
        "warnungen": warn,
    }


def rangliste(signals, pivot, crv=None, top_setups=None, anzahl=ANZAHL):
    sig = {s.get("ticker"): s for s in (signals or {}).get("treffer") or []}
    crvw = (crv or {}).get("werte") or {}
    ts = {s.get("ticker") for s in (top_setups or {}).get("setups") or []}
    kandidaten, geprueft = [], 0
    for pv in (pivot or {}).get("treffer") or []:
        s = sig.get(pv.get("ticker"))
        if not s:
            continue
        geprueft += 1
        if pruefe(s, pv):
            continue
        kandidaten.append(eintrag(s, pv, crvw.get(pv.get("ticker")), pv.get("ticker") in ts))
    kandidaten.sort(key=lambda e: (-(e["score_ohne_ampel"] or 0), -((e["canslim"] or {}).get("erfuellt") or 0),
                                   -(e["qualitaet"] or 0), e["ticker"] or ""))
    liste, weitere, je_markt = kandidaten[:anzahl], [], {}
    for i, e in enumerate(kandidaten):
        je_markt[e["markt"]] = je_markt.get(e["markt"], 0) + 1
        if i >= anzahl and je_markt[e["markt"]] <= anzahl:
            weitere.append(e)
    ampeln = {}
    for s in sig.values():
        a = (s.get("marktampel") or {}).get("ampel")
        if s.get("markt") and a:
            ampeln.setdefault(s["markt"], a)
    return {
        "erstellt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "basis_signals": (signals or {}).get("erstellt"),
        "regeln": {"trend_template": MIN_TT, "rs_min": MIN_RS, "max_unter_pivot_pct": MAX_UNTER_PIVOT,
                   "max_ueber_pivot_pct": MAX_UEBER_PIVOT, "max_stop_pct": MAX_STOP,
                   "reihenfolge": "Signal-Hub-Score ohne Marktampel-Abzug, dann CAN SLIM, dann Pivot-Qualität"},
        "geprueft": geprueft,
        "bestanden": len(kandidaten),
        "marktampeln": ampeln,
        "bestanden_ticker": [e["ticker"] for e in kandidaten],   # Sortierung im Signal-Hub
        "liste": liste,
        "weitere": weitere,          # nur in der Top 10 ihres Marktes (Umschalter der Startseite)
    }


def log_felder(signals, pivot, top_setups=None):
    """ticker -> Messfelder fuer den Forward-Test (pivot_backtest.log_heute).

    Rang = Platz unter allen Bestandenen nach dem GEDAEMPFTEN Score (so seit
    Teststart 2026-12-12; die Anzeige sortiert seit 2026-12-22 ohne Ampel, der
    Test bleibt absichtlich bei seiner Rangfolge). Die
    Schwelle 10 (ANZAHL) ist vorab festgelegt und wird nicht aus den Daten gewaehlt.
    """
    sig = {s.get("ticker"): s for s in (signals or {}).get("treffer") or []}
    ts = {s.get("ticker") for s in (top_setups or {}).get("setups") or []}
    aus, bestanden = {}, []
    for pv in (pivot or {}).get("treffer") or []:
        tk, s = pv.get("ticker"), sig.get(pv.get("ticker"))
        if not s or pv.get("pivot_status") not in ("ARMED", "BREAKOUT"):
            continue
        fehlt = pruefe(s, pv)
        cs = s.get("canslim") or {}
        aus[tk] = {
            "pflicht_ok": not fehlt, "pflicht_fehlt": fehlt,
            "score": s.get("score"), "rs_rating": s.get("rs_rating"),
            "canslim_erfuellt": cs.get("erfuellt"), "canslim_bekannt": cs.get("bekannt"),
            # Messfeld seit 2026-12-27 (schaetzungen.py), ohne Einfluss auf Rang und Pflicht
            "gewinn_trend": (s.get("gewinn_trend") or {}).get("richtung"),
            # Messfeld seit 2026-12-28 (drei_daumen.py), None solange ein Daumen offen ist
            "drei_daumen": (lambda d: d["hoch"] if None not in d["hand"] else None)(s.get("drei_daumen") or {"hand": [None]}),
            "abstand_pct": abstand_zum_pivot(pv), "stop_pct": pv.get("stop_pct"),
            "marktampel": (s.get("marktampel") or {}).get("ampel"),
            "konfluenz": len((s.get("quellen") or {}).get("unabhaengig") or []),
            "top_setup": tk in ts,
            "rang_unter_bestanden": None, "top10_rang": None,
        }
        if not fehlt:
            bestanden.append((-(s.get("score") or 0), -(cs.get("erfuellt") or 0), -(pv.get("qualitaet") or 0), tk or ""))
    for i, (_, _, _, tk) in enumerate(sorted(bestanden), 1):
        aus[tk]["rang_unter_bestanden"] = i
        aus[tk]["top10_rang"] = i if i <= ANZAHL else None
    for f in aus.values():
        f["top10_bestanden_n"] = len(bestanden)
    return aus


def main():
    signals = _lade(os.path.join(pfade.DATA, "signals.json"))
    pivot = _lade(os.path.join(pfade.DATA, "pivot.json"))
    if not signals or not pivot:
        print("top10: signals.json oder pivot.json fehlt - nichts geschrieben")
        return
    crv = _lade(os.path.join(pfade.DATA, "crv.json"))
    ts = _lade(os.path.join(pfade.DATA, "top_setups.json"))
    erg = rangliste(signals, pivot, crv, ts)
    pfade.schreibe_json_atomar(TOP10_JSON, erg, ensure_ascii=False)
    with open(TOP10_JS, "w", encoding="utf-8") as f:
        f.write("window.TOP10_DATA=" + json.dumps(erg, ensure_ascii=False) + ";\n")
    print(f"top10: {erg['bestanden']} von {erg['geprueft']} Pivot-Werten erfüllen die Pflichtpunkte, "
          f"{len(erg['liste'])} gelistet")


if __name__ == "__main__":
    main()
