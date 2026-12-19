#!/bin/bash
# Einmalige Einrichtung der Magazin-Ablage auf Google Drive (im Terminal ausführen).
# Meldet rclone mit dem Recht "drive.file" an (nur selbst angelegte Dateien) und
# legt die Zugangsdaten direkt als GitHub-Secret ab - sie werden nie angezeigt
# und bleiben nicht auf der Platte.
set -euo pipefail
RCLONE="$(command -v rclone || echo "$HOME/bin/rclone")"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

read -r -p "Client-ID aus der Google Cloud Console: " id
read -r -s -p "Clientschlüssel (Eingabe bleibt unsichtbar): " geheim
echo
[ -n "$id" ] && [ -n "$geheim" ] || { echo "Beide Werte werden gebraucht."; exit 1; }

echo "Gleich öffnet sich der Browser: mit dem Drive-Konto anmelden und zustimmen."
"$RCLONE" --config "$tmp/rclone.conf" config create gdrive drive \
  client_id "$id" client_secret "$geheim" scope drive.file >/dev/null
grep -q '^token = ' "$tmp/rclone.conf" || { echo "Anmeldung nicht abgeschlossen."; exit 1; }

"$RCLONE" --config "$tmp/rclone.conf" mkdir gdrive:TF-Magazine-Archiv
gh secret set GDRIVE_RCLONE_CONF --repo Miksch52/signal-hub < "$tmp/rclone.conf"
gh workflow run magazine-drive.yml --repo Miksch52/signal-hub
echo "Fertig. Der erste Kopierlauf ist gestartet (Actions → Magazin-Ablage Google Drive)."
