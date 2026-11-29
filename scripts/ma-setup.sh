#!/bin/bash
# Music Assistant mit Soundpi verbinden (Token neu erzeugen). Aufruf: sudo /opt/soundpi/scripts/ma-setup.sh
set -e
[ "$(id -u)" = 0 ] || { echo "Bitte mit sudo starten." >&2; exit 1; }
/opt/soundpi/venv/bin/python /opt/soundpi/scripts/ma-setup.py \
  --token-file /var/lib/soundpi/ma-token --credentials-file /etc/soundpi/music-assistant.txt \
  --owner soundpi --interactive "$@"
systemctl restart soundpi-core
