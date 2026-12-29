#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Backtest / Evaluations-Loop fuer den Pivot-Armed-Detektor.

Misst, OB die Zustaende ARMED/BREAKOUT ueberhaupt Forward-Return bringen — sonst
automatisiert man nur eine plausible, aber unbewiesene Heuristik.

Drei Modi:

  python3 src/pivot_backtest.py            # RETRO: Walk-Forward ueber die
        126-Tage-Charts in signals.json. Liefert SOFORT ein Urteil, ist aber
        durch die Vorauswahl des Universums verzerrt (siehe Bias-Hinweis).
        Deshalb immer GEGEN eine Baseline (zufaelliger Uptrend-Tag derselben
        Aktien): nur der DELTA ARMED-minus-Baseline ist der eigentliche Edge.

  python3 src/pivot_backtest.py --log      # haengt die heutigen ARMED/BREAKOUT
        aus data/pivot.json mit Datum+Kurs ans Forward-Logbuch (lokal). Wird
        vom taeglichen Lauf automatisch aufgerufen -> baut die UNVERZERRTE
        Stichprobe ueber echte Kalenderzeit auf.

  python3 src/pivot_backtest.py --evaluate # bewertet die gereiften Logbuch-Picks
        gegen die aktuellen Yahoo-Kurse (echter Forward-Test, reift ueber Wochen).

Earnings-Fenster-Validierung (seit 2026-08-21): prueft, ob Minervinis Regel
"nicht kurz vor Earnings kaufen" tatsaechlich einen messbaren Unterschied
macht, statt reine Heuristik zu bleiben - mit derselben unverzerrten
Forward-Methodik wie der Rest dieser Datei. --log haengt ab jetzt zusaetzlich
earnings_tage (aus signals.json, dieselbe Extraktion wie top_setups.py) an
jeden neuen Logbuch-Eintrag; --evaluate splittet ARMED/BREAKOUT je zusaetzlich
in "_earnings_nah" (0..warn_tage Tage bis zum naechsten Termin, Config
earnings.warn_tage, Default 10) und "_earnings_fern" (alles andere,
einschliesslich unbekannt). WICHTIG: bereits vor diesem Umbau geloggte
Eintraege haben kein earnings_tage und zaehlen bis zu ihrer natuerlichen
Reife weiterhin als "_earnings_fern" (kein rueckwirkendes Backfill moeglich -
Yahoo/Earnings-Kalender kennen keine historischen Terminabstaende) - die
_earnings_nah-Kohorte waechst deshalb NUR aus ab jetzt neu geloggten Picks
und braucht wie jede neue Kohorte mehrere Wochen, bevor SCHWELLE_PUSH erreicht
und die Aussage belastbar wird.

Exit-Regel-Backtest (seit 2026-08-21): bislang testen alle Backtests im
System nur den EINSTIEG (welches Setup kaufen) - simuliert jetzt zusaetzlich
die Minervini-Ausstiegsstaffel aus dem Trade-Planner (Maick's Trading
System.html: T1 +8%/50%, T2 +20%/25%, T3 +40%/25%, siehe _simulate_exit())
Tag fuer Tag gegen den ECHTEN historischen Kursverlauf (Hoch/Tief, nicht nur
Schluss - ein Stop/Target kann intraday ausgeloest werden) und vergleicht das
Ergebnis mit einfachem Halten bis zum selben 12-Wochen-Zeitpunkt (derselbe
Schlusskurs, damit beide Zahlen exakt denselben Stichtag meinen statt wie
sonst im System "jetzt, wann auch immer --evaluate laeuft"). KEINE
zusaetzliche Yahoo-Anfrage noetig: scorer.py::yahoo_chart() holt bei jedem
Aufruf ohnehin schon 2 Jahre komplette Tageshistorie (seit 2026-08-21
zusaetzlich mit Datums-Array) - evaluate() nutzte davon bisher nur den
letzten Schlusskurs, jetzt zusaetzlich highs/lows/dates fuer dieselben schon
abgerufenen Ticker. Ergebnis wird pro Logbuch-Eintrag EINMALIG unter
"exit_sim" berechnet und dauerhaft gecacht (wie "realisiert") - kein erneutes
Nachrechnen bei spaeteren --evaluate-Laeufen, die Kosten wachsen also nur mit
der Zahl neu gereifter Picks, nicht kumulativ mit der Zeit. Nur fuer ab
2026-08-21 neu geloggte Eintraege moeglich (aeltere haben kein "stop"-Feld,
siehe log_heute()) und erst auswertbar, sobald der Chart tatsaechlich 78
Kalendertage nach dem Signal erreicht (frueher waere der Hold-Vergleich
unfair fruehzeitig abgeschnitten).

Top-10-Forward-Test (seit 2026-12-12, Design mit dem statistik-skeptiker):
log_heute() schreibt je ARMED/BREAKOUT-Eintrag die Felder aus top10.log_felder()
(pflicht_ok, pflicht_fehlt, top10_rang, rang_unter_bestanden, score, rs_rating,
CAN SLIM, Abstand, Stop, Marktampel, Konfluenz, top_setup) plus "erstsignal"
(Ticker seit ERST_PAUSE_TAGE nicht im Logbuch) und "top10_erstaufnahme" (seit
ERST_PAUSE_TAGE nicht in der Top 10) sowie kursquelle/universum_stand. Gezaehlt
wird nur auf Erstsignalen bzw. Erstaufnahmen - ein Wert, der wochenlang in der
Top 10 steht, ergaebe sonst Dutzende fast deckungsgleiche Episoden.
HAUPTVERGLEICH (vorab festgelegt): TOP10_B_pflicht_ok gegen TOP10_B_pflicht_nein,
4W, Index-Vorsprung, kohorten_test mit --varianten 3. A (Top 10 gegen Rest) und
C (Rang 1-10 gegen Rang > 10 unter den Bestandenen, prueft die Score-Reihenfolge)
nur als Nebenvergleiche, je Markt getrennt (sonst misst man Europa gegen USA).
Bei mehreren Laeufen je Handelstag zaehlt der erste geloggte Rang. Frueheste
Bewertung 4W: Mitte Mai 2027 (126 Tage Signalspanne + 21 Tage Reife). Reine
Messung - die Top 10 bleibt Anzeige, bis der Skeptiker "belegt" sagt.

Ausgabe: data/pivot_backtest.json (+ Konsolentabelle).
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import exit_simulation
import top10
import index_vergleich
import pfade
import pivot

HORIZONTE = [("4W", 20), ("8W", 40), ("12W", 60)]   # Forward-Fenster in Handelstagen
# Top-10-Forward-Test (seit 2026-12-12), siehe Modul-Docstring
ERST_PAUSE_TAGE = 30          # ~21 Handelstage ohne Eintrag -> naechster gilt als Erstsignal
# Seit 2026-12-25 (Kursspeicher-Schritt 3b), vorher "eigenabruf". Der Eigenabruf
# bleibt Rueckfall; je Eintrag steht deshalb die tatsaechliche Quelle, siehe _kursquelle().
KURSQUELLE = "kursspeicher"
TOP10_HAUPTVERGLEICH = {"kohorten": ["TOP10_B_pflicht_ok", "TOP10_B_pflicht_nein"], "horizont": "4W",
                        "kennzahl": "edge_idx_pct", "varianten": 3, "log_start": "2026-12-12",
                        "frueheste_bewertung": "2027-05-15"}
TOP10_MAERKTE = ("USA", "Europa")
DUBLETTEN = 0   # vom letzten evaluate() herausgefilterte Dubletten (seit 2026-10-04)
HAERTETEST = {}   # Zusatzauswertung des letzten evaluate() (seit 2026-12-29, index_vergleich.Haertetest)
# Nur die Grundkohorten: SEPA-Paare und Top 10 vergleicht der Skeptiker je Paar,
# die Top-10-Kennzahl steht in TOP10_HAUPTVERGLEICH fest.
HAERTETEST_KOHORTEN = ("ARMED", "BREAKOUT", "ARMED_q70+", "ARMED_q<70")
RETRO_STEP = 2                                       # jeden 2. Tag (weniger Autokorrelation)
GATE_GRUENDE = {"kein Aufwaertstrend (Stage 2)", "zu wenig Historie"}

# Exit-Regel-Backtest (seit 2026-08-21): Staffel und Horizont liegen seit
# 2026-09-12 in exit_simulation.py, damit score_backtest.py (und kuenftige
# Engines) dieselbe Konvention nutzen statt je eine eigene zu definieren.
EXIT_HORIZONT_TAGE = exit_simulation.HORIZONT_TAGE


