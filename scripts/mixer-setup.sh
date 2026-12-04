#!/bin/bash
# WM8960: Signalwege und Grundpegel setzen (Ausgabe + Mikrofon). Mehrfach ausführbar.
# Danach speichert "alsactl store" den Zustand dauerhaft.
#
#   mixer-setup.sh [KARTE] [speaker|line]
#     speaker = kleine Lautsprecher direkt am HAT (Zimmer, Standard)
#     line    = 3,5-mm-Ausgang als Line-Ausgang zum Verstärker (Auto): fester Pegel 0 dB,
#               Lautsprecher-Endstufe des HAT aus. Die Lautstärke regelt dann CamillaDSP.
CARD="${1:-wm8960soundcard}"
MODE="${2:-speaker}"

set_ctl() {  # set_ctl "<Regler>" <Wert...>
  if ! amixer -q -c "$CARD" sset "$1" "${@:2}" 2>/dev/null; then
    echo "  (Regler '$1' nicht vorhanden – übersprungen)"
  fi
}

if ! amixer -c "$CARD" info >/dev/null 2>&1; then
  echo "Soundkarte '$CARD' nicht gefunden. Ist der HAT aktiv? (aplay -l)" >&2
  exit 1
fi

echo "Ausgabe einrichten …"
set_ctl "Left Output Mixer PCM" on
set_ctl "Right Output Mixer PCM" on
if [ "$MODE" = line ]; then
  # Werte laut WM8960-Datenblatt/Treiber: "Playback" 255 = 0 dB digital, "Headphone" 121 = 0 dB
  # analog (1 Vrms Vollaussteuerung). Höher würde der Kopfhörerverstärker verzerren.
  set_ctl "Playback" 255
  set_ctl "Headphone" 121
  set_ctl "Speaker" 0
  set_ctl "PCM Playback -6dB" off
  set_ctl "3D" off
else
  set_ctl "Playback" 100%           # Digital-Lautstärke (Gesamt) – regelt soundpi
  set_ctl "Speaker" 90% on          # Lautsprecher-Ausgang (Phase 1)
  set_ctl "Headphone" 90% on        # 3,5 mm (Phase 2: Verstärker)
  set_ctl "Speaker AC" 80%
  set_ctl "Speaker DC" 80%
fi

echo "Mikrofon einrichten …"
set_ctl "Left Input Mixer Boost" on
set_ctl "Right Input Mixer Boost" on
set_ctl "Left Boost Mixer LINPUT1" on
set_ctl "Right Boost Mixer RINPUT1" on
set_ctl "Left Input Boost Mixer LINPUT1" 2
set_ctl "Right Input Boost Mixer RINPUT1" 2
set_ctl "Capture" 75% cap
set_ctl "ADC PCM" 90%

alsactl store 2>/dev/null || true
echo "Fertig."
