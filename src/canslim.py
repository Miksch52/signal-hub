"""CAN SLIM nach William O'Neil als reine Anzeige (Paket D, seit 2026-12-12).

Fuehrt vorhandene Felder eines Signal-Hub-Treffers zu sieben Buchstaben zusammen.
Kein Score, kein Filter: erst nach Forward-Test (Backtest-Pflicht, CLAUDE.md).
Fehlt die Datengrundlage, ist der Buchstabe "unbekannt" (None) und zaehlt
weder als erfuellt noch als verfehlt.

  C  Quartalsgewinn >= +25 % zum Vorjahresquartal (Code 33 bzw. Yahoo-Quartal).
     Gewinn nach Verlust: nicht berechenbar -> unbekannt; Verlust: verfehlt
  A  Jahresgewinn >= +25 %: Nasdaq-EPS, sonst Nettogewinn des letzten
     Geschaeftsjahres (Yahoo, seit 2026-12-13), sonst zwei Quartale in Folge.
     Der Nettogewinn muss zugleich ueber allen frueheren Jahren im Abruf liegen:
     O'Neil laesst ein schwaches Jahr nur gelten, wenn der Gewinn danach auf ein
     neues Hoch steigt. Blosse Erholung nach einem Einbruch zaehlt nicht.
     Vorjahr mit Verlust: Wachstum nicht berechenbar -> unbekannt, bei erneutem
     Verlust verfehlt
  N  hoechstens 15 % unter dem 52-Wochen-Hoch
  S  Nachfrage: Auf-/Ab-Volumen (50 T) ueber 1,0
  L  Marktfuehrer: RS-Rating >= 80
  I  Institutionen haben im letzten 13F-Quartal aufgestockt
  M  Marktampel des Marktes gruen
"""
import re

SCHWELLE_GEWINN = 0.25
SCHWELLE_ABSTAND_HOCH = 15.0
SCHWELLE_RS = 80
SCHWELLE_UD = 1.0
BUCHSTABEN = ("C", "A", "N", "S", "L", "I", "M")


def _zahl(text, muster):
    m = re.search(muster, text or "")
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except ValueError:
        return None


def _pct(x):
    return f"{x * 100:+.0f} %"


def quartalslage(c33):
    """'turnaround' (Gewinn nach Verlust), 'verlust' oder None. Seit 2026-12-27: diese
    Werte standen bis dahin als "keine Quartalszahlen" da, obwohl die Reihe vorlag.
    eps_erfuellt ohne eps_yoy_pct heisst laut yahoo_code33: Vorjahr <= 0, jetzt Gewinn."""
    if not (c33 or {}).get("verfuegbar") or c33.get("eps_yoy_pct") is not None:
        return None
    if c33.get("eps_erfuellt"):
        return "turnaround"
    m = c33.get("marge_aktuell_pct")
    return "verlust" if isinstance(m, (int, float)) and m < 0 else None


