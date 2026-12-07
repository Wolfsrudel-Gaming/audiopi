#!/bin/bash
# =============================================================================
#  Soundpi – Installer für Raspberry Pi 4/5 (WM8960 Audio HAT oder USB-Soundkarte, 7" Touch-Display)
#
#  Aufruf (im Projektordner, als normaler Benutzer mit sudo):
#      sudo ./install.sh              # fragt vor jeder Systemänderung nach
#      sudo ./install.sh --yes        # alles ohne Rückfrage
#
#      sudo ./install.sh --profile car        # fest im Auto (Klangprozessor, Zündung, Fahr-Ansicht)
#      sudo ./install.sh --profile case       # Sound-Koffer (Klangprozessor, Soundkarte wählbar, Live-Eingang)
#      sudo ./install.sh --multiroom server   # Zentrale: Musik synchron in weitere Räume
#      sudo ./install.sh --profile satellite --multiroom-server soundpi.local   # Empfänger-Pi
#      sudo ./install.sh --profile screen --screen-server soundpi.local      # Beamer-Pi (zeigt /screen der Zentrale)
#      sudo ./install.sh --profile full       # Vollpaket: alles installieren, Betriebsart am Display wählen
#
#  Optionen:
#      -y, --yes          alle Fragen mit "ja" beantworten
#      --profile NAME     home (Lautsprecher im Zimmer, Standard), car (fest im Auto, docs/auto/),
#                         case (Sound-Koffer, docs/koffer/), satellite (Empfänger in einem weiteren
#                         Raum, docs/multiroom/), full (Vollpaket: alle Bausteine installiert,
#                         Betriebsart danach am Display unter System → Betriebsart umschaltbar).
#                         Bleibt bei späteren Aufrufen erhalten.
#      --dsp / --no-dsp   Klangprozessor CamillaDSP (Equalizer, Weichen, Einmessen …) an/aus.
#                         Standard: an in den Profilen car und case, sonst aus.
#      --multiroom ROLLE  off (Standard), server (Zentrale) oder client (Empfänger) – Snapcast
#      --multiroom-server NAME   Name/IP der Zentrale für Empfänger (leer = automatisch finden)
#      --full             Vollpaket nachrüsten: alle Bausteine installieren, Betriebsart bleibt
#                         (auch nachträglich bei einer abgespeckten Installation; am Display:
#                         System → Betriebsart → „Vollpaket nachrüsten“)
#      --voice / --no-voice           Sprachsteuerung (Vosk/Piper/openWakeWord) an/aus
#      --streaming / --no-streaming   Music Assistant (Spotify/Tidal/YouTube Music am Display) an/aus
#      --tidal / --no-tidal           Tidal Connect (inoffiziell) an/aus
#      --bluetooth / --no-bluetooth   Bluetooth (Empfang, Lautsprecher als Ausgang, Freisprechen) an/aus
#      --dj / --no-dj                 DJ-Modus: Mixxx mit USB-Controller (Start am Display) an/aus
#      --kiosk / --no-kiosk           Vollbild-Oberfläche beim Booten an/aus
#                         Die Bausteine merkt sich der Installer; ein späterer Aufruf (auch --update
#                         und der Schalter am Display) kann sie einzeln dazu- oder abschalten.
#      --no-boot-config   /boot/firmware/config.txt nicht anfassen
#      --ma-docker        Music Assistant in Docker statt in eigener Python-Umgebung (Standard ohne
#                         Docker auf Trixie/64-Bit; Bookworm nimmt automatisch Docker)
#      --no-auto-update   keine nächtlichen automatischen Updates
#      --update           nicht-interaktives Update (vom Auto-Update genutzt): übernimmt die
#                         Auswahl der Erstinstallation, ändert keine Boot-Dateien, startet nicht neu
#      --user NAME        Desktop-Benutzer (Standard: der Benutzer hinter sudo)
#
#  Erneut ausführen = Update. Eigene Einstellungen in /etc/soundpi/config.toml
#  bleiben erhalten. Jede geänderte Systemdatei wird vorher als <datei>.bak gesichert.
# =============================================================================
# shellcheck disable=SC1111,SC1091  # deutsche Anführungszeichen sind Absicht
set -euo pipefail
umask 022   # Dienste (soundpi, mpd …) müssen Programm und Vorlagen lesen können

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP=/opt/soundpi
ETC=/etc/soundpi
DATA=/var/lib/soundpi
MUSIC=/srv/soundpi/music
LOG=/var/log/soundpi-install.log

VOSK_URL="https://alphacephei.com/vosk/models/vosk-model-small-de-0.15.zip"
PIPER_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/de/de_DE/thorsten/medium"
PIPER_VOICE="de_DE-thorsten-medium"

YES=0; VOICE=1; KIOSK=1; BOOTCFG=1; STREAMING=1; TIDAL=1; BT=1; DJ=0; TARGET_USER="${SUDO_USER:-}"
UPDATE=0; AUTO_UPDATE=1
VOICE_CLI=""; KIOSK_CLI=""; STREAMING_CLI=""; TIDAL_CLI=""; BT_CLI=""; DJ_CLI=""; FULL_CLI=""; SCREEN_SERVER_CLI=""   # Bausteine von der Kommandozeile
PROFILE=""; DSP=""          # leer = aus der letzten Installation übernehmen bzw. Standard
MULTIROOM=""; MR_SERVER=""
MA_MODE=""                  # native | docker (leer = automatisch: native auf Trixie/aarch64)
# CamillaDSP: feste Version + Prüfsumme des Archivs (github.com/HEnquist/camilladsp, GPL-3/MPL-2)
CDSP_VERSION="4.1.3"
CDSP_URL="https://github.com/HEnquist/camilladsp/releases/download/v${CDSP_VERSION}/camilladsp-linux-aarch64.tar.gz"
CDSP_SHA256="d9a17092923ebfe5d20a770c6b6a7eb2268f9700f999bf604b9db09f518aca5a"
TIDAL_REPO="https://github.com/GioF71/tidal-connect.git"
TIDAL_COMMIT="05ea5d780df4496f1f071278cf967cff44a4cc9e"   # geprüfter Stand (2026-03-31)
REBOOT_NEEDED=0
declare -a RESULTS=() WARNINGS=()

# --- Ausgabe ------------------------------------------------------------------
if [ -t 1 ]; then B=$'\e[1m'; G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; C=$'\e[36m'; N=$'\e[0m'
else B=""; G=""; Y=""; R=""; C=""; N=""; fi
step() { echo; echo "${B}${C}==> $*${N}"; }
info() { echo "    $*"; }
ok()   { echo "    ${G}✓${N} $*"; RESULTS+=("${G}✓${N} $*"); }
warn() { echo "    ${Y}!${N} $*"; RESULTS+=("${Y}!${N} $*"); WARNINGS+=("$*"); }
fail() { echo "${R}✗ $*${N}" >&2; exit 1; }

confirm() {  # confirm "Frage" [j|n] [vorsichtig]  – "vorsichtig": bei --yes gilt die Vorgabe
  local q="$1" def="${2:-j}" ans
  if [ "$YES" = 1 ] && [ "${3:-}" = vorsichtig ]; then [ "$def" = j ]; return; fi
  if [ "$YES" = 1 ]; then return 0; fi
  local hint="[J/n]"; [ "$def" = n ] && hint="[j/N]"
  read -r -p "    ${B}? ${q} ${hint}${N} " ans </dev/tty || ans=""
  ans="${ans:-$def}"
  [[ "$ans" =~ ^[jJyY] ]]
}

backup() {  # erstes Original als <datei>.bak behalten
  local f="$1"
  if [ -e "$f" ] && [ ! -e "$f.bak" ]; then cp -a "$f" "$f.bak"; info "Backup: $f.bak"; fi
}

put() {  # put <quelle> <ziel> [modus] – Backup + Installation, nur bei Änderung
  local src="$1" dst="$2" mode="${3:-0644}"
  if [ -f "$dst" ] && cmp -s "$src" "$dst"; then return 0; fi
  backup "$dst"
  install -D -m "$mode" "$src" "$dst"
  info "geschrieben: $dst"
}

# --- Argumente ---------------------------------------------------------------
while [ $# -gt 0 ]; do
  case "$1" in
    -y|--yes) YES=1 ;;
    --voice) VOICE=1; VOICE_CLI=1 ;;
    --no-voice) VOICE=0; VOICE_CLI=0 ;;
    --kiosk) KIOSK=1; KIOSK_CLI=1 ;;
    --no-kiosk) KIOSK=0; KIOSK_CLI=0 ;;
    --no-boot-config) BOOTCFG=0 ;;
    --streaming) STREAMING=1; STREAMING_CLI=1 ;;
    --no-streaming) STREAMING=0; STREAMING_CLI=0 ;;
    --ma-docker) MA_MODE=docker ;;
    --tidal) TIDAL=1; TIDAL_CLI=1 ;;
    --no-tidal) TIDAL=0; TIDAL_CLI=0 ;;
    --bluetooth) BT=1; BT_CLI=1 ;;
    --no-bluetooth) BT=0; BT_CLI=0 ;;
    --dj) DJ=1; DJ_CLI=1 ;;
    --no-dj) DJ=0; DJ_CLI=0 ;;
    --full) FULL_CLI=1 ;;
    --no-auto-update) AUTO_UPDATE=0 ;;
    --update) UPDATE=1; YES=1; BOOTCFG=0 ;;
    --user) TARGET_USER="$2"; shift ;;
    --profile) PROFILE="${2:-}"; shift ;;
    --dsp) DSP=1 ;;
    --no-dsp) DSP=0 ;;
    --multiroom) MULTIROOM="${2:-}"; shift ;;
    --multiroom-server) MR_SERVER="${2:-}"; MR_SERVER_SET=1; shift ;;
    --screen-server) SCREEN_SERVER_CLI="${2:-}"; shift ;;
    -h|--help) sed -n '2,40p' "$0"; exit 0 ;;
    *) fail "Unbekannte Option: $1 (siehe --help)" ;;
  esac
  shift
done

