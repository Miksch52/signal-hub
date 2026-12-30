#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Drei Warnzeichen fuer 2027 in der Wochenendausgabe (seit 2026-12-30).

Anlass: Interview mit Cathie Wood (ARK Invest). Sie nennt drei Signale, die ihre
Positionierung aendern wuerden, und als Risiko einen anhaltend hohen Oelpreis:
  1. Produktivitaet unter 2 % UND Lohnstueckkosten ueber 3 % (Zahlen von ihr)
  2. Umsatz der fuehrenden KI-Anbieter stagniert, Token-Preise fallen weiter
  3. Credit Default Swaps von Banken weiten sich aus
  Oel: anhaltend ueber 90 US-Dollar (Zahl von ihr, Sorte nennt sie nicht)

Reine Anzeige: nie Ampel, Score, Filter oder Push. Eine Marke bekommt nur, wozu
sie eine Zahl nennt (1 und Oel); 2 und 3 zeigen nur Werte. Fuer Bank-CDS gibt es
keine freie Datenreihe, deshalb zwei gekennzeichnete Ersatzwerte.

Quellen (Kennungen am 2026-12-30 bei FRED, State Street und Yahoo geprueft):
  OPHNFB, ULCNFB, DCOILBRENTEU, DCOILWTICO, BAMLH0A0HYM2 (FRED), KBE, SPY (Yahoo),
  openrouter.ai/api/v1/models (Listenpreise).

Die Token-Preise haben keine freie Vorgeschichte: Der Verlauf waechst je Ausgabe
um einen Eintrag und wandert ueber die Datei der Vorwoche weiter (--vorwoche).
Faellt eine Quelle aus, fehlt nur ihre Zeile; der Verlauf bleibt erhalten.

