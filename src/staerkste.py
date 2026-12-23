#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Liste "Staerkste Werte" (seit 2026-12-22) - reine Anzeige mit Ablaufdatum.

Einfache Rangliste je Markt, neben dem bestehenden System und ohne Einfluss
darauf: kein Score, kein Tier, keine Marktampel, kein Push, kein Kursabruf.

  Aufnahme  Trend-Template 8/8 und RS >= 95, beides aus universum.json
            (Trend-Screener; ein RS-Rang ueber das ganze Universum des Marktes).
            95 ist eine Anzeigegrenze ("oberste 5 %"), keine Minervini-Regel und
            nicht aus Daten gewaehlt.
  Rang      RS absteigend, bei Gleichstand rs_gewichtet (Signal-Hub).
  Status    ohne Einfluss auf den Rang, der erste zutreffende gilt:
            unbekannt    Pivot-Engine hat den Wert nie geprueft (nicht in signals.json)
                         oder der Abstand zur 50-Tage-Linie fehlt
            gelaufen     >= 25 % ueber der 50-Tage-Linie (Vorrang vor kaufbereit:
                         Risikoentscheidung vom 2026-12-22, kein Befund)
            kaufbereit   Pflichtpunkte aus top10.pruefe()
            basis        steht in pivot.json, Pflichtpunkte nicht erfuellt
            kein_setup   alles andere

Das RS des Signal-Hubs taugt nicht fuer den Rang: es stammt aus Markets 360
(~640 grosse Werte) oder ist darauf umgerechnet und deckelt dann bei 98.
Die Marktampel steht nur im Kopf der Seite (Kaufsperre bei Rot gilt weiter).

FORWARD-TEST (HAUPTVERGLEICH, vor dem Start festgeschrieben, nicht aendern):
Listenwerte gegen Trend-Template 8/8 mit RS 80-94, 4W = 21 Kalendertage,
Vorsprung vor dem Leitindex. Gezaehlt werden Erstaufnahmen (30 Tage nicht in der
Gruppe). Ein einziges Urteil ueber elf 21-Tage-Bloecke, beide Maerkte gleich
gewichtet: benachbarte Signaltage teilen sich fast dasselbe Fenster, deshalb ist
der Block die Beobachtung, nicht die Aktie. Vor dem Urteilstag gibt
--evaluate nur Fallzahlen aus, keine Zwischenergebnisse.
Danach: belegt -> ersetzt den Stufe-2-Monitor; sonst wird die Liste entfernt.

  python3 src/staerkste.py              # data/staerkste.json schreiben
  python3 src/staerkste.py --log        # Tagesstand ins Logbuch (je Markt + Handelstag einmal)
  python3 src/staerkste.py --evaluate   # gereifte Faelle ins Archiv, ggf. Urteil

