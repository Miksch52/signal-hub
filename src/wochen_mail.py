#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Wochenendausgabe per Mail (seit 2026-12-11, Wunsch des Nutzers): nach jeder
neuen Ausgabe eine Mail mit Link und der Ausgabe als PDF-Anhang.

Absender und Empfaenger sind dasselbe Konto, das der Signal-Hub schon per
IMAP liest (config.json quellen.email.benutzer, Secret SIGNALHUB_CONFIG_JSON;
Passwort Secret SIGNALHUB_IMAP_PASSWORD). Keine Adresse im Code - das Repo
ist oeffentlich. Versand ueber SMTP desselben Anbieters (freenet: Host wie
IMAP, Port 587 mit STARTTLS). Das PDF erzeugt der Workflow
wochenend-mail.yml mit Headless-Chrome aus derselben Seite wie auf Pages.

Inhalt: nur, was ohnehin oeffentlich auf der Seite steht (keine Depotdaten;
der private Teil laedt nur im Browser mit Token und fehlt im PDF).

  python3 src/wochen_mail.py --dossier D.json [--pdf A.pdf] [--test] [--trocken]
"""

import argparse
import html
import json
import os
import smtplib
import ssl
import sys
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import wochen_dossier  # noqa: E402

LINK = f"{wochen_dossier.PAGES}/Signal-Hub/wochen-dossier.html"
SMTP_PORT = 587


def konto(config_json):
    """(benutzer, host) aus config.json; (None, None), wenn nicht konfiguriert."""
    try:
        e = (json.loads(config_json or "{}").get("quellen") or {}).get("email") or {}
    except ValueError:
        return None, None
    benutzer, host = (e.get("benutzer") or "").strip(), (e.get("imap_host") or "").strip()
    if "@" not in benutzer or not host or "example" in benutzer:
        return None, None
    return benutzer, host


def dateiname(dossier):
    return f"Wochenendausgabe-{dossier['kw']}.pdf"


def baue_mail(dossier, an, pdf=None, test=False, link=LINK):
    titel, text = wochen_dossier.push_text(dossier)
    betreff = ("[Test] " if test else "") + titel
    zeilen = text.splitlines()
    m = EmailMessage()
    m["Subject"] = betreff
    m["From"] = f"MTS Wochenendausgabe <{an}>"
    m["To"] = an
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain=an.split("@", 1)[1])
    anhang = "Die Ausgabe hängt als PDF an." if pdf else "Das PDF konnte diesmal nicht erzeugt werden."
    m.set_content("\n".join([titel, "", *zeilen, "", f"Online lesen: {link}", anhang, "",
                             "Automatisch erzeugt vom Signal-Hub (wochenend-mail.yml)."]))
    m.add_alternative(
        "<div style=\"font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:15px;line-height:1.45\">"
        f"<h2 style=\"margin:0 0 8px\">{html.escape(titel)}</h2>"
        + "".join(f"<div>{html.escape(z)}</div>" for z in zeilen)
        + f"<p style=\"margin:16px 0\"><a href=\"{html.escape(link)}\" style=\"display:inline-block;padding:10px 16px;"
          "background:#0f766e;color:#fff;border-radius:8px;text-decoration:none\">Ausgabe online lesen</a></p>"
        f"<p style=\"color:#666;font-size:13px\">{html.escape(anhang)} Automatisch erzeugt vom Signal-Hub.</p></div>",
        subtype="html")
    if pdf:
        m.add_attachment(pdf, maintype="application", subtype="pdf", filename=dateiname(dossier))
    return m


def sende(m, benutzer, passwort, host, port=SMTP_PORT):
    ctx = ssl.create_default_context()
    with smtplib.SMTP(host, port, timeout=60) as s:
        s.starttls(context=ctx)
        s.login(benutzer, passwort)
        s.send_message(m)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Wochenendausgabe per Mail")
    ap.add_argument("--dossier", required=True)
    ap.add_argument("--pdf")
    ap.add_argument("--test", action="store_true", help="Betreff mit [Test]")
    ap.add_argument("--trocken", action="store_true", help="nur bauen, nicht senden")
    a = ap.parse_args(argv)
    with open(a.dossier, encoding="utf-8") as f:
        dossier = json.load(f)
    pdf = None
    if a.pdf and os.path.exists(a.pdf) and os.path.getsize(a.pdf) > 10_000:
        with open(a.pdf, "rb") as f:
            pdf = f.read()
    benutzer, host = konto(os.environ.get("SIGNALHUB_CONFIG_JSON"))
    passwort = os.environ.get("MAIL_PASSWORT") or ""
    if not benutzer or not passwort:
        print("::warning title=Wochenend-Mail::kein Mailkonto/Passwort konfiguriert - keine Mail.")
        return 0
    m = baue_mail(dossier, benutzer, pdf, test=a.test)
    if a.trocken:
        print(f"Trocken: {m['Subject']} · PDF {len(pdf) if pdf else 0} Bytes")
        return 0
    sende(m, benutzer, passwort, host)
    print(f"Mail gesendet: {m['Subject']} · PDF {'ja' if pdf else 'nein'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