[ "$(id -u)" = 0 ] || fail "Bitte mit sudo starten:  sudo ./install.sh"
PROFILE_CLI="$PROFILE"; DSP_CLI="$DSP"; MULTIROOM_CLI="$MULTIROOM"; MR_SERVER_CLI="$MR_SERVER"; MA_MODE_CLI="$MA_MODE"
saved() {  # Wert aus der letzten Installation, z. B. saved PROFILE
  [ -f "$ETC/install.conf" ] || return 0
  sed -n "s/^$1=\"\{0,1\}\([^\"]*\)\"\{0,1\}\$/\1/p" "$ETC/install.conf" | tail -n 1
}
FIRST_INSTALL=1
if [ -f "$ETC/install.conf" ]; then
  FIRST_INSTALL=0
  if [ "$UPDATE" = 1 ]; then
    # Auswahl der Erstinstallation übernehmen (z. B. Tidal Connect ja/nein)
    # shellcheck source=/dev/null
    . "$ETC/install.conf"
    # … aber einzelne Bausteine lassen sich auch im Update dazu- oder abschalten (Schalter am Display)
    [ -n "$VOICE_CLI" ] && VOICE="$VOICE_CLI"
    [ -n "$KIOSK_CLI" ] && KIOSK="$KIOSK_CLI"
    [ -n "$STREAMING_CLI" ] && STREAMING="$STREAMING_CLI"
    [ -n "$TIDAL_CLI" ] && TIDAL="$TIDAL_CLI"
    [ -n "$BT_CLI" ] && BT="$BT_CLI"
    [ -n "$DJ_CLI" ] && DJ="$DJ_CLI"
  fi
fi
[ "$UPDATE" = 1 ] && [ "$FIRST_INSTALL" = 1 ] && fail "--update geht erst nach einer normalen Installation (sudo ./install.sh)"
# Profil und Klangprozessor: Kommandozeile > letzte Installation > Standard
SAVED_PROFILE="$(saved PROFILE)"
PROFILE="${PROFILE_CLI:-${SAVED_PROFILE:-home}}"
case "$PROFILE" in home|car|case|satellite|full|screen) ;; *) fail "Unbekanntes Profil '$PROFILE' (home, car, case, satellite, full oder screen)" ;; esac
# Beamer-Pi (Profil screen): nur Oberfläche + Kiosk auf das Party-Bild der Zentrale, Bausteine aus,
# solange sie nicht ausdrücklich gewählt sind
if [ "$PROFILE" = screen ] && [ "$FIRST_INSTALL" = 1 ]; then
  [ -z "$VOICE_CLI" ] && VOICE=0; [ -z "$STREAMING_CLI" ] && STREAMING=0; [ -z "$TIDAL_CLI" ] && TIDAL=0
  [ -z "$BT_CLI" ] && BT=0; [ -z "$DJ_CLI" ] && DJ=0
fi
SAVED_SCREEN_SERVER="$(saved SCREEN_SERVER)"
SCREEN_SERVER="${SCREEN_SERVER_CLI:-$SAVED_SCREEN_SERVER}"
case "$SCREEN_SERVER" in ""|http://*|https://*) ;; *) SCREEN_SERVER="http://$SCREEN_SERVER" ;; esac
case "$SCREEN_SERVER" in *[!A-Za-z0-9.:/_-]*) fail "Ungültige Adresse der Zentrale: $SCREEN_SERVER" ;; esac
case "$SCREEN_SERVER" in http://*:*|https://*:*|"") ;; *) SCREEN_SERVER="$SCREEN_SERVER:8080" ;; esac
# Vollpaket: einmal "full" installiert = alle Bausteine bleiben da, auch wenn die Betriebsart später wechselt
FULL=0; { [ "$PROFILE" = full ] || [ "$FULL_CLI" = 1 ] || [ "$(saved FULL)" = 1 ]; } && FULL=1
# Wird das Vollpaket gerade erst eingerichtet (Erstinstallation mit --profile full oder Nachrüsten mit --full),
# gehen alle Bausteine an – außer die, die auf der Kommandozeile ausdrücklich abgeschaltet wurden
FULL_NEW=0; [ "$FULL" = 1 ] && [ "$(saved FULL)" != 1 ] && FULL_NEW=1
if [ "$FULL_NEW" = 1 ]; then
  [ -z "$VOICE_CLI" ] && VOICE=1
  [ -z "$STREAMING_CLI" ] && STREAMING=1
  [ -z "$TIDAL_CLI" ] && TIDAL=1
  [ -z "$BT_CLI" ] && BT=1
  [ -z "$DJ_CLI" ] && DJ=1
fi
# Bausteine ausdrücklich gewählt (Kommandozeile oder Vollpaket neu): Schalter auch in config.toml eintragen
MODULES_CLI=0; { [ -n "$VOICE_CLI" ] || [ -n "$STREAMING_CLI" ] || [ -n "$TIDAL_CLI" ] || [ -n "$BT_CLI" ] || [ -n "$DJ_CLI" ] || [ "$FULL_NEW" = 1 ]; } && MODULES_CLI=1
SAVED_DSP="$(saved DSP)"
if [ -n "$DSP_CLI" ]; then DSP="$DSP_CLI"
elif [ -n "$SAVED_DSP" ] && [ "$PROFILE" = "${SAVED_PROFILE:-home}" ]; then DSP="$SAVED_DSP"
elif [ "$PROFILE" = car ] || [ "$PROFILE" = case ] || [ "$PROFILE" = full ]; then DSP=1
else DSP=0; fi
# Music Assistant: ohne Docker (eigene Python-Umgebung) auf Trixie/64-Bit, sonst Docker
SAVED_MA_MODE="$(saved MA_MODE)"
if [ -n "$MA_MODE_CLI" ]; then MA_MODE="$MA_MODE_CLI"
elif [ -n "$SAVED_MA_MODE" ]; then MA_MODE="$SAVED_MA_MODE"
else MA_MODE=auto; fi
# Multiroom: Kommandozeile > letzte Installation > Standard des Profils
SAVED_MULTIROOM="$(saved MULTIROOM)"
if [ -n "$MULTIROOM_CLI" ]; then MULTIROOM="$MULTIROOM_CLI"
elif [ "${MR_SERVER_SET:-0}" = 1 ]; then MULTIROOM=client
elif [ -n "$SAVED_MULTIROOM" ] && [ "$PROFILE" = "${SAVED_PROFILE:-home}" ]; then MULTIROOM="$SAVED_MULTIROOM"
elif [ "$PROFILE" = satellite ]; then MULTIROOM=client
else MULTIROOM=off; fi
case "$MULTIROOM" in off|server|client) ;; *) fail "Unbekannte Multiroom-Rolle '$MULTIROOM' (off, server oder client)" ;; esac
if [ "${MR_SERVER_SET:-0}" = 1 ]; then MR_SERVER="$MR_SERVER_CLI"; else MR_SERVER="$(saved MR_SERVER)"; fi
case "$MR_SERVER" in *[!A-Za-z0-9.:_-]*) fail "Ungültiger Name der Zentrale: $MR_SERVER" ;; esac
PROFILE_CHANGED=0
[ "$FIRST_INSTALL" = 0 ] && [ "$PROFILE" != "${SAVED_PROFILE:-home}" ] && PROFILE_CHANGED=1
# Betriebsart/Klangprozessor/Multiroom auf der Kommandozeile (auch vom Umschalter mode.sh mit --update)
# werden immer in config.toml eingetragen
SELECTION_CLI=0; { [ -n "$PROFILE_CLI" ] || [ -n "$DSP_CLI" ] || [ -n "$MULTIROOM_CLI" ]; } && SELECTION_CLI=1
if [ -z "$TARGET_USER" ] || [ "$TARGET_USER" = root ] || ! id "$TARGET_USER" >/dev/null 2>&1; then
  fail "Desktop-Benutzer unbekannt. Mit sudo als normaler Benutzer starten oder --user NAME angeben."
fi
TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
[ -f "$REPO_DIR/soundpi/core.py" ] || fail "Installer muss im Soundpi-Projektordner liegen."

exec > >(tee -a "$LOG") 2>&1
echo "--- Soundpi-Installation $(date -Is) ---" >>"$LOG"

# --- 0. Prüfen ------------------------------------------------------------------
step "System prüfen"
. /etc/os-release
CODENAME="${VERSION_CODENAME:-unbekannt}"
ARCH="$(uname -m)"
MODEL="$(tr -d '\0' </proc/device-tree/model 2>/dev/null || echo unbekannt)"
info "Gerät: $MODEL"
info "System: ${PRETTY_NAME:-?} ($ARCH)"
info "Benutzer: $TARGET_USER"
[ "$ARCH" = aarch64 ] || warn "Kein 64-Bit-System ($ARCH) – empfohlen ist Raspberry Pi OS 64-bit."
case "$CODENAME" in bookworm|trixie) ;; *) warn "Getestet für Bookworm/Trixie, gefunden: $CODENAME" ;; esac
if [ "$MA_MODE" = auto ]; then
  if [ "$CODENAME" != bookworm ] && [ "$ARCH" = aarch64 ]; then MA_MODE=native; else MA_MODE=docker; fi
fi
if [ "$MA_MODE" = native ] && [ "$CODENAME" = bookworm ]; then
  warn "Music Assistant ohne Docker braucht ffmpeg >= 7 (Trixie) – auf Bookworm bleibt es bei Docker"
  MA_MODE=docker
fi
curl -fsS -m 10 -o /dev/null https://deb.debian.org/ || fail "Keine Internetverbindung."
if [ -d /boot/firmware ]; then BOOT=/boot/firmware; else BOOT=/boot; fi

