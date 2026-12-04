#!/bin/bash
# Takt-Test für den WM8960 (einmalig, vor dem Einbau ins Auto) – dauert zwei Minuten.
#
# Warum: Laut Schaltplan des HAT sitzt ein 24-MHz-Quarz am Codec, der Kernel-Treiber nimmt aber
# 12,288 MHz an. Ob das hörbare Störtöne erzeugt, ist NICHT belegt – dieser Test klärt es.
# Ein reiner 10-kHz-Sinus muss sauber und gleichmäßig klingen (ein hoher Pfeifton, sonst nichts).
# Hörst du zusätzlich Zwitschern, Brummen oder ein Flattern: siehe docs/auto/05-audio.md (Plan B USB-DAC).
#
# Aufruf:  sudo systemctl stop soundpi-camilladsp; ./scripts/clock-test.sh; sudo systemctl start soundpi-camilladsp
set -u
CARD="${1:-wm8960soundcard}"
if systemctl is-active -q soundpi-camilladsp 2>/dev/null; then
  echo "Der Klangprozessor belegt die Soundkarte. Erst:  sudo systemctl stop soundpi-camilladsp" >&2
  exit 1
fi
echo "Lautstärke am Verstärker/Kopfhörer vorher KLEIN stellen – 10 kHz sind unangenehm."
echo
for f in 1000 10000; do
  echo "== ${f} Hz, 6 Sekunden, direkt auf hw:${CARD} (48 kHz) =="
  timeout 6 speaker-test -D "hw:${CARD}" -c 2 -r 48000 -F S32_LE -t sine -f "$f" >/dev/null 2>&1 \
    || timeout 6 speaker-test -D "hw:${CARD}" -c 2 -r 48000 -F S16_LE -t sine -f "$f" >/dev/null 2>&1
  rc=$?
  # 124 = von timeout beendet (so soll es sein)
  if [ "$rc" != 124 ] && [ "$rc" != 0 ]; then echo "!! Wiedergabe fehlgeschlagen (Karte belegt oder nicht vorhanden?)"; exit 1; fi
done
echo
echo "Beide Töne sauber und stabil?  Ja -> der WM8960 taugt als DAC.  Nein -> docs/auto/05-audio.md, Plan B."
echo "Zusätzlich: Aufdruck des kleinen Quarzes/Oszillators auf dem HAT ablesen (24.000 oder 12.288)."
