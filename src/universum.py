#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Stammdaten-Verzeichnis des Aktienuniversums (seit 2026-12-01).

Fuehrt die vorhandenen Quellen zu EINER Datei zusammen, ohne neue Kurse zu
holen:

  * Trend-Screener (signals.json, ~2.100 Werte: RS, Trend-Template-Punkte,
    Leader/Minervini/Code 33/VCP, Kurs, Abstand zum 52W-Hoch/-Tief, SMA50)
  * Markets 360 (CSV: Name, Sektor nach TradingView-Einteilung)
  * Signal-Hub signals.json (Sektor/Branche/Name nach Yahoo, nur Treffer)
  * lokale Profil-Caches (profil_cache.json des Scorers, universum_profil.json)

Ergebnis: data/universum.json. Daraus baut das Minervini Dashboard die
aufklappbare Werteliste je Sektor-ETF und die Branchen-Rangliste (Tab
Sektoren; Feld bg = deutsche Branchengruppe, siehe branchengruppe()). Der Trend-Screener liefert
fuer US-Werte keinen Sektor - er wird aus den Quellen oben ergaenzt; Luecken
fuellt ein kleiner Profilabruf in Portionen (--backfill N, Cache in
universum_profil.json, in der Cloud ueber R2 _state/ gesichert; Yahoo, bei
US-Werten Nasdaq als Zweitquelle).

Sektor-Schluessel sind die elf SPDR-Sektor-ETFs (XLK ...), damit die Liste zur
Performance-Tabelle des Dashboards passt. Die Zuordnung aus Yahoo-, Nasdaq-
und TradingView-Bezeichnungen ist eine Naeherung, kein exaktes GICS
(z. B. Alphabet/Meta: GICS Kommunikation, bei Yahoo/TradingView Technologie).

Fremdtext (Namen, Branchen) geht wie ueberall nur ueber scorer.fremdtext.

