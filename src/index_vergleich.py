#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Index-Vergleich fuer alle Forward-Tests (seit 2026-09-12, Systempruefung
Punkt 5).

Problem: Bis dahin rechnete nur score_backtest.py den Vorsprung gegen den
Markt-Index. Pivot-, Muster-, Hebel- und Rotations-Backtest meldeten reine
Absolutrenditen - in einem fallenden Markt sieht damit jedes Signal schlecht
aus, in einem steigenden jedes gut. "Leader-Aktie 91,7 % Trefferquote" und
"Trendbar stark bullisch 21,1 %" waren deshalb gleich wenig belegt, nur in
entgegengesetzte Richtungen. Erst der Abzug des Index macht aus einer
Kohorten-Statistik eine Aussage ueber das SIGNAL.

DIESE DATEI LIEGT IDENTISCH IN DREI REPOS:
  Signal-Hub/src/index_vergleich.py        (Referenz)
  Price-Action-Hub/src/index_vergleich.py
  Rotation-Dashboard/src/index_vergleich.py
Bewusste Duplizierung statt Import ueber Repo-Grenzen: die drei Engines
laufen als eigenstaendige Jobs mit unterschiedlichen relativen Pfaden (lokal
Geschwisterordner, im Cloud-Lauf Secondary-Checkout) - ein Import waere genau
die Art stiller Bruch, die das Projekt schon bei den zwei Datenpfaden der
Datenfusion kennt. Damit die Kopien nicht auseinanderlaufen, vergleicht
tests/test_index_vergleich.py ihre Pruefsummen: wer hier etwas aendert, muss
alle drei Dateien anfassen, sonst schlaegt der Test fehl.

Methodik: Der Pick wird gegen den Leitindex SEINES Marktes gemessen
(USA -> ^GSPC, Europa -> ^STOXX), ueber exakt denselben Zeitraum. Liegt eine
Datumsreihe vor (Signal-Hub-Charts seit 2026-08-21, Price-Action-Hub und
Rotation-Dashboard seit 2026-09-12), wird der Startpunkt exakt ueber das
Signaldatum gesucht; sonst faellt die Rechnung auf die Naeherung
"Handelstage ~ Kalendertage * 5/7" zurueck (so rechnete score_backtest.py
bis hierher, Fehler ca. zwei Handelstage durch Feiertage). Der Fallback
greift auch bei Charts, die am Umstellungstag noch aus dem Tages-Cache ohne
Datumsreihe kommen - kein Grund, deshalb einen ganzen Lauf auszusetzen.

