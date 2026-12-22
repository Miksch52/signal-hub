#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Weitere Rubriken der Wochenendausgabe (seit 2026-12-21): was vorher der
"Micksch-Kurier" (Cloud-Routine, samstags) und die "Wochen-Terminvorschau
Watchlist" (Cloud-Routine, sonntags) lieferten, jetzt deterministisch und
ohne KI in der Wochenendausgabe.

  themen()          Schlagzeilen zu den Kurier-Themen (nur Titel/Quelle/Link,
                    gleiche Regeln wie schlagzeilen.py) + Lichtblicke
  aufzug(...)       Aufzugsbranche: kein eigener Feed lieferbar (am 2026-12-21
                    geprueft: Lift-Journal, Elevator World, Kone, Otis,
                    Schindler ohne brauchbares RSS) -> Stichwortfilter ueber
                    alle Titel der Woche
  wetter()          Kiel/Schwentinental, 7 Tage, Open-Meteo (frei, ohne
                    Schluessel, CC BY 4.0 - Quelle wird genannt)
  earnings_woche()  Quartalszahlen Mo-Fr aus dem Nasdaq-Kalender (wie
                    scorer.lade_earnings_kalender), nur Werte aus
                    universum.json. Oeffentlich, weil es eine Marktliste ist;
                    der Abgleich mit der eigenen Watchlist passiert NUR im
                    Browser (wochen-dossier.html, ladePrivat).
  wochenfokus(...)  ein nuechterner Satz, welcher Termin die Woche taktet
                    (feste Rangfolge, keine Prognose)

