#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kursspeicher: ein gemeinsamer Tageskurs-Abruf fuer das ganze Universum
(seit 2026-12-11, Schritt 2 des Kursspeicher-Plans nach Zweitmeinung des
Beraters).

Bisher holt jede Engine (Scorer, Price-Action-Hub, Rotation, Trend-Screener,
Markets 360) ihre Yahoo-Kurse selbst, auf dem Cloud-Runner bei jedem Lauf neu.
Dieser Schritt baut EINEN wiederherstellbaren Cache der Rohkurse in R2
(kursspeicher/<markt>.json.gz). Seit Schritt 3b (2026-12-25) liest der
Scorer daraus (src/kursquelle.py), der Eigenabruf bleibt Rueckfall; der Job
laeuft deshalb VOR dem Scorer. Der Speicher ist KEIN Archiv: datierte,
unveraenderliche Historie bleibt in ohlc-history/ und */history/; hier wird
je Ticker ein rollierendes 2-Jahres-Fenster gefuehrt und ueberschrieben.

Abruf wie scorer.yahoo_chart (Chart-API v8, Tagesbars, nur splitbereinigt,
NICHT dividendenbereinigt - Pivot-Marken, Einstiege und Stops in den
Logbuechern sind absolute Preise). Dividendenbereinigt nur getrennt in "a".
  * neuer Ticker oder voller Abruf aelter als VOLL_TAGE  -> range=2y
  * sonst Nachtrag range=1mo, angehaengt an den Bestand
  * Split-Waechter: weicht ein ueberlappender Schlusskurs um mehr als
    SPLIT_TOLERANZ ab (Yahoo schreibt bei Splits rueckwirkend um) oder
    passt der Nachtrag nicht lueckenlos an -> ganze Reihe neu (range=2y)

Notbremse (wie 13F-Radar): Die neue Datei ersetzt die alte nur, wenn
mindestens MIN_ABDECKUNG der Soll-Ticker einen aktuellen Bar haben UND das
Soll nicht um mehr als 10 % unter dem alten Bestand liegt. Sonst bleibt der
alte Stand stehen (Exit 0, ::warning::).

Universum: data/universum.json (Trend-Screener-Verzeichnis, ~2.100 Werte)
+ alle yahoo_symbol aus data/signals.json + die drei Indizes, die das System
schon nutzt (^GSPC, ^IXIC, ^STOXX; Symbole seit Monaten im Einsatz).

Seit 2026-12-21 zusaetzlich Markt "leiste" (LEISTE, Ticker-Leiste der
Wochenendausgabe) in eigener Datei leiste.json.gz.

Format je Markt (us, eu, index, leiste):
  {"meta": {"version": 1, "markt", "erstellt", "quelle", "soll", "ist",
            "abdeckung", "neuester_bar"},
   "werte": {SYMBOL: {"d": [...], "o", "h", "l", "c", "v", "a": [...],
                      "w": Waehrung, "m": {Yahoo-Metadaten, META_FELDER},
                      "voll": "JJJJ-MM-TT", "abg": ISO-Zeit}}}
"m" und verlustfreie Kurse gibt es seit 2026-12-25; Reihen ohne "m" werden
beim naechsten Lauf einmal ganz neu geholt.
Dazu kursspeicher/status.json: die letzten 60 Laeufe (Abdeckung je Markt),
Grundlage fuer das Fertig-Kriterium "5 Handelstage >= 95 %".

  python3 src/kursspeicher.py --alt DIR --neu DIR [--limit N]
