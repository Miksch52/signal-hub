#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Schlagzeilen der Woche fuer die Wochenendausgabe (seit 2026-12-11).

Nur TITEL, QUELLE, ZEIT und LINK aus oeffentlichen RSS-Feeds - nie
Artikeltext (Urheberrecht). Titel sind Fremdinhalt und laufen durch
scorer.fremdtext, Links nur mit https.

Feeds am 2026-12-11 einzeln geprueft (HTTP 200, gueltiges RSS, aktuelle
Eintraege). Faellt ein Feed aus, fehlen nur seine Titel; die Rubrik meldet
das im Feld "fehlgeschlagen".
"""

import re
import ssl
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

FEEDS = [
    # (Thema, Quelle, URL)
    ("Märkte Deutschland", "tagesschau", "https://www.tagesschau.de/wirtschaft/finanzen/index~rss2.xml"),
    ("Märkte Deutschland", "Handelsblatt", "https://www.handelsblatt.com/contentexport/feed/finanzen"),
    ("Wirtschaft", "tagesschau", "https://www.tagesschau.de/wirtschaft/index~rss2.xml"),
    ("Märkte USA", "CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    ("Märkte USA", "MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("Wirtschaft", "CNBC", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
    ("Notenbanken", "Federal Reserve", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
    ("Notenbanken", "EZB", "https://www.ecb.europa.eu/rss/press.html"),
]
THEMEN = ["Märkte Deutschland", "Märkte USA", "Wirtschaft", "Notenbanken"]
JE_THEMA = 6
TITEL_LAENGE = 160
MAX_BYTES = 2_000_000
TIMEOUT = 15
TAGE = 7

try:
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL = ssl.create_default_context()


def _text(t):
    try:
        from scorer import fremdtext          # dieselbe Bereinigung wie signals.json
    except Exception:                          # pragma: no cover - nur ohne scorer-Abhaengigkeiten
        def fremdtext(x, laenge=None):
            s = re.sub(r"[<>&\"'`]", "", str(x or ""))
            s = re.sub(r"\s+", " ", s).strip()
            return s[:laenge] if laenge else s
    return fremdtext(t, TITEL_LAENGE)


def zerlege(xml_bytes, thema, quelle, jetzt, tage=TAGE):
    """RSS-Bytes -> Liste {titel, link, quelle, thema, zeit}. Wirft ValueError
    bei ungueltigem oder verdaechtigem XML (Entity-Deklarationen)."""
    if b"<!ENTITY" in xml_bytes[:5000].upper() or b"<!DOCTYPE" in xml_bytes[:5000].upper():
        raise ValueError("Feed mit DOCTYPE/ENTITY abgelehnt")
    try:
        wurzel = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        raise ValueError(f"kein gueltiges XML ({e})")
    grenze = jetzt - timedelta(days=tage)
    aus = []
    for it in wurzel.iter("item"):
        titel = _text(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        if not titel or not link.startswith("https://"):
            continue
        zeit = None
        roh = (it.findtext("pubDate") or "").strip()
        try:
            try:
                zeit = parsedate_to_datetime(roh)
            except (TypeError, ValueError):    # shz liefert ISO statt RFC 822 (seit 2026-12-22)
                zeit = datetime.fromisoformat(roh.replace("Z", "+00:00"))
            if zeit.tzinfo is None:
                zeit = zeit.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            pass
        if zeit and zeit < grenze:
            continue
        aus.append({"titel": titel, "link": link, "quelle": quelle, "thema": thema,
                    "zeit": zeit.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ") if zeit else None})
    return aus


def hole(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; MTS-Wochenendausgabe)"})
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=_SSL) as r:
        return r.read(MAX_BYTES)


def sammle(jetzt=None, abruf=hole, feeds=FEEDS):
    """{themen: {Thema: [Eintraege]}, fehlgeschlagen: [Quelle], stand, alle_titel}
    alle_titel = alle Titel der Woche (ungekuerzt je Thema) fuer narrative.py;
    der Aufrufer nimmt sie vor dem Schreiben wieder heraus."""
    jetzt = jetzt or datetime.now(timezone.utc)
    je_thema, fehler, gesehen = {t: [] for t in THEMEN}, [], set()
    for thema, quelle, url in feeds:
        try:
            eintraege = zerlege(abruf(url), thema, quelle, jetzt)
        except Exception as e:                 # ein kaputter Feed darf die Ausgabe nie verhindern
            print(f"Schlagzeilen: {quelle} ({thema}) fehlgeschlagen: {e}")
            fehler.append(quelle)
            continue
        for e in eintraege:
            schluessel = e["titel"].lower()
            if schluessel in gesehen:
                continue
            gesehen.add(schluessel)
            je_thema.setdefault(thema, []).append(e)
    alle = [e for liste in je_thema.values() for e in liste]
    for thema, liste in je_thema.items():
        liste.sort(key=lambda e: e["zeit"] or "", reverse=True)
        je_thema[thema] = liste[:JE_THEMA]
    return {"stand": jetzt.replace(microsecond=0).isoformat(),
            "themen": {t: l for t, l in je_thema.items() if l},
            "fehlgeschlagen": sorted(set(fehler)), "alle_titel": alle}
