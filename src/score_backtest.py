#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Trefferquoten-Auswertung fuer den Momentum-Score (Tier A/B).

Der Scorer haelt seit Anfang taeglich alle Treffer ab "Beobachten"-Schwelle
im Logbuch fest (pfade.LOGBUCH, Feld tier seit 2026-07). Dieses Skript ist
das Gegenstueck zu pivot_backtest.py --evaluate, nur fuer den Score selbst:
es beantwortet, OB Tier A (Kauf-Kandidat) nach 4/8/12 Wochen tatsaechlich
besser laeuft als Tier B (Beobachten) - und ob beide ueberhaupt besser
laufen als ihr Markt-Index im selben Zeitraum (edge_idx). Erst mit dieser
Rueckkopplung lassen sich die score_gewichte datengetrieben statt nach
Plausibilitaet setzen.

Methodik:
  - Episoden-Dedupe: ein Ticker steht taeglich im Logbuch, solange er
    Kandidat bleibt -> nur die ERSTE Nennung je (Ticker, Tier)-Episode wird
    gewertet; erst nach EPISODE_LUECKE Tagen Pause zaehlt ein Wiederauftauchen
    als neue Episode (sonst misst man denselben Trade hundertfach).
  - Forward-Return (seit 2026-09-13 feste Fenster): Kurs bei Erstnennung (im
    Logbuch gespeichert) gegen den Schlusskurs genau 21/50/78 Kalendertage
    spaeter; eine Episode zaehlt in jedem erreichten Horizont.
    Unverzerrt, weil die Auswahl VOR dem Ergebnis feststand.
  - edge_idx: Differenz zum Markt-Index (^GSPC/^STOXX) im selben Zeitraum
    (Handelstage-Offset ~ Kalendertage * 5/7 - Naeherung, fuer Kohorten-
    Statistik ausreichend). Ohne diesen Abzug saehe in einem Bullenmarkt
    JEDER Score gut aus.

Strategie-Spur (seit 2026-09-12, Systempruefung Punkt 4): Alles oben misst,
was das SIGNAL gebracht haette (kaufen und liegen lassen bis heute) - real
gehandelt wird aber mit 8-%-Stop und gestaffelter Gewinnmitnahme. Die stark
negativen 12W-Zahlen (-11,5 % bei Tier A) entstehen deshalb zu einem
unbekannten Teil aus Positionen, die laengst ausgestoppt gewesen waeren.
exit_simulation.py rechnet dieselben Episoden zusaetzlich MIT Risikomanagement
durch (Konventionen dort dokumentiert, aus den 252 realen Trades abgelesen)
und stellt beides nebeneinander:
  ergebnis[tier]["12W"]["strategie_sim"] = {strategie, hold, vorsprung_avg,
                                            gestoppt_pct, t1/t2/t3_pct,
                                            mfe/mae_median, n}
Nur der 12W-Slot: die Simulation ist inhaerent ein fixer 78-Tage-Test, es
gibt keine 4W/8W-Zwischenstaende. WICHTIG fuer den Vergleich - "strategie"
und "hold" darin messen beide gegen denselben festen Stichtag (Signaltag +
78 Tage), die uebrigen Zahlen dieser Datei dagegen gegen "heute"; nur die
beiden Simulationswerte sind daher direkt miteinander vergleichbar.

Teilt den Tages-Yahoo-Cache mit dem Scorer -> direkt nach einem Scorer-Lauf
kosten fast alle Kursabrufe nichts. Laeuft deshalb taeglich in run.py mit.

Ausgabe: data/score_backtest.json (Dashboard-Panel "Trefferquoten") + Tabelle.

