"""Boersenfreie Tage und Push-Slots (seit 2026-12-26)."""
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import boersentage as bt  # noqa: E402


def test_karfreitag_belegte_daten():
    assert [bt.karfreitag(j) for j in (2024, 2025, 2026, 2027, 2028, 2030)] == [
        date(2024, 3, 29), date(2025, 4, 18), date(2026, 4, 3),
        date(2027, 3, 26), date(2028, 4, 14), date(2030, 4, 19)]


def test_frei_nur_wenn_beide_seiten_zu():
    for t in (date(2026, 12, 25), date(2027, 1, 1), date(2027, 3, 26), date(2026, 12, 26), date(2026, 12, 27)):
        assert not bt.ist_handelstag(t), t
    # Ostermontag, 1. Mai (USA offen), Thanksgiving, 24.12., normaler Montag
    for t in (date(2027, 3, 29), date(2026, 5, 1), date(2026, 11, 26), date(2026, 12, 24), date(2026, 12, 28)):
        assert bt.ist_handelstag(t), t


def test_boersenfrei_nur_morgenslot():
    import run
    c = {"benachrichtigung": {"zeiten": ["07:30", "15:00", "17:00", "21:30"]}}
    abend = lambda t, m=12: datetime(2026, m, t, 22, 0)
    assert run.faellige_slots(c, {}, abend(26)) == ["07:30"]
    assert run.faellige_slots(c, {"gesendet": {"2026-12-26": ["07:30"]}}, abend(26)) == []
    assert run.faellige_slots(c, {}, abend(28)) == ["07:30", "15:00", "17:00", "21:30"]