cat <<EOF

    ${B}Geplante Änderungen:${N}
      • Pakete: mpd, shairport-sync, raspotify, alsa-utils, python3-venv$( [ $KIOSK = 1 ] && echo ", chromium")
      • $( [ $BOOTCFG = 1 ] && echo "$BOOT/config.txt: WM8960-Overlay aktivieren (mit Rückfrage)" || echo "config.txt bleibt unverändert")
      • /etc/asound.conf, /etc/mpd.conf, /etc/shairport-sync.conf, /etc/raspotify/conf (mit .bak)
      • Programm nach $APP, Einstellungen in $ETC, Musik in $MUSIC
      • Soundkarte wird erkannt (WM8960-HAT, USB, Kopfhörerbuchse, sonst nur Bluetooth); Oberfläche im Netz: http://$(hostname).local:8080
      • Dienste: soundpi-core$( [ $VOICE = 1 ] && echo ", soundpi-voice (offline Sprachsteuerung, ~150 MB Modelle)")
      • $( [ $KIOSK = 1 ] && echo "Vollbild-Oberfläche + automatische Anmeldung am Desktop" || echo "kein Kiosk-Modus")
      • $( [ $STREAMING = 1 ] && echo "Music Assistant ($( [ "$MA_MODE" = native ] && echo "eigene Python-3.14-Umgebung unter $APP/ma, kein Docker" || echo "Docker")) für Spotify, Tidal, YouTube Music + Player Squeezelite" || echo "kein Music Assistant")
      • $( [ $TIDAL = 1 ] && echo "Tidal Connect (inoffiziell, Docker, mit Rückfrage)" || echo "kein Tidal Connect")
      • $( [ $BT = 1 ] && echo "Bluetooth (bluez-alsa): Empfang vom Handy, Lautsprecher/Kopfhörer als Ausgang, Freisprechen (Kernel-Modul snd-aloop)" || echo "kein Bluetooth")
      • $( [ $DJ = 1 ] && echo "DJ-Modus: Mixxx (Paket, ~300 MB) mit USB-Controller, Start am Display" || echo "kein DJ-Modus")
      • Profil: ${B}$PROFILE${N}$( [ "$PROFILE" = car ] && echo " – Autoradio: Dienst soundpi-car (Zündung, Verstärker, Lenkradtasten), Fahr-Ansicht" )$( [ "$PROFILE" = case ] && echo " – Sound-Koffer: Soundkarte am Display wählbar, Live-Eingang, Fahr-Ansicht per Schalter" )$( [ "$PROFILE" = satellite ] && echo " – Empfänger in einem weiteren Raum" )$( [ "$PROFILE" = full ] && echo " – Vollpaket: alles installiert, Betriebsart am Display (System → Betriebsart)" )$( [ "$PROFILE" = screen ] && echo " – Beamer-Pi: Kiosk zeigt ${SCREEN_SERVER:-http://soundpi.local:8080}/screen" )$( [ "$FULL" = 1 ] && [ "$PROFILE" != full ] && echo " (Vollpaket: alle Bausteine bleiben installiert)" )
      • $( case "$MULTIROOM" in server) echo "Multiroom-Zentrale: Pakete snapserver + snapclient, /etc/snapserver.conf, /etc/default/snapclient, /etc/asound.conf mit Sendeweg (ca. 0,6 s Verzögerung)" ;; client) echo "Multiroom-Empfänger: Paket snapclient, /etc/default/snapclient (Zentrale: ${MR_SERVER:-automatisch finden})" ;; *) echo "kein Multiroom" ;; esac )
      • $( [ "$DSP" = 1 ] && echo "Klangprozessor CamillaDSP $CDSP_VERSION + Kernel-Modul snd-aloop, /etc/asound.conf mit Loopback" || echo "kein Klangprozessor (Lautstärke direkt am HAT)")

EOF
confirm "Installation starten?" j || { echo "Abgebrochen."; exit 0; }

# --- 1. Pakete --------------------------------------------------------------------
step "Pakete installieren"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
PKGS=(mpd mpc shairport-sync avahi-daemon alsa-utils python3-venv python3-dev curl ca-certificates
      unzip dbus rsync git)
# dnsmasq-base: NetworkManager braucht es für das eigene WLAN (Hotspot, ipv4.method shared)
if apt-cache policy dnsmasq-base 2>/dev/null | grep -q 'Candidate: [0-9]'; then PKGS+=(dnsmasq-base); fi
[ "$STREAMING" = 1 ] && PKGS+=(squeezelite)
[ "$BT" = 1 ] && PKGS+=(bluez bluez-alsa-utils)
{ [ "$DSP" = 1 ] || [ "$FULL" = 1 ]; } && PKGS+=(libasound2-plugins)       # guter Abtastratenwandler (44,1 -> 48 kHz)
{ [ "$MULTIROOM" = server ] || [ "$FULL" = 1 ]; } && PKGS+=(snapserver snapclient)
[ "$MULTIROOM" = client ] && PKGS+=(snapclient)
if [ "$PROFILE" = car ] || [ "$FULL" = 1 ]; then
  PKGS+=(python3-lgpio)                              # GPIO für Zündung, Verstärker, Lenkradtasten
  if apt-cache policy raspi-utils 2>/dev/null | grep -q 'Candidate: [0-9]'; then PKGS+=(raspi-utils); fi  # pinctrl
fi
if [ "$STREAMING" = 1 ] && [ "$MA_MODE" = native ]; then
  # ffmpeg für Music Assistant; cmake/g++/libssl-dev: ein Python-Paket (aiolibdatachannel) wird beim
  # Installieren übersetzt
  PKGS+=(ffmpeg cmake g++ pkg-config libssl-dev)
fi
if { [ "$STREAMING" = 1 ] && [ "$MA_MODE" = docker ]; } || [ "$TIDAL" = 1 ]; then
  if ! command -v docker >/dev/null; then
    PKGS+=(docker.io)
    # Trixie: das docker-Kommando ist ein eigenes Paket (bei docker.io nur "empfohlen")
    if apt-cache policy docker-cli 2>/dev/null | grep -q 'Candidate: [0-9]'; then PKGS+=(docker-cli); fi
  fi
fi
if [ "$KIOSK" = 1 ]; then
  PKGS+=(fonts-noto-color-emoji)   # Bildsymbole im Kindermodus
  if apt-cache policy chromium 2>/dev/null | grep -q 'Candidate: [0-9]'; then PKGS+=(chromium)
  else PKGS+=(chromium-browser); fi
fi
apt-get install -y -qq --no-install-recommends "${PKGS[@]}"
ok "Pakete installiert"
if [ "$DJ" = 1 ]; then
  # Mixxx (Trixie 2.5, Bookworm 2.3) – eigener Schritt, damit ein fehlendes Paket nicht alles stoppt
  if command -v mixxx >/dev/null 2>&1 || apt-get install -y -qq mixxx; then ok "Mixxx installiert ($(mixxx --version 2>/dev/null | head -n 1 || echo '?'))"
  else warn "Mixxx ließ sich nicht installieren (Paket 'mixxx' fehlt in den Quellen?) – DJ-Modus ohne Programm"; fi
  # Übertragung Mixxx → Beamer: ffmpeg dekodiert den Stream (Pegel), aplay spielt einen Laptop-Mix über die Anlage
  apt-get install -y -qq --no-install-recommends ffmpeg alsa-utils >/dev/null 2>&1 || warn "ffmpeg/alsa-utils fehlen – Mixxx-Übertragung nur mit Titel, ohne Pegel"
fi

# --- 1b. Soundkarte erkennen ------------------------------------------------------------
# Reihenfolge: in config.toml eingetragene Karte (wenn vorhanden) > WM8960-HAT > USB-/I2S-Karte >
# Kopfhörerbuchse des Pi 4 ("Headphones") > HDMI > keine (dann Loopback: Ton nur über Bluetooth).
step "Soundkarte"
alsa_cards() { aplay -l 2>/dev/null | sed -n 's/^card [0-9]*: \([^ ]*\) \[.*/\1/p' | sort -u; }
detect_card() {  # detect_card <Wunsch aus config.toml>
  local want="$1" cards usb
  cards="$(alsa_cards)"
  if [ -n "$want" ] && [ "$want" != Loopback ] && grep -qxF "$want" <<<"$cards"; then echo "$want"; return; fi
  if grep -qx wm8960soundcard <<<"$cards"; then echo wm8960soundcard; return; fi
  usb="$(grep -vxE 'Headphones|vc4hdmi[0-9]*|Loopback|b1|b2|wm8960soundcard' <<<"$cards" | head -n 1)"
  if [ -n "$usb" ]; then echo "$usb"; return; fi
  if grep -qx Headphones <<<"$cards"; then echo Headphones; return; fi
  grep -x 'vc4hdmi[0-9]*' <<<"$cards" | head -n 1
}
CARD_WANT="$(awk '/^\[/{s=($0=="[audio]")} s && /^card *=/{sub(/^[^"]*"/,""); sub(/".*/,""); print}' "$ETC/config.toml" 2>/dev/null | tail -n 1)"
CARD="$(detect_card "$CARD_WANT")"
if [ -n "$CARD" ]; then
  CTL_CARD="$CARD"
  if arecord -l 2>/dev/null | grep -q "^card [0-9]*: $CARD "; then CAPTURE_CARD="$CARD"; else CAPTURE_CARD=none; fi
  case "$CARD" in
    wm8960soundcard) info "Soundkarte: WM8960 Audio HAT (Lautsprecher, Kopfhörer/Line, 2 Mikrofone)" ;;
    Headphones) info "Soundkarte: Kopfhörerbuchse des Pi (kein Mikrofon) – kein HAT gefunden" ;;
    vc4hdmi*) info "Soundkarte: HDMI-Ton des Displays (kein Mikrofon) – kein HAT gefunden" ;;
    *) info "Soundkarte: $CARD (USB/I2S)$( [ "$CAPTURE_CARD" = none ] && echo ", ohne Aufnahme")" ;;
  esac
else
  CTL_CARD=Loopback; CAPTURE_CARD=none
  warn "Keine Soundkarte gefunden – Ton geht nur über einen Bluetooth-Lautsprecher/Kopfhörer (System → Bluetooth)"
fi
if [ "$CARD" = wm8960soundcard ]; then MASTER_CONTROL=Playback; else MASTER_CONTROL="Soundpi Master"; fi
ok "Lautstärkeregler: $MASTER_CONTROL auf Karte $CTL_CARD"

if ! dpkg -s raspotify >/dev/null 2>&1 && [ "$UPDATE" = 1 ]; then
  info "raspotify nicht installiert – beim Update werden keine Paketquellen hinzugefügt"
elif ! dpkg -s raspotify >/dev/null 2>&1; then
  info "raspotify (Spotify Connect) kommt aus einer eigenen Paketquelle (dtcooper.github.io/raspotify)."
  if confirm "Paketquelle für raspotify hinzufügen und installieren?" j; then
    curl -fsSL https://dtcooper.github.io/raspotify/install.sh | sh
    ok "raspotify installiert"
  else
    warn "raspotify übersprungen – kein Spotify Connect"
  fi
else
  ok "raspotify bereits installiert"
fi

