"""CRV je Aktie: crv_setup.py muss rechnen wie der Setup-Check in
setup-detail.html (skChart/skStandard)."""
import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import sys
WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "src"))
import crv_setup  # noqa: E402
import universum  # noqa: E402


def _treffer(sym, seed, tt=7, tage=126):
    z = random.Random(seed)
    c, h, l, kurs = [], [], [], 100.0
    for _ in range(tage):
        kurs *= 1 + z.uniform(-0.025, 0.032)
        c.append(round(kurs, 2))
        h.append(round(kurs * (1 + z.uniform(0, 0.02)), 2))
        l.append(round(kurs * (1 - z.uniform(0, 0.02)), 2))
    s50 = [round(sum(c[max(0, i - 49):i + 1]) / min(i + 1, 50), 2) if i >= 49 else None
           for i in range(tage)]
    return {"ticker": sym, "trend_template": {"erfuellt": tt, "gesamt": 8},
            "chart": {"c": c, "h": h, "l": l, "s50": s50, "v": [1000] * tage}}


def test_ableitung_und_rechnung():
    hochs = [10.0] * 30 + [20.0] + [15.0] * 5
    tiefs = [9.0] * 30 + [18.0, 14.0, 13.0, 14.0, 14.0, 14.0]
    assert crv_setup.ableiten(hochs, tiefs, 15.0, 12.0, 7, 8) == (20.0, 13.0)
    assert crv_setup.ableiten(hochs, tiefs, 11.0, 12.0, 8, 8) is None   # unter SMA 50
    assert crv_setup.ableiten(hochs, tiefs, 15.0, 12.0, 5, 8) is None   # Trend-Template < 6
    r = crv_setup.rechne(100.0, 92.0)
    assert r["crv"] == 2.5 and r["sp"] == 8.0
    assert crv_setup.rechne(100.0, 100.0) is None


def test_pivot_engine_hat_vorrang():
    t = _treffer("AAA", 1)
    w = crv_setup.baue([t], [{"ticker": "AAA", "pivot": 50.0, "stop": 45.0}])["AAA"]
    assert w["q"] == "engine" and w["crv"] == 2.0
    # Pivot ohne Stop: wie im Setup-Check kein CRV, auch keine Ableitung
    w = crv_setup.baue([t], [{"ticker": "AAA", "pivot": 50.0, "stop": None}])["AAA"]
    assert w == {"q": "kein"}


def test_universum_uebernimmt_crv():
    zeile = {"setup_pivot": 100.0, "setup_stop": 95.0}
    assert universum.crv_fuer("X", zeile, {}) == {"cr": 4.0, "sp": 5.0, "cq": "screener"}
    engine = {"X": {"q": "engine", "crv": 2.0, "sp": 10.0}}
    assert universum.crv_fuer("X", zeile, engine)["cq"] == "engine"
    # "kein Setup" des Signal-Hub wird nicht durch den Screener ueberstimmt
    assert universum.crv_fuer("X", zeile, {"X": {"q": "kein"}})["cr"] is None


def _js_funktion(quelle, name):
    m = re.search(r"^function %s\(.*?^}" % name, quelle, re.S | re.M)
    assert m, name
    return m.group(0)


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_gleich_wie_setup_check(tmp_path):
    html = (WURZEL / "setup-detail.html").read_text(encoding="utf-8")
    faelle = [{"t": _treffer("T%d" % i, i, tt=5 + i % 4), "p": None} for i in range(60)]
    faelle.append({"t": _treffer("P", 99), "p": {"pivot": 80.0, "stop": 74.0}})
    skript = """
const dzahl = v => String(v);
let SK = null;
const skMittel = a => { const b = a.filter(x => x!=null); return b.length ? b.reduce((x,y)=>x+y,0)/b.length : null; };
const document = {getElementById: () => ({})};
const skZeichne = () => {};
%s
%s
const faelle = JSON.parse(require('fs').readFileSync(process.argv[2]));
console.log(JSON.stringify(faelle.map(f => {
  SK = {t: f.t, p: f.p, ch: skChart(f.t)};
  skStandard();
  return [SK.ein.entry, SK.ein.stop, SK.ein.ziel];
})));
""" % (_js_funktion(html, "skChart"), _js_funktion(html, "skStandard"))
    (tmp_path / "s.js").write_text(skript, encoding="utf-8")
    (tmp_path / "f.json").write_text(json.dumps(faelle), encoding="utf-8")
    aus = subprocess.run(["node", str(tmp_path / "s.js"), str(tmp_path / "f.json")],
                         capture_output=True, text=True, check=True).stdout
    mit_crv = 0
    for f, (e, s, ziel) in zip(faelle, json.loads(aus)):
        w = crv_setup.fuer_treffer(f["t"], f["p"])
        if e and s and e > s:
            mit_crv += 1
            assert w["e"] == pytest.approx(e) and w["s"] == pytest.approx(s)
            assert w["crv"] == pytest.approx((ziel - e) / (e - s), abs=0.006)
        else:
            assert w == {"q": "kein"}
    assert mit_crv > 10