Beleg zu Signal 1 nachrechnen: python3 src/warnzeichen.py --beleg
"""
import csv
import io
import json
import ssl
import statistics
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

try:
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL = ssl.create_default_context()

WORKER = "https://mts-cors.miksch267.workers.dev/?url="
FRED = ("OPHNFB", "ULCNFB", "DCOILBRENTEU", "DCOILWTICO", "BAMLH0A0HYM2")
YAHOO = ("KBE", "SPY")
MODELLE = "https://openrouter.ai/api/v1/models"

PRODUKTIVITAET_UNTER = 2.0      # Prozent zum Vorjahr, Marke aus dem Interview
LOHNSTUECK_UEBER = 3.0
OEL_UEBER = 90.0                # US-Dollar je Fass
OEL_TAGE = 60                   # "anhaltend" beziffert Wood nicht: nur Zaehlung, kein Urteil
WOCHEN = 13                     # Vergleichszeitraum Banken und Zinsaufschlag
KURZ_TAGE = 5                   # Meldetage fuer den Kurzfristvergleich
GROSSE = ("openai/", "anthropic/", "google/")
MIN_MODELLE = 50                # weniger = Antwort unvollstaendig, kein Eintrag

INTERVIEW = {
    "wer": "Cathie Wood, ARK Invest",
    "text": "Diese Punkte nennt Cathie Wood (ARK Invest) im Interview als Signale, die ihre Positionierung für 2027 "
            "ändern würden. Als größtes Risiko sieht sie einen politischen Fehler, etwa eine US-Notenbank, die in "
            "fallende Preise hinein bremst. Beim Interview sah sie keines der drei Signale als erreicht an.",
}
# Oeffentliche Startwerte. Neuere traegt der Nutzer im Browser ein (nur privater Gist).
KI_UMSATZ = [
    {"tag": "2026-09-30", "anbieter": "OpenAI", "mrd": 50, "quelle": "WSJ-Bericht, ungefähr"},
    {"tag": "2026-11-30", "anbieter": "OpenAI", "mrd": 50, "quelle": "WSJ-Bericht, ungefähr"},
    {"tag": "2026-09-30", "anbieter": "Anthropic", "mrd": 71, "quelle": "Börsenprospekt, ungefähr"},
    {"tag": "2026-10-31", "anbieter": "Anthropic", "mrd": 81, "quelle": "Börsenprospekt, ungefähr"},
]
KI_UMSATZ_LINK = "https://finance.yahoo.com/markets/stocks/articles/openai-stalled-near-50-billion-123812026.html"


# ---------------------------------------------------------------- Abruf

def _hole(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
        return r.read().decode("utf-8")


def _json(url):
    """Direkt, sonst ueber den eigenen Worker."""
    try:
        return json.loads(_hole(url))
    except Exception:
        return json.loads(_hole(WORKER + urllib.parse.quote(url, safe="")))


def lies_fred_csv(text):
    zeilen = list(csv.reader(io.StringIO(text)))
    if not zeilen or zeilen[0][:1] != ["observation_date"]:
        raise ValueError("keine FRED-Tabelle")
    return [(z[0], float(z[1])) for z in zeilen[1:] if len(z) > 1 and z[1] not in ("", ".")]


def hole_fred(reihe):
    try:
        return lies_fred_csv(_hole(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={reihe}"))
    except Exception:
        ziel = (f"https://api.stlouisfed.org/fred/series/observations?series_id={reihe}"
                "&observation_start=1947-01-01&file_type=json")
        roh = json.loads(_hole(WORKER + urllib.parse.quote(ziel, safe="")))
        return [(o["date"], float(o["value"])) for o in roh["observations"] if o["value"] != "."]


def lies_yahoo(roh):
    r = roh["chart"]["result"][0]
    return [(datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d"), k)
            for t, k in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if k is not None]


def hole_yahoo(symbol, spanne="6mo", takt="1d"):
    return lies_yahoo(_json("https://query1.finance.yahoo.com/v8/finance/chart/"
                            f"{urllib.parse.quote(symbol)}?range={spanne}&interval={takt}"))


def hole_alles():
    """{Name: Reihe oder None}; ein Ausfall betrifft nur seine Quelle."""
    auftraege = {**{r: (hole_fred, r) for r in FRED}, **{s: (hole_yahoo, s) for s in YAHOO},
                 "modelle": (_json, MODELLE)}

    def einer(name):
        fn, arg = auftraege[name]
        try:
            return name, fn(arg)
        except Exception as e:
            print(f"Warnzeichen: {name} nicht abrufbar ({type(e).__name__})")
            return name, None

    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(pool.map(einer, auftraege))


# ---------------------------------------------------------------- Rechnen

def vorjahr(reihe):
    """[(Quartalsbeginn, Veraenderung zum Vorjahresquartal in %)], Luecken fallen weg."""
    d = dict(reihe or [])
    aus = []
    for tag, wert in reihe or []:
        alt = d.get(f"{int(tag[:4]) - 1}{tag[4:]}")
        if alt:
            aus.append((tag, round((wert / alt - 1) * 100, 6)))     # ohne Rundungsrest an der Marke
    return aus


def quartal(tag):
    return f"Q{(int(tag[5:7]) - 1) // 3 + 1} {tag[:4]}"


def wert_am(reihe, tag):
    """Letzter Wert bis einschliesslich tag (JJJJ-MM-TT)."""
    vorher = [w for t, w in reihe if t <= tag]
    return vorher[-1] if vorher else None


def _tage_vor(tag, tage):
    return (datetime.strptime(tag, "%Y-%m-%d") - timedelta(days=tage)).strftime("%Y-%m-%d")


def produktivitaet(ophnfb, ulcnfb):
    p, u = vorjahr(ophnfb), dict(vorjahr(ulcnfb))
    p = [(t, w) for t, w in p if t in u]
    if not p:
        return None
    tag, prod = p[-1]
    lohn = u[tag]
    vor = p[-2] if len(p) > 1 else None
    return {
        "stand": quartal(tag),
        "produktivitaet_pct": round(prod, 1), "lohnstueck_pct": round(lohn, 1),
        "vor_quartal": {"stand": quartal(vor[0]), "produktivitaet_pct": round(vor[1], 1),
                        "lohnstueck_pct": round(u[vor[0]], 1)} if vor else None,
        # verglichen wird vor der Rundung auf eine Stelle
        "erreicht": prod < PRODUKTIVITAET_UNTER and lohn > LOHNSTUECK_UEBER,
    }


def oel(brent, wti):
    aus = {}
    for name, reihe in (("brent", brent), ("wti", wti)):
        if not reihe:
            continue
        letzte = [w for _, w in reihe[-OEL_TAGE:]]
        tag, wert = reihe[-1]
        aus[name] = {"stand": tag, "preis": round(wert, 2), "ueber": wert > OEL_UEBER,
                     "tage_ueber": sum(w > OEL_UEBER for w in letzte), "tage": len(letzte)}
    return aus or None


def banken(aufschlag, kbe, spy):
    aus = {}
    if aufschlag:
        tag, wert = aufschlag[-1]
        alt = wert_am(aufschlag, _tage_vor(tag, 7 * WOCHEN))
        kurz = aufschlag[-1 - KURZ_TAGE][1] if len(aufschlag) > KURZ_TAGE else None
        fenster = [(w, t) for t, w in aufschlag if t >= _tage_vor(tag, 7 * WOCHEN)]
        alle = [w for _, w in aufschlag]
        aus["aufschlag"] = {"stand": tag, "pct": round(wert, 2),
                            "diff_pp": round(wert - alt, 2) if alt is not None else None,
                            # kurz und lang nebeneinander: beides kann gegenlaeufig sein
                            "start_pct": round(alt, 2) if alt is not None else None,
                            "kurz_pp": round(wert - kurz, 2) if kurz is not None else None, "kurz_tage": KURZ_TAGE,
                            "hoch_13w": {"pct": round(max(fenster)[0], 2), "tag": max(fenster)[1]},
                            "spanne": {"seit": aufschlag[0][0], "tief": round(min(alle), 2), "hoch": round(max(alle), 2)}}
    if kbe and spy:
        tag = min(kbe[-1][0], spy[-1][0])       # beide zum selben Tag
        start = _tage_vor(tag, 7 * WOCHEN)
        x = [(wert_am(r, tag), wert_am(r, start)) for r in (kbe, spy)]
        if all(a and b for a, b in x):
            b, s = ((a / b - 1) * 100 for a, b in x)
            aus["aktien"] = {"stand": tag, "banken_pct": round(b, 1), "sp500_pct": round(s, 1),
                             "abstand_pp": round(b - s, 1)}
    return aus or None


def token_preise(roh, jetzt):
    """Median der Listenpreise in US-Dollar je 1 Mio. Token, gemischt 3 Teile
    Eingabe zu 1 Teil Ausgabe. Kostenlose Modelle, Varianten (id mit ":") und
    Sammelnamen ("~") zaehlen nicht."""
    grenze = (jetzt - timedelta(days=365)).timestamp()
    alle, grosse = [], []
    for m in (roh or {}).get("data") or []:
        kennung = str(m.get("id") or "")
        if ":" in kennung or kennung.startswith("~"):
            continue
        if "text" not in ((m.get("architecture") or {}).get("output_modalities") or ["text"]):
            continue
        try:
            ein, aus = float(m["pricing"]["prompt"]), float(m["pricing"]["completion"])
        except (KeyError, TypeError, ValueError):
            continue
        if ein <= 0 or aus <= 0:
            continue
        preis = (3 * ein + aus) / 4 * 1e6
        alle.append(preis)
        if kennung.startswith(GROSSE) and (m.get("created") or 0) >= grenze:
            grosse.append(preis)
    if len(alle) < MIN_MODELLE:
        return None
    return {"alle": round(statistics.median(alle), 2), "n_alle": len(alle),
            "grosse": round(statistics.median(grosse), 2) if grosse else None, "n_grosse": len(grosse)}


def verlauf_fortschreiben(alt, neu, kw, tag):
    """Ein Eintrag je Kalenderwoche. Bestehende Wochen bleiben unveraendert, auch
    bei einem zweiten Lauf (Berichtigung) - Verlauf wird nur angehaengt."""
    liste = [dict(x) for x in alt or [] if isinstance(x, dict) and x.get("kw")]
    if neu and not any(x["kw"] == kw for x in liste):
        liste.append({"kw": kw, "tag": tag, **neu})
    return liste


def baue(quellen, vorwoche, kw, jetzt):
    q = quellen or {}
    alt = ((vorwoche or {}).get("warnzeichen") or {}).get("token_verlauf")

    def sicher(fn, *args):
        try:
            return fn(*args)
        except Exception as e:
            print(f"Warnzeichen: {fn.__name__} nicht berechenbar ({type(e).__name__})")
            return None

    neu = sicher(token_preise, q.get("modelle"), jetzt)
    return {
        "interview": INTERVIEW,
        "marken": {"produktivitaet_unter": PRODUKTIVITAET_UNTER, "lohnstueck_ueber": LOHNSTUECK_UEBER,
                   "oel_ueber": OEL_UEBER},
        "produktivitaet": sicher(produktivitaet, q.get("OPHNFB"), q.get("ULCNFB")),
        "oel": sicher(oel, q.get("DCOILBRENTEU"), q.get("DCOILWTICO")),
        "banken": sicher(banken, q.get("BAMLH0A0HYM2"), q.get("KBE"), q.get("SPY")),
        "ki_umsatz": KI_UMSATZ, "ki_umsatz_link": KI_UMSATZ_LINK,
        "token_verlauf": verlauf_fortschreiben(alt, neu, kw, jetzt.strftime("%Y-%m-%d")),
    }


def sammle(vorwoche, kw, jetzt):
    return baue(hole_alles(), vorwoche, kw, jetzt)


# ---------------------------------------------------------------- Beleg

def beleg(ophnfb, ulcnfb, sp_monate, ab="1990"):
    """S&P 500 (ohne Dividenden) 12 Monate nach Quartalen mit und ohne Signal 1.
    Start: Monatsschluss fuenf Monate nach Quartalsbeginn, dann sind die Zahlen
    veroeffentlicht. Heutiger, revidierter Datenstand."""
    def plus(monat, n):
        i = int(monat[:4]) * 12 + int(monat[5:7]) - 1 + n
        return f"{i // 12}-{i % 12 + 1:02d}"

    sp, u = {t[:7]: k for t, k in sp_monate}, dict(vorjahr(ulcnfb))
    mit, ohne, quartale, phasen, vorher = [], [], 0, 0, False
    for tag, prod in vorjahr(ophnfb):
        if tag < ab or tag not in u:
            continue
        an = prod < PRODUKTIVITAET_UNTER and u[tag] > LOHNSTUECK_UEBER
        quartale += an
        phasen += an and not vorher
        vorher = an
        a, b = sp.get(plus(tag, 5)), sp.get(plus(tag, 17))
        if a and b:
            (mit if an else ohne).append((b / a - 1) * 100)
    return {"quartale": quartale, "phasen": phasen, "n_mit": len(mit), "n_ohne": len(ohne),
            "median_mit": round(statistics.median(mit), 1) if mit else None,
            "median_ohne": round(statistics.median(ohne), 1) if ohne else None}


if __name__ == "__main__":
    if "--beleg" in sys.argv:
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC"
               f"?period1=473385600&period2={int(time.time())}&interval=1mo")
        print(json.dumps(beleg(hole_fred("OPHNFB"), hole_fred("ULCNFB"), lies_yahoo(_json(url))), indent=1))
    else:
        print(json.dumps(sammle(None, "Probe", datetime.now(timezone.utc)), ensure_ascii=False, indent=1))