# --- 2. Boot-Konfiguration ----------------------------------------------------------
step "Audio-HAT und Display (Boot-Konfiguration)"
CFG="$BOOT/config.txt"
if [ "$BOOTCFG" = 1 ] && [ -f "$CFG" ]; then
  if [ ! -f "$BOOT/overlays/wm8960-soundcard.dtbo" ]; then
    warn "Overlay wm8960-soundcard.dtbo fehlt in $BOOT/overlays – Kernel aktualisieren (sudo apt full-upgrade)"
    warn "oder den Waveshare-Treiber installieren: github.com/waveshare/WM8960-Audio-HAT"
  fi
  NEED=()
  grep -qE '^\s*dtparam=i2c_arm=on' "$CFG" || NEED+=("dtparam=i2c_arm=on")
  grep -qE '^\s*dtparam=i2s=on' "$CFG" || NEED+=("dtparam=i2s=on")
  grep -qE '^\s*dtoverlay=wm8960-soundcard' "$CFG" || NEED+=("dtoverlay=wm8960-soundcard")
  if [ ${#NEED[@]} -eq 0 ]; then
    ok "config.txt: WM8960 bereits aktiv"
  else
    info "Fehlende Einträge in $CFG: ${NEED[*]}"
    if confirm "Diese Zeilen in $CFG ergänzen (Backup wird angelegt)?" j; then
      backup "$CFG"
      { echo; echo "[all]"; echo "# --- Soundpi: WM8960 Audio HAT ---"; printf '%s\n' "${NEED[@]}"; } >>"$CFG"
      REBOOT_NEEDED=1
      ok "config.txt ergänzt"
    else
      warn "config.txt nicht geändert – der HAT ist ohne Overlay nicht nutzbar"
    fi
  fi

  if [ "$PROFILE" = car ] && ! grep -qE '^\s*dtoverlay=gpio-poweroff' "$CFG"; then
    HOLD_PIN="$(awk '/^\[/{s=($0=="[car]")} s && /^hold_pin *=/{gsub(/[^0-9-]/,"",$3); print $3}' "$ETC/config.toml" 2>/dev/null | tail -n 1)"
    HOLD_PIN="${HOLD_PIN:-24}"
    info "Auto: Damit der Pi sich nach dem Herunterfahren selbst vom Bordnetz trennt (Relais-Selbsthaltung,"
    info "docs/auto/04-stromversorgung.md), schaltet der Kernel beim Ausschalten GPIO $HOLD_PIN auf LOW."
    info "Ohne die Relais-Schaltung ist der Eintrag wirkungslos und schadet nicht."
    if [ "$HOLD_PIN" -ge 0 ] 2>/dev/null && confirm "dtoverlay=gpio-poweroff (GPIO $HOLD_PIN) in $CFG eintragen (Backup wird angelegt)?" j; then
      backup "$CFG"
      { echo; echo "[all]"; echo "# --- Soundpi Auto: Selbsthaltung der Stromversorgung ---"
        echo "dtoverlay=gpio-poweroff,gpiopin=$HOLD_PIN,active_low=1"; } >>"$CFG"
      REBOOT_NEEDED=1
      ok "config.txt: gpio-poweroff auf GPIO $HOLD_PIN"
    else
      warn "gpio-poweroff nicht eingetragen – der Pi bleibt nach dem Herunterfahren am Strom (Batterie!)"
    fi
  fi

  CMDLINE="$BOOT/cmdline.txt"
  if [ -f "$CMDLINE" ] && ! grep -q 'video=HDMI-A-1:1024x600' "$CMDLINE"; then
    info "Display: Normalerweise erkennt der Pi 1024×600 automatisch (EDID)."
    if confirm "1024×600 fest einstellen? (nur nötig, wenn das Bild nicht passt)" n; then
      backup "$CMDLINE"
      sed -i '1 s/$/ video=HDMI-A-1:1024x600@60/' "$CMDLINE"
      REBOOT_NEEDED=1
      ok "Auflösung 1024×600 fest eingestellt"
    fi
  fi
else
  info "übersprungen"
fi

# --- 3. Benutzer und Ordner ------------------------------------------------------------
step "Benutzer und Ordner"
if ! id soundpi >/dev/null 2>&1; then
  useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin --user-group soundpi
fi
usermod -aG audio soundpi
getent group bluetooth >/dev/null && usermod -aG bluetooth soundpi
# WLAN lesen/suchen als Dienstbenutzer (NetworkManager erlaubt es der Gruppe netdev; Regel zur Sicherheit)
getent group netdev >/dev/null && usermod -aG netdev soundpi
# Journal lesen (Dienst-Protokolle am Display, z. B. warum Music Assistant nicht läuft)
getent group systemd-journal >/dev/null && usermod -aG systemd-journal soundpi
install -d /etc/polkit-1/rules.d
cat >/etc/polkit-1/rules.d/50-soundpi-network.rules <<'EOF'
// Soundpi: der Dienstbenutzer darf NetworkManager bedienen (WLAN suchen/verbinden, Hotspot am Display)
polkit.addRule(function(action, subject) {
    if (subject.user == "soundpi" && action.id.indexOf("org.freedesktop.NetworkManager.") == 0) {
        return polkit.Result.YES;
    }
});
EOF
install -d -o soundpi -g soundpi -m 0755 "$DATA"
install -d -m 0755 "$ETC" "$APP" /srv/soundpi
install -d -o "$TARGET_USER" -g audio -m 2775 "$MUSIC"
install -d -o "$TARGET_USER" -g audio -m 2775 /srv/soundpi/pictures   # Fotos für die Diaschau am Beamer (/screen)
if [ ! -e "$TARGET_HOME/Musik" ]; then
  ln -s "$MUSIC" "$TARGET_HOME/Musik"
  chown -h "$TARGET_USER:" "$TARGET_HOME/Musik"
fi
ok "Benutzer 'soundpi', Musikordner $MUSIC (Verknüpfung ~/Musik)"

# --- 4. Programm + Python-Umgebung --------------------------------------------------------
step "Soundpi-Programm installieren"
# Besitzer root: Teile davon laufen als root (soundpi-car, wifi.sh, usb-music.sh) und dürfen
# weder vom Desktop-Benutzer noch vom Dienstbenutzer soundpi veränderbar sein.
rsync -a --delete --chown=root:root "$REPO_DIR/soundpi/" "$APP/soundpi/" --exclude __pycache__
rsync -a --delete --chown=root:root "$REPO_DIR/ui/" "$APP/ui/"
rsync -a --delete --chown=root:root "$REPO_DIR/scripts/" "$APP/scripts/"
install -d -m 0755 "$APP/config"
rsync -a --delete --chown=root:root "$REPO_DIR/config/mics/" "$APP/config/mics/"   # Mikrofon-Kurven (Einmessen)
chown root:root "$APP" "$APP/soundpi" "$APP/scripts"
chmod 0755 "$APP"/scripts/*.sh
[ -x "$APP/venv/bin/python" ] || python3 -m venv "$APP/venv"
PIP="$APP/venv/bin/pip"
"$PIP" install -q --upgrade pip
"$PIP" install -q aiohttp python-mpd2 dbus-fast
"$PIP" install -q segno || warn "segno nicht installiert – kein QR-Code für den Hotspot"
if [ "$DSP" = 1 ] || [ "$FULL" = 1 ]; then
  "$PIP" install -q numpy || warn "numpy nicht installiert – Einmessen steht nicht zur Verfügung"
fi
if [ "$STREAMING" = 1 ] && [ "$MA_MODE" = native ]; then
  "$PIP" install -q uv || warn "uv nicht installiert – Music Assistant ohne Docker nicht möglich"
fi
install -d -m 0750 -o soundpi -g soundpi "$DATA/measure" "$DATA/mics" 2>/dev/null || true
ok "Programm in $APP"

WAKE_ENGINE_OK=""
if [ "$VOICE" = 1 ]; then
  step "Sprachsteuerung (offline) einrichten"
  "$PIP" install -q numpy vosk piper-tts onnxruntime
  install -d "$APP/models/piper"
  if [ ! -d "$APP/models/vosk-de" ]; then
    info "Lade Spracherkennung (Vosk, Deutsch, ~45 MB) …"
    TMPD="$(mktemp -d)"
    curl -fL --progress-bar -o "$TMPD/vosk.zip" "$VOSK_URL"
    unzip -q "$TMPD/vosk.zip" -d "$TMPD"
    mv "$TMPD"/vosk-model-small-de-* "$APP/models/vosk-de"
    rm -rf "$TMPD"
  fi
  ok "Spracherkennung: Vosk (Deutsch)"
  for ext in onnx onnx.json; do
    f="$APP/models/piper/$PIPER_VOICE.$ext"
    [ -s "$f" ] || { info "Lade Stimme $PIPER_VOICE.$ext …"; curl -fL --progress-bar -o "$f" "$PIPER_BASE/$PIPER_VOICE.$ext"; }
  done
  ok "Sprachausgabe: Piper ($PIPER_VOICE)"

  info "Weckwort-Erkennung (openWakeWord) …"
  if "$PIP" install -q --no-deps openwakeword && "$PIP" install -q scipy scikit-learn tqdm requests \
     && "$APP/venv/bin/python" - <<'PY'
from openwakeword.utils import download_models
download_models(["hey_jarvis", "alexa", "hey_mycroft"])
from openwakeword.model import Model
Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
PY
  then
    WAKE_ENGINE_OK=openwakeword
    ok "Weckwort: „Hey Jarvis“ (openWakeWord)"
  else
    WAKE_ENGINE_OK=vosk
    warn "openWakeWord nicht installierbar – Weckwort „Computer“ über Vosk"
  fi
fi

# --- 5. Konfiguration ---------------------------------------------------------------
step "Konfiguration"
TEMPLATE="$REPO_DIR/config/soundpi.toml"
[ "$PROFILE" = car ] && TEMPLATE="$REPO_DIR/config/soundpi-car.toml"
# Ziel des ALSA-Mischers (ohne Klangprozessor) und Aufnahmequelle: erkannte Karte; den Bluetooth-Ausgang
# (Loopback-Substream 2) schreibt soundpi-core beim Start selbst wieder hinein, wenn einer gewählt war.
SINK_TMP="$(mktemp)"
sed "s/\"wm8960soundcard\"/\"$CTL_CARD\"/" "$REPO_DIR/config/asound-sink.conf" >"$SINK_TMP"
if [ "$CAPTURE_CARD" = none ]; then
  python3 - "$SINK_TMP" <<'PY'
import re, sys
p = sys.argv[1]
t = open(p, encoding="utf-8").read()
t = re.sub(r"pcm\.soundpi_capture \{.*?\n\}\n", "pcm.soundpi_capture {\n    type null\n}\n", t, flags=re.S)
open(p, "w", encoding="utf-8").write(t)
PY
fi
if [ ! -f "$ETC/asound-sink.conf" ] || ! cmp -s "$SINK_TMP" "$ETC/asound-sink.conf"; then
  install -o soundpi -g soundpi -m 0644 "$SINK_TMP" "$ETC/asound-sink.conf"
  info "geschrieben: $ETC/asound-sink.conf (Karte $CTL_CARD)"
fi
rm -f "$SINK_TMP"
chown soundpi:soundpi "$ETC/asound-sink.conf"
if [ ! -f "$ETC/config.toml" ]; then
  install -m 0644 "$TEMPLATE" "$ETC/config.toml"
  ok "Einstellungen: $ETC/config.toml (Profil $PROFILE)"
else
  ok "Einstellungen behalten: $ETC/config.toml (Vorlage: $TEMPLATE)"
fi
# Profil und Klangprozessor in der vorhandenen Datei eintragen (alles andere bleibt, wie es ist)
APPLY_MODULES=0; { [ "$UPDATE" = 0 ] || [ "$MODULES_CLI" = 1 ]; } && APPLY_MODULES=1
APPLY_SELECTION=0; { [ "$UPDATE" = 0 ] || [ "$SELECTION_CLI" = 1 ]; } && APPLY_SELECTION=1
# Immer: erkannte Soundkarte/Regler/Aufnahme und die Erreichbarkeit im Netz (http_host); Profil/Klangprozessor/
# Multiroom und Bausteine nur bei Erstinstallation oder ausdrücklicher Wahl
if true; then
  [ "$PROFILE_CHANGED" = 1 ] && backup "$ETC/config.toml"
  python3 - "$ETC/config.toml" "$PROFILE" "$DSP" "$MULTIROOM" "$MR_SERVER" \
    "$APPLY_MODULES" "$VOICE" "$STREAMING" "$BT" "$APPLY_SELECTION" "$CTL_CARD" "$CAPTURE_CARD" "$MASTER_CONTROL" "$CARD" "$DJ" <<'PY'
import re, sys
path, profile, dsp = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
multiroom, mr_server = sys.argv[4], sys.argv[5]
apply_modules = sys.argv[6] == "1"
modules = {"voice": sys.argv[7] == "1", "music_assistant": sys.argv[8] == "1", "bluetooth": sys.argv[9] == "1",
           "dj": sys.argv[15] == "1"}
apply_selection = sys.argv[10] == "1"
ctl_card, capture_card, master_control, real_card = sys.argv[11:15]
text = open(path, encoding="utf-8").read()


def set_key(text, section, key, value):
    """key = value im Abschnitt [section] setzen; Abschnitt/Schlüssel bei Bedarf anlegen."""
    lines = text.split("\n")
    start = next((i for i, l in enumerate(lines) if l.strip() == f"[{section}]"), None)
    if start is None:
        return text.rstrip("\n") + f"\n\n[{section}]\n{key} = {value}\n"
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"\s*\[", lines[i])), len(lines))
    for i in range(start + 1, end):
        if re.match(rf"\s*{re.escape(key)}\s*=", lines[i]):
            lines[i] = f"{key} = {value}"
            return "\n".join(lines)
    lines.insert(start + 1, f"{key} = {value}")
    return "\n".join(lines)


def get_key(text, section, key):
    m = re.search(rf"(?ms)^\[{re.escape(section)}\]\n(.*?)(?=^\[|\Z)", text)
    if not m:
        return None
    k = re.search(rf"(?m)^{re.escape(key)}\s*=\s*(.+?)\s*(?:#.*)?$", m.group(1))
    return k.group(1).strip().strip('"') if k else None


new = text
# Soundkarte, Regler, Aufnahme: immer die erkannte Karte (steckt der HAT später, wird er beim nächsten
# Update wieder eingetragen); "Soundpi Master" = Software-Regler aus asound.conf für Karten ohne HAT-Regler
new = set_key(new, "audio", "card", f'"{ctl_card}"')
new = set_key(new, "audio", "capture_card", '"none"' if capture_card == "none" else '""')
new = set_key(new, "audio", "master_control", f'"{master_control}"')
if real_card and real_card != "wm8960soundcard" and \
        get_key(new, "dsp", "playback_device") in (None, "hw:wm8960soundcard,0"):
    new = set_key(new, "dsp", "playback_device", f'"hw:{real_card},0"')
# Oberfläche aus dem Netz erreichbar (Handy/Laptop): die alte Vorgabe 127.0.0.1 einmal umstellen
if get_key(new, "general", "http_host") in (None, "127.0.0.1"):
    new = set_key(new, "general", "http_host", '"0.0.0.0"')
# Eigenes WLAN (Hotspot): einmal ein zufälliges Passwort eintragen, wenn noch keins da ist
# (steht am Display unter Netz / WLAN; ohne Eintrag gälte das abgeleitete "soundpi-NNNN")
if not get_key(new, "network", "hotspot_password"):
    import secrets
    pw = "soundpi-" + "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))
    new = set_key(new, "network", "hotspot_password", f'"{pw}"')
if apply_selection:
    new = set_key(new, "general", "profile", f'"{profile}"')
    # Nur eintragen, wenn es vom Standard des Profils abweicht oder schon ein Eintrag da ist
    default_dsp = profile in ("car", "case", "full")
    if dsp != default_dsp or re.search(r"(?m)^\[dsp\]", new):
        new = set_key(new, "dsp", "enabled", "true" if dsp else "false")
    default_multiroom = "client" if profile == "satellite" else "off"
    if multiroom != default_multiroom or mr_server or re.search(r"(?m)^\[multiroom\]", new):
        new = set_key(new, "multiroom", "role", f'"{multiroom}"')
        new = set_key(new, "multiroom", "server", f'"{mr_server}"')
if apply_modules:
    # Bausteine an/aus: nur den Schalter "enabled" im jeweiligen Abschnitt anfassen
    for section, on in modules.items():
        new = set_key(new, section, "enabled", "true" if on else "false")
if new != text:
    open(path, "w", encoding="utf-8").write(new)
PY
fi
if [ "$VOICE" = 0 ]; then
  # nur im Abschnitt [voice] "enabled = false" setzen
  awk '/^\[/{s=($0=="[voice]")} s && /^enabled *=/{$0="enabled = false"} {print}' \
    "$ETC/config.toml" >"$ETC/config.toml.new" && mv "$ETC/config.toml.new" "$ETC/config.toml"
elif [ "$WAKE_ENGINE_OK" = vosk ]; then
  sed -i 's/^wake_engine = .*/wake_engine = "vosk"/' "$ETC/config.toml"
fi

# Vier Varianten: mit/ohne Klangprozessor × mit/ohne Multiroom-Sendeweg (nur die Zentrale sendet)
ASOUND_SRC="$REPO_DIR/config/asound.conf"
NEED_ALOOP=0
if [ "$DSP" = 1 ]; then
  ASOUND_SRC="$(mktemp)"
  if [ "$MULTIROOM" = server ]; then cp "$REPO_DIR/config/asound-multiroom-dsp.conf" "$ASOUND_SRC"
  else cp "$REPO_DIR/config/asound-dsp.conf" "$ASOUND_SRC"; fi
  if ! find /usr/lib -name 'libasound_module_rate_samplerate.so' 2>/dev/null | grep -q .; then
    sed -i '/^defaults\.pcm\.rate_converter/d' "$ASOUND_SRC"
    warn "ALSA-Wandler 'samplerate' fehlt (libasound2-plugins) – einfache Abtastratenwandlung"
  fi
  NEED_ALOOP=1
elif [ "$MULTIROOM" = server ]; then
  ASOUND_SRC="$REPO_DIR/config/asound-multiroom.conf"
  NEED_ALOOP=1
fi
# Bluetooth-Lautsprecher als Ausgang: Mischer -> Loopback-Substream 2 -> alsaloop -> bluealsa
[ "$BT" = 1 ] && NEED_ALOOP=1
# Keine Soundkarte: der Software-Regler hängt an der Loopback-Karte, Ton geht nur über Bluetooth
[ -z "$CARD" ] && NEED_ALOOP=1
# Erkannte Karte in die Vorlage eintragen (Regler "Soundpi Music"/"Soundpi Master", ctl.!default)
ASOUND_TMP="$(mktemp)"
sed "s/wm8960soundcard/$CTL_CARD/g" "$ASOUND_SRC" >"$ASOUND_TMP"
ASOUND_SRC="$ASOUND_TMP"
if [ "$NEED_ALOOP" = 1 ]; then
  # virtuelle Soundkarte "Loopback": Substream 0 CamillaDSP, 1 Snapserver, 2 Bluetooth-Ausgang
  echo "snd-aloop" >/etc/modules-load.d/soundpi-aloop.conf
  if [ "$(cat /etc/modprobe.d/soundpi-aloop.conf 2>/dev/null)" != "options snd-aloop index=5 id=Loopback pcm_substreams=3" ] \
     && [ -d /sys/module/snd_aloop ]; then
    info "Loopback-Karte bekommt einen dritten Substream (Bluetooth-Ausgang) – wirkt nach dem Neustart"
    REBOOT_NEEDED=1
  fi
  echo "options snd-aloop index=5 id=Loopback pcm_substreams=3" >/etc/modprobe.d/soundpi-aloop.conf
  if ! modprobe snd-aloop 2>/dev/null; then
    warn "Kernel-Modul snd-aloop nicht ladbar – Klangprozessor/Multiroom/Bluetooth-Ausgang erst nach Neustart/Kernel-Update"
    REBOOT_NEEDED=1
  fi
else
  rm -f /etc/modules-load.d/soundpi-aloop.conf /etc/modprobe.d/soundpi-aloop.conf
fi
put "$ASOUND_SRC" /etc/asound.conf

# Multiroom (Snapcast): Zentrale = snapserver + lokaler snapclient, Empfänger = nur snapclient
snap_opts() {  # Zeile für /etc/default/snapclient ausgeben: snap_opts <Ziel-PCM> [<Server>]
  local lat
  lat="$(python3 - "$ETC/config.toml" <<'PY' 2>/dev/null || echo 0
import sys, tomllib
try:
    print(int(tomllib.load(open(sys.argv[1], "rb")).get("multiroom", {}).get("latency_ms", 0)))
except (OSError, ValueError, TypeError):
    print(0)
PY
)"
  printf 'START_SNAPCLIENT=true\nSNAPCLIENT_OPTS="%s--soundcard %s --hostID soundpi-%s%s"\n' \
    "${2:+--host $2 }" "$1" "$(hostname)" "$( [ "$lat" != 0 ] && echo " --latency $lat" )"
}
SNAP_TMP="$(mktemp)"
if [ "$MULTIROOM" = server ]; then
  SNAP_DEV="hw:Loopback,1,0"; [ "$DSP" = 1 ] && SNAP_DEV="hw:Loopback,1,1"
  MR_BUFFER="$(python3 - "$ETC/config.toml" <<'PY' 2>/dev/null || echo 600
import sys, tomllib
try:
    v = int(tomllib.load(open(sys.argv[1], "rb")).get("multiroom", {}).get("buffer_ms", 600))
except (OSError, ValueError, TypeError):
    v = 600
print(min(2000, max(200, v)))
PY
)"
  sed -e "s|@DEVICE@|$SNAP_DEV|" -e "s|@BUFFER@|$MR_BUFFER|" "$REPO_DIR/config/snapserver.conf" >"$SNAP_TMP"
  put "$SNAP_TMP" /etc/snapserver.conf
  snap_opts room 127.0.0.1 >"$SNAP_TMP"
  put "$SNAP_TMP" /etc/default/snapclient
  for u in snapserver snapclient; do id "$u" >/dev/null 2>&1 && usermod -aG audio "$u"; done
  systemctl enable -q snapserver snapclient 2>/dev/null || warn "snapserver/snapclient ließen sich nicht aktivieren"
  ok "Multiroom-Zentrale eingerichtet (Puffer $MR_BUFFER ms, Quelle $SNAP_DEV)"