Test:  python3 src/universum.py [--backfill 200]
"""

import csv
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
if HIER not in sys.path:
    sys.path.insert(0, HIER)
import pfade

UNIVERSUM_JSON = os.path.join(pfade.DATA, "universum.json")
PROFIL_CACHE = os.path.join(pfade.LOKAL, "universum_profil.json")
BACKFILL_STANDARD = 200          # Nasdaq-Abrufe je Lauf (US-Werte ohne Sektor)
NEGATIV_TTL_TAGE = 3             # "kein Profil" nach 3 Tagen erneut versuchen
                                 # (kurz: ein Netzfehler darf nicht lange sperren)

SYMBOL_OK = re.compile(r"^[A-Z0-9][A-Z0-9.\-^=]{0,14}$")

# Elf SPDR-Sektor-ETFs: Schluessel -> Anzeigename
SEKTOREN = {
    "XLK": "Technologie", "XLC": "Kommunikation", "XLF": "Finanzen",
    "XLV": "Gesundheit", "XLE": "Energie", "XLI": "Industrie",
    "XLY": "Zyklischer Konsum", "XLP": "Basiskonsum", "XLB": "Rohstoffe",
    "XLRE": "Immobilien", "XLU": "Versorger",
}

# Bezeichnung (klein geschrieben) -> SPDR-Schluessel. Drei Taxonomien:
# Yahoo, Nasdaq und TradingView (Markets 360); "Miscellaneous" bleibt ohne.
_ZUORDNUNG = {
    # Yahoo / Morningstar
    "technology": "XLK", "communication services": "XLC",
    "healthcare": "XLV", "financial services": "XLF",
    "consumer cyclical": "XLY", "consumer defensive": "XLP",
    "industrials": "XLI", "energy": "XLE", "utilities": "XLU",
    "real estate": "XLRE", "basic materials": "XLB",
    # Nasdaq
    "health care": "XLV", "consumer discretionary": "XLY",
    "finance": "XLF", "consumer staples": "XLP",
    "telecommunications": "XLC",
    # TradingView
    "electronic technology": "XLK", "technology services": "XLK",
    "health technology": "XLV", "health services": "XLV",
    "energy minerals": "XLE", "non-energy minerals": "XLB",
    "process industries": "XLB", "producer manufacturing": "XLI",
    "industrial services": "XLI", "transportation": "XLI",
    "commercial services": "XLI", "distribution services": "XLI",
    "retail trade": "XLY", "consumer durables": "XLY",
    "consumer services": "XLY", "consumer non-durables": "XLP",
    "communications": "XLC",
}


def sektor_schluessel(bezeichnung):
    """SPDR-Schluessel zu einer Sektorbezeichnung beliebiger Quelle (oder None)."""
    return _ZUORDNUNG.get((bezeichnung or "").strip().lower())


# Branchengruppen (seit 2026-12-05): Yahoo ("Biotechnology", "Banks - Regional")
# und Nasdaq/SIC ("Biotechnology: Pharmaceutical Preparations") benennen
# Branchen verschieden. Diese Regeln fassen beide zu einer deutschen Gruppe
# zusammen, damit die Branchen-Rangliste im Dashboard gleichartige Werte
# zusammen zaehlt. Reihenfolge zaehlt: die erste passende Regel gewinnt
# (spezielle vor allgemeinen). Nasdaq "Pharmaceutical Preparations" sind
# ueberwiegend Biotech-Werte (XNCR, KNSA, VRDN ...) -> Biotechnologie.
_BRANCHEN_REGELN = [
    # Gesundheit
    (r"in vitro|diagnostics|commercial physical|laboratory analytical", "Diagnostik & Forschung"),
    (r"electromedical|medical electronics|ophthalmic|medical devices|medical instruments|medical/dental", "Medizintechnik"),
    (r"^biotechnology", "Biotechnologie"),
    (r"drug manufacturers|other pharmaceuticals|medicinal chemicals", "Pharma"),
    (r"misc health|medical care|hospital|medical/nursing|medical specialities", "Gesundheitsdienste"),
    (r"healthcare plans", "Krankenversicherer"),
    (r"health information", "Gesundheits-IT"),
    (r"medical distribution", "Pharmahandel"),
    # Technologie
    (r"semiconductor equipment", "Halbleiter-Ausrüstung"),
    (r"semiconductor", "Halbleiter"),
    (r"software|programming, data processing", "Software"),
    (r"information technology services|edp services", "IT-Dienstleistungen"),
    (r"communications? equipme", "Kommunikationstechnik"),
    (r"computer hardware|computer manufacturing|computer peripheral", "Computer-Hardware"),
    (r"electronic components", "Elektronische Bauteile"),
    (r"scientific & technical instruments", "Messtechnik & Instrumente"),
    (r"electronics & computer distribution", "Elektronik-Distribution"),
    (r"solar", "Solar"),
    (r"consumer electronics", "Unterhaltungselektronik"),
    # Kommunikation
    (r"telecom", "Telekom"),
    (r"internet content", "Internet-Inhalte"),
    (r"electronic gaming", "Videospiele"),
    (r"advertising", "Werbung"),
    (r"pay television|entertainment|movies|broadcasting|publishing", "Medien & Unterhaltung"),
    # Finanzen
    (r"^banks - regional", "Regionalbanken"),
    (r"^banks|commercial banks|major banks", "Banken"),
    (r"insurance brokers", "Versicherungsmakler"),
    (r"insurance|insurers", "Versicherungen"),
    (r"asset management|investment managers", "Vermögensverwaltung"),
    (r"capital markets|investment bankers", "Kapitalmärkte & Broker"),
    (r"financial data|stock exchanges", "Börsen & Finanzdaten"),
    (r"credit services|finance: consumer", "Kreditdienste"),
    (r"mortgage finance", "Hypothekenfinanzierer"),
    (r"conglomerates", "Mischkonzerne"),
    # Immobilien
    (r"reit|real estate investment trusts", "REITs"),
    (r"real estate", "Immobilien & -dienste"),
    # Energie
    (r"oil & gas e&p|oil & gas production", "Öl & Gas – Förderung"),
    (r"oil & gas integrated|integrated oil", "Öl & Gas – integriert"),
    (r"midstream|oil/gas transmission", "Öl & Gas – Pipelines"),
    (r"refining", "Öl & Gas – Raffinerie"),
    (r"oilfield|oil & gas equipment|oil & gas drilling|oil and gas field", "Öl & Gas – Ausrüstung"),
    (r"uranium", "Uran"),
    (r"coal", "Kohle"),
    # Rohstoffe
    (r"gold|silver|precious metals", "Edelmetalle"),
    (r"steel", "Stahl"),
    (r"copper|aluminum|industrial metals|metal mining|mining & quarrying", "Industriemetalle & Bergbau"),
    (r"agricultural inputs", "Dünger & Agrarchemie"),
    (r"chemicals|paints|plastic|industrial specialties", "Chemie"),
    (r"retail: building materials|home improvement retail", "Baumärkte"),
    (r"building materials", "Baustoffe"),
    (r"packaging", "Verpackung"),
    (r"paper|forest|lumber", "Papier & Holz"),
    # Industrie
    (r"aerospace|military/government|ordnance", "Luft- & Raumfahrt, Verteidigung"),
    (r"farm & heavy|construction machinery|construction/ag equipment", "Bau- & Landmaschinen"),
    (r"industrial machinery|fluid controls|metal fabrication", "Industriemaschinen"),
    (r"electrical equipment|electrical products", "Elektrische Ausrüstung"),
    (r"engineering & construction|general bldg contractors", "Bau & Ingenieurwesen"),
    (r"building products", "Bauprodukte"),
    (r"railroads", "Bahn"),
    (r"airlines|airports", "Fluggesellschaften"),
    (r"trucking|integrated freight|air freight|transportation services|marine", "Transport & Logistik"),
    (r"industrial distribution|catalog/specialty distribution", "Industriehandel"),
    (r"waste|pollution|environmental services", "Entsorgung & Umwelt"),
    (r"rental", "Vermietung & Leasing"),
    (r"tools", "Werkzeuge"),
    (r"staffing|consulting|professional services|business services|commercial services|security & protection|office equipment", "Unternehmensdienste"),
    # Konsum
    (r"internet retail", "Online-Handel"),
    (r"apparel retail|clothing/shoe", "Bekleidungshandel"),
    (r"apparel|garments|footwear|shoe manufacturing", "Bekleidung & Schuhe"),
    (r"luxury", "Luxusgüter"),
    (r"auto manufactur|motor vehicles", "Autohersteller"),
    (r"auto parts|automotive aftermarket", "Autozulieferer"),
    (r"auto & truck dealerships|auto dealers", "Autohandel"),
    (r"recreational vehicles", "Freizeitfahrzeuge"),
    (r"homebuilding|residential construction", "Hausbau"),
    (r"restaurants", "Restaurants"),
    (r"resorts & casinos|gambling", "Casinos & Glücksspiel"),
    (r"hotels|lodging|travel services", "Hotels & Reisen"),
    (r"leisure|amusement|recreational games", "Freizeit"),
    (r"education", "Bildung"),
    (r"personal services|other consumer services", "Verbraucherdienste"),
    (r"furnishings", "Einrichtung & Haushaltsgeräte"),
    (r"drug stores", "Apotheken & Drogerien"),
    (r"grocery|food chains", "Lebensmittelhandel"),
    (r"department|discount stores", "Kaufhäuser & Discounter"),
    (r"specialty retail|other specialty stores|auto & home supply", "Fachhandel"),
    # Basiskonsum
    (r"beverages", "Getränke"),
    (r"food distribut", "Lebensmittel-Großhandel"),
    (r"packaged foods|confectioners|farm products|specialty foods|meat/poultry|farming/seeds", "Nahrungsmittel"),
    (r"tobacco", "Tabak"),
    (r"household & personal|package goods/cosmetics", "Haushalts- & Körperpflege"),
    # Versorger
    (r"water", "Wasserversorger"),
    (r"gas distribution|regulated gas", "Gasversorger"),
    (r"renewable|power generation|independent power", "Strom – erneuerbar & unabhängig"),
    (r"utilities", "Stromversorger"),
]
_BRANCHEN_REGELN = [(re.compile(m), g) for m, g in _BRANCHEN_REGELN]


def branchengruppe(branche):
    """Deutsche Branchengruppe zu einer Yahoo-/Nasdaq-Branche, sonst None
    (dann zeigt das Dashboard die Originalbranche)."""
    b = (branche or "").strip().lower()
    if not b:
        return None
    for muster, gruppe in _BRANCHEN_REGELN:
        if muster.search(b):
            return gruppe
    return None


# Yahoo-Endung -> TradingView-Boerse. Geprueft am 2026-12-01 ueber die
# Symbolsuche von TradingView (symbol-search.tradingview.com) mit je einem
# Beispiel: .L LSE, .DE XETR, .PA/.AS/.BR/.IR EURONEXT, .SW SIX, .ST OMXSTO,
# .MI MIL, .MC BME, .CO OMXCOP, .OL OSL, .WA GPW, .HE OMXHEX, .VI VIE.
# .LS (Lissabon) liess sich so nicht belegen: EURONEXT ist die uebliche
# Zuordnung, aber ungeprueft.
_TV_BOERSE = {
    "L": "LSE", "DE": "XETR", "PA": "EURONEXT", "AS": "EURONEXT",
    "BR": "EURONEXT", "IR": "EURONEXT", "LS": "EURONEXT", "SW": "SIX",
    "ST": "OMXSTO", "MI": "MIL", "MC": "BME", "CO": "OMXCOP",
    "OL": "OSL", "WA": "GPW", "HE": "OMXHEX", "VI": "VIE",
}


def tv_symbol(symbol, markt):
    """TradingView-Symbol zum Yahoo-Symbol. US: Ticker ohne Boerse (TradingView
    waehlt die Hauptnotierung), Bindestrich -> Punkt (BRK-B -> BRK.B).
    Europa: BOERSE:TICKER; unbekannte Endung -> None (kein Link)."""
    if markt != "eu":
        return symbol.replace("-", ".")
    if "." not in symbol:
        return None
    kern, endung = symbol.rsplit(".", 1)
    boerse = _TV_BOERSE.get(endung)
    if not boerse:
        return None
    return f"{boerse}:{kern.replace('-', '_')}"


def _zahl(x, stellen=1):
    try:
        return round(float(x), stellen)
    except (TypeError, ValueError):
        return None


def _de_float(s):
    s = (s or "").strip()
    if not s or s == "—":
        return None
    try:
        return float(s.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _json(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Quellen einlesen
# ---------------------------------------------------------------------------
def _trendscreener_roh():
    pfad = pfade.LOKAL_TRENDSCREENER if os.path.exists(pfade.LOKAL_TRENDSCREENER) \
        else pfade.EXTERN_TRENDSCREENER
    return _json(pfad) if os.path.exists(pfad) else None


def scan_zeiten(hub):
    """{'us'|'eu': 'JJJJ-MM-TT HH:MM'} - wann der Trend-Screener die Kurse
    wirklich geholt hat (seit 2026-12-16). 'stand' der Ausgabe ist nur die
    Schreibzeit dieses Skripts und bleibt auch bei einem ausgefallenen
    Nachtlauf frisch; der Stufe-2-Monitor prueft das Alter hieran. Bei mehreren
    Listen je Markt zaehlt die aelteste."""
    zeiten = {}
    for name, payload in ((hub or {}).get("markets") or {}).items():
        markt = "eu" if name.lower().startswith("eu") else "us"
        g = payload.get("generated")
        if isinstance(g, str) and re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d$", g) and payload.get("rows"):
            zeiten[markt] = min(g, zeiten.get(markt, g))
    return zeiten


def lade_trendscreener():
    """[(markt 'us'|'eu', Zeile)] aus der Trend-Screener-signals.json."""
    hub = _trendscreener_roh()
    if not hub:
        return []
    zeilen = []
    for name, payload in (hub.get("markets") or {}).items():
        markt = "eu" if name.lower().startswith("eu") else "us"
        for r in payload.get("rows", []):
            zeilen.append((markt, r))
    return zeilen


def lade_markets360():
    """{SYMBOL: {name, sektor}} aus der Markets-360-CSV."""
    pfad = pfade.LOKAL_MARKETS360 if os.path.exists(pfade.LOKAL_MARKETS360) \
        else pfade.EXTERN_MARKETS360
    out = {}
    if not os.path.exists(pfad):
        return out
    with open(pfad, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            sym = (row.get("Symbol") or "").strip().upper()
            if sym:
                out[sym] = {"name": (row.get("Name") or "").strip(),
                            "sektor": (row.get("Sektor") or "").strip()}
    return out


def lade_signalhub():
    """{SYMBOL: {name, sektor, branche}} aus der Signal-Hub-signals.json."""
    d = _json(pfade.SIGNALS_JSON) or {}
    out = {}
    for t in d.get("treffer", []):
        sym = (t.get("ticker") or "").strip().upper()
        if sym:
            out[sym] = {"name": t.get("name"), "sektor": t.get("sektor"),
                        "branche": t.get("branche")}
    return out


def lade_profile():
    """Profil-Caches: scorer-profil_cache.json und universum_profil.json."""
    p = {}
    for pfad in (pfade.PROFIL_CACHE, PROFIL_CACHE):
        d = _json(pfad) if os.path.exists(pfad) else None
        if isinstance(d, dict):
            for sym, v in d.items():
                if isinstance(v, dict) and v.get("sektor"):
                    p[sym.upper()] = v
    return p


def _standard_profil_fn():
    """Profilabruf: Yahoo quoteSummary (US und Europa), Nasdaq als Zweitquelle
    fuer US-Werte (liefert von manchen Netzen 403)."""
    import scorer
    op, crumb = scorer.yahoo_crumb()

    def fn(sym):
        r = scorer.yahoo_profil_earnings(sym, op, crumb) if op else None
        if r and r.get("sektor"):
            return r
        if "." not in sym:
            return scorer.nasdaq_profil(sym)
        return None
    return fn


def backfill_sektoren(symbole, limit, profil_fn=None, pause=0.3):
    """Holt fehlende Sektoren in Portionen (Yahoo, dann Nasdaq) und haengt sie
    an universum_profil.json. Gibt die Zahl der Abrufe zurueck."""
    if limit <= 0 or not symbole:
        return 0
    if profil_fn is None:
        profil_fn = _standard_profil_fn()
    cache = _json(PROFIL_CACHE) if os.path.exists(PROFIL_CACHE) else {}
    if not isinstance(cache, dict):
        cache = {}
    heute = datetime.now().strftime("%Y-%m-%d")
    jetzt = datetime.now()
    offen = []
    for sym in symbole:
        e = cache.get(sym)
        if e and e.get("sektor"):
            continue
        if e and e.get("stand"):
            try:
                alt = (jetzt - datetime.strptime(e["stand"], "%Y-%m-%d")).days
            except ValueError:
                alt = 999
            if alt < NEGATIV_TTL_TAGE:
                continue
        offen.append(sym)
    n = 0
    for sym in offen[:limit]:
        r = profil_fn(sym)
        cache[sym] = {"sektor": (r or {}).get("sektor"),
                      "branche": (r or {}).get("branche"), "stand": heute}
        n += 1
        time.sleep(pause)
    if n:
        pfade.schreibe_json_atomar(PROFIL_CACHE, cache, ensure_ascii=False)
    return n


# ---------------------------------------------------------------------------
# Gesamtmarkt USA (seit 2026-12-05)
# ---------------------------------------------------------------------------
# Das Universum ist nur das des Trend-Screeners (Index-Werte plus die 1.500
# umsatzstaerksten US-Aktien ab 10 $). Damit das Dashboard je Sektor zeigen
# kann, wie viele Werte FEHLEN, wird die oeffentliche Nasdaq-Gesamtliste (ein
# Abruf, ~7.000 US-Titel mit Sektor/Branche) gegengerechnet. Sie fuellt nebenbei
# fehlende US-Namen und -Branchen. Keine Kurse werden uebernommen. Das Ergebnis
# liegt im Profil-Cache unter "_markt" (ueber R2 _state/ gesichert): scheitert
# der Abruf, gilt der letzte Stand.
NASDAQ_LISTE_URL = ("https://api.nasdaq.com/api/screener/stocks"
                    "?tableonly=true&download=true")
MARKT_MIN_PREIS = 10.0           # wie US_LIQUID_MIN_PRICE im Trend-Screener
MARKT_MIN_ZEILEN = 3000          # weniger = unvollstaendige Antwort, verwerfen
_KEINE_AKTIE = re.compile(
    r"\bwarrants?\b|\brights?\b|preferred (stock|share|securit|unit)|"
    r"preference share|\bnotes\b|debenture|%", re.I)
_UNIT = re.compile(r"\bunits?\b", re.I)
_MLP = re.compile(r"limited partner|common units?", re.I)
_NAMENS_ENDE = re.compile(
    r"\s+(common stock|common shares?|ordinary shares?|capital stock|"
    r"american depositary (shares?|receipts?)|class [a-c] (common|ordinary|"
    r"subordinate|capital)).*$", re.I)


def _norm(sym):
    return (sym or "").strip().upper().replace("/", "-").replace(".", "-")


def _nasdaq_liste():
    import scorer
    kopf = {"User-Agent": scorer.UA["User-Agent"],
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9"}
    try:
        req = urllib.request.Request(NASDAQ_LISTE_URL, headers=kopf)
        with urllib.request.urlopen(req, timeout=40, context=scorer.SSL_CTX) as r:
            return ((json.load(r).get("data") or {}).get("rows")) or []
    except Exception as e:  # Netz/403: letzter Stand aus dem Cache gilt
        print(f"Nasdaq-Gesamtliste nicht ladbar: {e}")
        return []


def ist_aktie(zeile):
    """Stammaktie/ADR/MLP - keine Vorzugsaktien, Optionsscheine, Mantelfirmen."""
    sym, name = zeile.get("symbol") or "", zeile.get("name") or ""
    if "^" in sym or (zeile.get("industry") or "") == "Blank Checks":
        return False
    if _KEINE_AKTIE.search(name):
        return False
    return not (_UNIT.search(name) and not _MLP.search(name))


def markt_vergleich(liste, zeilen):
    """Aus der Gesamtliste: je Sektor-ETF die US-Aktien, die NICHT im Universum
    sind ('fehlt' ab 10 $, 'klein' darunter), plus Name/Branche der US-Werte im
    Universum. Reine Funktion (testbar ohne Netz)."""
    us = {_norm(x["s"]): x["s"] for x in zeilen if x["m"] == "us"}
    sektoren, stamm = {}, {}
    for r in liste:
        n = _norm(r.get("symbol"))
        if n in us:
            name = _NAMENS_ENDE.sub("", (r.get("name") or "").strip())
            stamm[us[n]] = {"name": name or None,
                            "branche": (r.get("industry") or "").strip() or None}
            continue
        k = sektor_schluessel(r.get("sector"))
        if not k or not ist_aktie(r):
            continue
        try:                                     # "$1,234.50" (US-Format)
            preis = float((r.get("lastsale") or "").strip().lstrip("$").replace(",", ""))
        except ValueError:
            continue
        e = sektoren.setdefault(k, {"fehlt": 0, "klein": 0})
        e["fehlt" if preis >= MARKT_MIN_PREIS else "klein"] += 1
    return {"sektoren": sektoren, "stamm": stamm}


def gesamtmarkt(zeilen, abruf=None):
    """Aktueller Vergleich (und Cache) oder letzter Stand; None ohne beides."""
    cache = _json(PROFIL_CACHE) if os.path.exists(PROFIL_CACHE) else {}
    if not isinstance(cache, dict):
        cache = {}
    liste = (abruf or _nasdaq_liste)()
    if len(liste) < MARKT_MIN_ZEILEN:
        return cache.get("_markt")
    markt = markt_vergleich(liste, zeilen)
    markt["stand"] = datetime.now().strftime("%Y-%m-%d")
    cache["_markt"] = markt
    pfade.schreibe_json_atomar(PROFIL_CACHE, cache, ensure_ascii=False)
    return markt


# ---------------------------------------------------------------------------
# Zusammenfuehren
# ---------------------------------------------------------------------------
def crv_fuer(sym, zeile, crv_werte):
    """CRV-Felder einer Zeile. Vorrang hat crv.json (Pivot-Engine bzw.
    Signal-Hub-Kursreihe, auch 'kein Setup'); sonst Pivot/Stop aus dem
    Trend-Screener."""
    import crv_setup
    w = (crv_werte or {}).get(sym)
    if w is None:
        r = crv_setup.rechne(_zahl(zeile.get("setup_pivot"), 4),
                             _zahl(zeile.get("setup_stop"), 4))
        w = dict(r, q="screener") if r else None
    if not w or w.get("q") == "kein":
        return {"cr": None, "sp": None, "cq": None}
    return {"cr": w.get("crv"), "sp": w.get("sp"), "cq": w.get("q")}


def baue(ts_zeilen, m360, signalhub, profile, fremdtext, crv_werte=None,
         stamm=None):
    """Liste kompakter Zeilen; reine Funktion (testbar ohne Dateien)."""
    zeilen = []
    gesehen = set()
    for markt, r in ts_zeilen:
        sym = (r.get("symbol") or "").strip().upper()
        if not SYMBOL_OK.match(sym) or sym in gesehen:
            continue
        gesehen.add(sym)
        sh, m, pr = signalhub.get(sym, {}), m360.get(sym, {}), profile.get(sym, {})
        # Vorrang: Yahoo (Signal-Hub, Trend-Screener) vor Nasdaq vor TradingView
        kandidaten = [(r.get("sector"), "yahoo"), (sh.get("sektor"), "yahoo"),
                      (pr.get("sektor"), "profil"), (m.get("sektor"), "tradingview")]
        schluessel = quelle = bezeichnung = None
        for bez, q in kandidaten:
            k = sektor_schluessel(bez)
            if k:
                schluessel, quelle, bezeichnung = k, q, bez
                break
        nq = (stamm or {}).get(sym, {}) if markt == "us" else {}
        branche = sh.get("branche") or pr.get("branche") or nq.get("branche")
        preis, sma50 = _zahl(r.get("price"), 2), _zahl(r.get("sma50"), 2)
        v50 = _zahl((preis / sma50 - 1) * 100) if preis and sma50 else None
        # GD 20/200 liefert der Trend-Screener seit 2026-12-23, davor None = unbekannt
        v20, v200 = (_zahl((preis / gd - 1) * 100) if preis and gd else None
                     for gd in (_zahl(r.get("sma20"), 2), _zahl(r.get("sma200"), 2)))
        tv = tv_symbol(sym, markt)
        zeilen.append({
            "s": sym, "m": markt,
            "n": fremdtext(sh.get("name") or m.get("name") or nq.get("name") or None, 60),
            "k": schluessel, "q": quelle,
            "b": fremdtext(branche, 60) if branche else None,
            "bg": branchengruppe(branche),
            "rs": _zahl(r.get("rs"), 0), "tt": _zahl(r.get("passed"), 0),
            "l": 1 if r.get("leader") else 0,
            "mv": 1 if r.get("minervini") else 0,
            "c3": 1 if r.get("code33") else 0,
            "vcp": 1 if r.get("vcp") else 0,
            "ms": _zahl(r.get("mscore"), 0),
            "p": preis, "h": _zahl(r.get("below_high")),
            "t": _zahl(r.get("above_low")), "v50": v50, "v20": v20, "v200": v200, "tv": tv,
            **crv_fuer(sym, r, crv_werte),
        })
    return zeilen


def abdeckung(zeilen):
    a = {}
    for markt in ("us", "eu"):
        z = [x for x in zeilen if x["m"] == markt]
        a[markt] = {"gesamt": len(z), "mit_sektor": sum(1 for x in z if x["k"])}
    return a


def main(backfill=BACKFILL_STANDARD):
    from scorer import fremdtext
    ts = lade_trendscreener()
    if not ts:
        print("Trend-Screener-Quelle fehlt - Stammdaten-Verzeichnis uebersprungen.")
        return False
    m360, signalhub = lade_markets360(), lade_signalhub()
    profile = lade_profile()
    import crv_setup
    crv_werte = crv_setup.lade_werte()
    zeilen = baue(ts, m360, signalhub, profile, fremdtext, crv_werte)
    fehlt = [x["s"] for x in zeilen if not x["k"]]
    if backfill and fehlt:
        n = backfill_sektoren(fehlt, backfill)
        if n:
            print(f"Profilabruf: {n} Werte nachgefragt.")
            profile = lade_profile()
            zeilen = baue(ts, m360, signalhub, profile, fremdtext, crv_werte)
    markt = gesamtmarkt(zeilen)
    if markt:
        zeilen = baue(ts, m360, signalhub, profile, fremdtext, crv_werte,
                      markt.get("stamm"))
    out = {
        "markt": {"stand": markt["stand"], "min_preis": MARKT_MIN_PREIS,
                  "sektoren": markt["sektoren"]} if markt else None,
        "stand": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scan": scan_zeiten(_trendscreener_roh()),
        "sektoren": SEKTOREN,
        "abdeckung": abdeckung(zeilen),
        "zeilen": zeilen,
    }
    pfade.schreibe_json_atomar(UNIVERSUM_JSON, out, ensure_ascii=False,
                               separators=(",", ":"))
    a = out["abdeckung"]
    print(f"Universum: {len(zeilen)} Werte "
          f"(US {a['us']['mit_sektor']}/{a['us']['gesamt']} mit Sektor, "
          f"EU {a['eu']['mit_sektor']}/{a['eu']['gesamt']}) -> {UNIVERSUM_JSON}")
    return True


if __name__ == "__main__":
    n = BACKFILL_STANDARD
    if "--backfill" in sys.argv:
        n = int(sys.argv[sys.argv.index("--backfill") + 1])
    main(n)
