"""TraderFox-Mails landen bei der richtigen Aktie, und eine verstummte Mail-Art faellt auf."""
import importlib.util
import json
import os
import sys
import types
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import quellen_watchdog as qw
import ticker_resolver

# Im Deploy-Gate fehlt pypdf, und pdf_screener beendet sich dann beim Import.
# Die Textsuche braucht das Paket nicht: Platzhalter nur für den Import.
_ohne_pypdf = importlib.util.find_spec("pypdf") is None
if _ohne_pypdf:
    sys.modules["pypdf"] = types.ModuleType("pypdf")
import pdf_screener
if _ohne_pypdf:
    del sys.modules["pypdf"]


@pytest.mark.parametrize("name", ["SimilarWeb Ltd", "Drägerwerk AG & Co. KGaA", "Friedrich Vorwerk Group SE",
                                  "Norwegian Cruise Line Holdings Ltd.", "Axalta Coating Systems Ltd."])
def test_teilfolge_ist_kein_treffer(name):
    assert ticker_resolver.guess_ticker(name) is None


@pytest.mark.parametrize("name,symbol", [
    ("RWE AG", "RWE.DE"), ("AXA S.A.", "CS.PA"), ("Dr. Ing. h.c. F. Porsche AG", "P911.DE"),
    ("Siemens Energy AG", "ENR.DE"), ("Hims & Hers Health", "HIMS"), ("ams-OSRAM AG", "AMS.SW"),
    ("Münchener Rückversicherungs-Gesellschaft Aktiengesellschaft in München", "MUV2.DE")])
def test_ganzer_name_trifft(name, symbol):
    assert ticker_resolver.guess_ticker(name) == symbol


def _ticker(text):
    return [s["ticker"] for s in pdf_screener.extrahiere_aus_text(text, "mail:traderfox", "x", "2026-12-18")
            if s["fund_art"] == "name_ticker"]


def test_aktiengattung_ist_kein_ticker():
    assert _ticker("Rivalland Swing long: Fox Corp. (B) zu 62,08 $") == []
    assert _ticker("Alphabet Inc. (A) steigt") == []
    assert _ticker("Barrick Mining (B) steigt") == ["B"]
    assert _ticker("Citigroup (C) steigt") == ["C"]
    assert _ticker("Kulicke & Soffa (KLIC) steigt") == ["KLIC"]


HEUTE = date(2026, 12, 31)


def _mails(art, alter):
    return [{"quelle_typ": art, "datum": (HEUTE - timedelta(days=a)).isoformat()} for a in alter]


def test_verstummte_art_wird_einmal_gemeldet():
    arten = {}
    assert qw.pruefe_mail_arten(_mails("mail:jahreshoch", range(6, 13)), arten, HEUTE.isoformat()) == []
    morgen = (HEUTE + timedelta(days=1)).isoformat()
    assert qw.pruefe_mail_arten([], arten, morgen) == [("mail:jahreshoch", "2026-12-25")]
    assert qw.pruefe_mail_arten([], arten, morgen) == []
    # kommt wieder, verstummt erneut -> neue Meldung
    qw.pruefe_mail_arten([{"quelle_typ": "mail:jahreshoch", "datum": morgen}], arten, morgen)
    assert qw.pruefe_mail_arten([], arten, "2027-01-08") == [("mail:jahreshoch", "2027-01-01")]


def test_seltene_und_sammelarten_schweigen():
    arten = {}
    mails = _mails("mail:kursalarm", [9, 12]) + _mails("mail:traderfox", range(8, 16)) + _mails("mail:alert", range(0, 9))
    assert qw.pruefe_mail_arten(mails, arten, HEUTE.isoformat()) == []
    assert set(arten) == {"mail:kursalarm", "mail:alert"}


def test_main_meldet_trotz_anderer_mails(tmp_path, monkeypatch):
    heute = date.today()
    tag = lambda a: (heute - timedelta(days=a)).isoformat()
    roh = [{"quelle_typ": "mail:jahreshoch", "datum": tag(a)} for a in range(7, 14)]
    roh += [{"quelle_typ": "mail:tagesperf", "datum": tag(a)} for a in range(14)]
    (tmp_path / "mail.json").write_text(json.dumps(roh))
    monkeypatch.setattr(qw.pfade, "RAW_MAIL", str(tmp_path / "mail.json"))
    monkeypatch.setattr(qw.pfade, "QUELLEN_HISTORIE", str(tmp_path / "h.json"))
    monkeypatch.setattr(qw.pfade, "QUELLEN_WATCHDOG_STATE", str(tmp_path / "s.json"))
    monkeypatch.setattr(qw, "QUELLEN", {"Mail": (str(tmp_path / "mail.json"), "email")})
    monkeypatch.setattr(qw, "_ist_aktiv", lambda k: True)
    gesendet = []
    monkeypatch.setattr(qw, "_sende_ntfy", lambda titel, text, **k: gesendet.append(text))
    assert qw.main() is False and qw.main() is True
    assert len(gesendet) == 1 and "jahreshoch" in gesendet[0] and "tagesperf" not in gesendet[0]