elif [ "$MULTIROOM" = client ]; then
  snap_opts music "$MR_SERVER" >"$SNAP_TMP"
  put "$SNAP_TMP" /etc/default/snapclient
  id snapclient >/dev/null 2>&1 && usermod -aG audio snapclient
  systemctl disable -q --now snapserver 2>/dev/null || true
  systemctl enable -q snapclient 2>/dev/null || warn "snapclient ließ sich nicht aktivieren"
  ok "Multiroom-Empfänger eingerichtet (Zentrale: ${MR_SERVER:-wird automatisch gesucht})"
elif [ -n "$SAVED_MULTIROOM" ] && [ "$SAVED_MULTIROOM" != off ]; then
  # war früher eingerichtet: Dienste stilllegen (Pakete bleiben)
  systemctl disable -q --now snapserver snapclient 2>/dev/null || true
  ok "Multiroom ausgeschaltet"
fi
rm -f "$SNAP_TMP"
put "$REPO_DIR/config/mpd.conf" /etc/mpd.conf
put "$REPO_DIR/config/shairport-sync.conf" /etc/shairport-sync.conf
if [ -d /etc/raspotify ]; then put "$REPO_DIR/config/raspotify.conf" /etc/raspotify/conf; fi
put "$REPO_DIR/systemd/soundpi.tmpfiles" /etc/tmpfiles.d/soundpi.conf
systemd-tmpfiles --create /etc/tmpfiles.d/soundpi.conf

