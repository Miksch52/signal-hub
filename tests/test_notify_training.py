"""Markt-Pushes sind seit 2026-12-23 standardmaessig aus (Signal-Hub/src/notify.py)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "Signal-Hub", "src"))
import notify  # noqa: E402
import pivot_screener  # noqa: E402


def _lauf(benachrichtigung, argumente, aufruf):
    gesendet = []
    alt = (notify.lade_config, notify.sende_ntfy, notify.baue_nachricht, sys.argv)
    notify.lade_config = lambda: {"benachrichtigung": {"aktiv": True, "ntfy_thema": "test", **benachrichtigung}}
    notify.sende_ntfy = lambda *a, **k: gesendet.append(a) or 200
    notify.baue_nachricht = lambda cfg, morgens=False: ("Titel", "Text")
    sys.argv = ["notify.py", *argumente]
    try:
        aufruf()
    finally:
        notify.lade_config, notify.sende_ntfy, notify.baue_nachricht, sys.argv = alt
    return len(gesendet)


def test_nur_ausdrueckliches_true_schaltet_ein():
    assert notify.markt_pushes({"markt_pushes": True})
    for b in ({}, None, {"markt_pushes": False}, {"markt_pushes": "true"}, {"training_bis": ""}):
        assert not notify.markt_pushes(b), b


def test_slot_und_morning_brief_stumm_testnachricht_nicht():
    assert _lauf({}, [], notify.main) == 0
    assert _lauf({}, ["--morgens"], notify.main) == 0
    assert _lauf({}, ["--test"], notify.main) == 1
    assert _lauf({"markt_pushes": True}, ["--morgens"], notify.main) == 1


def test_pivot_neuzugaenge_stumm():
    neu = [{"ticker": "AAA", "pivot_status": "ARMED", "dist_pct": 1}]
    assert _lauf({}, [], lambda: pivot_screener.push(neu)) == 0
    assert _lauf({"markt_pushes": True}, [], lambda: pivot_screener.push(neu)) == 1