"""

import argparse
import concurrent.futures
import gzip
import json
import os
import ssl
import struct
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HIER, "..", "data")

VERSION = 1
FENSTER_BARS = 520          # ~2 Jahre Handelstage
VOLL_TAGE = 7               # spaetestens dann die ganze Reihe neu
SPLIT_TOLERANZ = 0.01       # 1 % Abweichung im Ueberlappungsbereich
MIN_ABDECKUNG = 0.90        # Notbremse
MAX_SCHRUMPF = 0.90         # Soll darf nicht unter 90 % des alten Bestands fallen
AKTUELL_TAGE = 4            # Bar gilt als aktuell, wenn <= 4 Tage hinter dem neuesten
WORKERS = 5
PAUSE = 0.2
WIEDERHOL_PAUSE = 2
INDIZES = ["^GSPC", "^IXIC", "^STOXX"]
# Ticker-Leiste der Wochenendausgabe (seit 2026-12-21, reine Anzeige): eigener
# Markt "leiste", damit ein Ausfall hier nie die Notbremse von index.json.gz
# (Wochenbilanz, Kursschatten) ausloest. Dow, Russell 2000, DAX, Rendite der
# 10-jaehrigen US-Anleihe (^TNX = Rendite in %), WTI-Oel (Frontmonat).
LEISTE = ["^DJI", "^RUT", "^GDAXI", "^TNX", "CL=F"]
MAERKTE = ("us", "eu", "index", "leiste")

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15"}
try:
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    SSL_CTX = ssl.create_default_context()


# ---------------------------------------------------------------------------
# Abruf
# ---------------------------------------------------------------------------
def _http_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=15, context=SSL_CTX) as r:
        return json.load(r)


# Was der Scorer aus den Yahoo-Metadaten liest (Name, Boerse, 52-Wochen-Marken,
# Preis) - ohne sie koennte er keinen Wert aus dem Speicher bewerten.
META_FELDER = ("currency", "exchangeName", "fullExchangeName", "longName", "shortName",
               "regularMarketPrice", "fiftyTwoWeekHigh", "fiftyTwoWeekLow")


def f32(x):
    """Yahoo liefert Kurse als 32-Bit-Zahlen (36.005 -> 36.005001068115234)."""
    return struct.unpack("f", struct.pack("f", x))[0]


def _r(x):
    """Kuerzeste Dezimalzahl, aus der f32() wieder genau Yahoos Kurs macht.
    Bis 2026-12-25 waren es feste 4 Nachkommastellen: bei Kursen um 0,001 $
    (TIPS) ergab das 4 % Abweichung, und Rundungen auf Cent konnten kippen."""
    if x is None:
        return None
    x = float(x)
    ziel = f32(x)
    for stellen in range(5, 9):
        kurz = float(f"{x:.{stellen}g}")
        if f32(kurz) == ziel:
            return kurz
    return float(f"{x:.9g}")


def zerlege_chart(antwort):
    """Yahoo-Chart-JSON -> Reihe {d,o,h,l,c,v,a,w} oder None. Bars ohne
    Schlusskurs fallen weg; Datum = Handelstag an der Boerse (gmtoffset)."""
    res = (antwort or {}).get("chart", {}).get("result")
    if not res:
        return None
    r = res[0]
    meta = r.get("meta", {}) or {}
    off = meta.get("gmtoffset") or 0
    ts = r.get("timestamp") or []
    q = (r.get("indicators", {}).get("quote") or [{}])[0]
    adj = ((r.get("indicators", {}).get("adjclose") or [{}])[0] or {}).get("adjclose") or []
    spalten = {k: q.get(k) or [] for k in ("open", "high", "low", "close", "volume")}

    def hol(k, i):
        s = spalten[k]
        return s[i] if i < len(s) else None

    reihe = {k: [] for k in "dohlcva"}
    for i, t in enumerate(ts):
        c = hol("close", i)
        if c is None or t is None:
            continue
        reihe["d"].append(datetime.fromtimestamp(t + off, tz=timezone.utc).strftime("%Y-%m-%d"))
        reihe["o"].append(_r(hol("open", i)))
        reihe["h"].append(_r(hol("high", i)))
        reihe["l"].append(_r(hol("low", i)))
        reihe["c"].append(_r(c))
        v = hol("volume", i)
        reihe["v"].append(None if v is None else int(v))
        reihe["a"].append(_r(adj[i]) if i < len(adj) else None)
    if not reihe["d"]:
        return None
    # Yahoo liefert gelegentlich zwei Bars fuer denselben Tag (Intraday-Rest):
    # der spaetere gewinnt.
    return _eindeutig(reihe) | {"w": meta.get("currency"),
                                "m": {k: meta[k] for k in META_FELDER if meta.get(k) is not None}}


def _eindeutig(reihe):
    letzte = {}
    for i, d in enumerate(reihe["d"]):
        letzte[d] = i
    idx = sorted(letzte.values())
    return {k: [reihe[k][i] for i in idx] for k in "dohlcva"}


def hole(symbol, spanne, abruf=None):
    abruf = abruf or _http_json
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{urllib.parse.quote(symbol)}?range={spanne}&interval=1d")
    for versuch in range(2):
        try:
            return zerlege_chart(abruf(url))
        except Exception:
            if versuch == 0:
                time.sleep(WIEDERHOL_PAUSE)
    return None


# ---------------------------------------------------------------------------
# Zusammenfuehren
# ---------------------------------------------------------------------------
def kappe(reihe):
    return {k: (reihe[k][-FENSTER_BARS:] if k in "dohlcva" else reihe[k]) for k in reihe}


def nachtrag_passt(alt, neu):
    """True, wenn der Nachtrag an den Bestand anschliesst und die
    ueberlappenden Schlusskurse uebereinstimmen (kein Split dazwischen)."""
    if not alt or not alt.get("d") or not neu or not neu.get("d"):
        return False
    alt_c = dict(zip(alt["d"], alt["c"]))
    ueberlappung = [(alt_c[d], c) for d, c in zip(neu["d"], neu["c"]) if d in alt_c]
    if not ueberlappung:
        return False                       # Luecke: Nachtrag reicht nicht zurueck
    for a, n in ueberlappung:
        if a in (None, 0) or n is None or abs(n - a) / abs(a) > SPLIT_TOLERANZ:
            return False
    return True


def fuehre_zusammen(alt, neu):
    """Bestand bis vor den ersten Nachtrags-Tag, dann der Nachtrag (frischere
    Werte fuer ueberlappende Tage)."""
    start = neu["d"][0]
    behalten = [i for i, d in enumerate(alt["d"]) if d < start]
    reihe = {k: [alt[k][i] for i in behalten] + list(neu[k]) for k in "dohlcva"}
    return kappe(reihe | {"w": neu.get("w") or alt.get("w"), "m": neu.get("m") or alt.get("m")})


def aktualisiere(symbol, alt, heute, abruf=None):
    """-> (reihe oder None, art) mit art in voll/nachtrag/split/fehler."""
    voll_faellig = (not alt or not alt.get("voll") or not alt.get("m")
                    or (heute - date.fromisoformat(alt["voll"])).days >= VOLL_TAGE)
    if not voll_faellig:
        neu = hole(symbol, "1mo", abruf)
        if neu and nachtrag_passt(alt, neu):
            r = fuehre_zusammen(alt, neu)
            r["voll"] = alt["voll"]
            return r, "nachtrag"
        art = "split" if neu else "fehler"
        if not neu:
            return None, art
    else:
        art = "voll"
    neu = hole(symbol, "2y", abruf)
    if not neu:
        return None, "fehler"
    r = kappe(neu)
    r["voll"] = heute.isoformat()
    return r, art


# ---------------------------------------------------------------------------
# Universum
# ---------------------------------------------------------------------------
def lade_universum(data_dir=DATA):
    """{markt: [symbole]} aus universum.json + signals.json + Indizes."""
    maerkte = {"us": set(), "eu": set(), "index": set(INDIZES), "leiste": set(LEISTE)}
    try:
        with open(os.path.join(data_dir, "universum.json"), encoding="utf-8") as f:
            for z in json.load(f).get("zeilen", []):
                s = (z.get("s") or "").strip()
                if s and z.get("m") in ("us", "eu"):
                    maerkte[z["m"]].add(s)
    except (FileNotFoundError, ValueError):
        print("::warning::Kursspeicher: data/universum.json fehlt - nur signals.json")
    try:
        with open(os.path.join(data_dir, "signals.json"), encoding="utf-8") as f:
            for t in json.load(f).get("treffer", []):
                s = (t.get("yahoo_symbol") or "").strip()
                if s:
                    maerkte["us" if t.get("markt") == "USA" else "eu"].add(s)
    except (FileNotFoundError, ValueError):
        pass
    return {m: sorted(v) for m, v in maerkte.items()}


# ---------------------------------------------------------------------------
# Lesen/Schreiben
# ---------------------------------------------------------------------------
def lies(pfad):
    try:
        with gzip.open(pfad, "rt", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, OSError, ValueError):
        return None


def schreibe(pfad, daten):
    os.makedirs(os.path.dirname(os.path.abspath(pfad)), exist_ok=True)
    tmp = pfad + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(daten, f, separators=(",", ":"))
    os.replace(tmp, pfad)


def bewerte(werte, soll):
    """(ist, neuester_bar): Soll-Ticker, die IN DIESEM LAUF frisch geholt wurden
    (soll = nur diese uebergeben) und deren Bar <= AKTUELL_TAGE hinter dem
    neuesten liegt. Behaltene Altstaende zaehlen nie als aktuell."""
    letzte = [w["d"][-1] for s, w in werte.items() if s in soll and w.get("d")]
    if not letzte:
        return 0, None
    neuester = max(letzte)
    grenze = (date.fromisoformat(neuester) - timedelta(days=AKTUELL_TAGE)).isoformat()
    ist = sum(1 for d in letzte if d >= grenze)
    return ist, neuester


def baue_markt(markt, symbole, alt, heute, abruf=None, workers=WORKERS):
    alte_werte = (alt or {}).get("werte", {})
    werte, arten, frisch = {}, {}, set()

    def _eins(sym):
        r, art = aktualisiere(sym, alte_werte.get(sym), heute, abruf)
        time.sleep(PAUSE if abruf is None else 0)
        return sym, r, art

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for sym, r, art in ex.map(_eins, symbole):
            arten[art] = arten.get(art, 0) + 1
            if r:
                frisch.add(sym)
                werte[sym] = r | {"abg": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")}
            elif sym in alte_werte:
                werte[sym] = alte_werte[sym]       # alter Stand bleibt, zaehlt aber nicht als aktuell
    soll = set(symbole)
    ist, neuester = bewerte(werte, soll & frisch)
    meta = {"version": VERSION, "markt": markt,
            "erstellt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "quelle": "yahoo-chart-v8 (splitbereinigt; a = dividendenbereinigt)",
            "soll": len(soll), "ist": ist,
            "abdeckung": round(ist / len(soll), 4) if soll else 0.0,
            "neuester_bar": neuester, "abrufe": arten}
    return {"meta": meta, "werte": werte}


def notbremse(neu, alt):
    """(ersetzen, grund)"""
    m = neu["meta"]
    if m["soll"] == 0:
        return False, "leeres Universum"
    if m["abdeckung"] < MIN_ABDECKUNG:
        return False, f"Abdeckung {m['abdeckung']:.1%} < {MIN_ABDECKUNG:.0%}"
    alt_n = len((alt or {}).get("werte", {}))
    if alt_n and m["soll"] < alt_n * MAX_SCHRUMPF:
        return False, f"Universum geschrumpft ({alt_n} -> {m['soll']})"
    return True, f"Abdeckung {m['abdeckung']:.1%}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--alt", required=True, help="Ordner mit dem bisherigen Stand (aus R2)")
    ap.add_argument("--neu", required=True, help="Ausgabeordner fuer den Upload")
    ap.add_argument("--data", default=DATA)
    ap.add_argument("--limit", type=int, default=0, help="nur die ersten N je Markt (Test)")
    a = ap.parse_args(argv)

    heute = datetime.now(timezone.utc).date()
    universum = lade_universum(a.data)
    status_pfad = os.path.join(a.alt, "status.json")
    try:
        with open(status_pfad, encoding="utf-8") as f:
            status = json.load(f)
    except (FileNotFoundError, ValueError):
        status = []
    eintrag = {"lauf": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "maerkte": {}}
    os.makedirs(a.neu, exist_ok=True)
    for markt in MAERKTE:
        symbole = universum[markt][: a.limit] if a.limit else universum[markt]
        alt = lies(os.path.join(a.alt, f"{markt}.json.gz"))
        t0 = time.time()
        neu = baue_markt(markt, symbole, alt, heute)
        ersetzen, grund = notbremse(neu, alt)
        m = neu["meta"]
        print(f"Kursspeicher {markt}: {m['ist']}/{m['soll']} aktuell, neuester Bar "
              f"{m['neuester_bar']}, Abrufe {m['abrufe']}, {time.time() - t0:.0f}s -> "
              f"{'ersetzt' if ersetzen else 'NICHT ersetzt'} ({grund})")
        if ersetzen:
            schreibe(os.path.join(a.neu, f"{markt}.json.gz"), neu)
        else:
            print(f"::warning title=Kursspeicher::{markt} nicht ersetzt: {grund}")
        eintrag["maerkte"][markt] = {k: m[k] for k in ("soll", "ist", "abdeckung", "neuester_bar")} | {
            "ersetzt": ersetzen}
    status = (status + [eintrag])[-60:]
    with open(os.path.join(a.neu, "status.json"), "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
