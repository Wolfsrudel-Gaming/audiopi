#!/bin/bash
# Soundpi entfernen. Musik (/srv/soundpi/music), Einstellungen (/etc/soundpi) und die
# Pakete (mpd, shairport-sync, raspotify) bleiben erhalten.
# Gesicherte Originale (*.bak) werden auf Wunsch zurückgespielt.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Bitte mit sudo starten." >&2; exit 1; }
TARGET_USER="${SUDO_USER:-}"

ask() { local a; read -r -p "? $1 [j/N] " a </dev/tty || a=""; [[ "$a" =~ ^[jJyY] ]]; }

systemctl disable --now soundpi-car soundpi-voice soundpi-core soundpi-camilladsp soundpi-mixer \
  soundpi-squeezelite soundpi-music-assistant soundpi-tidal-connect soundpi-update.timer 2>/dev/null || true
systemctl disable --now soundpi-update-listen.service 2>/dev/null || true
systemctl stop soundpi-mode.service 2>/dev/null || true
rm -f /etc/systemd/system/soundpi-update.service /etc/systemd/system/soundpi-update-now.service /etc/systemd/system/soundpi-update-listen.service \
  /etc/systemd/system/soundpi-update.timer /etc/soundpi/install.conf
rm -f /etc/systemd/system/soundpi-{camilladsp,car}.service /etc/udev/rules.d/99-soundpi-usb.rules \
  /etc/modules-load.d/soundpi-aloop.conf /etc/modprobe.d/soundpi-aloop.conf \
  /etc/systemd/journald.conf.d/soundpi.conf /usr/lib/systemd/system-shutdown/soundpi-ignition-check \
  /etc/soundpi/car-ignition.env /etc/soundpi/asound-sink.conf
rm -f /etc/systemd/system/soundpi-{core,voice,mixer,squeezelite,music-assistant,tidal-connect}.service \
  /etc/systemd/system/bluealsa.service.d/soundpi.conf /etc/systemd/system/bluealsa-aplay.service.d/soundpi.conf \
  /etc/sudoers.d/soundpi /etc/tmpfiles.d/soundpi.conf
if command -v docker >/dev/null; then
  docker rm -f soundpi-music-assistant soundpi-tidal-connect >/dev/null 2>&1 || true
  if ask "Docker-Images von Music Assistant und Tidal Connect löschen (~1 GB)?"; then
    docker rmi ghcr.io/music-assistant/server:stable edgecrush3r/tidal-connect:latest >/dev/null 2>&1 || true
  fi
fi
systemctl daemon-reload
udevadm control --reload 2>/dev/null || true
rm -rf /opt/soundpi /run/soundpi /run/soundpi-usb
if [ -n "$TARGET_USER" ]; then
  H="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
  rm -f "$H/.config/autostart/soundpi-kiosk.desktop" \
        "$H/.config/wireplumber/wireplumber.conf.d/51-soundpi.conf" \
        "$H/.config/wireplumber/main.lua.d/51-soundpi.lua" \
        "$H/.config/wireplumber/bluetooth.lua.d/51-soundpi.lua"
fi
echo "Soundpi-Dienste und Programm entfernt."

# Multiroom: Dienste stilllegen (Pakete snapserver/snapclient bleiben installiert)
systemctl disable --now snapserver snapclient 2>/dev/null || true
for f in /etc/asound.conf /etc/mpd.conf /etc/shairport-sync.conf /etc/raspotify/conf \
         /etc/snapserver.conf /etc/default/snapclient; do
  if [ -e "$f.bak" ] && ask "Original von $f wiederherstellen?"; then mv "$f.bak" "$f"; echo "  $f wiederhergestellt"; fi
done
for f in /boot/firmware/config.txt /boot/firmware/cmdline.txt; do
  if [ -e "$f.bak" ] && ask "Original von $f wiederherstellen (deaktiviert den HAT)?"; then
    mv "$f.bak" "$f"; echo "  $f wiederhergestellt – Neustart nötig"
  fi
done
if grep -q 'Soundpi Auto: Selbsthaltung' /boot/firmware/config.txt 2>/dev/null; then
  echo "Hinweis: 'dtoverlay=gpio-poweroff' steht noch in /boot/firmware/config.txt (harmlos; von Hand entfernen)."
fi
if [ -x /usr/local/bin/camilladsp ] && ask "CamillaDSP (/usr/local/bin/camilladsp) löschen?"; then
  rm -f /usr/local/bin/camilladsp
fi
rm -rf /var/lib/soundpi-car     # letzte gute Konfiguration des Fahrzeug-Dienstes
echo "Fertig. Behalten: /etc/soundpi, /srv/soundpi/music, /var/lib/soundpi (inkl. Music-Assistant-Daten)"
