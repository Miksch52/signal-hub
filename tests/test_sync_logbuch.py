"""Sync-Skripte der Logbuecher: leere Dateien weder ablegen noch hochladen (seit 2026-12-22).
Laeuft mit einem nachgestellten npx in einem Wegwerf-HOME, ohne Netz."""
import os
import subprocess

SKRIPTE = os.path.join(os.path.dirname(__file__), "..", "scripts")
NPX = """#!/bin/bash
# npx --yes wrangler r2 object <get|put> signalhub-magazine/_state/<datei> --file=<pfad> --remote
name="$(basename "$6")"; pfad="${7#--file=}"
echo "$5 $name" >> "$HOME/aufrufe"
[ "$5" = put ] && exit 0
if [ -f "$HOME/r2/$name" ]; then cp "$HOME/r2/$name" "$pfad"; exit 0; fi
: > "$pfad"          # wie wrangler: leere Datei trotz fehlendem Objekt
[ "$name" = staerkste_archiv.json ] && exit 0
exit 1
"""


def starte(tmp, skript, r2=None, lokal=None):
    ablage = tmp / "Library" / "Application Support" / "SignalHub"
    for ordner in (ablage, tmp / "r2", tmp / "p" / "cloudflare-worker", tmp / "p" / "Signal-Hub" / "scripts"):
        ordner.mkdir(parents=True)
    for ziel, dateien in ((tmp / "r2", r2), (ablage, lokal)):
        for name, inhalt in (dateien or {}).items():
            (ziel / name).write_text(inhalt)
    npx = tmp / "npx"
    npx.write_text(NPX)
    npx.chmod(0o755)
    with open(os.path.join(SKRIPTE, skript), encoding="utf-8") as f:
        text = f.read()
    assert "/usr/local/bin/npx" in text
    kopie = tmp / "p" / "Signal-Hub" / "scripts" / skript
    kopie.write_text(text.replace("/usr/local/bin/npx", f'"{npx}"'))
    subprocess.run(["bash", str(kopie)], env={**os.environ, "HOME": str(tmp)}, check=True, capture_output=True)
    return {p.name: p.read_text() for p in ablage.iterdir()}, (tmp / "aufrufe").read_text().splitlines()


def test_holen_legt_keine_leeren_dateien_an_und_behaelt_den_lokalen_stand(tmp_path):
    dateien, _ = starte(tmp_path, "sync_logbuch_pull.sh", r2={"logbuch.json": "[2]"},
                        lokal={"logbuch.json": "[1]", "pivot_logbuch.json": "[1]"})
    assert dateien == {"logbuch.json": "[2]", "pivot_logbuch.json": "[1]"}


def test_sichern_ueberspringt_leere_dateien(tmp_path):
    _, aufrufe = starte(tmp_path, "sync_logbuch_push.sh", lokal={"logbuch.json": "[1]", "staerkste_archiv.json": ""})
    assert aufrufe == ["put logbuch.json"]