# ---------------------------------------------------------------------------
# Statistik-Helfer
# ---------------------------------------------------------------------------
def _stats(rets):
    if not rets:
        return {"n": 0, "win": None, "avg": None, "median": None}
    rets = sorted(rets)
    n = len(rets)
    win = sum(1 for r in rets if r > 0) / n
    avg = sum(rets) / n
    median = rets[n // 2] if n % 2 else (rets[n // 2 - 1] + rets[n // 2]) / 2
    return {"n": n, "win": round(win * 100, 1),
            "avg": round(avg * 100, 2), "median": round(median * 100, 2)}


def _ist_uptrend_tag(r):
    """True, wenn der Tag das Stage-2-Gate passiert (egal welcher Pivot-Status)."""
    if r.get("status") in ("BREAKOUT", "ARMED", "WATCH"):
        return True
    return r.get("status") == "-" and r.get("grund") not in GATE_GRUENDE


# ---------------------------------------------------------------------------
# RETRO: Walk-Forward ueber die Charts in signals.json
# ---------------------------------------------------------------------------
def _truncate(chart, t):
    """Chart-Block bis einschliesslich Tag t (SMA bleiben trailing -> korrekt)."""
    out = {"c": chart["c"][:t + 1], "v": (chart.get("v") or [])[:t + 1]}
    # h/l seit 2026-11-24: pivot.klassifiziere misst Kontraktionen zusaetzlich
    # auf Hoch/Tief - ohne sie waeren die *_hl-Retro-Kohorten immer leer.
    for k in ("s50", "s150", "s200", "h", "l"):
        if chart.get(k):
            out[k] = chart[k][:t + 1]
    return out


STOP_LOOKBACK = 10        # Stop = tiefster Schluss der letzten N Tage (Swing-Low)
RISK_MIN = 0.005          # entartete (zu enge) Stops ignorieren


def _r_multiple(c, t, h, stop):
    """Terminale R-Vielfache mit Stop-Logik: -1 wenn der Pfad den Stop reisst,
    sonst (Schluss nach h Tagen - Einstieg) / Anfangsrisiko."""
    entry = c[t]
    risiko = entry - stop
    if risiko <= 0 or risiko / entry < RISK_MIN:
        return None
    pfad = c[t + 1:t + h + 1]
    if any(x <= stop for x in pfad):     # zwischendurch ausgestoppt
        return -1.0
    return (c[t + h] - entry) / risiko


def _mean(xs):
    return round(sum(xs) / len(xs), 2) if xs else None


# Tuning-Splits (seit 2026-07-24): beantworten die drei offenen Fragen aus der
# ersten Retro-Messung, BEVOR pivot.py-Parameter angefasst werden.
#   BREAKOUT nah/weit  -> ist der Einstieg >4% ueber Pivot der Grund fuers
#                         negative BREAKOUT-R? (Basis fuer BREAKOUT_DEHN)
#   ARMED supply +/-   -> trennt der Supply-Score (Overhead-Angebot) die Spreu?
#   ARMED megaphone    -> sind expandierende rechte Seiten wirklich schlechter?
SPLIT_BREAKOUT_NAH = 4.0     # % ueber Pivot
SPLIT_SUPPLY_GUT = 0.7       # Supply-Score-Schwelle (1.0 = kaum Angebot oben)

SPLIT_STATI = ("BREAKOUT_nah", "BREAKOUT_weit",
               "ARMED_supply_gut", "ARMED_supply_schwach",
               "ARMED_megaphone", "ARMED_sauber") + tuple(
    f"{st}_{k}" for st in ("ARMED", "BREAKOUT") for k in (
        "vcp_ge2", "vcp_lt2", "vcp_ge3", "vcp_lt3",
        "eng_le5", "eng_gt5", "basis_ge7w", "basis_lt7w",
        "vcp_hl_ge3", "vcp_hl_lt3", "eng_hl_le5", "eng_hl_gt5",
        "volk_ab", "volk_auf")
) + ("BREAKOUT_ft_ok", "BREAKOUT_ft_schwach")


def _split_stati(r):
    """Zusatz-Kohorten fuer einen klassifizierten Tag (Liste von Labels)."""
    st = r.get("status")
    out = []
    if st == "BREAKOUT" and r.get("dist_pct") is not None:
        out.append("BREAKOUT_nah" if r["dist_pct"] <= SPLIT_BREAKOUT_NAH else "BREAKOUT_weit")
    if st == "ARMED":
        sup = r.get("supply_score")
        if sup is not None:
            out.append("ARMED_supply_gut" if sup >= SPLIT_SUPPLY_GUT else "ARMED_supply_schwach")
        if r.get("megaphone") is not None:
            out.append("ARMED_megaphone" if r["megaphone"] else "ARMED_sauber")

    # SEPA-Kriterien auch RETROSPEKTIV (2026-09-22). klassifiziere() misst
    # Kontraktionen, Enge und Basisdauer an jedem Retro-Tag ohnehin mit - der
    # Forward-Test dagegen kennt die Felder erst ab dem 30.08. und beginnt
    # deshalb bei n=0, obwohl das Logbuch selbst viel aelter ist. Labels und
    # Schwellen sind bewusst identisch mit evaluate(): zwei Kohorten, die
    # unterschiedlich teilen, beantworten unterschiedliche Fragen, und der
    # Vergleich Retro/Forward waere wertlos.
    #
    # Was hier FEHLT und nicht nachruestbar ist: tt_pass braucht das marktweite
    # RS-Rating des jeweiligen Tages, inst_trend die 13F-Lage des damaligen
    # Quartals. Beides laesst sich nur mit heutigem Wissen rekonstruieren -
    # also genau der Bias, den dieser Backtest vermeiden soll.
    if st in ("ARMED", "BREAKOUT"):
        kt = r.get("kontraktionen")
        if kt is not None:
            out.append(f"{st}_vcp_{'ge2' if kt >= pivot.KONTRAKTION_MIN else 'lt2'}")
            out.append(f"{st}_vcp_{'ge3' if kt >= pivot.KONTRAKTION_MIN_STRENG else 'lt3'}")
        ep = r.get("eng_pct")
        if ep is not None:                                # eng_pct ist in Prozent
            out.append(f"{st}_eng_{'le5' if ep <= pivot.ENG_MAX_STRENG * 100 else 'gt5'}")
        bw = r.get("basis_wochen")
        if bw is not None:
            out.append(f"{st}_basis_{'ge7w' if bw >= pivot.BASIS_MIN_WOCHEN else 'lt7w'}")
        # Dieselben Minervini-Schwellen, gemessen auf Hoch/Tief (2026-11-24).
        kt_hl = r.get("kontraktionen_hl")
        if kt_hl is not None:
            out.append(f"{st}_vcp_hl_{'ge3' if kt_hl >= pivot.KONTRAKTION_MIN_STRENG else 'lt3'}")
        ep_hl = r.get("eng_hl_pct")
        if ep_hl is not None:
            out.append(f"{st}_eng_hl_{'le5' if ep_hl <= pivot.ENG_MAX_STRENG * 100 else 'gt5'}")
        # Volumen je Kontraktion (2026-11-24): letzte Welle leiser als erste?
        vk = r.get("kontraktion_vol_verh")
        if vk is not None:
            out.append(f"{st}_volk_{'ab' if vk < pivot.VOL_KONTRAKTION_MAX else 'auf'}")
        ft = r.get("follow_through_vol")
        if ft is not None and st == "BREAKOUT":
            out.append("BREAKOUT_ft_ok" if ft >= pivot.FT_VOL_MIN else "BREAKOUT_ft_schwach")
    return out


def retro():
    with open(pfade.SIGNALS_JSON, encoding="utf-8") as f:
        treffer = json.load(f).get("treffer", [])

    # Sammeleimer: status -> horizon-label -> [returns] und parallel [R-Vielfache]
    stati = ("BREAKOUT", "ARMED", "WATCH") + SPLIT_STATI
    eimer = {s: {h: [] for h, _ in HORIZONTE} for s in stati}
    eimer_R = {s: {h: [] for h, _ in HORIZONTE} for s in stati}
    baseline = {h: [] for h, _ in HORIZONTE}
    baseline_R = {h: [] for h, _ in HORIZONTE}
    n_charts = 0

    for tr in treffer:
        ch = tr.get("chart") or {}
        c = ch.get("c") or []
        if len(c) < 60 + HORIZONTE[0][1]:
            continue
        n_charts += 1
        for t in range(59, len(c) - HORIZONTE[0][1], RETRO_STEP):
            r = pivot.klassifiziere(_truncate(ch, t))
            uptrend = _ist_uptrend_tag(r)
            st = r.get("status")
            ziele = ([st] if st in eimer else []) + _split_stati(r)
            stop = min(c[max(0, t - STOP_LOOKBACK + 1):t + 1])   # einheitlicher Stop
            for label, h in HORIZONTE:
                if t + h >= len(c) or not c[t]:
                    continue
                fwd = c[t + h] / c[t] - 1
                rr = _r_multiple(c, t, h, stop)
                if uptrend:
                    baseline[label].append(fwd)
                    if rr is not None:
                        baseline_R[label].append(rr)
                for z in ziele:
                    eimer[z][label].append(fwd)
                    if rr is not None:
                        eimer_R[z][label].append(rr)

    ergebnis = {"baseline": {h: _stats(baseline[h]) for h, _ in HORIZONTE}}
    for label, _ in HORIZONTE:
        ergebnis["baseline"][label]["avg_R"] = _mean(baseline_R[label])
    for st in eimer:
        ergebnis[st] = {}
        for label, _ in HORIZONTE:
            s = _stats(eimer[st][label])
            s["avg_R"] = _mean(eimer_R[st][label])
            b = ergebnis["baseline"][label]
            if s["n"] and b["win"] is not None:
                s["edge_win"] = round(s["win"] - b["win"], 1)
                s["edge_avg"] = round(s["avg"] - b["avg"], 2)
                if s["avg_R"] is not None and b["avg_R"] is not None:
                    s["edge_R"] = round(s["avg_R"] - b["avg_R"], 2)   # der eigentliche Test
            ergebnis[st][label] = s
    return ergebnis, n_charts


# ---------------------------------------------------------------------------
# FORWARD-LOG: heutige Picks festhalten
# ---------------------------------------------------------------------------
def _logbuch_load():
    if os.path.exists(pfade.PIVOT_LOGBUCH):
        try:
            return json.load(open(pfade.PIVOT_LOGBUCH, encoding="utf-8"))
        except Exception:
            return []
    return []


def _logbuch_save(lb):
    with open(pfade.PIVOT_LOGBUCH, "w", encoding="utf-8") as f:
        json.dump(lb, f, ensure_ascii=False, indent=2)


def _archiv_load():
    """Gereifte Faelle aus frueheren Laeufen, Schluessel 'datum|ticker|status'."""
    if os.path.exists(pfade.PIVOT_FORWARD_ARCHIV):
        try:
            a = json.load(open(pfade.PIVOT_FORWARD_ARCHIV, encoding="utf-8"))
            return a if isinstance(a, dict) else {}
        except Exception:
            return {}
    return {}


def _naechster_werktag(datum):
    """Logdatum -> naechster Werktag ab diesem Tag (Sa/So -> Mo), ohne
    Feiertagskalender. Nur fuer Archiv-Datensaetze von vor 2026-10-04, die
    noch keinen echten Startbar fuehren (siehe evaluate)."""
    try:
        d = datetime.strptime(datum, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return datum
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d.isoformat()


def _archiv_save(archiv):
    with open(pfade.PIVOT_FORWARD_ARCHIV, "w", encoding="utf-8") as f:
        json.dump(archiv, f, ensure_ascii=False, separators=(",", ":"))


def _earnings_tage_map():
    """Ticker -> Tage bis zum naechsten Earnings-Termin (None = kein Termin im
    Pruef-Fenster oder Quelle nicht erreichbar) - dieselbe Extraktion wie
    top_setups.py, hier separat gehalten (Entflechtung, kein Cross-Import)."""
    try:
        signale = json.load(open(pfade.SIGNALS_JSON, encoding="utf-8")).get("treffer", [])
    except Exception:
        return {}
    out = {}
    for e in signale:
        earn = e.get("earnings") or {}
        if earn.get("status") == "termin":
            out[e.get("ticker")] = earn.get("tage")
    return out


def _trend_template_map():
    """Ticker -> Trend-Template bestanden (True/False/None).

    Liegt in signals.json, nicht in pivot.json (der Pivot-Detektor kennt das
    Template nicht) - deshalb wie _earnings_tage_map() separat extrahiert,
    ohne Cross-Import. None = nicht bewertbar (kein RS-Rating, siehe
    scorer.f_trend_template)."""
    try:
        signale = json.load(open(pfade.SIGNALS_JSON, encoding="utf-8")).get("treffer", [])
    except Exception:
        return {}
    return {e.get("ticker"): (e.get("trend_template") or {}).get("pass")
            for e in signale if e.get("trend_template")}


def _inst_trend_map():
    """Ticker -> institutioneller Besitz steigend (True/False/None).

    Wie _trend_template_map() aus signals.json extrahiert (pivot.json kennt
    das Feld nicht). None = nicht bewertbar, weil der Ticker nicht in den
    13F-Daten steht - das betrifft systematisch alle nicht-US-Werte und ist
    ausdruecklich KEIN "Kriterium nicht erfuellt"."""
    try:
        signale = json.load(open(pfade.SIGNALS_JSON, encoding="utf-8")).get("treffer", [])
    except Exception:
        return {}
    out = {}
    for e in signale:
        it = e.get("institutional_trend") or {}
        out[e.get("ticker")] = it.get("erfuellt") if it.get("verfuegbar") else None
    return out


def _underowned_map():
    """Ticker -> (Zufluss-Quadrant True/False/None, Pool-Perzentil).

    Die Breiten-Haelfte von Minervinis Besitz-Kriterium (scorer.f_underowned,
    seit 2026-09-15): True = noch nicht breit besetzt UND neue Adressen
    steigen ein. Sie hat bewusst KEIN Score-Gewicht, solange diese Kohorte
    nicht reif ist - genau dafuer wird sie hier ab sofort mitgeloggt.
    None = keine 13F-Melderzahlen (systematisch alle nicht-US-Werte), wie bei
    _inst_trend_map() ausdruecklich KEIN "Kriterium nicht erfuellt"."""
    try:
        signale = json.load(open(pfade.SIGNALS_JSON, encoding="utf-8")).get("treffer", [])
    except Exception:
        return {}
    out = {}
    for e in signale:
        uo = e.get("underowned") or {}
        if not uo.get("verfuegbar"):
            out[e.get("ticker")] = (None, None)
            continue
        zufluss = (uo.get("richtung") == "neue Adressen"
                   and uo.get("stufe") != "breit gehalten")
        out[e.get("ticker")] = (zufluss, uo.get("pool_pctl"))
    return out


def _top10_vorbereitung(daten, lb, heute):
    """Messfelder je Ticker (top10.log_felder) und letzte Logdaten fuer die
    Erstsignal-/Erstaufnahme-Pruefung. Fehler stoppen das Logbuch nie."""
    t10 = {}
    try:
        signals = json.load(open(pfade.SIGNALS_JSON, encoding="utf-8"))
        ts_pfad = os.path.join(pfade.DATA, "top_setups.json")
        ts = json.load(open(ts_pfad, encoding="utf-8")) if os.path.exists(ts_pfad) else None
        t10 = top10.log_felder(signals, daten, ts)
    except Exception as ex:
        print(f"  ! Top-10-Felder nicht verfuegbar ({ex}) -> Eintraege ohne Top-10-Felder.")
    letzte = {"alle": {}, "top10": {}}
    for e in lb:
        tk, d = e.get("ticker"), e.get("datum") or ""
        if not tk or d >= heute:      # heutige Laeufe nicht als "frueher" zaehlen
            continue
        letzte["alle"][tk] = max(letzte["alle"].get(tk, ""), d)
        if e.get("top10_rang"):
            letzte["top10"][tk] = max(letzte["top10"].get(tk, ""), d)
    letzte["heute"] = heute
    try:
        u = json.load(open(os.path.join(pfade.DATA, "universum.json"), encoding="utf-8"))
        letzte["universum_stand"] = u.get("stand")
    except Exception:
        letzte["universum_stand"] = None
    return t10, letzte


def _erst(letzte_datum, heute):
    if not letzte_datum:
        return True
    try:
        return (datetime.strptime(heute, "%Y-%m-%d") - datetime.strptime(letzte_datum, "%Y-%m-%d")).days > ERST_PAUSE_TAGE
    except ValueError:
        return True


def _kursquelle(cache, symbol, heute):
    """Quelle der Kurse, mit denen der Scorer den Wert heute bewertet hat."""
    chart = (cache or {}).get(f"{symbol}@{heute}") or {}
    return KURSQUELLE if chart.get("quelle") == KURSQUELLE else "eigenabruf"


def _top10_eintrag(t10, letzte, ticker, symbol=None):
    f = t10.get(ticker)
    if not f:
        return {}
    heute = letzte["heute"]
    return {**f,
            "erstsignal": _erst(letzte["alle"].get(ticker), heute),
            "top10_erstaufnahme": bool(f.get("top10_rang")) and _erst(letzte["top10"].get(ticker), heute),
            "kursquelle": _kursquelle(letzte.get("cache"), symbol or ticker, heute), "universum_stand": letzte.get("universum_stand")}


def top10_kohorten(e):
    """Kohorten-Labels des Top-10-Forward-Tests fuer einen Logbuch-Eintrag."""
    pf = e.get("pflicht_ok")
    if pf is None:
        return []
    m = e.get("markt") if e.get("markt") in TOP10_MAERKTE else "andere"
    aus = []
    if e.get("erstsignal"):
        aus.append("TOP10_B_pflicht_ok" if pf else "TOP10_B_pflicht_nein")
        if pf:
            aus.append(f"TOP10_C_rang1_10_{m}" if e.get("top10_rang") else f"TOP10_C_rang11plus_{m}")
        if not e.get("top10_rang"):
            aus.append(f"TOP10_A_rest_{m}")
    if e.get("top10_erstaufnahme"):
        aus.append(f"TOP10_A_top10_{m}")
    return aus


TOP10_STATI = ("TOP10_B_pflicht_ok", "TOP10_B_pflicht_nein") + tuple(
    f"TOP10_{k}_{m}" for m in TOP10_MAERKTE + ("andere",)
    for k in ("A_top10", "A_rest", "C_rang1_10", "C_rang11plus"))


def log_heute():
    if not os.path.exists(pfade.PIVOT_JSON):
        print("Keine pivot.json -> nichts zu loggen.")
        return
    daten = json.load(open(pfade.PIVOT_JSON, encoding="utf-8"))
    earn_map = _earnings_tage_map()
    tt_map = _trend_template_map()
    it_map = _inst_trend_map()
    uo_map = _underowned_map()
    heute = datetime.now().strftime("%Y-%m-%d")
    lb = _logbuch_load()
    t10, ersts = _top10_vorbereitung(daten, lb, heute)
    # Doppel-Pruefung ueber den belegten Handelstag statt das Schreibdatum
    # (seit 2026-10-04, siehe index_vergleich.logbuch_schluessel): Sa-, So- und
    # Mo-Lauf sehen dieselben Freitagskurse und legen nur EINEN Eintrag an.
    bekannt = {index_vergleich.logbuch_schluessel(e, "ticker", "status") for e in lb}
    idx_charts = {}
    try:
        import scorer
        cache = ersts["cache"] = scorer.lade_cache()
        idx_charts = index_vergleich.lade_index_charts(scorer.hole_chart_cached, cache)
        scorer.speichere_cache(cache)
    except Exception as ex:
        # Ohne Index-Chart kein belegter Handelstag - der Eintrag wird dann wie
        # bisher nur mit Logdatum geschrieben, die Auswertung filtert trotzdem.
        print(f"  ! Index-Charts nicht verfuegbar ({ex}) -> Logbuch ohne Handelstag.")
    neu = 0
    for e in daten.get("treffer", []):
        if e.get("pivot_status") not in ("ARMED", "BREAKOUT"):
            continue
        ht = index_vergleich.handelstag_fuer(idx_charts, e.get("markt"),
                                             e.get("yahoo_symbol") or e.get("ticker"))
        kopf = {"datum": heute, "ticker": e.get("ticker"), "status": e.get("pivot_status")}
        if ht:
            kopf["handelstag"] = ht
        key = index_vergleich.logbuch_schluessel(kopf, "ticker", "status")
        if key in bekannt:
            continue
        bekannt.add(key)
        lb.append({
            **({"handelstag": ht} if ht else {}),
            "datum": heute, "ticker": e.get("ticker"),
            "yahoo_symbol": e.get("yahoo_symbol"), "markt": e.get("markt"),
            "status": e.get("pivot_status"), "qualitaet": e.get("qualitaet"),
            "preis_signal": e.get("preis"), "pivot": e.get("pivot"),
            "stop": e.get("stop"),   # seit 2026-08-21, Basis fuer den Exit-Regel-Backtest (_simulate_exit)
            "earnings_tage": earn_map.get(e.get("ticker")),   # seit 2026-08-21, siehe Modul-Docstring
            # SEPA-Abgleich 2026-08-29: vier neue Kriterien, die bislang nicht
            # gemessen wurden. Alle vier sind im Live-Betrieb noch OHNE Wirkung
            # (pivot.GATES / config trend_template.strikt sind aus) - hier wird
            # zunaechst nur die unverzerrte Forward-Kohorte aufgebaut, damit
            # spaeter belegbar ist, ob ein Gate den Ertrag verbessert.
            # Wie beim Earnings-Split gilt: aeltere Logbuch-Eintraege haben
            # diese Felder nicht und bleiben bis zu ihrer Reife in der
            # jeweiligen "unbekannt"-Kohorte (kein rueckwirkendes Backfill).
            "kontraktionen": e.get("kontraktionen"),
            "basis_wochen": e.get("basis_wochen"),
            "follow_through_vol": e.get("follow_through_vol"),
            "tt_pass": tt_map.get(e.get("ticker")),
            # Range der Endkontraktion in Prozent - seit 2026-08-30 mitgeloggt,
            # damit sich auch Minervinis Enge-Vorgabe (3-5 %) als Kohorte
            # messen laesst und nicht nur unsere weichere 12-%-Schwelle.
            "eng_pct": e.get("eng_pct"),
            # Dieselben Messungen auf Hoch/Tief statt Schlusskursen (seit
            # 2026-11-24). Aeltere Eintraege haben die Felder nicht und
            # bleiben ausserhalb der *_hl-Kohorten (kein Backfill).
            "kontraktionen_hl": e.get("kontraktionen_hl"),
            "eng_hl_pct": e.get("eng_hl_pct"),
            # Volumen letzte / erste Kontraktions-Welle (seit 2026-11-24).
            "kontraktion_vol_verh": e.get("kontraktion_vol_verh"),
            # Minervinis Besitz-Richtung (SEC 13F, quartalsweise). None bei
            # nicht-US-Werten - siehe _inst_trend_map().
            "inst_trend": it_map.get(e.get("ticker")),
            # Besitzbreite ("underowned", seit 2026-09-15): Quadrant und
            # Pool-Perzentil - siehe _underowned_map(). Aeltere Eintraege
            # haben die Felder nicht und bleiben bis zu ihrer Reife in der
            # "unbekannt"-Kohorte (kein rueckwirkendes Backfill, wie bei den
            # SEPA-Feldern oben).
            "uo_zufluss": uo_map.get(e.get("ticker"), (None, None))[0],
            "uo_pctl": uo_map.get(e.get("ticker"), (None, None))[1],
            # Top-10-Forward-Test (seit 2026-12-12), siehe Modul-Docstring
            **_top10_eintrag(t10, ersts, e.get("ticker"), e.get("yahoo_symbol")),
            "realisiert": None,        # wird von --evaluate gefuellt
        })
        if (t10.get(e.get("ticker")) or {}).get("top10_rang"):
            ersts["top10"][e.get("ticker")] = heute
        ersts["alle"][e.get("ticker")] = heute
        neu += 1
    # Aufbewahrung nach ALTER statt nach Eintragszahl (seit 2026-09-13). Die
    # fruehere Kappe "lb[-N:]" skalierte mit der Treffermenge: bei ~417
    # Hebel- bzw. ~172 Pivot-Eintraegen je Tag behielt sie in der Cloud nur
    # 12 bzw. 29 Tage und loeschte Episoden, bevor sie 4W/8W/12W erreichen
    # konnten (Hebel-Backtest dauerhaft n=0, Pivot nie 8W/12W; Pivot-
    # Episoden 02.07.-15.08.2026 dadurch unwiederbringlich verloren).
    # 120 Tage = laengster Horizont (78 Kalendertage) plus Puffer. Seit
    # 2026-09-22 kostet diese Kappe keine Evidenz mehr: gereifte Faelle stehen
    # dauerhaft in pfade.PIVOT_FORWARD_ARCHIV und werden in evaluate() von dort
    # weiter mitgezaehlt. Das Logbuch bleibt bewusst klein - es wird bei JEDEM
    # Lauf komplett neu durchgerechnet, das Archiv nicht.
    aufbewahrung_tage = 120
    grenze = (datetime.now().date() - timedelta(days=aufbewahrung_tage)).isoformat()
    lb = [e for e in lb if (e.get("datum") or "") >= grenze]
    _logbuch_save(lb)
    print(f"Forward-Logbuch: {neu} neue Picks ergaenzt (gesamt {len(lb)}).")


# ---------------------------------------------------------------------------
# EVALUATE: gereifte Logbuch-Picks ueber feste Fenster (seit 2026-09-13)
# ---------------------------------------------------------------------------
def _bucket(elapsed_tage):
    """Kalendertage -> Horizont-Label (oder None, wenn noch nicht reif)."""
    if elapsed_tage >= 78:
        return "12W"
    if elapsed_tage >= 50:
        return "8W"
    if elapsed_tage >= 21:
        return "4W"
    return None


def _simulate_exit(chart, entry_datum, entry_preis, stop):
    """Duenner Wrapper um exit_simulation.simuliere() - die Logik selbst liegt
    seit 2026-09-12 dort (gemeinsame Konvention fuer alle Engines, siehe
    Systempruefung Punkt 4). Hier wird der Pivot-eigene Stop aus dem Logbuch
    uebergeben (Swing-Low, seit 2026-08-21 mitgeschrieben) statt des
    prozentualen Stops, den Kohorten ohne eigenes Stop-Feld verwenden."""
    return exit_simulation.simuliere(chart, entry_datum, entry_preis, stop)


def _warn_tage():
    try:
        cfg = json.load(open(pfade.CONFIG, encoding="utf-8"))
        return (cfg.get("earnings") or {}).get("warn_tage", 10)
    except Exception:
        return 10


def _ablegen(eimer, eimer_edge, kohorte, bk, ret, edge):
    """Legt einen Pick in seine Kohorte - und, wenn der Index-Zeitraum
    bestimmbar war, denselben Pick zusaetzlich in die Edge-Kohorte. Bewusst
    eine Funktion statt zweier Aufrufe an jeder der ~20 Ablagestellen: sonst
    waere frueher oder spaeter eine Kohorte ohne Index-Zahl geblieben."""
    eimer[kohorte][bk].append(ret)
    if edge is not None:
        eimer_edge[kohorte][bk].append(edge)


def _ablegen_alle(eimer, eimer_edge, kohorte, erreicht):
    """Feste Fenster (seit 2026-09-13, Systempruefung Punkt 2): eine Episode
    zaehlt in JEDEM Horizont, den sie erreicht hat - nicht mehr nur im
    reifsten. erreicht = [(horizont, return, edge), ...]."""
    for h, r, ed in erreicht:
        _ablegen(eimer, eimer_edge, kohorte, h, r, ed)


def evaluate():
    try:
        import scorer
    except Exception as ex:
        print(f"  ! scorer-Import fehlgeschlagen ({ex}) -> kein Yahoo-Abruf moeglich.")
        return {}, []
    lb = _logbuch_load()
    if not lb:
        print("Forward-Logbuch leer -> erst --log sammeln lassen.")
        return {}, []
    cache = scorer.lade_cache()
    heute = datetime.now().date()
    warn = _warn_tage()
    # Index-Vergleich (seit 2026-09-12, Systempruefung Punkt 5): jede Kohorte
    # bekommt parallel zum Absolut-Return den Vorsprung gegenueber dem
    # Leitindex ihres Marktes - ohne den sagt eine Trefferquote nur, wie der
    # Markt im selben Zeitraum lief.
    idx_charts = index_vergleich.lade_index_charts(scorer.hole_chart_cached, cache)
    # Qualitaets-Split (seit 2026-07-24): Basis fuer die Kalibrierung von
    # config.pivot.armed_schwelle - zeigt, ob hohe qualitaet-Werte forward
    # tatsaechlich besser laufen (erst ab ~8 Picks je Kohorte aussagekraeftig).
    basis_stati = ("BREAKOUT", "ARMED")
    qual_stati = ("ARMED_q70+", "ARMED_q<70")
    # Earnings-Fenster-Split (seit 2026-08-21, siehe Modul-Docstring): prueft
    # je Pivot-Status getrennt (sonst wuerde der ARMED/BREAKOUT-Unterschied den
    # Earnings-Effekt ueberdecken), ob ein Kauf nahe an Earnings tatsaechlich
    # schlechter ausgeht als einer mit sicherem Abstand.
    earn_stati = ("ARMED_earnings_nah", "ARMED_earnings_fern",
                  "BREAKOUT_earnings_nah", "BREAKOUT_earnings_fern")
    # Exit-Regel-Backtest (seit 2026-08-21, siehe Modul-Docstring): eigene
    # Kohorten je Status fuer "Staffel" (simulierter T1/T2/T3-Ausstieg) vs.
    # "Hold" (einfach bis zum selben 78-Tage-Stichtag halten) - beide nur im
    # "12W"-Slot befuellt, da die Simulation inhaerent ein fixer 78-Tage-Test
    # ist (keine 4W/8W-Zwischenstaende).
    exit_stati = ("ARMED_exit_staffel", "ARMED_exit_hold",
                  "BREAKOUT_exit_staffel", "BREAKOUT_exit_hold")
    # SEPA-Abgleich 2026-08-29: je Kriterium eine Ja/Nein-Kohorte, getrennt
    # nach Pivot-Status (sonst ueberdeckt der ARMED/BREAKOUT-Unterschied den
    # gesuchten Effekt - dieselbe Logik wie beim Earnings-Split). Erst wenn
    # eine Kohorte SCHWELLE_PUSH erreicht UND besser laeuft, darf das
    # zugehoerige Gate in pivot.GATES scharf geschaltet werden.
    sepa_stati = tuple(
        f"{st}_{k}" for st in basis_stati for k in (
            "vcp_ge2", "vcp_lt2",              # >= KONTRAKTION_MIN Kontraktionen?
            "basis_ge7w", "basis_lt7w",        # >= BASIS_MIN_WOCHEN Konsolidierung?
            "tt_pass", "tt_fail",              # Trend Template 8/8 bestanden?
            # Minervinis EIGENE Zahlen als zweite, strengere Teilung (seit
            # 2026-08-30). Ohne sie beantworten die Kohorten oben nur, ob
            # UNSERE gewaehlten Schwellen etwas bringen - nicht, ob seine
            # strengeren richtig waeren. Beide Teilungen laufen bewusst
            # parallel, damit sich hinterher vergleichen laesst, welche
            # Schwelle besser trennt.
            "vcp_ge3", "vcp_lt3",              # Minervini: 3-4 Kontraktionen
            "eng_le5", "eng_gt5",              # Minervini: Endkontraktion 3-5 %
            "insttrend_ja", "insttrend_nein",  # institutioneller Besitz steigend?
            # Breite statt nur Richtung (seit 2026-09-15): noch nicht breit
            # besetzt UND neue Adressen steigen ein ("underowned"). Erst wenn
            # diese Kohorte SCHWELLE_PUSH erreicht UND besser laeuft, darf die
            # Breite ein Score-Gewicht bekommen - vorher ist sie ein Messfeld.
            "uo_ja", "uo_nein",
            # Minervinis Schwellen auf Hoch/Tief gemessen (seit 2026-11-24).
            # Laufen parallel zu vcp_ge3/eng_le5 (Schlusskurse): gleiche
            # Schwellen, andere Datenquelle.
            "vcp_hl_ge3", "vcp_hl_lt3",
            "eng_hl_le5", "eng_hl_gt5",
            # Volumen je Kontraktion (seit 2026-11-24): letzte Welle
            # leiser als die erste (ab) oder nicht (auf).
            "volk_ab", "volk_auf",
        )
    ) + ("BREAKOUT_ft_ok", "BREAKOUT_ft_schwach")   # Folgevolumen nur bei Ausbruechen sinnvoll
    eimer = {s: {h: [] for h, _ in HORIZONTE}
             for s in basis_stati + qual_stati + earn_stati + exit_stati + sepa_stati + TOP10_STATI}
    # Parallelstruktur fuer den Index-Vorsprung, gleiche Schluessel (siehe
    # _ablegen). Die beiden exit_-Kohorten bleiben bewusst leer: sie messen
    # gegen einen festen Stichtag, ihr Index-Bezug steckt in score_backtest.py
    # (strategie_sim.vs_index) und waere hier eine andere Rechnung.
    eimer_edge = {s: {h: [] for h, _ in HORIZONTE}
                  for s in basis_stati + qual_stati + earn_stati + exit_stati + sepa_stati + TOP10_STATI}
    # Einzelfaelle (seit 2026-08): dieselben Belege wie eimer, aber ticker-
    # scharf statt aggregiert - Basis fuer die "Fundstellen"-Ansicht im
    # Backtest-Report (dashboard.html hat sonst keinen Zugriff auf das lokale,
    # nie synchronisierte Forward-Logbuch in ~/Library/Application Support).
    einzelfaelle = []
    haerte = index_vergleich.Haertetest(idx_charts)
    aktuell = {}
    charts = {}   # sym -> voller Chart-Dict (closes/highs/lows/dates), fuer _simulate_exit
    # Archiv (seit 2026-09-22): siehe pfade.PIVOT_FORWARD_ARCHIV. "gesehen"
    # merkt sich, welche Faelle in DIESEM Lauf schon aus dem Logbuch kamen -
    # nur die uebrigen werden unten aus dem Archiv nachgereicht, sonst zaehlte
    # dieselbe Episode doppelt.
    archiv = _archiv_load()
    gesehen = set()
    # Dubletten-Filter (seit 2026-10-04, siehe index_vergleich.ist_dublette):
    # eine Episode je Ticker, Status und Startbar - Sa/So/Mo bzw. Feiertag +
    # Folgetag zaehlten vorher mehrfach mit identischem Ergebnis. Die Dublette
    # bleibt im Logbuch stehen; ihr Archiv-Datensatz (falls schon angelegt)
    # bekommt "dublette_von" und wird unten nicht mehr nachgereicht.
    global DUBLETTEN, HAERTETEST
    DUBLETTEN = 0
    episoden = set()
    erster_schluessel = {}   # (ticker, status, startbar) -> Archiv-Schluessel der gezaehlten Episode
    for e in lb:
        try:
            tage = (heute - datetime.strptime(e["datum"], "%Y-%m-%d").date()).days
        except Exception:
            continue
        if e.get("status") not in basis_stati:
            continue
        sym = e.get("yahoo_symbol") or e.get("ticker")
        if sym not in charts:
            charts[sym] = scorer.hole_chart_cached(sym, cache) or {}
        # Feste Fenster (seit 2026-09-13, Systempruefung Punkt 2): Rendite vom
        # Signalkurs bis zum Schlusskurs genau 21/50/78 Kalendertage spaeter,
        # nicht mehr "bis heute". Die Episode zaehlt in jedem erreichten
        # Horizont; bk/ret/edge meinen den laengsten davon (Einzelfall-Liste).
        start = index_vergleich.start_datum(e)
        rets = index_vergleich.fenster_returns(charts[sym], start, e.get("preis_signal"))
        bk, ret = index_vergleich.laengster_horizont(rets)
        if bk is None:
            continue
        edges = index_vergleich.fenster_edges(idx_charts, e.get("markt"), start, rets,
                                              pick_chart=charts[sym], ticker=sym)
        erreicht = [(h, r, edges[h]) for h, r in rets.items() if r is not None]
        edge = edges[bk]
        # Feste Werte aendern sich nie mehr; das alte Format {horizont,
        # return_pct, stand} ("bis heute") wird dabei einfach ueberschrieben.
        e["realisiert"] = {h: round(r * 100, 2) for h, r, _ in erreicht}
        e["realisiert"]["stand"] = heute.strftime("%Y-%m-%d")

        schluessel = f"{e['datum']}|{e['ticker']}|{e['status']}"
        startbar = index_vergleich.episoden_start(charts[sym], start)
        if index_vergleich.ist_dublette(episoden, charts[sym], start, sym, e["status"]):
            DUBLETTEN += 1
            gesehen.add(schluessel)
            if schluessel in archiv:
                archiv[schluessel]["dublette_von"] = erster_schluessel.get(
                    (e["ticker"], e["status"], startbar))
            continue
        erster_schluessel[(e["ticker"], e["status"], startbar)] = schluessel

        # lege() statt _ablegen_alle(): legt zusaetzlich fest, WELCHEN Kohorten
        # diese Episode angehoert. Ohne diese Liste liesse sich ein Fall, der
        # spaeter aus dem Logbuch faellt, nicht mehr einsortieren - die
        # Kriterienfelder waeren dann naemlich mit weg.
        kohorten = []
        beta = haerte.beta(e.get("markt"), charts[sym], start, sym)

        def lege(label):
            kohorten.append(label)
            if label in HAERTETEST_KOHORTEN:
                haerte.lege(label, startbar, rets, edges, beta)
            _ablegen_alle(eimer, eimer_edge, label, erreicht)

        lege(e["status"])
        if e["status"] == "ARMED" and e.get("qualitaet") is not None:
            lege("ARMED_q70+" if e["qualitaet"] >= 70 else "ARMED_q<70")
        et = e.get("earnings_tage")
        nah = et is not None and 0 <= et <= warn
        lege(f"{e['status']}_earnings_{'nah' if nah else 'fern'}")

        # --- SEPA-Kriterien (2026-08-29) --------------------------------
        # Fehlt ein Feld (Eintrag von vor diesem Umbau), wird NICHT einsortiert
        # - lieber eine kleinere, saubere Kohorte als eine, in der "unbekannt"
        # stillschweigend als "nein" zaehlt und das Ergebnis verfaelscht.
        # Schwellen kommen aus pivot.py, NICHT als Zahlen hierher kopiert: die
        # Kohorte muss exakt dort teilen, wo das spaetere Gate greift. Zwei
        # unabhaengig gepflegte Zahlen wuerden sonst still auseinanderlaufen
        # und man wuerde ein Gate anhand einer Kohorte belegen, die eine
        # andere Frage beantwortet.
        kt = e.get("kontraktionen")
        if kt is not None:
            eng = kt >= pivot.KONTRAKTION_MIN
            lege(f"{e['status']}_vcp_{'ge2' if eng else 'lt2'}")
            streng = kt >= pivot.KONTRAKTION_MIN_STRENG
            lege(f"{e['status']}_vcp_{'ge3' if streng else 'lt3'}")
        ep = e.get("eng_pct")
        if ep is not None:
            schmal = ep <= pivot.ENG_MAX_STRENG * 100     # eng_pct ist in Prozent
            lege(f"{e['status']}_eng_{'le5' if schmal else 'gt5'}")
        bw = e.get("basis_wochen")
        if bw is not None:
            lang = bw >= pivot.BASIS_MIN_WOCHEN
            lege(f"{e['status']}_basis_{'ge7w' if lang else 'lt7w'}")
        kt_hl = e.get("kontraktionen_hl")
        if kt_hl is not None:
            lege(f"{e['status']}_vcp_hl_{'ge3' if kt_hl >= pivot.KONTRAKTION_MIN_STRENG else 'lt3'}")
        ep_hl = e.get("eng_hl_pct")
        if ep_hl is not None:
            lege(f"{e['status']}_eng_hl_{'le5' if ep_hl <= pivot.ENG_MAX_STRENG * 100 else 'gt5'}")
        vk = e.get("kontraktion_vol_verh")
        if vk is not None:
            lege(f"{e['status']}_volk_{'ab' if vk < pivot.VOL_KONTRAKTION_MAX else 'auf'}")
        tt = e.get("tt_pass")
        if tt is not None:
            lege(f"{e['status']}_tt_{'pass' if tt else 'fail'}")
        it = e.get("inst_trend")
        if it is not None:
            lege(f"{e['status']}_insttrend_{'ja' if it else 'nein'}")
        uo = e.get("uo_zufluss")
        if uo is not None:
            lege(f"{e['status']}_uo_{'ja' if uo else 'nein'}")
        ft = e.get("follow_through_vol")
        if ft is not None and e["status"] == "BREAKOUT":
            lege("BREAKOUT_ft_ok" if ft >= pivot.FT_VOL_MIN else "BREAKOUT_ft_schwach")
        # Top-10-Forward-Test (seit 2026-12-12): nur Erstsignale/Erstaufnahmen
        for label in top10_kohorten(e):
            lege(label)

        # Exit-Regel-Backtest: einmalig berechnen und dauerhaft im Logbuch-
        # Eintrag cachen (wie "realisiert") - kein erneutes Nachrechnen bei
        # spaeteren Laeufen, siehe Modul-Docstring.
        if e.get("exit_sim") is None and e.get("stop") is not None:
            sim = _simulate_exit(charts.get(sym) or {}, start, e["preis_signal"], e["stop"])
            if sim is not None:
                e["exit_sim"] = sim
        if e.get("exit_sim") is not None:
            sim = e["exit_sim"]
            # "blended_return": Schluesselname vor 2026-09-12, kann in schon
            # gecachten Logbuch-Eintraegen stehen (exit_sim wird nie neu berechnet).
            staffel = sim.get("strategie_return", sim.get("blended_return"))
            eimer[f"{e['status']}_exit_staffel"]["12W"].append(staffel / 100)
            eimer[f"{e['status']}_exit_hold"]["12W"].append(sim["hold_return"] / 100)

        einzelfaelle.append({
            "ticker": e["ticker"], "yahoo_symbol": sym, "status": e["status"],
            "qualitaet": e.get("qualitaet"), "datum": e["datum"],
            "handelstag": e.get("handelstag"),
            "preis_signal": e["preis_signal"], "horizont": bk,
            "return_pct": round(ret * 100, 2),
            "edge_idx_pct": round(edge * 100, 2) if edge is not None else None,
            "fenster": {h: round(r * 100, 2) for h, r, _ in erreicht},
            "earnings_tage": et,
            "exit_sim": e.get("exit_sim"),
            "kontraktionen": kt, "basis_wochen": bw,
            "follow_through_vol": e.get("follow_through_vol"), "tt_pass": tt,
            "eng_pct": e.get("eng_pct"), "inst_trend": it,
            "uo_zufluss": uo, "uo_pctl": e.get("uo_pctl"),
            "kontraktionen_hl": kt_hl, "eng_hl_pct": ep_hl,
            "kontraktion_vol_verh": vk,
            # je Horizont (seit 2026-12-12, Rat des Skeptikers): edge_idx_pct oben gilt nur
            # fuer den laengsten erreichten Horizont
            "fenster_edge": {h: round(ed * 100, 2) for h, _, ed in erreicht if ed is not None},
            "markt": e.get("markt"),
            **{k: e.get(k) for k in ("pflicht_ok", "top10_rang", "rang_unter_bestanden", "top10_bestanden_n", "erstsignal",
                    "top10_erstaufnahme", "marktampel", "score", "rs_rating", "kursquelle", "gewinn_trend", "drei_daumen")},
        })

        # Archiv fortschreiben. Der Eintrag wird bei jedem Lauf ueberschrieben,
        # solange die Episode im Logbuch steht - die spaetere Fassung ist immer
        # die vollstaendigere (8W/12W kommen erst mit der Zeit dazu). Wenn die
        # Episode nach 120 Tagen aus dem Logbuch faellt, sind alle Fenster
        # (laengstens 78 Tage) laengst final.
        gesehen.add(schluessel)
        archiv[schluessel] = {
            "status": e["status"], "ticker": e["ticker"],
            # Startbar (seit 2026-10-04): Episoden-Schluessel fuer die
            # Dubletten-Pruefung, auch nachdem der Fall aus dem Logbuch faellt.
            "start": startbar,
            "kohorten": kohorten,
            "fenster": {h: r for h, r, _ in erreicht},
            "fenster_edge": {h: ed for h, _, ed in erreicht if ed is not None},
            # seit 2026-12-29: nach 120 Tagen wird der Chart nicht mehr geholt
            "beta": beta,
            "exit_sim": e.get("exit_sim"),
            "kontraktionen": kt, "basis_wochen": bw, "eng_pct": e.get("eng_pct"),
            "kontraktionen_hl": kt_hl, "eng_hl_pct": ep_hl,
            "kontraktion_vol_verh": vk,
            "tt_pass": tt, "inst_trend": it,
            "follow_through_vol": e.get("follow_through_vol"),
            # Top-10-Felder (seit 2026-12-12) auch im Archiv, damit spaetere Rohtests
            # ueber mehr als 120 Tage moeglich sind
            "markt": e.get("markt"),
            **{k: e.get(k) for k in ("pflicht_ok", "top10_rang", "rang_unter_bestanden", "top10_bestanden_n", "erstsignal",
                    "top10_erstaufnahme", "marktampel", "score", "rs_rating", "kursquelle", "gewinn_trend", "drei_daumen")},
        }

    episoden_archiv = set(erster_schluessel)
    # Faelle, die inzwischen aus dem 120-Tage-Logbuch gefallen sind, kommen
    # hier zurueck in die Aggregate. Ohne diesen Block waere der Forward-Test
    # ein rollierendes Fenster: alte Evidenz ginge genauso schnell verloren,
    # wie neue dazukommt, und n liefe gegen eine feste Decke statt zu wachsen.
    # Die Einzelfall-Liste bleibt bewusst rollierend - sie haengt an der
    # oeffentlichen pivot_backtest.json, die nicht unbegrenzt wachsen soll.
    nachgereicht = 0
    for schluessel, rec in archiv.items():
        if schluessel in gesehen:
            continue
        if "dublette_von" in rec:
            continue
        # Auch unter den nachgereichten Faellen nur eine Episode je Startbar.
        # Datensaetze von vor 2026-10-04 ohne "start" naehern ihn ueber den
        # naechsten Werktag ab Logdatum (ohne Feiertage) - die Faelle sind
        # mindestens 120 Tage alt, ihr Chart wird dafuer nicht mehr geholt.
        startbar = rec.get("start") or _naechster_werktag(schluessel.split("|")[0])
        ek = (rec.get("ticker"), rec.get("status"), startbar)
        if ek in episoden_archiv:
            DUBLETTEN += 1
            continue
        episoden_archiv.add(ek)
        erreicht_alt = [(h, r, rec.get("fenster_edge", {}).get(h))
                        for h, r in (rec.get("fenster") or {}).items()]
        if not erreicht_alt:
            continue
        for label in rec.get("kohorten", []):
            if label in eimer:
                _ablegen_alle(eimer, eimer_edge, label, erreicht_alt)
            # Datensaetze von vor 2026-12-29 haben kein "beta" -> n_ohne_beta
            if label in HAERTETEST_KOHORTEN:
                haerte.lege(label, startbar, rec.get("fenster") or {},
                            rec.get("fenster_edge") or {}, rec.get("beta"))
        sim = rec.get("exit_sim")
        st_alt = rec.get("status")
        if sim and f"{st_alt}_exit_staffel" in eimer:
            staffel = sim.get("strategie_return", sim.get("blended_return"))
            if staffel is not None and sim.get("hold_return") is not None:
                eimer[f"{st_alt}_exit_staffel"]["12W"].append(staffel / 100)
                eimer[f"{st_alt}_exit_hold"]["12W"].append(sim["hold_return"] / 100)
        nachgereicht += 1

    scorer.speichere_cache(cache)
    _logbuch_save(lb)
    _archiv_save(archiv)
    if nachgereicht:
        print(f"Forward-Archiv: {nachgereicht} gereifte Faelle ausserhalb des "
              f"Logbuchs mitgezaehlt (Archiv gesamt {len(archiv)}).")
    HAERTETEST = haerte.auswertung()
    fr = {st: {h: index_vergleich.ergaenze_edge(_stats(eimer[st][h]), eimer_edge[st][h])
               for h, _ in HORIZONTE} for st in eimer}
    return fr, einzelfaelle


SCHWELLE_PUSH = 8        # ab so vielen gereiften Picks je Kohorte gilt der Test als "reif"


def _eval_state_load():
    if os.path.exists(pfade.PIVOT_EVAL_STATE):
        try:
            return json.load(open(pfade.PIVOT_EVAL_STATE, encoding="utf-8"))
        except Exception:
            return {}
    return {}


def push_reife(fr):
    """Push, sobald eine Kohorte (Status×Horizont) genug gereifte Picks hat —
    so meldet sich der Forward-Test nach ~6-8 Wochen von selbst. Anti-Spam:
    pro Kohorte nur beim ersten Erreichen der Schwelle bzw. wenn n sich ~verdoppelt."""
    state = _eval_state_load()
    # Seit 2026-09-13 feste Fenster: eine Episode zaehlt in jedem erreichten
    # Horizont, 8W/12W fuellen sich beim ersten Lauf schlagartig. Unter dem
    # alten Schluessel "gepusht" loeste das sofort einen Push-Schwall aus,
    # obwohl nur die Messmethode gewechselt hat. Deshalb ein eigener
    # Schluessel, der beim ersten Lauf OHNE Push mit den aktuellen n
    # vorbelegt wird - gepusht wird erst bei echtem spaeteren Wachstum.
    if "gepusht_fenster" not in state:
        state["gepusht_fenster"] = {
            f"{st}_{label}": (fr[st][label].get("n") or 0)
            for st in fr for label, _ in HORIZONTE
            if (fr[st][label].get("n") or 0) >= SCHWELLE_PUSH}
        state["stand"] = datetime.now().strftime("%Y-%m-%d")
        with open(pfade.PIVOT_EVAL_STATE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        print(f"Forward-Test: Umstellung auf feste Fenster - Push-Zustand mit "
              f"{len(state['gepusht_fenster'])} reifen Kohorten vorbelegt, kein Push.")
        return
    pushed = state["gepusht_fenster"]    # key 'STATUS_HOR' -> zuletzt gepushtes n
    zeilen, neu = [], False
    for st in fr:
        for label, _ in HORIZONTE:
            s = fr[st][label]
            n = s.get("n") or 0
            if n < SCHWELLE_PUSH:
                continue
            key = f"{st}_{label}"
            last = pushed.get(key, 0)
            if last == 0 or n >= 1.5 * last:      # erstmals reif oder deutlich gewachsen
                zeilen.append(f"{'🎯' if st=='ARMED' else '🚀'} {st} {label}: "
                              f"n={n} Win {s['win']}% Ø{s['avg']:+}% ØR {s.get('avg_R')}")
                pushed[key] = n
                neu = True
    if not neu:
        print("Forward-Test: keine neue Reife-Schwelle erreicht -> kein Push.")
        return
    try:
        import notify
        c = notify.lade_config()
        b = c.get("benachrichtigung", {})
        thema, server = b.get("ntfy_thema", ""), b.get("ntfy_server", "https://ntfy.sh")
        # Der Zustand laeuft auch ohne Push weiter, sonst kaeme beim
        # Wiedereinschalten ein Schwall alter Meldungen.
        if not notify.markt_pushes(b):
            print("Markt-Pushes sind aus, neue Reife nur im Log:\n  " + "\n  ".join(zeilen))
        elif thema and "NOCH" not in thema.upper():
            notify.sende_ntfy(server, thema, "📊 Pivot-Forward-Test reif",
                              "\n".join(zeilen) + "\n(realisiert, unverzerrt — jetzt aussagekraeftig)",
                              tags="bar_chart", prio="default")
            print("Push gesendet:\n  " + "\n  ".join(zeilen))
    except Exception as ex:
        print(f"  ! Push fehlgeschlagen: {ex}")
    state["gepusht_fenster"] = pushed
    state["stand"] = datetime.now().strftime("%Y-%m-%d")
    with open(pfade.PIVOT_EVAL_STATE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
def _schreibe_backtest(out):
    """JSON + window.PIVOT_BACKTEST_DATA-Fallback (file://-Zugriff ohne Server),
    analog pivot_screener.py::schreibe()."""
    with open(pfade.PIVOT_BACKTEST, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    with open(pfade.PIVOT_BACKTEST_JS, "w", encoding="utf-8") as f:
        f.write("window.PIVOT_BACKTEST_DATA = ")
        json.dump(out, f, ensure_ascii=False)
        f.write(";")


# ---------------------------------------------------------------------------
def _druck_tabelle(titel, block, mit_edge=False):
    """mit_edge: Delta gegen die RETRO-BASELINE (zufaelliger Uptrend-Tag).
    Davon streng zu unterscheiden sind die Spalten ØvsIdx/>Idx% - der
    Vorsprung gegenueber dem MARKT-INDEX (edge_idx_*, seit 2026-09-12,
    Systempruefung Punkt 5). Sie erscheinen automatisch, sobald eine Kohorte
    einen Index-Bezug hat, und gelten fuer den Forward-Test."""
    print(f"\n{titel}")
    hat_idx = any(("edge_idx_avg" in block[st][h])
                  for st in block if st != "baseline"
                  for h, _ in HORIZONTE)
    print(f"{'Status':26s}{'Hor':5s}{'n':>6s}{'Win%':>7s}{'Ø%':>7s}{'ØR':>6s}"
          + ("   ΔWin   ΔØ%    ΔR" if mit_edge else "")
          + ("   ØvsIdx  >Idx%" if hat_idx else ""))
    for st in block:
        if st == "baseline":
            continue
        for label, _ in HORIZONTE:
            s = block[st][label]
            if not s["n"]:
                continue
            zeile = (f"{st:26s}{label:5s}{s['n']:6d}{(s['win'] or 0):7.1f}"
                     f"{(s['avg'] or 0):7.2f}{(s.get('avg_R') or 0):6.2f}")
            if mit_edge and "edge_win" in s:
                zeile += (f"  {s['edge_win']:+6.1f}{s['edge_avg']:+7.2f}"
                          f"{(s.get('edge_R') or 0):+6.2f}")
            if hat_idx:
                ia, iw = s.get("edge_idx_avg"), s.get("edge_idx_win")
                zeile += (f"{ia:+9.2f}{iw:7.1f}" if ia is not None else f"{'–':>9s}{'–':>7s}")
            print(zeile)
    if "baseline" in block:
        print("  Baseline (alle Uptrend-Tage):")
        for label, _ in HORIZONTE:
            b = block["baseline"][label]
            if b["n"]:
                print(f"  {'(Base)':10s}{label:5s}{b['n']:6d}{(b['win'] or 0):7.1f}"
                      f"{(b['avg'] or 0):7.2f}{(b.get('avg_R') or 0):6.2f}")


def main():
    args = sys.argv[1:]

    if "--log" in args:
        log_heute()
        return

    if "--evaluate" in args:
        fr, einzelfaelle = evaluate()
        if fr and "--nopush" not in args:
            push_reife(fr)
        bestand = {}
        if os.path.exists(pfade.PIVOT_BACKTEST):
            try:
                bestand = json.load(open(pfade.PIVOT_BACKTEST, encoding="utf-8"))
            except Exception:
                bestand = {}
        bestand["forward_realisiert"] = fr
        bestand["forward_einzelfaelle"] = einzelfaelle
        bestand["forward_stand"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        bestand["forward_dubletten_gefiltert"] = DUBLETTEN
        bestand["top10_test"] = TOP10_HAUPTVERGLEICH
        bestand["haertetest"] = index_vergleich.haertetest_block(HAERTETEST)
        _schreibe_backtest(bestand)
        if fr:
            _druck_tabelle("=== FORWARD realisiert (unverzerrt, reift ueber Zeit) ===", fr)
        if DUBLETTEN:
            print(f"Dubletten herausgefiltert (gleicher Starttag): {DUBLETTEN}")
        print(f"\nGespeichert: {pfade.PIVOT_BACKTEST} ({len(einzelfaelle)} Einzelfaelle)")
        return

    # Default: RETRO
    ergebnis, n = retro()
    out = {
        "erstellt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "modus": "retrospektiv_walkforward",
        "bias_hinweis": ("Universum = heutige Momentum-Auswahl (signals.json). Diese "
                         "Aktien sind hier, WEIL sie zuletzt liefen -> absolute "
                         "Win-Raten sind nach oben verzerrt. Aussagekraeftig ist nur "
                         "der DELTA gegen die Baseline (zufaelliger Uptrend-Tag "
                         "derselben Aktien)."),
        "n_charts": n,
        "schritt_tage": RETRO_STEP,
        "ergebnis": ergebnis,
    }
    # forward_realisiert/-einzelfaelle stammen aus --evaluate - beim RETRO-Lauf
    # (der taeglich VOR --evaluate laeuft, siehe run.py) nicht ueberschreiben,
    # falls schon vorhanden.
    if os.path.exists(pfade.PIVOT_BACKTEST):
        try:
            alt = json.load(open(pfade.PIVOT_BACKTEST, encoding="utf-8"))
            for k in ("forward_realisiert", "forward_einzelfaelle", "forward_stand",
                      "forward_dubletten_gefiltert", "haertetest"):
                if k in alt:
                    out[k] = alt[k]
        except Exception:
            pass
    _schreibe_backtest(out)
    _druck_tabelle(f"=== RETRO Walk-Forward ueber {n} Charts (Bias: s. Hinweis) ===",
                   ergebnis, mit_edge=True)
    print(f"\nGespeichert: {pfade.PIVOT_BACKTEST}")


if __name__ == "__main__":
    main()