if visudo -cf "$REPO_DIR/systemd/soundpi.sudoers" >/dev/null; then
  put "$REPO_DIR/systemd/soundpi.sudoers" /etc/sudoers.d/soundpi 0440
else
  warn "sudoers-Datei fehlerhaft – Neustart-Knöpfe in der Oberfläche deaktiviert"
fi

# PipeWire der Desktop-Sitzung soll den HAT nicht belegen (sonst Konflikt mit dmix)
WP="$TARGET_HOME/.config/wireplumber"
install -d -o "$TARGET_USER" -g "$TARGET_USER" "$WP/wireplumber.conf.d" "$WP/main.lua.d"
install -o "$TARGET_USER" -g "$TARGET_USER" -m 0644 "$REPO_DIR/config/wireplumber-soundpi.conf" \
  "$WP/wireplumber.conf.d/51-soundpi.conf"
install -o "$TARGET_USER" -g "$TARGET_USER" -m 0644 "$REPO_DIR/config/wireplumber-soundpi.lua" \
  "$WP/main.lua.d/51-soundpi.lua"
if [ "$BT" = 1 ]; then
  install -d -o "$TARGET_USER" -g "$TARGET_USER" "$WP/bluetooth.lua.d"
  install -o "$TARGET_USER" -g "$TARGET_USER" -m 0644 "$REPO_DIR/config/wireplumber-soundpi-bluez.lua" \
    "$WP/bluetooth.lua.d/51-soundpi.lua"
fi
ok "ALSA, MPD, AirPlay, Spotify konfiguriert (Gerätename „Soundpi“)"

# --- 5b. Klangprozessor CamillaDSP ------------------------------------------------------
if [ "$DSP" = 1 ] || [ "$FULL" = 1 ]; then
  step "Klangprozessor CamillaDSP $CDSP_VERSION"
  CDSP_BIN=/usr/local/bin/camilladsp
  if [ -x "$CDSP_BIN" ] && "$CDSP_BIN" --version 2>/dev/null | grep -q "$CDSP_VERSION"; then
    ok "CamillaDSP $CDSP_VERSION bereits installiert"
  elif [ "$ARCH" != aarch64 ]; then
    warn "CamillaDSP: fertiges Programm nur für 64-Bit (aarch64) hinterlegt – bitte von Hand nach $CDSP_BIN legen"
  else
    TMPD="$(mktemp -d)"
    info "Lade $CDSP_URL"
    if curl -fL --progress-bar -o "$TMPD/camilladsp.tar.gz" "$CDSP_URL" \
       && echo "$CDSP_SHA256  $TMPD/camilladsp.tar.gz" | sha256sum -c --status; then
      tar -xzf "$TMPD/camilladsp.tar.gz" -C "$TMPD" camilladsp
      install -m 0755 "$TMPD/camilladsp" "$CDSP_BIN"
      ok "CamillaDSP $CDSP_VERSION installiert (Prüfsumme stimmt)"
    else
      warn "CamillaDSP nicht installiert: Download fehlgeschlagen oder Prüfsumme falsch – nichts verändert"
    fi
    rm -rf "$TMPD"
  fi
  # Start-Konfiguration aus den gespeicherten Klangeinstellungen erzeugen (JSON ist gültiges YAML)
  if [ "$DSP" = 0 ]; then
    ok "CamillaDSP bereitgehalten (Vollpaket) – einschalten: System → Betriebsart"
  elif (cd "$APP" && sudo -u soundpi "$APP/venv/bin/python" -m soundpi.dsp.build \
        --config "$ETC/config.toml" --settings "$DATA/dsp.json" --out "$DATA/camilladsp.yml"); then
    if [ -x "$CDSP_BIN" ]; then
      if "$CDSP_BIN" --check "$DATA/camilladsp.yml" >/dev/null 2>&1; then ok "CamillaDSP-Konfiguration geprüft"
      else warn "CamillaDSP lehnt die Konfiguration ab – siehe: camilladsp --check $DATA/camilladsp.yml"; fi
    fi
  else
    warn "CamillaDSP-Konfiguration nicht erzeugt – siehe Protokoll"
  fi
fi

# --- 6. Dienste ------------------------------------------------------------------------
step "Dienste einrichten"
for unit in soundpi-core.service soundpi-voice.service soundpi-squeezelite.service \
            soundpi-tidal-connect.service soundpi-camilladsp.service soundpi-car.service; do
  put "$REPO_DIR/systemd/$unit" "/etc/systemd/system/$unit"
done
if [ "$MA_MODE" = native ]; then
  put "$REPO_DIR/systemd/soundpi-music-assistant.service" /etc/systemd/system/soundpi-music-assistant.service
else
  put "$REPO_DIR/systemd/soundpi-music-assistant-docker.service" /etc/systemd/system/soundpi-music-assistant.service
fi
# USB-Stick mit Musik: nur lesend einhängen, danach MPD aktualisieren
put "$REPO_DIR/config/99-soundpi-usb.rules" /etc/udev/rules.d/99-soundpi-usb.rules
udevadm control --reload 2>/dev/null || true
install -d -m 0755 "$MUSIC/usb"
udevadm trigger --subsystem-match=block --action=add 2>/dev/null || true   # schon steckende Sticks
# Protokoll klein halten (SD-Karte schonen)
install -d /etc/systemd/journald.conf.d
printf '[Journal]\nSystemMaxUse=60M\n' >/etc/systemd/journald.conf.d/soundpi.conf
MIXER_MODE=speaker; { [ "$PROFILE" = car ] || [ "$PROFILE" = case ] || [ "$PROFILE" = full ]; } && MIXER_MODE=line
[ "$CARD" = wm8960soundcard ] || MIXER_MODE=none   # andere Karten haben keine WM8960-Signalwege
if [ "$(cat "$DATA/.mixer-done" 2>/dev/null)" != "$MIXER_MODE" ]; then rm -f "$DATA/.mixer-done"; fi
if [ "$BT" = 1 ]; then
  put "$REPO_DIR/systemd/dropins/bluealsa.conf" /etc/systemd/system/bluealsa.service.d/soundpi.conf
  put "$REPO_DIR/systemd/dropins/bluealsa-aplay.conf" /etc/systemd/system/bluealsa-aplay.service.d/soundpi.conf
fi
cat >/etc/systemd/system/soundpi-mixer.service <<EOF
[Unit]
Description=Soundpi: WM8960-Mixer einmalig einrichten
After=sound.target
ConditionPathExists=!$DATA/.mixer-done

