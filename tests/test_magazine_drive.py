"""Magazin-Ablage auf Drive: R2 ist nur ein 21-Tage-Fenster, Drive das Archiv.
Deshalb darf der Workflow dort nie etwas löschen und nur Magazine kopieren."""
import os
import re

WURZEL = os.path.join(os.path.dirname(__file__), "..")


def lies(*teile):
    with open(os.path.join(WURZEL, *teile), encoding="utf-8") as f:
        return f.read()


def test_nur_kopieren_nie_loeschen():
    text = lies(".github", "workflows", "magazine-drive.yml")
    befehle = re.findall(r"^\s*rclone (\w+)", text, re.M)
    assert befehle == ["copy"]
    assert '--include "/*.pdf"' in text
    assert "--ignore-existing" in text


def test_einrichtung_nur_mit_engem_recht():
    text = lies("scripts", "drive_einrichten.sh")
    assert "scope drive.file" in text
    assert "GDRIVE_RCLONE_CONF" in text