Test:  python3 src/score_backtest.py
"""

import json
import os
import sys
from datetime import datetime, timezone

import exit_simulation
import index_vergleich
import pfade

HORIZONTE = [("4W", 21), ("8W", 50), ("12W", 78)]   # Mindest-KALENDERtage je Kohorte
EPISODE_LUECKE = 30       # Tage ohne Nennung, ab denen ein Ticker als neue Episode zaehlt
INDEX = {"USA": "^GSPC", "Europa": "^STOXX"}
HAERTETEST = {}   # Zusatzauswertung des letzten evaluate() (seit 2026-12-29, index_vergleich.Haertetest)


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


def _bucket(elapsed_tage):
    """Kalendertage -> reifster Horizont (oder None, wenn noch zu jung)."""
    for label, mindest in reversed(HORIZONTE):
        if elapsed_tage >= mindest:
            return label
    return None


def lade_logbuch():
    if not os.path.exists(pfade.LOGBUCH):
        return []
    try:
        return json.load(open(pfade.LOGBUCH, encoding="utf-8"))
    except Exception:
        return []


def episoden(lb, schwellen):
    """Erste Nennung je (Ticker, Tier)-Episode, chronologisch."""
    picks = []
    zuletzt = {}    # (ticker, tier) -> date der letzten Nennung
    for tag in sorted(lb, key=lambda e: e.get("datum") or ""):
        try:
            datum = datetime.strptime(tag["datum"], "%Y-%m-%d").date()
        except Exception:
            continue
        for p in tag.get("treffer", []):
            if not p.get("ticker") or not p.get("preis"):
                continue
            # Aeltere Logbuch-Eintraege (vor 2026-07) haben noch kein tier-Feld
            # -> aus dem gespeicherten Score + aktuellen Schwellen ableiten.
            tier = p.get("tier") or ("A" if p["score"] >= schwellen["kauf_kandidat"] else "B")
            key = (p["ticker"], tier)
            last = zuletzt.get(key)
            if last is None or (datum - last).days > EPISODE_LUECKE:
                picks.append({"ticker": p["ticker"], "tier": tier,
                              "datum": tag["datum"], "preis": p["preis"],
                              "markt": p.get("markt"),
                              # seit 2026-08-02 im Logbuch vorhanden (aeltere Eintraege: leer) -
                              # Basis fuer eine kuenftige Pro-Faktor-Auswertung, siehe Docstring oben.
                              "faktoren": p.get("faktoren")})
            zuletzt[key] = datum
    return picks


def evaluiere(picks):
    global HAERTETEST
    import scorer
    cache = scorer.lade_cache()
    # Index-Charts einmal holen (fuer edge_idx und die Index-Bereinigung der
    # Strategie-Spur - beides ueber feste Fenster, siehe unten)
    idx_charts = index_vergleich.lade_index_charts(scorer.hole_chart_cached, cache)

    charts = {}     # symbol -> volles Chart-Dict (feste Fenster + Strategie-Simulation)
    eimer = {t: {h: [] for h, _ in HORIZONTE} for t in ("A", "B")}
    eimer_edge = {t: {h: [] for h, _ in HORIZONTE} for t in ("A", "B")}
    # Strategie-Spur (seit 2026-09-12, siehe Modul-Docstring): je Tier eine
    # Liste von exit_simulation.simuliere()-Ergebnissen, nur fuer Episoden, die
    # den festen 78-Tage-Stichtag im Chart tatsaechlich erreichen.
    sims = {t: [] for t in ("A", "B")}
    haerte = index_vergleich.Haertetest(idx_charts)
    gewertet = ohne_datumsreihe = 0
    for p in picks:
        if p["tier"] not in eimer:
            continue
        sym = p["ticker"]
        if sym not in charts:
            charts[sym] = scorer.hole_chart_cached(sym, cache) or {}
        chart = charts[sym]
        # Feste Fenster (seit 2026-09-13, Systempruefung Punkt 2): Rendite vom
        # Kurs der Erstnennung bis zum Schlusskurs genau 21/50/78 Kalendertage
        # spaeter - nicht mehr "bis heute". Eine Episode zaehlt damit in JEDEM
        # erreichten Horizont (vorher nur im reifsten, 8W/12W blieben leer),
        # und ihr Wert dort aendert sich nie mehr.
        rets = index_vergleich.fenster_returns(chart, p["datum"], p["preis"])
        if all(r is None for r in rets.values()):
            if chart and not index_vergleich.hat_datumsreihe(chart):
                ohne_datumsreihe += 1
            continue
        gewertet += 1
        edges = index_vergleich.fenster_edges(idx_charts, p.get("markt"), p["datum"], rets,
                                              pick_chart=chart, ticker=sym)
        haerte.lege(p["tier"], index_vergleich.episoden_start(chart, p["datum"]), rets, edges,
                    haerte.beta(p.get("markt"), chart, p["datum"], sym))
        for h, r in rets.items():
            if r is None:
                continue
            eimer[p["tier"]][h].append(r)
            if edges[h] is not None:
                eimer_edge[p["tier"]][h].append(edges[h])
        # Strategie-Spur: Stop 8 % unter Einstieg (das Score-Logbuch fuehrt -
        # anders als das Pivot-Logbuch - kein eigenes Stop-Feld, der
        # prozentuale Stop ist deshalb rueckwirkend auf jede Episode
        # anwendbar). Liefert None, solange der Chart den 78-Tage-Stichtag
        # nicht erreicht - dann bleibt die Episode einfach aus dieser Spur.
        # Stop prozentual zum TATSAECHLICHEN Einstieg (Signaltagsschluss, seit
        # 2026-09-13) - nicht zum geloggten Preis, siehe exit_simulation.simuliere.
        sim = exit_simulation.simuliere(
            chart, p["datum"], p["preis"], None, stop_pct=exit_simulation.STOP_PCT)
        if sim:
            # Index ueber GENAU dasselbe feste Fenster - nur so ist der
            # Strategie-Return als Leistung des Signals lesbar und nicht als
            # Abbild der Marktphase (Systempruefung Punkt 5).
            # An exakt den Handelstagen des Picks (Code-Review 2026-09-13): der
            # Stichtag der Simulation folgt denselben Regeln wie die festen Fenster.
            idx_ret = index_vergleich.index_return_fuer_pick(
                idx_charts, p.get("markt"), chart, p["datum"], exit_simulation.HORIZONT_TAGE,
                ticker=sym)
            if idx_ret is not None:
                sim["index_return"] = round(idx_ret * 100, 2)
            sims[p["tier"]].append(sim)

    scorer.speichere_cache(cache)
    HAERTETEST = haerte.auswertung()
    if ohne_datumsreihe:
        print(f"  {ohne_datumsreihe} Episoden uebersprungen: Chart ohne Datumsreihe "
              "(feste Fenster brauchen sie).")

    ergebnis = {}
    for tier in eimer:
        ergebnis[tier] = {}
        for label, _ in HORIZONTE:
            s = _stats(eimer[tier][label])
            e = _stats(eimer_edge[tier][label])
            if e["n"]:
                s["edge_idx_avg"] = e["avg"]        # Ø-Vorsprung vs. Markt-Index
                s["edge_idx_win"] = e["win"]        # % der Picks, die den Index schlagen
            if label == "12W":
                agg = exit_simulation.aggregiere(sims[tier])
                if agg.get("n"):
                    s["strategie_sim"] = agg
            ergebnis[tier][label] = s
    return ergebnis, gewertet


def main():
    cfg = json.load(open(pfade.CONFIG, encoding="utf-8"))
    schwellen = cfg["score_schwellen"]
    lb = lade_logbuch()
    if not lb:
        # Cloud-Lauf oder frische Maschine: Logbuch lebt lokal (pfade.LOKAL)
        # und baut sich erst ueber Kalenderzeit auf - kein Fehler.
        print("Score-Logbuch leer/fehlt -> nichts auszuwerten (reift ueber Zeit).")
        return

    picks = episoden(lb, schwellen)
    reif = [p for p in picks
            if _bucket((datetime.now().date()
                        - datetime.strptime(p["datum"], "%Y-%m-%d").date()).days)]
    print(f"Logbuch: {len(lb)} Tage, {len(picks)} Episoden, davon {len(reif)} reif (>=21 Tage).")
    if not reif:
        print("Noch keine Episode alt genug -> keine Auswertung.")
        return

    ergebnis, gewertet = evaluiere(picks)

    out = {
        "erstellt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "logbuch_tage": len(lb),
        "episoden": len(picks),
        "gewertet": gewertet,
        "horizonte_kalendertage": {h: t for h, t in HORIZONTE},
        "hinweis": ("Forward-Test mit festen Fenstern (seit 2026-09-13): Kurs bei ERSTER "
                    "Logbuch-Nennung je Episode vs. Schlusskurs genau 21/50/78 Kalendertage "
                    "spaeter. Eine Episode zaehlt in jedem erreichten Horizont, ihr Wert dort "
                    "aendert sich danach nicht mehr. Unverzerrt (Auswahl stand vor dem "
                    "Ergebnis fest). edge_idx_* = Vergleich zum Markt-Index ueber dasselbe "
                    "Fenster - nur ein positiver Index-Vorsprung belegt echten "
                    "Selektions-Edge, nicht bloss einen steigenden Markt."),
        "ergebnis": ergebnis,
        "haertetest": index_vergleich.haertetest_block(HAERTETEST),
    }
    with open(pfade.SCORE_BACKTEST, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print(f"\n=== Trefferquoten Momentum-Score (Forward, {gewertet} gewertete Episoden) ===")
    print(f"{'Tier':6s}{'Hor':5s}{'n':>5s}{'Win%':>7s}{'Ø%':>8s}{'Med%':>8s}{'ØvsIdx':>9s}{'>Idx%':>7s}")
    for tier in ("A", "B"):
        for label, _ in HORIZONTE:
            s = ergebnis[tier][label]
            if not s["n"]:
                continue
            print(f"{tier:6s}{label:5s}{s['n']:5d}{(s['win'] or 0):7.1f}"
                  f"{(s['avg'] or 0):8.2f}{(s['median'] or 0):8.2f}"
                  f"{(s.get('edge_idx_avg') if s.get('edge_idx_avg') is not None else 0):+9.2f}"
                  f"{(s.get('edge_idx_win') if s.get('edge_idx_win') is not None else 0):7.1f}")
    # Strategie-Spur (seit 2026-09-12): zeigt, wie viel des 12W-Minus reines
    # fehlendes Risikomanagement in der MESSUNG war, statt ein schwaches Signal.
    for tier in ("A", "B"):
        sim = ergebnis[tier]["12W"].get("strategie_sim")
        if not sim:
            continue
        print(f"\n--- Tier {tier}: mit Stop/Staffel vs. nur halten "
              f"(fester 78-Tage-Stichtag, n={sim['n']}) ---")
        print(f"  mit Stop/Staffel : {sim['strategie']['avg']:+7.2f} %  "
              f"Win {sim['strategie']['win']:5.1f} %  Median {sim['strategie']['median']:+6.2f} %")
        print(f"  nur halten       : {sim['hold']['avg']:+7.2f} %  "
              f"Win {sim['hold']['win']:5.1f} %  Median {sim['hold']['median']:+6.2f} %")
        print(f"  Vorsprung {sim['vorsprung_avg']:+.2f} Pp | ausgestoppt {sim['gestoppt_pct']} % | "
              f"T1 {sim['t1_pct']} % / T2 {sim['t2_pct']} % / T3 {sim['t3_pct']} %")
        print(f"  MFE-Median {sim['mfe_median']:+.2f} % | MAE-Median {sim['mae_median']:+.2f} % | "
              f"ausgestoppt und spaeter >= +8 %: {sim['gestoppt_mfe_ge_t1_pct']} %")
        vi = sim.get("vs_index")
        if vi:
            print(f"  vs. Index (gleiches Fenster, n={vi['n']}): Index {vi['index_avg']:+.2f} % | "
                  f"Strategie {vi['strategie_edge_avg']:+.2f} Pp | Halten {vi['hold_edge_avg']:+.2f} Pp | "
                  f"schlaegt Index: {vi['strategie_schlaegt_index_pct']} %")

    print(f"\nGespeichert: {pfade.SCORE_BACKTEST}")


if __name__ == "__main__":
    main()