def bewerte(e):
    """{'C': {'ok': True/False/None, 'text': ...}, ...} fuer einen Treffer."""
    f = e.get("faktoren") or {}
    fz = e.get("fundamental_zahlen") or {}
    c33 = e.get("code33") or {}
    r = {}

    # C - aktuelles Quartal
    q = None
    if c33.get("verfuegbar") and c33.get("eps_yoy_pct") is not None:
        q = c33["eps_yoy_pct"] / 100
        art = "Nettogewinn" if c33.get("eps_ersatz") else "EPS"
        quelle = f"{art} Quartal {c33.get('quartal')}"
    elif fz.get("eps_g") is not None and fz.get("quelle") != "nasdaq":
        q = fz["eps_g"]
        quelle = "EPS Quartal (" + ("Trend-Screener" if fz.get("quelle") == "trendscreener" else "Yahoo") + ")"
    if q is not None:
        r["C"] = {"ok": q >= SCHWELLE_GEWINN, "text": f"{quelle} {_pct(q)}"}
    elif quartalslage(c33) == "turnaround":
        r["C"] = {"ok": None, "text": f"Gewinn nach Verlust im Vorjahresquartal, Wachstum nicht berechenbar (Quartal {c33.get('quartal')})"}
    elif quartalslage(c33) == "verlust":
        r["C"] = {"ok": False, "text": f"Verlust im Quartal {c33.get('quartal')}"}
    else:
        r["C"] = {"ok": None, "text": ("nur Halbjahres-/Jahreszahlen" if e.get("code33_grund") == "nur_jahr"
                                       else "keine Quartalszahlen")}

    # A - jaehrlich / nachhaltig
    if fz.get("quelle") == "nasdaq" and fz.get("eps_g") is not None:
        a = fz["eps_g"]
        r["A"] = {"ok": a >= SCHWELLE_GEWINN, "text": f"EPS Jahr {_pct(a)} (Nasdaq)"}
    elif e.get("jahresgewinn"):
        j = e["jahresgewinn"]
        gj = f"Geschäftsjahr bis {j['gj'][8:10]}.{j['gj'][5:7]}.{j['gj'][:4]}"
        if j.get("gewinn_verlust"):
            r["A"] = {"ok": False, "text": f"Verlust ({gj})"}
        elif j.get("g") is not None:
            davor = f", davor {_pct(j['g_vor'])}" if j.get("g_vor") is not None else ""
            wert = "über +999 %" if j["g"] > 9.99 else _pct(j["g"])
            erholung = j["g"] >= SCHWELLE_GEWINN and not j.get("neues_hoch")
            r["A"] = {"ok": j["g"] >= SCHWELLE_GEWINN and not erholung,
                      "text": f"Nettogewinn {wert}{davor}{', nur Erholung unter früherem Gewinn' if erholung else ''} ({gj})"}
        else:
            r["A"] = {"ok": None, "text": f"Gewinn nach Verlust im Vorjahr, Wachstum nicht berechenbar ({gj})"}
    elif fz.get("eps_g") is not None and fz.get("eps_g_prior") is not None:
        ok = fz["eps_g"] >= SCHWELLE_GEWINN and fz["eps_g_prior"] >= SCHWELLE_GEWINN
        r["A"] = {"ok": ok, "text": f"EPS {_pct(fz['eps_g'])}, davor {_pct(fz['eps_g_prior'])}"}
    else:
        r["A"] = {"ok": None, "text": "keine Jahreszahlen"}

    # N - neues Hoch
    ab = _zahl((f.get("naehe_52w_hoch") or {}).get("detail"), r"(\d+(?:[.,]\d+)?)% unter 52W-Hoch")
    if ab is None and "neues 52W-Hoch" in ((f.get("naehe_52w_hoch") or {}).get("detail") or ""):
        ab = 0.0
    r["N"] = ({"ok": ab <= SCHWELLE_ABSTAND_HOCH, "text": f"{ab:.0f} % unter dem 52W-Hoch"} if ab is not None
              else {"ok": None, "text": "kein Hoch-Abstand"})

    # S - Angebot und Nachfrage
    ud = _zahl((f.get("smart_money") or {}).get("detail"), r"U/D-Vol (\d+(?:[.,]\d+)?)")
    r["S"] = ({"ok": ud > SCHWELLE_UD, "text": f"Auf-/Ab-Volumen {ud:.2f}".replace(".", ",")} if ud is not None
              else {"ok": None, "text": "kein Volumenverhältnis"})

    # L - Leader
    rs = e.get("rs_rating")
    r["L"] = ({"ok": rs >= SCHWELLE_RS, "text": f"RS-Rating {rs}"} if isinstance(rs, (int, float))
              else {"ok": None, "text": "kein RS-Rating"})

    # I - institutionelle Nachfrage
    it = e.get("institutional_trend") or {}
    reihe = it.get("norm_pct") or []
    letzt = reihe[-1] if reihe else None
    if it.get("verfuegbar") and isinstance(letzt, (int, float)):
        r["I"] = {"ok": letzt > 0, "text": f"13F letztes Quartal {letzt:+.1f} %".replace(".", ",")}
    else:
        r["I"] = {"ok": None, "text": "keine 13F-Veränderung (nur US)"}

    # M - Marktrichtung
    amp = (e.get("marktampel") or {}).get("ampel")
    r["M"] = ({"ok": amp == "gruen", "text": "Marktampel " + {"gruen": "grün"}.get(amp, amp)} if amp
              else {"ok": None, "text": "keine Marktampel"})
    return r


def zusammenfassung(b):
    erfuellt = sum(1 for k in BUCHSTABEN if b[k]["ok"] is True)
    bekannt = sum(1 for k in BUCHSTABEN if b[k]["ok"] is not None)
    return {"erfuellt": erfuellt, "bekannt": bekannt, "gesamt": len(BUCHSTABEN),
            "kurz": "".join(k if b[k]["ok"] else ("·" if b[k]["ok"] is None else "–") for k in BUCHSTABEN),
            "buchstaben": b}


def ergaenze(ergebnisse):
    """Setzt e['canslim'] fuer alle Treffer (reine Anzeige)."""
    for e in ergebnisse:
        try:
            e["canslim"] = zusammenfassung(bewerte(e))
        except Exception:
            e["canslim"] = None