Feste Fenster (seit 2026-09-13, Systempruefung Punkt 2): fenster_returns(),
fenster_edges() und laengster_horizont() messen jede Episode vom Signalkurs bis
zum Schlusskurs genau 21/50/78 Kalendertage spaeter statt "bis heute". Sie
liegen hier, weil dieses Modul ohnehin in allen drei Repos identisch gefuehrt
wird - so rechnen alle Engines dieselben Fenster, und der Pruefsummen-Test
deckt auch diese Funktionen ab.
"""

INDEX = {"USA": "^GSPC", "Europa": "^STOXX"}
STANDARD_MARKT = "USA"

# Naeherung fuer Charts ohne Datumsreihe: Handelstage je Kalendertag.
HANDELSTAGE_PRO_KALENDERTAG = 5 / 7


def index_symbol(markt):
    """Leitindex-Symbol fuer einen Markt. Unbekannt/leer -> US-Leitindex
    (Rotation-Dashboard loggt z.B. gar keinen Markt, arbeitet aber
    ausschliesslich mit US-Themen-ETFs und deren Leadern)."""
    return INDEX.get(markt or STANDARD_MARKT, INDEX[STANDARD_MARKT])


def markt_fuer(markt, ticker=None):
    """Markt eines Picks fuer die Index-Zuordnung (seit 2026-09-13, Code-Review).

    Ist ein gueltiger Markt geloggt, gilt er. Sonst entscheidet das
    Boersensuffix: ein Punkt im Ticker (SAP.DE, SHEL.L, ASML.AS) heisst Europa,
    kein Punkt USA - dieselbe Regel, die ohlc_history.py im System schon nutzt.
    Anlass: Das Rotations-Logbuch fuehrt gar keinen Markt, und 10 von 68 seiner
    Ticker sind europaeische Werte, die bis dahin gegen den S&P 500 gemessen
    wurden."""
    if markt in INDEX:
        return markt
    if ticker and "." in ticker:
        return "Europa"
    return STANDARD_MARKT


def index_return(idx_chart, signal_datum, kalendertage):
    """Index-Rendite vom Signaltag bis zum letzten Kurs des Charts.

    idx_chart: dict mit "closes" (optional "dates") - das Chart-Format aller
    drei Repos. Gibt None zurueck, wenn sich der Zeitraum nicht abbilden
    laesst; der Aufrufer laesst den Pick dann aus der Edge-Kohorte weg
    (er bleibt in der normalen Kohorte, nur ohne Index-Bezug)."""
    closes = (idx_chart or {}).get("closes") or []
    dates = (idx_chart or {}).get("dates") or []
    if not closes or not closes[-1]:
        return None

    start = None
    if dates and len(dates) == len(closes):
        for i, d in enumerate(dates):
            if d and d >= signal_datum:
                start = closes[i]
                break
    else:
        offset = max(1, round((kalendertage or 0) * HANDELSTAGE_PRO_KALENDERTAG))
        if len(closes) > offset:
            start = closes[-1 - offset]
    if not start:
        return None
    return closes[-1] / start - 1


def index_return_fenster(idx_chart, start_datum, horizont_tage, vor_datum=None):
    """Index-Rendite ueber ein FESTES Fenster: vom Schlusskurs am Signaltag (erster
    Bar ab start_datum) bis zum Schlusskurs am ersten Handelstag >= start_datum +
    horizont_tage. Braucht zwingend eine Datumsreihe; ohne sie None (eine
    Naeherung waere hier irrefuehrend, weil der Vergleichswert selbst exakt
    datiert ist).

    Start und Stichtag folgen seit 2026-09-13 exakt denselben Regeln wie
    fenster_returns() (_start_index/_stichtag_index) - nur so messen Pick und
    Index denselben Zeitraum. Vorher begann der Index am Signaltagsschluss, der
    Pick aber beim geloggten Preis, und der ist je nach Logzeit Vortagesschluss,
    Intraday-Kurs oder Signaltagsschluss (Code-Review 2026-09-13). Ausserdem
    zaehlte hier der Intraday-Bar des laufenden Tages als Stichtag, sodass sich
    der Index-Vorsprung am Folgetag noch aendern konnte."""
    closes = (idx_chart or {}).get("closes") or []
    dates = (idx_chart or {}).get("dates") or []
    if not closes or not dates or len(dates) != len(closes):
        return None
    vor_datum = vor_datum or _heute()
    s = _start_index(dates, start_datum, vor_datum)
    e = _stichtag_index(dates, start_datum, horizont_tage, vor_datum)
    if s is None or e is None or e <= s or not closes[s] or not closes[e]:
        return None
    return closes[e] / closes[s] - 1


# ---------------------------------------------------------------------------
# Feste Fenster (seit 2026-09-13, Systempruefung Punkt 2)
# ---------------------------------------------------------------------------
# Kalendertage je Horizont: dieselben Schwellen, die alle Forward-Tests seit
# jeher als Mindestalter nutzen, und derselbe 78-Tage-Stichtag wie
# exit_simulation.HORIZONT_TAGE.
HORIZONTE_TAGE = (("4W", 21), ("8W", 50), ("12W", 78))


def _heute():
    from datetime import date
    return date.today().isoformat()


def _start_index(dates, signal_datum, vor_datum):
    """Index des Startbars: erster Bar mit Datum >= signal_datum, der strikt vor
    vor_datum liegt. Sein Schlusskurs ist der gemeinsame Startpunkt fuer Pick UND
    Index (seit 2026-09-13).

    Warum nicht der geloggte Preis: Stichproben aus Score- und Pivot-Logbuch
    zeigen, dass er je nach Logzeit etwas anderes meint - in den USA zu rund
    88 % den Vortagesschluss (Morgenlauf vor Handelsbeginn), in Europa nur zu
    50-60 %, zu 30-40 % einen Intraday-Kurs und zu ~10 % schon den
    Signaltagsschluss. Ein Index-Fenster laesst sich an diese Mischung nicht
    anpassen. Der Signaltagsschluss dagegen passt fuer jede Logzeit und liegt
    nie VOR dem Signal - wer das Signal morgens, mittags oder abends sieht, kann
    zu diesem Kurs noch einsteigen."""
    for i, d in enumerate(dates):
        if d and d >= signal_datum:
            return i if d < vor_datum else None
    return None


def _stichtag_index(dates, start_datum, tage, vor_datum):
    """Index des ersten Bars mit Datum >= start_datum + tage - aber nur, wenn
    dieser Bar strikt VOR vor_datum liegt. Der Bar des laufenden Tages ist bei
    Yahoo bis Handelsschluss ein Intraday-Stand; zaehlte er als Stichtag,
    aenderte sich ein "fester" Wert noch einmal, sobald der Bar final ist - und
    genau die Eigenschaft, die feste Fenster wertvoll macht, waere weg."""
    from datetime import datetime, timedelta
    try:
        grenze = (datetime.strptime(start_datum, "%Y-%m-%d")
                  + timedelta(days=tage)).strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return None
    for i, d in enumerate(dates):
        if d and d >= grenze:
            return i if d < vor_datum else None
    return None


def fenster_returns(chart, signal_datum, preis_signal, horizonte=HORIZONTE_TAGE,
                    vor_datum=None):
    """Rendite vom Schlusskurs am Signaltag bis zum Schlusskurs am ersten
    Handelstag >= Signaltag + N Kalendertage, je Horizont.

    Ersetzt das bisherige Verfahren aller Forward-Tests ("Signalkurs gegen den
    heutigen Kurs, einsortiert nach dem reifsten erreichten Horizont"). Das
    hatte zwei Fehler: Der 4W-Wert einer Episode aenderte sich jeden Tag, und
    jede Episode zaehlte nur in EINEM Horizont - 8W/12W blieben leer, solange
    Episoden nicht alt genug waren, und eine gereifte Episode verschwand aus
    der 4W-Kohorte. Jetzt zaehlt eine Episode in jedem erreichten Horizont,
    und ihr Wert dort steht fuer immer fest.

    -> {"4W": r|None, "8W": r|None, "12W": r|None} als Dezimalwerte. None, wenn
    der Stichtag im Chart (noch) nicht vorliegt oder der Chart keine
    Datumsreihe hat - dann wird bewusst nichts genaehert, der Wert soll ja
    exakt und dauerhaft sein."""
    out = {h: None for h, _ in horizonte}
    closes = (chart or {}).get("closes") or []
    dates = (chart or {}).get("dates") or []
    if not preis_signal or not closes or not dates or len(dates) != len(closes):
        return out
    vor_datum = vor_datum or _heute()
    # Startkurs = Schlusskurs am Signaltag aus dem Chart, NICHT preis_signal
    # (seit 2026-09-13, siehe _start_index). preis_signal dient nur noch als
    # Pruefung, dass der Logbuch-Eintrag vollstaendig ist.
    s = _start_index(dates, signal_datum, vor_datum)
    if s is None or not closes[s]:
        return out
    start = closes[s]
    for h, tage in horizonte:
        i = _stichtag_index(dates, signal_datum, tage, vor_datum)
        if i is not None and i > s and closes[i]:
            out[h] = closes[i] / start - 1
    return out


def hat_datumsreihe(chart):
    """True, wenn der Chart eine zu den Kursen passende Datumsreihe fuehrt -
    Voraussetzung fuer feste Fenster."""
    c = chart or {}
    d = c.get("dates") or []
    return bool(d) and len(d) == len(c.get("closes") or [])


def _index_return_zwischen(idx_chart, start_datum, end_datum, vor_datum):
    """Index-Rendite vom ersten Bar ab start_datum bis zum ersten Bar ab
    end_datum - also an den Handelstagen, die der PICK tatsaechlich verwendet
    hat, nicht an denen, die sich aus dem Index-Kalender ergeben wuerden."""
    closes = (idx_chart or {}).get("closes") or []
    dates = (idx_chart or {}).get("dates") or []
    if not closes or not dates or len(dates) != len(closes):
        return None
    s = _start_index(dates, start_datum, vor_datum)
    e = _start_index(dates, end_datum, vor_datum)
    if s is None or e is None or e <= s or not closes[s] or not closes[e]:
        return None
    return closes[e] / closes[s] - 1


def index_return_fuer_pick(idx_charts, markt, pick_chart, signal_datum, tage,
                           ticker=None, vor_datum=None):
    """Index-Rendite ueber EXAKT die Handelstage, die der Pick fuer diesen
    Horizont verwendet (seit 2026-09-13, Code-Review).

    Start- und Stichtag werden zuerst am Pick-Chart bestimmt (dieselben Regeln
    wie fenster_returns), erst dann wird im Index-Chart der jeweils erste Bar
    ab diesen Daten gesucht. Vorher bestimmte der Index beides nach seinem
    eigenen Kalender - bei Boersen mit eigenen Feiertagen lagen Pick und Index
    dann einen Tag auseinander. Beleg: Signal am 2026-08-10, 4W-Stichtag
    2026-08-31 - London geschlossen, SHEL.L endete am 01.09., ^STOXX am 31.08.

    Ohne Datumsreihe im Pick-Chart faellt die Rechnung auf das Kalenderfenster
    des Index zurueck (index_return_fenster)."""
    vor_datum = vor_datum or _heute()
    idx_chart = idx_charts.get(markt_fuer(markt, ticker))
    if idx_chart is None:
        idx_chart = idx_charts.get(STANDARD_MARKT)
    pick_dates = (pick_chart or {}).get("dates") or []
    if not hat_datumsreihe(pick_chart):
        return index_return_fenster(idx_chart, signal_datum, tage, vor_datum)
    s = _start_index(pick_dates, signal_datum, vor_datum)
    e = _stichtag_index(pick_dates, signal_datum, tage, vor_datum)
    if s is None or e is None or e <= s:
        return None
    return _index_return_zwischen(idx_chart, pick_dates[s], pick_dates[e], vor_datum)


def fenster_edges(idx_charts, markt, signal_datum, returns, horizonte=HORIZONTE_TAGE,
                  pick_chart=None, ticker=None, vor_datum=None):
    """Vorsprung gegenueber dem Leitindex je Horizont. None, wo der Pick-Return
    fehlt oder der Index-Zeitraum nicht bestimmbar ist.

    Mit pick_chart (seit 2026-09-13 von allen Engines uebergeben) misst der
    Index exakt an den Handelstagen des Picks (index_return_fuer_pick), und mit
    ticker wird ein fehlender Markt aus dem Boersensuffix abgeleitet
    (markt_fuer). Ohne pick_chart gilt das Kalenderfenster des Index."""
    vor_datum = vor_datum or _heute()
    out = {}
    for h, tage in horizonte:
        r = returns.get(h)
        if r is None:
            out[h] = None
            continue
        if pick_chart is not None:
            idx = index_return_fuer_pick(idx_charts, markt, pick_chart, signal_datum,
                                         tage, ticker=ticker, vor_datum=vor_datum)
        else:
            idx_chart = idx_charts.get(markt_fuer(markt, ticker))
            if idx_chart is None:
                idx_chart = idx_charts.get(STANDARD_MARKT)
            idx = index_return_fenster(idx_chart, signal_datum, tage, vor_datum)
        out[h] = (r - idx) if idx is not None else None
    return out


def laengster_horizont(returns, horizonte=HORIZONTE_TAGE):
    """(label, return) des laengsten erreichten Horizonts - fuer die
    Einzelfall-Listen der Frontends, die je Episode genau EINE Zeile zeigen
    (sonst erschiene dieselbe Episode dreimal als "bester Einzelfall")."""
    for h, _ in reversed(horizonte):
        if returns.get(h) is not None:
            return h, returns[h]
    return None, None


# ---------------------------------------------------------------------------
# Belegter Handelstag statt Schreibdatum (seit 2026-10-04)
# ---------------------------------------------------------------------------
# Bis dahin trugen alle Forward-Logbuecher als "datum" das SCHREIBdatum
# (datetime.now()). Zwei Folgen, belegt am Rotations-Logbuch gegen echte
# Yahoo-Schlusskurse: (1) der Signalkurs war fast immer der Schluss des
# VORHERIGEN Handelstags (Morgenlauf vor Boersenstart), das Datum also um
# einen Tag verschoben; (2) Sa, So und Mo - ebenso ein Feiertag und der Tag
# danach - starteten in fenster_returns() am selben Bar und waren damit
# Dubletten mit identischem Ergebnis (je nach Engine 15-32 % aller Episoden).
# Neue Eintraege fuehren deshalb zusaetzlich "handelstag" (der juengste
# abgeschlossene Handelstag, den der Lauf gesehen haben kann); "datum" bleibt
# das Logdatum, weil die 120-Tage-Aufbewahrung daran haengt. Altbestand wird
# nie umgeschrieben - die Auswertung filtert Dubletten ueber den Startbar
# (ist_dublette), das wirkt auf alte und neue Eintraege gleichermassen.

def _tag_danach(datum):
    from datetime import datetime, timedelta
    return (datetime.strptime(datum, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")


def letzter_handelstag(chart, vor_datum=None):
    """Datum des letzten Bars STRIKT vor vor_datum (Standard: heute). Der Bar
    des laufenden Tages zaehlt nie - er ist bis Handelsschluss ein Intraday-
    Stand (gleiche Regel wie _stichtag_index). None ohne Datumsreihe."""
    vor_datum = vor_datum or _heute()
    dates = (chart or {}).get("dates") or []
    kandidaten = [d for d in dates if d and d < vor_datum]
    return max(kandidaten) if kandidaten else None


def handelstag_fuer(idx_charts, markt, ticker=None, vor_datum=None):
    """Belegter Handelstag fuer einen neuen Logbuch-Eintrag, bestimmt am
    Leitindex SEINES Marktes (markt_fuer). Bewusst nicht am Ticker-Chart: die
    Engines loggen bis zu ~400 Eintraege je Lauf, die Index-Charts holt
    lade_index_charts() ohnehin. Ein boersenspezifischer Feiertag des Tickers
    stoert nicht - die Dubletten-Pruefung der Auswertung arbeitet am echten
    Ticker-Chart. None, wenn der Index-Chart fehlt (der Eintrag wird dann wie
    bisher nur mit Logdatum geschrieben)."""
    idx_charts = idx_charts or {}
    idx_chart = idx_charts.get(markt_fuer(markt, ticker)) or idx_charts.get(STANDARD_MARKT)
    return letzter_handelstag(idx_chart, vor_datum)


def logbuch_schluessel(eintrag, *felder):
    """Schluessel fuer die Doppel-Pruefung beim Loggen: belegter Handelstag
    plus die genannten Felder (Ticker, Kohorte ...). Eintraege ohne
    "handelstag" (Altbestand, Index nicht abrufbar) bekommen einen eigenen
    Namensraum mit dem Logdatum - sonst wuerde ein altes Logdatum, das zufaellig
    dem neuen Handelstag gleicht, einen echten neuen Eintrag blockieren."""
    ht = eintrag.get("handelstag")
    tag = ("HT", ht) if ht else ("LOG", eintrag.get("datum"))
    return (tag,) + tuple(eintrag.get(f) for f in felder)


def start_datum(eintrag):
    """Ab welchem Datum fenster_returns() den Startbar sucht.

    Neue Eintraege (mit "handelstag"): erster Bar NACH dem belegten
    Handelstag - das Signal stand erst nach dessen Schluss fest, eingestiegen
    werden kann fruehestens am naechsten Handelstag. Altbestand: erster Bar ab
    Logdatum (bisherige Regel). Beides meint denselben Bar: ein Logdatum lag
    bisher immer nach dem Handelstag, dessen Kurse der Lauf sah."""
    ht = eintrag.get("handelstag")
    if ht:
        try:
            return _tag_danach(ht)
        except (ValueError, TypeError):
            pass
    return eintrag.get("datum")


def episoden_start(chart, start_ab, vor_datum=None):
    """Datum des Startbars einer Episode - der Schluessel, ueber den die
    Auswertung Dubletten erkennt (Sa/So/Mo bzw. Feiertag + Folgetag landen
    alle auf demselben Bar). None ohne Datumsreihe; fenster_returns() liefert
    dann ohnehin keinen Wert, die Episode wird gar nicht erst gezaehlt."""
    if not hat_datumsreihe(chart):
        return None
    dates = chart["dates"]
    s = _start_index(dates, start_ab, vor_datum or _heute())
    return dates[s] if s is not None else None


def ist_dublette(gesehen, chart, start_ab, *kohorte):
    """True, wenn dieselbe Episode (gleiche Kohorte, gleicher Startbar) in
    diesem Lauf schon gezaehlt wurde; sonst wird sie in `gesehen` vermerkt.
    Die erste - also aelteste - Nennung gewinnt, weil die Logbuecher
    chronologisch angehaengt werden. Nichts wird geloescht: die Dublette
    bleibt im Logbuch stehen und zaehlt nur nicht doppelt."""
    schluessel = tuple(kohorte) + (episoden_start(chart, start_ab),)
    if schluessel in gesehen:
        return True
    gesehen.add(schluessel)
    return False


def ergaenze_edge(stats, edge_rets):
    """Haengt die Index-Kennzahlen an ein fertiges _stats()-Ergebnis - gleiche
    Feldnamen wie score_backtest.py sie seit jeher schreibt, damit
    backtest-vergleich.html alle Engines gleich behandeln kann:
      edge_idx_avg = Ø-Vorsprung gegenueber dem Index (Prozentpunkte)
      edge_idx_win = Anteil der Picks, die den Index geschlagen haben
    edge_rets: Liste von (Pick-Return - Index-Return) als Dezimalwerte."""
    if not edge_rets:
        return stats
    n = len(edge_rets)
    stats["edge_idx_avg"] = round(sum(edge_rets) / n * 100, 2)
    stats["edge_idx_win"] = round(sum(1 for r in edge_rets if r > 0) / n * 100, 1)
    stats["edge_idx_n"] = n
    return stats


def lade_index_charts(hole_chart, *args, **kwargs):
    """Holt die Leitindex-Charts einmal pro Lauf. `hole_chart` ist die
    repo-eigene Abruffunktion; zusaetzliche Argumente werden durchgereicht
    (Signal-Hub: (symbol, cache), Price-Action-Hub/Rotation-Dashboard:
    (symbol, cache, heute)). Zwei zusaetzliche Yahoo-Abrufe je Lauf."""
    charts = {}
    for markt, sym in INDEX.items():
        try:
            charts[markt] = hole_chart(sym, *args, **kwargs) or {}
        except Exception:
            charts[markt] = {}
    return charts


def edge_fuer(idx_charts, markt, signal_datum, kalendertage, pick_return):
    """Bequemer Einzelaufruf: Vorsprung eines Picks gegenueber seinem Index.
    None, wenn der Index-Zeitraum nicht bestimmbar ist."""
    markt = markt if markt in idx_charts else STANDARD_MARKT
    idx_ret = index_return(idx_charts.get(markt), signal_datum, kalendertage)
    if idx_ret is None:
        return None
    return pick_return - idx_ret


# ---------------------------------------------------------------------------
# Haertetest (seit 2026-12-29): Beta, Handelskosten, ohne die besten Tage
# ---------------------------------------------------------------------------
# edge_idx_* zieht den Index 1:1 ab und unterstellt damit jeder Aktie Beta 1.
# Momentum-Werte schwanken oft staerker als der Markt: Steigt er, sieht eine
# Kohorte mit Beta 1,5 nach Vorsprung aus, obwohl sie nur mehr Marktrisiko
# trug. Handelskosten fehlten in allen Forward-Tests ganz.
# REINE ZUSATZANZEIGE neben den bisherigen Zahlen (backtest-vergleich.html):
# nie Score, Filter, Ampel, Push oder Grundlage der festgelegten
# Hauptvergleiche. Kein Urteil - das faellt weiter der Statistik-Skeptiker.

# Fest 120 Handelstage, nicht "so viel wie da ist": Price-Action-Hub laedt nur
# ein Jahr Kurse, ein laengeres Fenster wuerde je Engine und Lauf wandern.
BETA_TAGE = 120
BETA_MINDEST_TAGE = 100
# Tagessprung, ab dem ein Kurs als Datenfehler gilt (Pence/Pfund, fehlender Split)
BETA_MAX_TAGESSPRUNG = 0.5
# ANNAHME, nicht gemessen: Kauf und Verkauf zusammen, Gebuehr + Spanne + Ausfuehrung
KOSTEN_RUNDE = 0.003
BESTE_TAGE = 5
# Darunter sind fuenf Tage ein zu grosser Teil der Stichprobe
BESTE_TAGE_MINDEST_SIGNALTAGE = 20


class Haertetest:
    """Sammelt die Episoden eines Laufs und wertet sie je Kohorte/Horizont aus."""

    def __init__(self, idx_charts):
        self._idx = {}
        for markt, c in (idx_charts or {}).items():
            if hat_datumsreihe(c):
                self._idx[markt] = {d: k for d, k in zip(c["dates"], c["closes"]) if d and k}
        self._beta = {}
        self._faelle = {}    # (kohorte, horizont) -> [(startbar, rendite, edge, beta)]

    def beta(self, markt, pick_chart, start_ab, ticker=None, vor_datum=None):
        """Beta gegen den Leitindex aus den BETA_TAGE Tagesrenditen VOR dem
        Einstiegsbar - nie aus Kursen danach, sonst kennte der Test die Zukunft.
        None bei zu kurzer Historie (z.B. Boersengang)."""
        startbar = episoden_start(pick_chart, start_ab, vor_datum)
        idx = self._idx.get(markt_fuer(markt, ticker)) or self._idx.get(STANDARD_MARKT)
        if startbar is None or not idx:
            return None
        schluessel = (ticker, markt_fuer(markt, ticker), startbar)
        if ticker and schluessel in self._beta:
            return self._beta[schluessel]
        bars = [(d, k) for d, k in zip(pick_chart["dates"], pick_chart["closes"])
                if d and k and d < startbar and d in idx][-(BETA_TAGE + 1):]
        paare = []
        for (d0, k0), (d1, k1) in zip(bars, bars[1:]):
            r = k1 / k0 - 1
            if abs(r) <= BETA_MAX_TAGESSPRUNG:
                paare.append((idx[d1] / idx[d0] - 1, r))
        wert = None
        if len(paare) >= BETA_MINDEST_TAGE:
            mx = sum(x for x, _ in paare) / len(paare)
            my = sum(y for _, y in paare) / len(paare)
            var = sum((x - mx) ** 2 for x, _ in paare)
            if var > 0:
                wert = sum((x - mx) * (y - my) for x, y in paare) / var
        if ticker:
            self._beta[schluessel] = wert
        return wert

    def lege(self, kohorte, startbar, returns, edges, beta):
        """Eine Episode in jedem erreichten Horizont ablegen."""
        for h, r in returns.items():
            edge = (edges or {}).get(h)
            if r is not None and edge is not None:
                self._faelle.setdefault((kohorte, h), []).append((startbar, r, edge, beta))

    def auswertung(self, ohne_kosten=()):
        """{kohorte: {horizont: Kennzahlen in Prozent(punkten)}}. Alle Werte
        eines Feldes stammen von DENSELBEN n Episoden (mit Beta), damit
        edge_idx_avg und alpha_avg vergleichbar sind.
        ohne_kosten: baerische Kohorten - dort ist ein Minus das Ziel, Kosten
        eines Kaufs abzuziehen waere sinnlos."""
        out = {}
        for (kohorte, h), alle in self._faelle.items():
            f = [x for x in alle if x[3] is not None]
            if not f:
                continue
            n = len(f)
            # Rendite - Beta * Indexrendite; Indexrendite = Rendite - Vorsprung
            alpha = [(tag, r - b * (r - e)) for tag, r, e, b in f]
            mittel = sum(a for _, a in alpha) / n
            s = {"n": n, "n_ohne_beta": len(alle) - n,
                 "beta": round(sum(b for *_, b in f) / n, 2),
                 "edge_idx_avg": round(sum(e for _, _, e, _ in f) / n * 100, 2),
                 "alpha_avg": round(mittel * 100, 2)}
            tage = {}
            for tag, a in alpha:
                tage.setdefault(tag, []).append(a - KOSTEN_RUNDE)
            s["signaltage"] = len(tage)
            if kohorte not in ohne_kosten:
                s["netto_avg"] = round((mittel - KOSTEN_RUNDE) * 100, 2)
                s["netto_doppelt_avg"] = round((mittel - 2 * KOSTEN_RUNDE) * 100, 2)
                if len(tage) >= BESTE_TAGE_MINDEST_SIGNALTAGE:
                    rest = sorted(tage.values(), key=sum, reverse=True)[BESTE_TAGE:]
                    werte = [a for t in rest for a in t]
                    s["ohne_beste_tage_avg"] = round(sum(werte) / len(werte) * 100, 2)
            out.setdefault(kohorte, {})[h] = s
        return out


def haertetest_block(kohorten):
    """Ausgabeblock mit den Annahmen, damit die Seite sie nicht doppelt fuehrt."""
    return {"beta_tage": BETA_TAGE, "kosten_pct": round(KOSTEN_RUNDE * 100, 2),
            "beste_tage": BESTE_TAGE, "kohorten": kohorten}
