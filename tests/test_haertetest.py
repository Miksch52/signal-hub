#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Haertetest (seit 2026-12-29, index_vergleich.Haertetest): Beta nur aus Kursen
VOR dem Einstieg, Kosten, ohne die besten Tage - und nie Einfluss auf Score & Co."""
import os
import sys
from datetime import date, timedelta

HIER = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HIER, "..", "src")
sys.path.insert(0, SRC)
import index_vergleich as iv

SPAET = "2099-01-01"


def _reihen(n=200, beta=1.5, start=date(2026, 1, 1)):
    """Index mit wechselnden Tagesrenditen, Aktie = beta * Index."""
    dates, idx, akt = [start.isoformat()], [100.0], [50.0]
    for i in range(1, n):
        r = ((i * 7) % 11 - 5) / 1000
        dates.append((start + timedelta(days=i)).isoformat())
        idx.append(idx[-1] * (1 + r))
        akt.append(akt[-1] * (1 + beta * r))
    return {"dates": dates, "closes": idx}, {"dates": list(dates), "closes": akt}


def test_beta_wird_getroffen():
    idx, akt = _reihen()
    b = iv.Haertetest({"USA": idx}).beta("USA", akt, idx["dates"][150], "X", SPAET)
    assert abs(b - 1.5) < 1e-9, b


def test_beta_kennt_die_zukunft_nicht():
    idx, akt = _reihen()
    start = idx["dates"][150]
    vorher = iv.Haertetest({"USA": idx}).beta("USA", akt, start, "X", SPAET)
    akt["closes"][150:] = [k * (1 + 0.05 * (i % 3)) for i, k in enumerate(akt["closes"][150:])]
    assert iv.Haertetest({"USA": idx}).beta("USA", akt, start, "X", SPAET) == vorher


def test_zu_kurze_historie_und_datenfehler():
    idx, akt = _reihen()
    h = iv.Haertetest({"USA": idx})
    assert h.beta("USA", akt, idx["dates"][60], "KURZ", SPAET) is None
    akt["closes"][:120] = [k * 100 for k in akt["closes"][:120]]     # Pence statt Pfund
    assert abs(h.beta("USA", akt, idx["dates"][150], "GBX", SPAET) - 1.5) < 1e-9
    assert iv.Haertetest({}).beta("USA", akt, idx["dates"][150], "X", SPAET) is None


def test_europa_gegen_stoxx():
    us, _ = _reihen()
    eu, akt = _reihen(beta=0.5)
    us["closes"] = us["closes"][::-1]
    b = iv.Haertetest({"USA": us, "Europa": eu}).beta(None, akt, eu["dates"][150], "SAP.DE", SPAET)
    assert abs(b - 0.5) < 1e-9, b


def test_reines_beta_hat_kein_alpha():
    """Index +10 %, Beta 1,5, Aktie +15 %: 5 Punkte vor dem Index, aber kein Alpha."""
    h = iv.Haertetest({})
    h.lege("A", "2026-05-01", {"4W": 0.15, "8W": None}, {"4W": 0.05, "8W": None}, 1.5)
    h.lege("A", "2026-05-01", {"4W": 0.40}, {"4W": 0.30}, None)       # ohne Beta zaehlt nicht mit
    s = h.auswertung()["A"]
    assert list(s) == ["4W"]
    s = s["4W"]
    assert (s["n"], s["n_ohne_beta"], s["edge_idx_avg"], s["alpha_avg"]) == (1, 1, 5.0, 0.0), s
    assert s["netto_avg"] == round(-iv.KOSTEN_RUNDE * 100, 2)
    assert s["netto_doppelt_avg"] == round(-2 * iv.KOSTEN_RUNDE * 100, 2)
    assert "ohne_beste_tage_avg" not in s                             # zu wenige Signaltage


def test_ohne_beste_tage_entlarvt_gluecksfaelle():
    h = iv.Haertetest({})
    for i in range(30):
        r = 0.5 if i < iv.BESTE_TAGE else 0.0
        h.lege("A", f"2026-06-{i + 1:02d}", {"4W": r}, {"4W": r}, 1.0)
    s = h.auswertung()["A"]["4W"]
    assert s["netto_avg"] > 8 and s["ohne_beste_tage_avg"] == round(-iv.KOSTEN_RUNDE * 100, 2), s


def test_baerische_kohorten_ohne_kosten():
    h = iv.Haertetest({})
    h.lege("bear", "2026-05-01", {"4W": -0.1}, {"4W": -0.1}, 1.0)
    s = h.auswertung(ohne_kosten=("bear",))["bear"]["4W"]
    assert "netto_avg" not in s and "alpha_avg" in s


def test_reine_anzeige():
    """Weder Scorer noch Pushes, Top-Setups oder Waechter duerfen den Haertetest lesen."""
    wurzel = os.path.join(HIER, "..", "..")
    erlaubt = {"index_vergleich.py", "pivot_backtest.py", "score_backtest.py",
               "muster_backtest.py", "hebel_backtest.py", "rotation_backtest.py"}
    for repo in ("Signal-Hub", "Price-Action-Hub", "Rotation-Dashboard"):
        ordner = os.path.join(wurzel, repo, "src") if repo != "Signal-Hub" else SRC
        if not os.path.isdir(ordner):
            continue
        for name in os.listdir(ordner):
            if name.endswith(".py") and name not in erlaubt:
                with open(os.path.join(ordner, name), encoding="utf-8") as f:
                    assert "haertetest" not in f.read().lower(), f"{repo}/{name}"
