#!/bin/bash
# Schneller Überblick: Dienste, Strom, Temperatur, letzte Fehler.
for s in soundpi-core soundpi-voice mpd raspotify shairport-sync soundpi-music-assistant soundpi-squeezelite soundpi-tidal-connect bluealsa bluealsa-aplay; do
  printf "%-16s %s\n" "$s" "$(systemctl is-active "$s" 2>/dev/null)"
done
echo
command -v vcgencmd >/dev/null && { vcgencmd get_throttled; vcgencmd measure_temp; }
echo
echo "Letzte Fehler (soundpi):"
journalctl -u soundpi-core -u soundpi-voice -p warning -n 15 --no-pager 2>/dev/null
