#!/bin/bash
# Audio-Test: Ausgabe (links/rechts) und Mikrofon-Aufnahme. Aufruf: ./scripts/audio-test.sh
set -u
echo "== Soundkarten =="
aplay -l | grep -i -E "wm8960|card" || true
echo
echo "== Ausgabe: Sprecher links/rechts (2 Durchgänge) =="
speaker-test -D voice -c 2 -t wav -l 1 || echo "!! Ausgabe fehlgeschlagen"
echo
echo "== Mikrofon: 5 Sekunden sprechen … =="
TMP=$(mktemp --suffix=.wav)
arecord -D mic -f S16_LE -r 16000 -c 1 -d 5 "$TMP" || { echo "!! Aufnahme fehlgeschlagen"; exit 1; }
echo "== Wiedergabe der Aufnahme =="
aplay -D voice "$TMP"
rm -f "$TMP"
echo
echo "== Strom/Temperatur =="
command -v vcgencmd >/dev/null && { vcgencmd get_throttled; vcgencmd measure_temp; }
