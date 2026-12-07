#!/bin/bash
# =============================================================================
#  Soundpi Service-Zugriff vom Display – ohne SSH an das System kommen.
#
#  Läuft als root:   sudo -n /opt/soundpi/scripts/service.sh <verb>
#
#    status        Zeilen key=value: ssh=on|off  kiosk=1|0  session=1|0  user=<name>  terminal=<prog|->
#    ssh on|off    SSH-Zugang (raspi-config, sonst systemctl) ein-/ausschalten
#    terminal      ein Terminalfenster in der Desktop-Sitzung öffnen (über der Oberfläche)
#    desktop       die Vollbild-Oberfläche beenden -> der normale Desktop ist zu sehen
#    kiosk         die Vollbild-Oberfläche wieder starten
#
#  Der Desktop-Benutzer steht in /etc/soundpi/install.conf (TARGET_USER). Programme in der
#  grafischen Sitzung starten als dieser Benutzer mit der Umgebung seiner Wayland-/X11-Sitzung.
#  Rückgabe: 0 = ok, 1 = nicht möglich (keine Sitzung, kein Terminal), 2 = Aufruf abgelehnt.
# =============================================================================
# shellcheck disable=SC1111  # deutsche Anführungszeichen sind Absicht
set -euo pipefail

ETC=/etc/soundpi
KIOSK=/opt/soundpi/scripts/kiosk.sh
die() { echo "service.sh: $*" >&2; exit 2; }

[ $# -ge 1 ] || die "Aufruf: service.sh status | ssh on|off | terminal | desktop | kiosk"
VERB="$1"

USER_NAME="$(sed -n 's/^TARGET_USER="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "$ETC/install.conf" 2>/dev/null | tail -n 1)"
if [ -z "$USER_NAME" ] || ! id "$USER_NAME" >/dev/null 2>&1; then die "Desktop-Benutzer unbekannt (TARGET_USER in install.conf)"; fi
USER_UID="$(id -u "$USER_NAME")"
USER_HOME="$(getent passwd "$USER_NAME" | cut -d: -f6)"
RUNTIME="/run/user/$USER_UID"

session_env() {  # Umgebung der grafischen Sitzung, eine Variable je Zeile
  local wl
  wl="$(find "$RUNTIME" -maxdepth 1 -name 'wayland-[0-9]*' ! -name '*.lock' -printf '%f\n' 2>/dev/null | head -n 1 || true)"
  printf '%s\n' "XDG_RUNTIME_DIR=$RUNTIME" "HOME=$USER_HOME" "USER=$USER_NAME" "LOGNAME=$USER_NAME" "DISPLAY=:0"
  [ -n "$wl" ] && printf '%s\n' "WAYLAND_DISPLAY=$wl"
  return 0
}
has_session() { [ -d "$RUNTIME" ] && { ls "$RUNTIME"/wayland-[0-9]* >/dev/null 2>&1 || [ -S /tmp/.X11-unix/X0 ]; }; }
as_user() {  # Programm in der Sitzung starten, losgelöst (setsid), Ausgabe ins Journal
  local -a envv
  mapfile -t envv < <(session_env)
  runuser -u "$USER_NAME" -- env "${envv[@]}" setsid -f "$@" >/dev/null 2>&1 </dev/null
}
kiosk_running() { pgrep -u "$USER_NAME" -f -- '--user-data-dir=.*soundpi-kiosk' >/dev/null 2>&1; }
terminal_prog() {
  local t
  for t in lxterminal x-terminal-emulator foot xfce4-terminal gnome-terminal xterm; do
    if command -v "$t" >/dev/null 2>&1; then echo "$t"; return 0; fi
  done
  echo "-"
}
ssh_state() {
  if systemctl is-enabled -q ssh 2>/dev/null || systemctl is-active -q ssh 2>/dev/null; then echo on; else echo off; fi
}

case "$VERB" in
  status)
    echo "ssh=$(ssh_state)"
    echo "kiosk=$(kiosk_running && echo 1 || echo 0)"
    echo "session=$(has_session && echo 1 || echo 0)"
    echo "user=$USER_NAME"
    echo "terminal=$(terminal_prog)"
    ;;
  ssh)
    case "${2:-}" in
      on)
        if command -v raspi-config >/dev/null 2>&1; then raspi-config nonint do_ssh 0
        else systemctl enable -q --now ssh; fi
        echo "SSH eingeschaltet: ssh $USER_NAME@$(hostname).local" ;;
      off)
        if command -v raspi-config >/dev/null 2>&1; then raspi-config nonint do_ssh 1
        else systemctl disable -q --now ssh; fi
        echo "SSH ausgeschaltet" ;;
      *) die "ssh on|off" ;;
    esac
    ;;
  terminal)
    has_session || { echo "Keine Desktop-Sitzung – Terminal nicht möglich" >&2; exit 1; }
    T="$(terminal_prog)"
    [ "$T" != "-" ] || { echo "Kein Terminalprogramm installiert (apt install lxterminal)" >&2; exit 1; }
    as_user "$T"
    echo "Terminal geöffnet ($T) – Schließen bringt die Oberfläche zurück"
    ;;
  desktop)
    has_session || { echo "Keine Desktop-Sitzung" >&2; exit 1; }
    if kiosk_running; then pkill -u "$USER_NAME" -f -- '--user-data-dir=.*soundpi-kiosk' || true; fi
    echo "Oberfläche beendet – der Desktop ist zu sehen; zurück mit dem Symbol „Soundpi“ oder vom Handy aus"
    ;;
  kiosk)
    has_session || { echo "Keine Desktop-Sitzung" >&2; exit 1; }
    if kiosk_running; then echo "Oberfläche läuft schon"; exit 0; fi
    [ -x "$KIOSK" ] || die "kiosk.sh fehlt"
    as_user "$KIOSK"
    echo "Oberfläche wird gestartet"
    ;;
  *) die "Unbekanntes Verb '$VERB'" ;;
esac