[Service]
Type=oneshot
ExecStart=$APP/scripts/mixer-setup.sh wm8960soundcard $MIXER_MODE
ExecStartPost=/bin/sh -c 'echo $MIXER_MODE >$DATA/.mixer-done'

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable -q mpd shairport-sync soundpi-core soundpi-mixer
dpkg -s raspotify >/dev/null 2>&1 && systemctl enable -q raspotify
if [ "$VOICE" = 1 ]; then systemctl enable -q soundpi-voice; else systemctl disable -q --now soundpi-voice 2>/dev/null || true; fi
if [ "$BT" = 0 ]; then systemctl disable -q --now bluealsa bluealsa-aplay 2>/dev/null || true; fi
if [ "$DSP" = 1 ] && [ -x /usr/local/bin/camilladsp ]; then
  systemctl enable -q soundpi-camilladsp
else
  systemctl disable -q --now soundpi-camilladsp 2>/dev/null || true
fi
if [ "$PROFILE" = car ]; then
  systemctl enable -q soundpi-car
  if ! python3 -c "import lgpio" 2>/dev/null; then
    warn "Python-Modul lgpio fehlt (Paket python3-lgpio) – Zündung, Verstärker und Tasten bleiben ohne Funktion"
  fi
  # Zündungs-Pin für den (optionalen) Haken beim Ausschalten bereitlegen (nur wenn ein Pin gesetzt ist)
  IGN_PIN=$(python3 - "$ETC/config.toml" <<'PY' || echo -1
import sys, tomllib
try:
    car = tomllib.load(open(sys.argv[1], "rb")).get("car", {})
except (OSError, ValueError):
    car = {}
print(int(car.get('ignition_pin', 27)))
print(1 if car.get('ignition_active_low', True) else 0)
PY
)
  IGN_LOW=$(echo "$IGN_PIN" | sed -n 2p); IGN_PIN=$(echo "$IGN_PIN" | sed -n 1p)
  if [ "${IGN_PIN:--1}" -ge 0 ] 2>/dev/null; then
    printf 'IGNITION_PIN=%s\nIGNITION_ACTIVE_LOW=%s\n' "$IGN_PIN" "${IGN_LOW:-1}" >"$ETC/car-ignition.env"
  else
    rm -f "$ETC/car-ignition.env"
    info "Kein Zündungs-Pin ([car] ignition_pin = -1): der Pi läuft dauerhaft, Nachlauf/Abschalten entfallen"
  fi
  HOOK=/usr/lib/systemd/system-shutdown/soundpi-ignition-check
  if [ "$UPDATE" = 0 ] && [ ! -e "$HOOK" ]; then
    info "Optional (experimentell, auf echter Hardware noch nicht erprobt): Wird die Zündung genau während"
    info "des Herunterfahrens wieder eingeschaltet, startet der Pi neu, statt ausgeschaltet stehen zu bleiben."
    if confirm "Diesen Haken installieren?" n vorsichtig; then
      install -D -m 0755 "$REPO_DIR/scripts/ignition-check.sh" "$HOOK"
      ok "Haken installiert: $HOOK"
    fi
  elif [ -e "$HOOK" ]; then
    install -D -m 0755 "$REPO_DIR/scripts/ignition-check.sh" "$HOOK"
  fi
else
  systemctl disable -q --now soundpi-car 2>/dev/null || true
fi
if [ "$BT" = 1 ]; then
  if dpkg -s ofono >/dev/null 2>&1; then
    warn "Paket ofono ist installiert – es nimmt bluez-alsa das Freisprechen (HFP) weg: sudo apt remove ofono"
  fi
  systemctl enable -q bluetooth bluealsa bluealsa-aplay
  systemctl restart bluetooth bluealsa bluealsa-aplay || warn "Bluetooth-Dienste starten nach dem Neustart"
  ok "Bluetooth eingerichtet: Empfang, Lautsprecher als Ausgang, Freisprechen (System → Bluetooth)"
fi

if [ "$CARD" = wm8960soundcard ]; then
  "$APP/scripts/mixer-setup.sh" wm8960soundcard "$MIXER_MODE" && echo "$MIXER_MODE" >"$DATA/.mixer-done"
elif [ "$MIXER_MODE" = none ]; then
  echo none >"$DATA/.mixer-done"
fi
if [ -n "$CARD" ] || [ -d /sys/module/snd_aloop ]; then
  # Reihenfolge: erst der Klangprozessor (belegt den DAC), dann die Quellen
  for s in soundpi-camilladsp snapserver snapclient mpd shairport-sync raspotify soundpi-core soundpi-voice soundpi-car; do
    systemctl is-enabled -q "$s" 2>/dev/null && systemctl restart "$s" || true
  done
  # Software-Regler "Soundpi Master"/"Soundpi Music" entstehen beim ersten Öffnen des Mischers
  timeout 3 aplay -q -D voice -f S16_LE -r 48000 -c 2 -d 1 /dev/zero >/dev/null 2>&1 || true
  ok "Dienste gestartet (Soundkarte: $CTL_CARD)"
else
  warn "Keine Soundkarte und kein Loopback-Modul – Dienste starten nach dem Neustart"
  REBOOT_NEEDED=1
  systemctl restart soundpi-core || true
fi

# --- 6b. Streaming: Music Assistant + Tidal Connect -------------------------------------------
if { { [ "$STREAMING" = 1 ] && [ "$MA_MODE" = docker ]; } || [ "$TIDAL" = 1 ]; } && ! command -v docker >/dev/null; then
  warn "Docker fehlt (sudo apt install docker.io docker-cli) – Music Assistant (Docker) und Tidal Connect übersprungen"
  [ "$MA_MODE" = docker ] && STREAMING=0
  TIDAL=0
fi
if [ "$STREAMING" = 1 ]; then
  step "Music Assistant (Spotify, Tidal, YouTube Music)"
  # Der Debian-Squeezelite-Dienst würde als zweiter Player "$(hostname)" auftauchen
  systemctl disable --now squeezelite >/dev/null 2>&1 || true
  install -d -o soundpi -g soundpi -m 0755 "$DATA/music-assistant"
  if [ "$MA_MODE" = native ]; then
    info "Music Assistant ohne Docker: eigene Python-3.14-Umgebung unter $APP/ma (erstmalig ~1 GB, dauert)"
    if ! "$APP/scripts/ma-native.sh" install; then
      if command -v docker >/dev/null; then
        # Docker ist schon da (z. B. für Tidal Connect): dann lieber darüber, als ohne Streaming dazustehen
        warn "Music Assistant ohne Docker nicht einsatzbereit (Protokoll: /var/log/soundpi-ma-install.log) – weiche auf Docker aus"
        MA_MODE=docker
        put "$REPO_DIR/systemd/soundpi-music-assistant-docker.service" /etc/systemd/system/soundpi-music-assistant.service
        systemctl daemon-reload
      else
        warn "Music Assistant ohne Docker nicht einsatzbereit – Protokoll: /var/log/soundpi-ma-install.log (am Display unter „Konten verbinden“); Ausweg: dort „Über Docker“ oder sudo ./install.sh --ma-docker"
      fi
    fi
  fi
  if [ "$MA_MODE" = docker ]; then
    # Docker-Daten gehören root (Container läuft als root)
    chown root:root "$DATA/music-assistant"
    info "Lade Music Assistant (~600 MB, dauert beim ersten Mal einige Minuten) …"
    if ! docker pull -q ghcr.io/music-assistant/server:stable >/dev/null; then
      warn "Music Assistant (Docker) konnte nicht geladen werden – Internet? Später: sudo ./install.sh --update"
    fi
  fi
  systemctl enable -q soundpi-music-assistant soundpi-squeezelite
  systemctl restart soundpi-music-assistant soundpi-squeezelite
  set +e
  "$APP/venv/bin/python" "$APP/scripts/ma-setup.py" --token-file "$DATA/ma-token" \
    --credentials-file "$ETC/music-assistant.txt" --owner soundpi
  rc=$?
  if [ $rc = 4 ]; then  # Einrichtungsfenster abgelaufen -> Neustart, nochmal
    systemctl restart soundpi-music-assistant
    "$APP/venv/bin/python" "$APP/scripts/ma-setup.py" --token-file "$DATA/ma-token" \
      --credentials-file "$ETC/music-assistant.txt" --owner soundpi
    rc=$?
  fi
  set -e
  if [ -f "$ETC/music-assistant.txt" ]; then
    chgrp soundpi "$ETC/music-assistant.txt"; chmod 0640 "$ETC/music-assistant.txt"
  fi
  case $rc in
    0) ok "Music Assistant läuft – Konten verbinden: am Display System → Streaming-Konten" ;;
    3) warn "Music Assistant war schon eingerichtet – verbinden mit: sudo $APP/scripts/ma-setup.sh" ;;
    *) warn "Music Assistant antwortet nicht – später: sudo $APP/scripts/ma-setup.sh" ;;
  esac
  systemctl restart soundpi-core || true
else
  systemctl disable --now soundpi-music-assistant soundpi-squeezelite >/dev/null 2>&1 || true
fi

if [ "$TIDAL" = 1 ]; then
  step "Tidal Connect"
  info "Tidal Connect für eigene Geräte gibt es nicht offiziell. Genutzt wird ein Community-Projekt"
  info "(github.com/GioF71/tidal-connect) mit Programmdateien eines Hardware-Herstellers."
  info "Es kann jederzeit aufhören zu funktionieren; Titel/Cover erscheinen nicht am Display."
  info "Tidal geht auch ohne: über Music Assistant (Streaming-Ansicht) oder Bluetooth."
  if confirm "Tidal Connect trotzdem installieren?" j; then
    if [ ! -d "$APP/tidal-connect/.git" ]; then
      git clone -q "$TIDAL_REPO" "$APP/tidal-connect"
    fi
    if ! { git -C "$APP/tidal-connect" fetch -q origin && git -C "$APP/tidal-connect" checkout -q "$TIDAL_COMMIT"; }; then
      warn "Tidal-Connect-Stand $TIDAL_COMMIT nicht gefunden – nutze vorhandenen"
    fi
    install -m 0644 /etc/asound.conf "$APP/tidal-connect/userconfig/asound.conf"
    if docker pull -q edgecrush3r/tidal-connect:latest >/dev/null; then
      systemctl enable -q soundpi-tidal-connect
      systemctl restart soundpi-tidal-connect || true
      ok "Tidal Connect: in der Tidal-App unter „Gerät auswählen“ → „Soundpi“"
    else
      warn "Tidal-Connect-Image nicht ladbar (Docker Hub) – später: sudo systemctl restart soundpi-tidal-connect"
      systemctl enable -q soundpi-tidal-connect
    fi
  else
    TIDAL=0
  fi