Feeds am 2026-12-21 einzeln geprueft (HTTP 200, gueltiges RSS, aktuelle
Eintraege). Faellt einer aus, fehlen nur seine Titel.
Bewusst NICHT aus dem Kurier uebernommen: Lichtblicke aus der Region (ohne
KI nicht zuverlaessig als "nur positiv" filterbar), Wochenkurse fuer Dow,
Russell, DAX, Zinsen, Oel (stehen nicht im Kursspeicher), Watchlist-Kurse
und Minervini-Zitate im oeffentlichen Teil (privat, siehe ladePrivat).
"""

import json
import re
import ssl
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone

import schlagzeilen
import termin_kalender

KN = "https://www.kn-online.de/arc/outboundfeeds/rss/category/"
WIRTSCHAFT_NORD = "Wirtschaft im Norden"
REGION = ("Kreis Plön", "Kiel und Schleswig-Holstein")
FEEDS = [
    # (Thema, Quelle, URL) - Politik bewusst ueber das Spektrum gestreut
    ("Politik Deutschland", "tagesschau", "https://www.tagesschau.de/inland/index~rss2.xml"),
    ("Politik Deutschland", "FAZ", "https://www.faz.net/rss/aktuell/politik/"),
    ("Politik Deutschland", "WELT", "https://www.welt.de/feeds/section/politik.rss"),
    ("Wirtschaft Deutschland", "FAZ", "https://www.faz.net/rss/aktuell/wirtschaft/"),
    ("Wirtschaft Deutschland", "WELT", "https://www.welt.de/feeds/section/wirtschaft.rss"),
    ("Tech und KI", "heise", "https://www.heise.de/rss/heise.rdf"),
    ("Tech und KI", "golem", "https://rss.golem.de/rss.php?feed=RSS2.0"),
    ("Tech und KI", "t3n", "https://t3n.de/rss.xml"),
    ("Immobilien", "Handelsblatt", "https://www.handelsblatt.com/contentexport/feed/immobilien"),
    ("Immobilien", "WELT", "https://www.welt.de/feeds/section/finanzen/immobilien.rss"),
    # Seit 2026-12-22: Kreis Ploen VOR Kiel, damit ein Titel aus beiden Feeds dort landet
    ("Kreis Plön", "Kieler Nachrichten", KN + "lokales/ploen/"),
    ("Kiel und Schleswig-Holstein", "Kieler Nachrichten", KN + "lokales/kiel/"),
    # ueberwiegend bundesweit -> nur Titel mit Ortsbezug, siehe wirtschaft_nord()
    (WIRTSCHAFT_NORD, "Kieler Nachrichten", KN + "wirtschaft/"),
    ("Kiel und Schleswig-Holstein", "NDR", "https://www.ndr.de/nachrichten/schleswig-holstein/index~rss2.xml"),
    ("Kiel und Schleswig-Holstein", "shz", "https://www.shz.de/lokales/kiel/rss"),
    ("Holstein Kiel und FC Bayern", "kicker", "https://newsfeed.kicker.de/team/holstein-kiel"),
    ("Holstein Kiel und FC Bayern", "kicker", "https://newsfeed.kicker.de/team/fc-bayern-muenchen"),
    ("Lichtblicke", "Good News Network", "https://www.goodnewsnetwork.org/category/news/feed/"),
    ("Lichtblicke", "Good News", "https://goodnews.eu/feed/"),
    ("Lichtblicke", "Gute Nachrichten", "https://www.gute-nachrichten.com.de/feed/"),
]
THEMEN = ["Politik Deutschland", "Wirtschaft Deutschland", "Tech und KI", "Immobilien",
          "Kiel und Schleswig-Holstein", "Kreis Plön", WIRTSCHAFT_NORD,
          "Holstein Kiel und FC Bayern", "Lichtblicke"]
JE_THEMA = 5
JE_QUELLE = 2        # damit ein fleissiger Feed die anderen nicht verdraengt
# Dauerseiten und Gewinnspiele der Regionalfeeds, keine Nachrichten
REGION_RAUS = re.compile(
    r"^(kreis )?[\w-]+( [\w-]+)?$|^schleswig-holstein( magazin| 18:00| news)|\b(baustellen|benzinpreise|spritpreise|"
    r"adventskalender|gewinnen|whatsapp|facebook|instagram|youtube|liveblog|zuschauerfotos|so wird das wetter)\b", re.I)
# Wirtschaft im Norden: deterministisch, zwei Wege (siehe wirtschaft_nord)
NORD = re.compile(
    r"\b(schleswig-holstein\w*|sh|kiel\w*|plön\w*|lübeck\w*|flensburg\w*|neumünster\w*|rendsburg\w*|eckernförde\w*|"
    r"heide|dithmarschen|brunsbüttel\w*|itzehoe\w*|lägerdorf\w*|husum\w*|preetz\w*|schwentinental\w*|lütjenburg\w*|"
    r"norderstedt\w*|pinneberg\w*|elmshorn\w*|ostholstein\w*|nordfriesland\w*|steinburg|sylt\w*|fehmarn\w*|probstei|"
    r"nord-ostsee-kanal\w*|tkms|northvolt|lyten)\b", re.I)
GESCHAEFT = re.compile(
    r"wirtschaft|unternehmen|\bfirm(a|en)\b|konzern|insolven|arbeitsplätz|arbeitsmarkt|\bjobs?\b|werft|investi|"
    r"industrie|handwerk|einzelhandel|einkauf|\bumsatz|tourism|gewerbe|übernimmt|übernahme|baustart|windpark|windkraft|"
    r"wasserstoff|\bhafen\b|häfen|fähren|\bihk\b|\bmesse\b|gründer|start-?up|tarif|warnstreik|\bstreik|"
    r"\bfabrik|\bwerk\b|tkms|northvolt|lyten", re.I)
# Lichtblicke: Rubrik soll nur Positives zeigen. Ohne KI geht das nur grob:
# Quellen, die ausschliesslich gute Nachrichten bringen, plus ein Ausschluss
# fuer Feuilleton-Reihen ("Good News in History") und Trauriges.
LICHT_RAUS = re.compile(r"good news in history|\b(dies|died|death|tot|stirbt|unfall|crash)\b", re.I)

AUFZUG = re.compile(r"\b(kone|otis|schindler|tk elevator|thyssenkrupp elevator|aufz(u|ü)g\w*|fahrst(u|ü)hl\w*|elevator\w*)\b", re.I)
MAX_AUFZUG = 5

# Kiel/Schwentinental
WETTER_ORT = "Kiel / Schwentinental"
WETTER_URL = ("https://api.open-meteo.com/v1/forecast?latitude=54.31&longitude=10.20"
              "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
              "precipitation_probability_max,wind_speed_10m_max&timezone=Europe%2FBerlin&forecast_days=7")
WETTER_QUELLE = "https://open-meteo.com/"
# WMO-Wettercodes -> kurzes Wort + Symbol
WMO = [((0,), "klar", "☀"), ((1, 2), "heiter bis wolkig", "⛅"), ((3,), "bedeckt", "☁"),
       ((45, 48), "Nebel", "🌫"), ((51, 53, 55, 56, 57), "Niesel", "🌦"),
       ((61, 63, 65, 66, 67, 80, 81, 82), "Regen", "🌧"), ((71, 73, 75, 77, 85, 86), "Schnee", "🌨"),
       ((95, 96, 99), "Gewitter", "⛈")]

NASDAQ_KAL = "https://api.nasdaq.com/api/calendar/earnings?date={}"
NASDAQ_ZEIT = {"time-pre-market": "vor Börsenbeginn", "time-after-hours": "nach Börsenschluss"}
MAX_EARNINGS_UNIVERSUM = 200

# Wochenfokus: Rangfolge (erster Treffer taktet die Woche)
FOKUS_RANG = [
    (re.compile(r"Fed-Zinsentscheid"), "Der Fed-Zinsentscheid", "taktet"),
    (re.compile(r"Verbraucherpreise"), "Die US-Verbraucherpreise", "takten"),
    (re.compile(r"Arbeitsmarktbericht"), "Der US-Arbeitsmarktbericht", "taktet"),
    (re.compile(r"PCE"), "Die PCE-Preisdaten", "takten"),
    (re.compile(r"EZB-Zinsentscheid"), "Der EZB-Zinsentscheid", "taktet"),
    (re.compile(r"Erzeugerpreise"), "Die US-Erzeugerpreise", "takten"),
    (re.compile(r"Einzelhandel"), "Die US-Einzelhandelsumsätze", "takten"),
]

try:
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL = ssl.create_default_context()


def _json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; MTS-Wochenendausgabe)",
        "Accept": "application/json, text/plain, */*", "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=schlagzeilen.TIMEOUT, context=_SSL) as r:
        return json.loads(r.read(schlagzeilen.MAX_BYTES))


# ---------------------------------------------------------------- Themen

def themen(jetzt=None, abruf=schlagzeilen.hole, feeds=FEEDS):
    """{stand, themen: {Thema: [..]}, fehlgeschlagen, alle_titel}. Gleiche
    Bereinigung und Dublettenpruefung wie schlagzeilen.sammle."""
    roh = schlagzeilen.sammle(jetzt, abruf=abruf, feeds=feeds)
    # sammle kappt je Thema auf schlagzeilen.JE_THEMA; gefilterte Rubriken nehmen alle Titel
    t = {}
    for thema in THEMEN:
        if thema in REGION:
            liste = gemischt(roh.get("alle_titel"), thema, REGION_RAUS)
        elif thema == "Lichtblicke":
            liste = gemischt(roh.get("alle_titel"), thema, LICHT_RAUS)
        elif thema == WIRTSCHAFT_NORD:
            liste = wirtschaft_nord(roh.get("alle_titel"))
        else:
            liste = roh["themen"].get(thema) or []
        if liste:
            t[thema] = liste[:JE_THEMA]
    return {"stand": roh["stand"], "themen": t, "fehlgeschlagen": roh["fehlgeschlagen"],
            "alle_titel": roh.get("alle_titel", [])}


def _neueste(liste):
    return sorted(liste, key=lambda e: e.get("zeit") or "", reverse=True)


def gemischt(alle, thema, raus):
    """Neueste Titel des Themas ohne `raus`-Treffer, zuerst hoechstens
    JE_QUELLE je Quelle, freie Plaetze danach mit dem Rest."""
    liste = _neueste(e for e in alle or [] if e.get("thema") == thema and not raus.search(e["titel"]))
    vorn, rest, je = [], [], {}
    for e in liste:
        je[e["quelle"]] = je.get(e["quelle"], 0) + 1
        (vorn if je[e["quelle"]] <= JE_QUELLE else rest).append(e)
    return _neueste((vorn + rest)[:JE_THEMA])


def wirtschaft_nord(alle):
    """Wirtschaftsmeldungen aus dem Norden: aus dem KN-Wirtschaftsfeed nur Titel
    mit Ortsbezug, aus den Regionalfeeds nur Titel mit Wirtschaftsbezug. Darf
    sich mit den Regionalrubriken ueberschneiden; Stichworte, keine KI."""
    aus = [e for e in alle or [] if not REGION_RAUS.search(e["titel"]) and
           ((e.get("thema") == WIRTSCHAFT_NORD and NORD.search(e["titel"])) or
            (e.get("thema") in REGION and GESCHAEFT.search(e["titel"])))]
    return _neueste(aus)[:JE_THEMA]


def aufzug(*titel_listen):
    """Titel der Woche mit Bezug zur Aufzugsbranche (Dubletten raus, neueste zuerst)."""
    gesehen, aus = set(), []
    for liste in titel_listen:
        for e in liste or []:
            if e.get("thema") == "Lichtblicke" or not AUFZUG.search(e.get("titel") or ""):
                continue
            k = e["titel"].lower()
            if k not in gesehen:
                gesehen.add(k)
                aus.append(e)
    aus.sort(key=lambda e: e.get("zeit") or "", reverse=True)
    return aus[:MAX_AUFZUG]


# ---------------------------------------------------------------- Wetter

def _wmo(code):
    for codes, wort, sym in WMO:
        if code in codes:
            return wort, sym
    return "–", ""


def wetter_zerlege(j):
    d = (j or {}).get("daily") or {}
    tage = []
    for i, tag in enumerate(d.get("time") or []):
        def wert(feld):
            v = (d.get(feld) or [None] * (i + 1))
            return v[i] if i < len(v) else None
        code = wert("weather_code")
        wort, sym = _wmo(code)
        tage.append({"datum": tag, "wort": wort, "symbol": sym,
                     "max": wert("temperature_2m_max"), "min": wert("temperature_2m_min"),
                     "regen_mm": wert("precipitation_sum"), "regen_pct": wert("precipitation_probability_max"),
                     "wind_kmh": wert("wind_speed_10m_max")})
    return tage


def wetter(abruf=_json):
    try:
        tage = wetter_zerlege(abruf(WETTER_URL))
    except Exception as e:
        print(f"Wetter: Abruf fehlgeschlagen: {e}")
        return None
    if not tage:
        return None
    return {"ort": WETTER_ORT, "tage": tage, "quelle": WETTER_QUELLE,
            "lizenz": "Wetterdaten: Open-Meteo.com (CC BY 4.0)"}


# ---------------------------------------------------------------- Quartalszahlen

def earnings_woche(von, bis, universum, abruf=_json, pause=0.3):
    """Quartalszahlen Mo-Fr fuer Werte aus universum.json -> Liste
    {datum, ticker, name, zeit}. Nur US-Werte (Nasdaq-Kalender)."""
    namen = {z.get("s"): z.get("n") for z in ((universum or {}).get("zeilen") or []) if z.get("s")}
    if not namen:
        return None
    aus, tag, fehler = [], von, 0
    while tag <= bis:
        try:
            j = abruf(NASDAQ_KAL.format(tag.isoformat()))
            for row in ((j or {}).get("data") or {}).get("rows") or []:
                sym = (row.get("symbol") or "").upper().strip()
                if sym in namen:
                    aus.append({"datum": tag.isoformat(), "ticker": sym,
                                "name": schlagzeilen._text(namen[sym]),
                                "zeit": NASDAQ_ZEIT.get(row.get("time"))})
        except Exception as e:
            print(f"Earnings {tag}: Nasdaq-Kalender fehlgeschlagen: {e}")
            fehler += 1
        tag += timedelta(days=1)
        if pause:
            time.sleep(pause)
    gesehen, eindeutig = set(), []
    for e in sorted(aus, key=lambda x: (x["datum"], x["ticker"])):
        if e["ticker"] not in gesehen:
            gesehen.add(e["ticker"])
            eindeutig.append(e)
    return {"liste": eindeutig[:MAX_EARNINGS_UNIVERSUM], "fehlgeschlagene_tage": fehler,
            "quelle": "https://www.nasdaq.com/market-activity/earnings"}


# ---------------------------------------------------------------- Wochenfokus

def _tag_de(s):
    d = date.fromisoformat(s)
    return ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"][d.weekday()] + \
        f", {d:%d.%m.}"


def wochenfokus(kalender, earnings=None):
    """Ein Absatz: welcher Termin die Woche taktet. Keine Marktprognose."""
    for muster, wer, verb in FOKUS_RANG:
        t = next((k for k in kalender or [] if muster.search(k.get("titel") or "")), None)
        if t:
            zeit = f" um {t['zeit']} Uhr" if t.get("zeit") else ""
            return (f"{wer} am {_tag_de(t['datum'])}{zeit}, {verb} die Woche. Neue Positionen vorher nur "
                    f"in Ruhe aufbauen oder bewusst bis nach dem Termin warten; der Termin sagt nichts über "
                    f"die Richtung.")
    if earnings:
        return ("Keine großen Notenbank- oder Inflationstermine. Die Woche taktet die Berichtssaison: "
                f"{len(earnings)} Werte aus dem Universum melden Zahlen.")
    return "Keine großen Termine. Eine ruhige Woche, in der die Kurse selbst den Ton angeben."