Kurse fuer --evaluate kommen aus dem Kursspeicher (KURSSPEICHER_DIR), der in der
Pipeline ohnehin geholt wird. Test: tests/test_staerkste.py
"""

import glob
import gzip
import json
import math
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
if HIER not in sys.path:
    sys.path.insert(0, HIER)
import index_vergleich  # noqa: E402
import pfade  # noqa: E402
import top10  # noqa: E402

AUSGABE = os.path.join(pfade.DATA, "staerkste.json")
HISTORY = os.path.join(pfade.PROJEKT, "_magazine", "trendscreener", "history")

MIN_TT = 8
MIN_RS = 95
VERGLEICH_RS = (80, 94)
GELAUFEN_AB = 25.0
EARNINGS_TAGE = 10
MAERKTE = {"us": "USA", "eu": "Europa"}
HISTORY_NAME = {"us": "us", "eu": "europe"}
# wie UNIVERSUM_MIN im Trend-Screener (config.py); darunter ist der Scan unvollstaendig
UNIVERSUM_MIN = {"us": 1200, "eu": 400}

# --- Forward-Test: vorab festgelegt, nicht nachtraeglich aendern -------------
HAUPTVERGLEICH = {
    "gruppen": ["liste", "vergleich"], "horizont": "4W", "kennzahl": "Vorsprung vor dem Leitindex",
    "start": "2027-01-04", "letzter_signaltag": "2027-08-22", "reif_mit_schluss": "2027-09-13",
    "urteil_am": "2027-09-14", "block_tage": 21, "bloecke": 11, "varianten": 1,
    "ersetzt": "Stufe-2-Monitor",
}
PAUSE_TAGE = 30               # so lange nicht in der Gruppe -> wieder Erstaufnahme
SPRUNG_MAX = 0.03             # Universum aendert sich staerker -> kein Signaltag
MIN_FAELLE_BLOCK = 3          # je Markt und Gruppe, sonst zaehlt der Block nicht
MIN_BLOECKE = 6
LOGBUCH_TAGE = 120
OHNE_KURS_NACH = 45           # Tage nach dem Signal ohne Kurs -> Fall ohne Wert ablegen
T_KRITISCH = {5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228}   # zweiseitig 5 %


def _lade(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _zahl(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _nach_symbol(treffer):
    """Ticker UND Yahoo-Symbol -> Eintrag (beide Systeme benennen verschieden)."""
    aus = {}
    for t in treffer or []:
        for k in (t.get("ticker"), t.get("yahoo_symbol")):
            if k:
                aus.setdefault(k.upper(), t)
    return aus


# ---------------------------------------------------------------------------
# Liste
# ---------------------------------------------------------------------------
def status(sig, pv, v50):
    if not sig or _zahl(v50) is None:
        return "unbekannt"
    if v50 >= GELAUFEN_AB:
        return "gelaufen"
    if pv:
        return "basis" if top10.pruefe(sig, pv) else "kaufbereit"
    return "kein_setup"


def canslim_ohne_m(sig):
    """CAN SLIM ohne das M (Marktampel). None, wenn nichts bekannt ist."""
    b = {k: v for k, v in (((sig or {}).get("canslim") or {}).get("buchstaben") or {}).items() if k != "M"}
    ok = [v.get("ok") for v in b.values()]
    bekannt = [x for x in ok if x is not None]
    if not bekannt:
        return None
    return {"erfuellt": sum(bekannt), "bekannt": len(bekannt), "gesamt": len(ok),
            "buchstaben": {k: v.get("ok") for k, v in b.items()}}


def quartalszahlen(sig):
    e = (sig or {}).get("earnings") or {}
    if e.get("status") == "termin" and _zahl(e.get("tage")) is not None:
        return {"status": "termin", "tage": e["tage"], "nah": 0 <= e["tage"] <= EARNINGS_TAGE}
    return {"status": "kein_termin" if e.get("status") == "kein_termin" else "unbekannt"}


def _zeile(z, sig, pv):
    v50 = _zahl(z.get("v50"))
    unabh = ((sig or {}).get("quellen") or {}).get("unabhaengig")
    pv = pv or {}
    return {
        "s": z["s"], "ticker": (sig or {}).get("ticker") or z["s"],
        "n": z.get("n") or (sig or {}).get("name"), "branche": z.get("bg") or z.get("b"),
        "rs": int(z["rs"]), "status": status(sig, pv or None, v50), "v50": v50,
        # reine Anzeige wie im Stufe-2-Monitor (seit 2026-12-23), ohne Einfluss auf Rang und Status
        "tt": z.get("tt"), "kurs": _zahl(z.get("p")), "unter_hoch": _zahl(z.get("h")), "ueber_tief": _zahl(z.get("t")),
        "v20": _zahl(z.get("v20")), "v200": _zahl(z.get("v200")),
        "pflicht_ok": bool(sig and pv and not top10.pruefe(sig, pv)),
        "pivot_status": pv.get("pivot_status"), "pivot": _zahl(pv.get("pivot")),
        "stop": _zahl(pv.get("stop")), "stop_pct": _zahl(pv.get("stop_pct")),
        "abstand_pct": top10.abstand_zum_pivot(pv) if pv else None,
        "waehrung": (sig or {}).get("currency"),
        "quellen": sorted(unabh) if unabh is not None else None,
        "canslim": canslim_ohne_m(sig), "zahlen": quartalszahlen(sig),
    }


def _gruppen(zeilen):
    """(Liste, Vergleichsgruppe) aus Zeilen mit s, tt, rs."""
    ok = [z for z in zeilen if z.get("tt") == MIN_TT and _zahl(z.get("rs")) is not None]
    return ([z for z in ok if z["rs"] >= MIN_RS],
            [z for z in ok if VERGLEICH_RS[0] <= z["rs"] <= VERGLEICH_RS[1]])


def baue(universum, signals, pivot):
    """Reine Funktion (testbar ohne Dateien). Fehlende Quellen stehen in "fehlt"."""
    fehlt = []
    if not (universum or {}).get("zeilen"):
        fehlt.append("Trend-Screener")
    if not (signals or {}).get("treffer"):
        fehlt.append("Signal-Hub")
    # Pivot nur, wenn er zu DIESEM Signal-Hub-Lauf gehoert (sonst alte Marken)
    if not (pivot or {}).get("treffer") or pivot.get("basis_signals") != (signals or {}).get("erstellt"):
        fehlt.append("Pivot-Engine")
        pivot = None
    sig = _nach_symbol((signals or {}).get("treffer"))
    piv = _nach_symbol((pivot or {}).get("treffer"))
    ampeln = {}
    for s in sig.values():
        a = (s.get("marktampel") or {}).get("ampel")
        if s.get("markt") and a:
            ampeln.setdefault(s["markt"], a)
    maerkte = {}
    for m, name in MAERKTE.items():
        alle = [z for z in (universum or {}).get("zeilen") or [] if z.get("m") == m]
        liste = []
        for z in _gruppen(alle)[0]:
            s = sig.get(z["s"].upper())
            # ohne Pivot-Daten ist "kein Setup" nicht belegt -> unbekannt
            e = _zeile(z, s, piv.get(z["s"].upper()))
            if pivot is None and e["status"] not in ("gelaufen",):
                e["status"] = "unbekannt"
            liste.append((-z["rs"], -(_zahl((s or {}).get("rs_gewichtet")) or 0), z["s"], e))
        liste.sort(key=lambda x: x[:3])
        anzahl = {}
        for i, x in enumerate(liste, 1):
            x[3]["rang"] = i
            anzahl[x[3]["status"]] = anzahl.get(x[3]["status"], 0) + 1
        maerkte[m] = {"name": name, "ampel": ampeln.get(name), "universum": len(alle),
                      "unvollstaendig": len(alle) < UNIVERSUM_MIN[m],
                      "anzahl": anzahl, "liste": [x[3] for x in liste]}
    return {
        "erstellt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scan": (universum or {}).get("scan") or {},
        "basis_signals": (signals or {}).get("erstellt"),
        "fehlt": fehlt,
        "regeln": {"trend_template": MIN_TT, "rs_min": MIN_RS, "gelaufen_ab_pct": GELAUFEN_AB,
                   "zahlen_tage": EARNINGS_TAGE},
        "test": dict(HAUPTVERGLEICH, faelle={}, urteil=None),
        "maerkte": maerkte,
    }


# ---------------------------------------------------------------------------
# Logbuch
# ---------------------------------------------------------------------------
def handelstag_aus_history(m, scan, ordner=HISTORY):
    """Belegter Handelstag des Nachtscans: die History-Datei mit genau dieser
    Laufzeit, Tag laut _meta (history_datum.py). None ohne Beleg."""
    if not scan:
        return None
    for pfad in sorted(glob.glob(os.path.join(ordner, "20*.json")), reverse=True)[:10]:
        d = _lade(pfad) or {}
        if ((d.get("markets") or {}).get(HISTORY_NAME[m]) or {}).get("generated") == scan:
            return _meta_tag(pfad, m)
    return None


def _meta_tag(pfad, m):
    meta = _lade(os.path.join(os.path.dirname(pfad), "_meta", os.path.basename(pfad))) or {}
    return (meta.get(m) or {}).get("handelstag") or (os.path.basename(pfad)[:10] if m == "us" else None)


# Ortszeit; USA ab 14:30, weil die Zeitumstellung dort einige Wochen abweicht.
BOERSENZEIT = {"us": ("14:30", "22:15"), "eu": ("09:00", "18:00")}


def handelstag_aus_index(m, scan, idx_charts):
    """Ersatz ohne History: juengster Index-Bar, der beim Scan schon fertig war.
    None fuer Scans waehrend der Boersenzeit (BOERSENZEIT): Sie enthalten schon
    Kurse des laufenden Tages und duerfen nie unter dem Vortag im Logbuch stehen."""
    if not re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d$", scan or ""):
        return None
    tag, zeit = scan.split(" ")
    offen, fertig = BOERSENZEIT[m]
    if offen <= zeit < fertig:
        return None
    if zeit >= fertig:
        tag = (date.fromisoformat(tag) + timedelta(days=1)).isoformat()
    return index_vergleich.handelstag_fuer(idx_charts, MAERKTE[m], vor_datum=tag)


def eintrag(m, handelstag, zeilen, quelle, ausgabe=None, top=None):
    liste, vergleich = _gruppen(zeilen)
    rang = {z["s"]: [z["rang"], z["status"]] for z in (ausgabe or [])}
    return {"handelstag": handelstag, "datum": date.today().isoformat(), "markt": MAERKTE[m],
            "quelle": quelle, "universum": len(zeilen),
            "liste": {z["s"]: rang.get(z["s"]) for z in liste},
            "vergleich": [z["s"] for z in vergleich], "top10": top}


def aus_history(ordner=HISTORY, tage=45, heute=None):
    """Logbuch-Eintraege aus den datierten Nachtscans der letzten `tage` Tage.
    Fuellt die Vorgeschichte (sonst waere am Teststart jeder Wert "neu") und
    Tage, an denen die Pipeline ausfiel. Es sind die Daten von damals."""
    ab = (date.fromisoformat(heute or date.today().isoformat()) - timedelta(days=tage)).isoformat()
    aus = []
    for pfad in sorted(glob.glob(os.path.join(ordner, "20*.json"))):
        if os.path.basename(pfad)[:10] < ab:
            continue
        maerkte = (_lade(pfad) or {}).get("markets") or {}
        for m in MAERKTE:
            rows = (maerkte.get(HISTORY_NAME[m]) or {}).get("rows") or []
            ht = _meta_tag(pfad, m)
            if rows and ht:
                aus.append(eintrag(m, ht, [{"s": (r.get("symbol") or "").upper(), "tt": r.get("passed"),
                                            "rs": r.get("rs")} for r in rows], "history"))
    return aus


def ergaenze(logbuch, neue, heute=None):
    """Haengt neue Tage an (je Markt und Handelstag einmal, der erste gilt) und
    kappt nach Alter. Bestehende Eintraege bleiben unveraendert."""
    bekannt = {index_vergleich.logbuch_schluessel(e, "markt") for e in logbuch}
    for e in neue:
        k = index_vergleich.logbuch_schluessel(e, "markt")
        if e.get("handelstag") and k not in bekannt:
            bekannt.add(k)
            logbuch.append(e)
    grenze = (date.fromisoformat(heute or date.today().isoformat()) - timedelta(days=LOGBUCH_TAGE)).isoformat()
    return sorted((e for e in logbuch if e["handelstag"] >= grenze), key=lambda e: (e["handelstag"], e["markt"]))


def _lade_zustand(pfad, typ):
    """Zustandsdatei; eine vorhandene, aber kaputte Datei bricht ab, statt
    still bei null anzufangen."""
    if not os.path.exists(pfad):
        return typ()
    with open(pfad, encoding="utf-8") as f:
        d = json.load(f)
    if not isinstance(d, typ):
        raise ValueError(f"{pfad}: unerwarteter Aufbau")
    return d


def log_heute():
    aus = _lade(AUSGABE)
    universum = _lade(os.path.join(pfade.DATA, "universum.json"))
    lb = _lade_zustand(pfade.STAERKSTE_LOGBUCH, list)
    vorher, neue, ersatz = len(lb), [], []
    if aus and universum and "Trend-Screener" not in aus["fehlt"]:
        t10 = _lade(top10.TOP10_JSON) or {}
        idx = None
        for m in MAERKTE:
            scan = (universum.get("scan") or {}).get(m)
            ht = handelstag_aus_history(m, scan)
            ziel = neue if ht else ersatz
            if not ht:
                if idx is None:
                    idx = _index_charts()
                ht = handelstag_aus_index(m, scan, idx)
            if not ht:
                print(f"  ! {MAERKTE[m]}: Handelstag des Nachtscans nicht belegt oder Scan bei offener Börse - kein Eintrag.")
                continue
            top = [e["ticker"] for e in (t10.get("liste") or []) + (t10.get("weitere") or [])
                   if e.get("markt") == MAERKTE[m]][:top10.ANZAHL]
            zeilen = [z for z in universum["zeilen"] if z.get("m") == m]
            ziel.append(eintrag(m, ht, zeilen, "lauf", aus["maerkte"][m]["liste"], top))
    # Reihenfolge = Vorrang: belegter Nachtscan, dann History, zuletzt der Ersatz.
    lb = ergaenze(lb, neue + aus_history() + ersatz)
    pfade.schreibe_json_atomar(pfade.STAERKSTE_LOGBUCH, lb, ensure_ascii=False, separators=(",", ":"))
    print(f"Stärkste Werte: Logbuch {vorher} -> {len(lb)} Einträge (je Markt und Handelstag).")


def _index_charts():
    try:
        import scorer
        cache = scorer.lade_cache()
        return index_vergleich.lade_index_charts(scorer.hole_chart_cached, cache)
    except Exception as ex:
        print(f"  ! Index-Charts nicht verfügbar ({ex})")
        return {}


# ---------------------------------------------------------------------------
# Auswertung
# ---------------------------------------------------------------------------
def erstaufnahmen(logbuch):
    """[(markt, gruppe, ticker, handelstag)] im Testzeitraum.

    Unvollstaendige Scans werden ganz uebergangen. An einem Tag mit
    Universumssprung zaehlt niemand als neu, die Mitgliedschaft wird aber
    vermerkt - sonst waeren die Zugaenge am Folgetag Erstaufnahmen."""
    h, aus = HAUPTVERGLEICH, []
    for m, name in MAERKTE.items():
        tage = sorted((e for e in logbuch if e["markt"] == name and e["universum"] >= UNIVERSUM_MIN[m]),
                      key=lambda e: e["handelstag"])
        if not tage:
            continue
        erster, vor, zuletzt = date.fromisoformat(tage[0]["handelstag"]), None, {}
        for e in tage:
            tag = date.fromisoformat(e["handelstag"])
            sprung = vor is not None and abs(e["universum"] / vor - 1) > SPRUNG_MAX
            vor = e["universum"]
            zaehlt = (not sprung and h["start"] <= e["handelstag"] <= h["letzter_signaltag"]
                      and (tag - erster).days >= PAUSE_TAGE)
            for g in ("liste", "vergleich", "top10"):
                for s in e.get(g) or []:
                    alt = zuletzt.get((g, s))
                    zuletzt[(g, s)] = tag
                    if zaehlt and (alt is None or (tag - alt).days >= PAUSE_TAGE):
                        aus.append((name, g, s, e["handelstag"]))
    return aus


def lade_kursspeicher(ordner):
    """({Yahoo-Symbol: Chart}, {Markt: Index-Chart}) im Format von index_vergleich."""
    def lies(name):
        with gzip.open(os.path.join(ordner, name + ".json.gz"), "rt", encoding="utf-8") as f:
            return {s: {"dates": w["d"], "closes": w["c"]} for s, w in json.load(f)["werte"].items()}
    charts = {**lies("us"), **lies("eu")}
    idx = lies("index")
    return charts, {m: idx[s] for m, s in index_vergleich.INDEX.items()}


def reife(archiv, episoden, charts, idx, heute):
    """Legt gereifte Faelle einmalig im Archiv ab (feste Fenster aendern sich nicht)."""
    start = date.fromisoformat(HAUPTVERGLEICH["start"])
    for markt, g, s, ht in episoden:
        key = f"{ht}|{markt}|{g}|{s}"
        if key in archiv:
            continue
        chart, ab = charts.get(s) or {}, index_vergleich.start_datum({"handelstag": ht})
        r = index_vergleich.fenster_returns(chart, ab, 1, vor_datum=heute)
        edge = index_vergleich.fenster_edges(idx, markt, ab, r, pick_chart=chart, ticker=s, vor_datum=heute)["4W"]
        if edge is None and (date.fromisoformat(heute) - date.fromisoformat(ht)).days <= OHNE_KURS_NACH:
            continue
        archiv[key] = {"markt": markt, "gruppe": g, "ticker": s, "handelstag": ht,
                       "block": (date.fromisoformat(ht) - start).days // HAUPTVERGLEICH["block_tage"],
                       "ret": r["4W"], "edge": edge}
    return archiv


def _mittel(x):
    return sum(x) / len(x)


def urteile(faelle, a="liste", b="vergleich"):
    """Differenz a - b (Prozentpunkte) ueber Bloecke, beide Maerkte gleich gewichtet.
    Ein Block zaehlt nur mit genug Faellen in beiden Gruppen beider Maerkte."""
    diff, je_markt = [], {n: [] for n in MAERKTE.values()}
    for bl in range(HAUPTVERGLEICH["bloecke"]):
        teil = {}
        for n in je_markt:
            w = {g: [f["edge"] for f in faelle if f["block"] == bl and f["markt"] == n and f["gruppe"] == g
                     and f["edge"] is not None] for g in (a, b)}
            if min(len(w[a]), len(w[b])) >= MIN_FAELLE_BLOCK:
                teil[n] = (_mittel(w[a]) - _mittel(w[b])) * 100
                je_markt[n].append(teil[n])
        if len(teil) == len(je_markt):
            diff.append(_mittel(list(teil.values())))
    n = len(diff)
    erg = {"bloecke": n, "je_markt": {k: round(_mittel(v), 2) if v else None for k, v in je_markt.items()},
           "differenz_pp": round(_mittel(diff), 2) if diff else None, "t": None, "schwelle_t": None,
           "belegt": False}
    if n < MIN_BLOECKE:
        return dict(erg, grund=f"nur {n} auswertbare Blöcke (mindestens {MIN_BLOECKE})")
    mu = _mittel(diff)
    se = math.sqrt(sum((x - mu) ** 2 for x in diff) / (n - 1) / n)
    t, schwelle = (mu / se if se else 0.0), T_KRITISCH[n - 1]
    frueh, spaet = _mittel(diff[:n // 2]), _mittel(diff[n // 2:])
    erg.update(t=round(t, 2), schwelle_t=schwelle, haelften_pp=[round(frueh, 2), round(spaet, 2)],
               belegt=bool(t > schwelle and frueh > 0 and spaet > 0))
    erg["grund"] = ("t über der Schwelle, beide Zeithälften positiv" if erg["belegt"] else
                    "t unter der Schwelle" if t <= schwelle else "Vorsprung nicht in beiden Zeithälften")
    return erg


def evaluate(heute=None):
    heute = heute or date.today().isoformat()
    ordner = os.environ.get("KURSSPEICHER_DIR")
    archiv = _lade_zustand(pfade.STAERKSTE_ARCHIV, dict)
    logbuch = _lade_zustand(pfade.STAERKSTE_LOGBUCH, list)
    h = HAUPTVERGLEICH
    if heute > h["start"] and "_urteil" not in archiv:
        try:
            charts, idx = lade_kursspeicher(ordner or "")
        except (OSError, ValueError, KeyError) as ex:
            print(f"Stärkste Werte: Kursspeicher nicht lesbar ({ex.__class__.__name__}) - Auswertung übersprungen.")
        else:
            reife(archiv, erstaufnahmen(logbuch), charts, idx, heute)
            # Erst urteilen, wenn der Speicher den letzten Reifetag wirklich enthaelt
            if heute >= h["urteil_am"] and all(
                    c["dates"] and max(c["dates"]) >= h["reif_mit_schluss"] for c in idx.values()):
                f = [v for v in archiv.values() if isinstance(v, dict)]
                archiv["_urteil"] = dict(urteile(f), datum=heute, nebenvergleich_top10=urteile(f, "liste", "top10"))
            pfade.schreibe_json_atomar(pfade.STAERKSTE_ARCHIV, archiv, ensure_ascii=False, separators=(",", ":"))
    faelle = {}
    for k, v in archiv.items():
        if k != "_urteil":
            n = faelle.setdefault(v["markt"], {}).setdefault(v["gruppe"], {"reif": 0, "ohne_kurs": 0})
            n["ohne_kurs" if v["edge"] is None else "reif"] += 1
    urteil = archiv.get("_urteil")
    aus = _lade(AUSGABE)
    if aus:
        aus["test"].update(faelle=faelle, urteil=urteil)
        pfade.schreibe_json_atomar(AUSGABE, aus, ensure_ascii=False, separators=(",", ":"))
    print(f"Stärkste Werte: gereifte Fälle {faelle or 'keine'}; "
          + (f"Urteil {'belegt' if urteil['belegt'] else 'nicht belegt'} ({urteil['grund']})" if urteil
             else f"Urteil frühestens am {h['urteil_am']}."))


def main():
    d = baue(*(_lade(os.path.join(pfade.DATA, n + ".json")) for n in ("universum", "signals", "pivot")))
    pfade.schreibe_json_atomar(AUSGABE, d, ensure_ascii=False, separators=(",", ":"))
    print("Stärkste Werte: " + ", ".join(f"{x['name']} {len(x['liste'])} {x['anzahl']}" for x in d["maerkte"].values())
          + (f" - fehlt: {', '.join(d['fehlt'])}" if d["fehlt"] else ""))


if __name__ == "__main__":
    if "--log" in sys.argv:
        log_heute()
    elif "--evaluate" in sys.argv:
        evaluate()
    else:
        main()
