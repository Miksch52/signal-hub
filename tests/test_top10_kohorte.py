"""Top-10-Forward-Test im Pivot-Logbuch (seit 2026-12-12, Design: statistik-skeptiker)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import pivot_backtest as pb  # noqa: E402


def test_erstsignal_nach_pause():
    assert pb._erst(None, "2026-12-12")
    assert not pb._erst("2026-11-20", "2026-12-12")          # 22 Tage
    assert pb._erst("2026-11-10", "2026-12-12")              # 32 Tage > 30


def test_kohorten_nur_auf_erstsignalen():
    alt = {"pflicht_ok": True, "top10_rang": 3, "erstsignal": False, "top10_erstaufnahme": False, "markt": "USA"}
    assert pb.top10_kohorten(alt) == []                       # Dauerbrenner zaehlt nicht erneut
    neu = {"pflicht_ok": True, "top10_rang": 3, "erstsignal": True, "top10_erstaufnahme": True, "markt": "Europa"}
    assert set(pb.top10_kohorten(neu)) == {"TOP10_B_pflicht_ok", "TOP10_C_rang1_10_Europa", "TOP10_A_top10_Europa"}
    rest = {"pflicht_ok": False, "top10_rang": None, "erstsignal": True, "markt": "USA"}
    assert set(pb.top10_kohorten(rest)) == {"TOP10_B_pflicht_nein", "TOP10_A_rest_USA"}
    spaet = {"pflicht_ok": True, "top10_rang": 5, "erstsignal": False, "top10_erstaufnahme": True, "markt": "USA"}
    assert pb.top10_kohorten(spaet) == ["TOP10_A_top10_USA"]


def test_alte_eintraege_ohne_felder_bleiben_draussen():
    assert pb.top10_kohorten({"status": "ARMED"}) == []


def test_alle_labels_haben_eimer():
    beispiele = [{"pflicht_ok": p, "top10_rang": r, "erstsignal": True, "top10_erstaufnahme": bool(r), "markt": m}
                 for p in (True, False) for r in (None, 4) for m in ("USA", "Europa", "Asien")]
    for e in beispiele:
        for label in pb.top10_kohorten(e):
            assert label in pb.TOP10_STATI, label


def test_hauptvergleich_vorab_festgelegt():
    h = pb.TOP10_HAUPTVERGLEICH
    assert h["kohorten"] == ["TOP10_B_pflicht_ok", "TOP10_B_pflicht_nein"] and h["horizont"] == "4W"
    assert all(k in pb.TOP10_STATI for k in h["kohorten"])
