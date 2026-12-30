"""Ein Pipeline-Lauf ohne neue Daten darf aus R2 geholte Kopien nicht zurueckschreiben (30.12.2026)."""
import os
import re
import shutil
import subprocess

import pytest

YML = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "pipeline.yml")
KOPIEN = {"pivot_backtest.json", "pivot_backtest.js", "top_setups_katalysator.json", "top_setups_katalysator.js"}
FRISCH = {"truflation.json", "signals.json", "signals.js"}


def _schritt():
    with open(YML, encoding="utf-8") as f:
        text = f.read()
    teil = text[text.index("- name: Ausgabedateien nach R2 hochladen"):]
    env, run = re.search(r"        env:\n(.*?)        run: \|\n((?:          [^\n]*\n)+)", teil, re.S).groups()
    return env, re.sub(r"^          ", "", run, flags=re.M)


def test_schritt_kennt_das_slot_ergebnis():
    assert "NEUE_DATEN: ${{ needs.signal-hub.outputs.neue_daten }}" in _schritt()[0]


@pytest.mark.skipif(not shutil.which("rclone"), reason="rclone fehlt (GitHub-Testlauf)")
@pytest.mark.parametrize("neu, erwartet", [("true", KOPIEN | FRISCH), ("", FRISCH)])
def test_leerlauf_laedt_keine_kopien_hoch(tmp_path, neu, erwartet):
    quelle = tmp_path / "data" / "signal-hub"
    quelle.mkdir(parents=True)
    for n in KOPIEN | FRISCH | {"ARTIFACT_KEEP"}:
        (quelle / n).write_text("neu")
    skript = _schritt()[1].replace("r2:signalhub-magazine/", str(tmp_path / "ziel") + "/")
    assert "r2:" not in skript      # nie gegen den echten Speicher
    subprocess.run(["bash", "-e", "-c", skript], cwd=tmp_path, check=True,
                   env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), "NEUE_DATEN": neu})
    assert set(os.listdir(tmp_path / "ziel" / "_deploy" / "signal-hub")) == erwartet


def test_monatswaechter_nur_mit_neuen_daten():
    with open(YML, encoding="utf-8") as f:
        text = f.read()
    assert ("- name: Forward-Test-Waechter ausfuehren\n"
            "        if: needs.signal-hub.outputs.neue_daten == 'true'\n") in text
