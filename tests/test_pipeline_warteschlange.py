"""Geplante Pipeline-Laeufe duerfen einen Slot nicht doppelt rechnen (22.12.2026)."""
import os
import re

YML = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "pipeline.yml")


def test_geplante_laeufe_stehen_an_manuelle_nicht():
    with open(YML, encoding="utf-8") as f:
        text = f.read()
    job = re.search(r"^  signal-hub:\n(.*?)^    steps:", text, re.M | re.S).group(1)
    gruppe = re.search(r"^    concurrency:\n      group: (.+)\n      cancel-in-progress: false$", job, re.M).group(1)
    assert "github.event_name == 'schedule' || inputs.geplant" in gruppe
    assert "'signal-hub-geplant'" in gruppe
    assert "github.run_id" in gruppe      # Cloud-Button: eigene Gruppe, wird nie verdraengt


def test_zustand_wird_im_selben_job_gelesen_und_gesichert():
    """Nur dann sieht der wartende Lauf den Slot des ersten als erledigt."""
    with open(YML, encoding="utf-8") as f:
        text = f.read()
    job = re.search(r"^  signal-hub:\n(.*?)(?=^  [\w-]+:\n)", text, re.M | re.S).group(1)
    lesen = job.index("_state/state.json")
    assert lesen < job.index("src/run.py --scheduled") < job.index("zustand_waechter.py ~/")
