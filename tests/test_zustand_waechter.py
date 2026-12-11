#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Selbsttest: der Zustands-Waechter (src/zustand_waechter.py) laesst einen
geleerten oder kaputten Logbuch-Stand nie ueber den R2-Bestand schreiben
(seit 2026-12-11).

Funktional mit einem nachgebauten rclone (Wegwerfverzeichnis statt R2), dazu
statisch: jede Zustands-Zeile in pipeline.yml laeuft ueber den Waechter, und
der deploy-Job faerbt den Lauf bei einer Blockade rot.

Kein Netz, kein R2, keine POSTs.

  python3 -m pytest tests/test_zustand_waechter.py
"""

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest

HIER = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HIER, "..", "src")
sys.path.insert(0, SRC)
import zustand_waechter as zw  # noqa: E402

PIPELINE = os.path.join(HIER, "..", ".github", "workflows", "pipeline.yml")
SKRIPT = os.path.join(SRC, "zustand_waechter.py")

# Nachgebautes rclone: "r2:" zeigt auf $FAKE_R2, copy/copyto kopieren Dateien.
FAKE_RCLONE = """#!/usr/bin/env python3
import os, shutil, sys
def pfad(p):
    return os.path.join(os.environ["FAKE_R2"], p[3:]) if p.startswith("r2:") else p
cmd, quelle, ziel = sys.argv[1], pfad(sys.argv[2]), pfad(sys.argv[3])
if not os.path.exists(quelle):
    sys.exit(0 if cmd == "copyto" else 1)
if cmd == "copy":
    os.makedirs(ziel, exist_ok=True)
    ziel = os.path.join(ziel, os.path.basename(quelle))
else:
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
shutil.copyfile(quelle, ziel)
"""


class Pruefregeln(unittest.TestCase):
    def test_umfang(self):
        self.assertEqual(zw.umfang([1, 2, 3]), 3)
        self.assertEqual(zw.umfang({"stand": "x", "eintraege": list(range(40))}), 40)
        self.assertEqual(zw.umfang({str(i): {} for i in range(25)}), 25)
        self.assertEqual(zw.umfang("text"), 0)


class Ablauf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.r2 = os.path.join(t, "r2")
        self.lokal = os.path.join(t, "lokal")
        binordner = os.path.join(t, "bin")
        for d in (os.path.join(self.r2, "_state"), self.lokal, binordner):
            os.makedirs(d)
        rclone = os.path.join(binordner, "rclone")
        with open(rclone, "w") as f:
            f.write(FAKE_RCLONE)
        os.chmod(rclone, os.stat(rclone).st_mode | stat.S_IEXEC)
        self.marker = os.path.join(t, "waechter", "blockiert.txt")
        self.env = dict(os.environ, FAKE_R2=self.r2, ZUSTAND_BLOCKIERT=self.marker,
                        PATH=binordner + os.pathsep + os.environ["PATH"])

    def tearDown(self):
        self.tmp.cleanup()

    def schreibe(self, wo, name, daten, roh=False):
        ordner = os.path.join(self.r2, "_state") if wo == "r2" else self.lokal
        with open(os.path.join(ordner, name), "w") as f:
            f.write(daten if roh else json.dumps(daten))

    def r2_inhalt(self, name):
        with open(os.path.join(self.r2, "_state", name)) as f:
            return json.load(f)

    def lauf(self, name):
        return subprocess.run(
            [sys.executable, SKRIPT, os.path.join(self.lokal, name), "r2:_state/"],
            env=self.env, capture_output=True, text=True)

    def blockiert(self):
        if not os.path.exists(self.marker):
            return ""
        with open(self.marker) as f:
            return f.read()

    def test_geleertes_logbuch_ueberschreibt_r2_nicht(self):
        bestand = [{"datum": f"2026-09-{i % 28 + 1:02d}", "ticker": f"T{i}"} for i in range(500)]
        self.schreibe("r2", "pivot_logbuch.json", bestand)
        self.schreibe("lokal", "pivot_logbuch.json", [])
        r = self.lauf("pivot_logbuch.json")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertEqual(len(self.r2_inhalt("pivot_logbuch.json")), 500)
        self.assertIn("pivot_logbuch.json", self.blockiert())
        self.assertIn("::error", r.stdout)

    def test_kaputtes_json_ueberschreibt_r2_nicht(self):
        self.schreibe("r2", "state.json", {"gesendet": {}})
        self.schreibe("lokal", "state.json", '{"gesendet": ', roh=True)
        self.assertEqual(self.lauf("state.json").returncode, 3)
        self.assertEqual(self.r2_inhalt("state.json"), {"gesendet": {}})

    def test_wachsendes_logbuch_wird_gesichert(self):
        self.schreibe("r2", "muster_logbuch.json", list(range(100)))
        self.schreibe("lokal", "muster_logbuch.json", list(range(104)))
        r = self.lauf("muster_logbuch.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.r2_inhalt("muster_logbuch.json")), 104)
        self.assertEqual(self.blockiert(), "")

    def test_altersgrenze_kappt_langsam_und_ist_erlaubt(self):
        self.schreibe("r2", "rotation_logbuch.json", list(range(100)))
        self.schreibe("lokal", "rotation_logbuch.json", list(range(80)))
        self.assertEqual(self.lauf("rotation_logbuch.json").returncode, 0)

    def test_erster_upload_ohne_r2_stand(self):
        self.schreibe("lokal", "neues_logbuch.json", [])
        self.assertEqual(self.lauf("neues_logbuch.json").returncode, 0)
        self.assertEqual(self.r2_inhalt("neues_logbuch.json"), [])

    def test_kleiner_antispam_zustand_darf_schrumpfen(self):
        self.schreibe("r2", "pivot_state.json", {"zustand": {str(i): 1 for i in range(90)}})
        self.schreibe("lokal", "pivot_state.json", {"zustand": {}})
        self.assertEqual(self.lauf("pivot_state.json").returncode, 0)

    def test_fehlende_lokale_datei_laedt_nichts(self):
        self.schreibe("r2", "hebel_logbuch.json", list(range(50)))
        self.assertEqual(self.lauf("hebel_logbuch.json").returncode, 1)
        self.assertEqual(len(self.r2_inhalt("hebel_logbuch.json")), 50)


class Pipeline(unittest.TestCase):
    def setUp(self):
        with open(PIPELINE, encoding="utf-8") as f:
            self.yml = f.read()

    def test_jeder_json_zustand_laeuft_ueber_den_waechter(self):
        zeilen = [z.strip() for z in self.yml.splitlines()
                  if re.search(r'\.json"? r2:signalhub-magazine/_state/', z)]
        self.assertGreaterEqual(len(zeilen), 15)
        ungeschuetzt = [z for z in zeilen if "zustand_waechter.py" not in z]
        self.assertEqual(ungeschuetzt, [], "Zustands-Upload ohne Waechter")

    def test_deploy_job_meldet_blockade_rot(self):
        deploy = self.yml.split("\n  deploy:\n", 1)[1]
        self.assertIn("zustand-waechter-*", deploy)
        self.assertIn("ZUSTAND_BLOCKIERT", self.yml)
        self.assertIn("exit 1", deploy.split("Zustands-Waechter: Blockaden melden", 1)[1])

    def test_sicherungsordner_wird_nicht_mitgeladen(self):
        self.assertIn('--exclude "_sicherung/**"', self.yml)


if __name__ == "__main__":
    unittest.main()