fi
if [ "$TIDAL" = 0 ]; then systemctl disable --now soundpi-tidal-connect >/dev/null 2>&1 || true; fi

# --- 7. Kiosk ------------------------------------------------------------------------------
if [ "$KIOSK" = 1 ]; then
  step "Vollbild-Oberfläche"
  AUTOSTART="$TARGET_HOME/.config/autostart"
  install -d -o "$TARGET_USER" -g "$TARGET_USER" "$AUTOSTART"
  cat >"$AUTOSTART/soundpi-kiosk.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Soundpi
Exec=$( [ "$PROFILE" = screen ] && echo "env SOUNDPI_URL=${SCREEN_SERVER:-http://soundpi.local:8080}/screen " )$APP/scripts/kiosk.sh
X-GNOME-Autostart-enabled=true
EOF
  chown "$TARGET_USER:" "$AUTOSTART/soundpi-kiosk.desktop"
  # Zurück zur Oberfläche, wenn sie am Display (System → Service) beendet wurde: Symbol auf dem Desktop
  DESK="$TARGET_HOME/Desktop"; [ -d "$DESK" ] || DESK="$TARGET_HOME/Schreibtisch"
  if [ -d "$DESK" ]; then
    cat >"$DESK/soundpi.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Soundpi
Comment=Soundpi-Oberfläche im Vollbild starten
Exec=$APP/scripts/kiosk.sh
Icon=audio-speakers
Terminal=false
EOF
    chown "$TARGET_USER:" "$DESK/soundpi.desktop"; chmod 0755 "$DESK/soundpi.desktop"
  fi
  ok "Oberfläche startet nach dem Login im Vollbild"
  if command -v raspi-config >/dev/null && [ "$UPDATE" = 0 ]; then
    if confirm "Automatisch am Desktop anmelden und Bildschirmschoner aus (für Kiosk nötig)?" j; then
      raspi-config nonint do_boot_behaviour B4 || warn "Auto-Login nicht gesetzt"
      raspi-config nonint do_blanking 1 || true
      ok "Auto-Login + kein Bildschirmschoner"
    fi
  fi
fi

# --- 7b. Auto-Update ----------------------------------------------------------------------
step "Automatische Updates"
for unit in soundpi-update.service soundpi-update-now.service soundpi-update.timer \
            soundpi-update-listen.service; do
  put "$REPO_DIR/systemd/$unit" "/etc/systemd/system/$unit"
done
# Geheimer Kanalname für Push-Meldungen (GitHub Action -> ntfy -> Pi), einmalig erzeugt
if [ ! -s "$ETC/update-topic" ]; then
  echo "soundpi-$(head -c 15 /dev/urandom | base32 | tr -d '=' | tr '[:upper:]' '[:lower:]')" >"$ETC/update-topic"
fi
chgrp soundpi "$ETC/update-topic"; chmod 0640 "$ETC/update-topic"
UPDATE_TOPIC="$(cat "$ETC/update-topic")"
systemctl daemon-reload
if [ "$UPDATE" = 0 ] && [ "$AUTO_UPDATE" = 1 ] && [ "$FIRST_INSTALL" = 1 ]; then
  systemctl enable -q soundpi-update.timer
elif [ "$UPDATE" = 0 ] && [ "$AUTO_UPDATE" = 0 ]; then
  systemctl disable -q --now soundpi-update.timer 2>/dev/null || true
fi
# Push-Empfänger folgt dem Auto-Update-Schalter
if systemctl is-enabled -q soundpi-update.timer 2>/dev/null; then
  systemctl enable -q soundpi-update-listen.service
  systemctl restart soundpi-update.timer soundpi-update-listen.service || true
  ok "Auto-Update an: alle 10 Min. + sofort bei Push-Meldung; eingespielt wird nach 5 Min. Ruhe"
else
  systemctl disable -q --now soundpi-update-listen.service 2>/dev/null || true
  ok "Auto-Update aus (einschalten: am Display unter System → Updates)"
fi
BRANCH_NOW="$(sudo -u "$TARGET_USER" git -C "$REPO_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "?")"
if ! sudo -u "$TARGET_USER" git -C "$REPO_DIR" -c credential.interactive=never ls-remote -q origin >/dev/null 2>&1; then
  warn "GitHub ohne Anmeldung nicht erreichbar – für Auto-Update einmal: git config --global credential.helper store; git -C $REPO_DIR pull"
fi

# Auswahl merken (für Updates) + Versionsinfo für das Display
cat >"$ETC/install.conf" <<EOF
# Von install.sh geschrieben – Auswahl der Installation, wird von Updates übernommen
REPO_DIR="$REPO_DIR"
TARGET_USER="$TARGET_USER"
VOICE=$VOICE
KIOSK=$KIOSK
STREAMING=$STREAMING
TIDAL=$TIDAL
BT=$BT
DJ=$DJ
PROFILE="$PROFILE"
FULL=$FULL
DSP=$DSP
MULTIROOM="$MULTIROOM"
MR_SERVER="$MR_SERVER"
MA_MODE="$MA_MODE"
SCREEN_SERVER="$SCREEN_SERVER"
EOF
# shellcheck disable=SC2024  # Datei schreibt root, sudo gilt nur für git
sudo -u "$TARGET_USER" git -C "$REPO_DIR" log -1 --format='{"commit": "%h", "date": "%cs", "subject": "%s"}' \
  >"$APP/VERSION.json" 2>/dev/null || echo '{}' >"$APP/VERSION.json"
python3 - "$APP/VERSION.json" "$BRANCH_NOW" <<'PY' || true
import json, sys
p, branch = sys.argv[1], sys.argv[2]
try:
    d = json.load(open(p))
except ValueError:
    d = {}
d["branch"] = branch
json.dump(d, open(p, "w"), ensure_ascii=False)
PY

# --- 8. Selbsttest ----------------------------------------------------------------------
step "Selbsttest"
for _ in $(seq 1 15); do curl -fs -o /dev/null http://127.0.0.1:8080/api/state && break; sleep 1; done
if curl -fs -o /dev/null http://127.0.0.1:8080/api/state; then ok "Soundpi-Core antwortet"
else warn "Soundpi-Core antwortet nicht – siehe: journalctl -u soundpi-core -n 50"; fi
if [ "$DSP" = 1 ]; then
  if systemctl is-active -q soundpi-camilladsp; then ok "Klangprozessor läuft"
  else warn "Klangprozessor läuft (noch) nicht – nach dem Neustart prüfen: systemctl status soundpi-camilladsp"; fi
fi
if [ "$PROFILE" = car ]; then
  if systemctl is-active -q soundpi-car; then ok "Fahrzeug-Dienst läuft (Zündung, Verstärker, Lenkradtasten)"
  else warn "Fahrzeug-Dienst läuft nicht – siehe: journalctl -u soundpi-car -n 30"; fi
fi
if [ "$MULTIROOM" = server ]; then
  if systemctl is-active -q snapserver && systemctl is-active -q snapclient; then ok "Multiroom-Zentrale läuft (Räume: Display → Klang → Räume oder http://$(hostname).local:1780)"
  else warn "Multiroom-Dienste laufen (noch) nicht – siehe: journalctl -u snapserver -u snapclient -n 30"; fi
elif [ "$MULTIROOM" = client ]; then
  if systemctl is-active -q snapclient; then ok "Multiroom-Empfänger läuft"
  else warn "Multiroom-Empfänger läuft (noch) nicht – siehe: journalctl -u snapclient -n 30"; fi
fi
if command -v vcgencmd >/dev/null; then
  T="$(vcgencmd get_throttled | cut -d= -f2)"
  if [ "$T" = 0x0 ]; then ok "Stromversorgung OK"
  else warn "Unterspannung/Drosselung erkannt ($T) – Display ggf. separat versorgen"; fi
fi

echo
echo "${B}Zusammenfassung${N}"
printf '  %s\n' "${RESULTS[@]}"
cat <<EOF

  Musik kopieren nach:   $MUSIC   (oder ~/Musik)
  Einstellungen:         $ETC/config.toml
  Status:                $APP/scripts/status.sh
  Audio-Test:            $APP/scripts/audio-test.sh
  Protokoll:             $LOG
$( [ "$PROFILE" = car ] && echo "  Einbau im Auto:        $REPO_DIR/docs/auto/README.md" )$( [ "$FULL" = 1 ] && echo "
  Betriebsart wechseln:  am Display System → Betriebsart (oder sudo $APP/scripts/mode.sh <home|car|case|satellite|full>)" )$( [ "$PROFILE" = case ] && echo "  Sound-Koffer bauen:    $REPO_DIR/docs/koffer/README.md" )$( [ "$MULTIROOM" != off ] && echo "
  Multiroom/Satelliten:  $REPO_DIR/docs/multiroom/README.md" )$( [ "$DSP" = 1 ] && echo "
  Einmessen:             $REPO_DIR/docs/einmessen/README.md" )

  Sofort-Updates (optional): im GitHub-Repo unter Settings → Secrets and variables → Actions
  das Secret SOUNDPI_NTFY_TOPIC = $UPDATE_TOPIC anlegen.
EOF
# Ergebnis für das Display (System → Betriebsart zeigt Warnungen und „Neustart nötig“)
python3 - "$DATA/install.json" "$REBOOT_NEEDED" "$UPDATE" "$PROFILE" "$FULL" "${WARNINGS[@]}" <<'PY' || true
import json, os, sys, time
path, reboot, update, profile, full = sys.argv[1:6]
data = {"finished": time.time(), "ok": True, "reboot_needed": reboot == "1", "update": update == "1",
        "profile": profile, "full": full == "1", "warnings": sys.argv[6:]}
json.dump(data, open(path + ".tmp", "w"), ensure_ascii=False)
os.chmod(path + ".tmp", 0o644)
os.replace(path + ".tmp", path)
PY
if [ "$REBOOT_NEEDED" = 1 ] && [ "$UPDATE" = 1 ]; then
  info "Neustart nötig – wird beim Update nicht automatisch ausgelöst"
elif [ "$REBOOT_NEEDED" = 1 ]; then
  echo
  if confirm "Jetzt neu starten (nötig für HAT/Display)?" j; then reboot; fi
  echo "  ${Y}Bitte später neu starten: sudo reboot${N}"
fi
