#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Selbsttest Wochenendausgabe per Mail (Signal-Hub/src/wochen_mail.py, seit
2026-12-11). Ohne Netz und ohne Versand. Geprueft: Konto nur aus config.json
(keine Adresse im Code), Betreff/Link/PDF-Anhang, Testkennzeichnung, und
dass ohne Konto nichts gesendet wird.

  python3 -m pytest tests/test_wochen_mail.py -q
"""
import json
import os
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "..", "Signal-Hub", "src"))
import wochen_mail as wm

DOSSIER = {"kw": "2026-KW50", "kandidaten": [{"ticker": "ABC"}], "vergleich": None,
           "marktlage": {"maerkte": {"USA": {"ampel": "rot", "kaufpause": True}}},
           "wochenbilanz": [{"name": "S&P 500", "woche_pct": -2.5}], "datenstand": {}}
KONFIG = json.dumps({"quellen": {"email": {"benutzer": "leser@beispiel.de", "imap_host": "mx.beispiel.de"}}})


def test_konto_nur_aus_config():
    assert wm.konto(KONFIG) == ("leser@beispiel.de", "mx.beispiel.de")
    assert wm.konto("") == (None, None)
    assert wm.konto("kaputt") == (None, None)
    vorlage = json.dumps({"quellen": {"email": {"benutzer": "deine-mail@example.de", "imap_host": "x"}}})
    assert wm.konto(vorlage) == (None, None)


def test_mail_mit_pdf_link_und_bilanz():
    m = wm.baue_mail(DOSSIER, "leser@beispiel.de", pdf=b"%PDF-1.7 " + b"x" * 20_000)
    assert m["To"] == m["From"].split("<")[1].rstrip(">") == "leser@beispiel.de"
    assert m["Subject"].startswith("📰 Wochenendausgabe KW50")
    text = m.get_body(("plain",)).get_content()
    assert wm.LINK in text and "S&P 500 -2.5 %" in text and "Kaufpause" in text
    pdfs = [t for t in m.iter_attachments() if t.get_content_type() == "application/pdf"]
    assert len(pdfs) == 1 and pdfs[0].get_filename() == "Wochenendausgabe-2026-KW50.pdf"
    html_teil = m.get_body(("html",)).get_content()
    assert "S&amp;P 500" in html_teil                      # escaped


def test_testmail_und_ohne_pdf():
    m = wm.baue_mail(DOSSIER, "leser@beispiel.de", pdf=None, test=True)
    assert m["Subject"].startswith("[Test] ")
    assert not list(m.iter_attachments()) and "nicht erzeugt" in m.get_body(("plain",)).get_content()


def test_ohne_konto_kein_versand(tmp_path, monkeypatch):
    p = tmp_path / "d.json"; p.write_text(json.dumps(DOSSIER))
    monkeypatch.delenv("SIGNALHUB_CONFIG_JSON", raising=False)
    monkeypatch.setenv("MAIL_PASSWORT", "x")
    monkeypatch.setattr(wm, "sende", lambda *a, **k: (_ for _ in ()).throw(AssertionError("gesendet")))
    assert wm.main(["--dossier", str(p)]) == 0


def test_keine_adresse_im_code():
    # Das Repo ist oeffentlich: Empfaenger kommt nur aus dem Secret.
    for datei in (wm.__file__, os.path.join(HIER, "..", ".github", "workflows", "wochenend-mail.yml")):
        assert "freenet.de" not in open(datei, encoding="utf-8").read()
