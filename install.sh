#!/bin/bash
# =============================================================================
#  Soundpi – Installer für Raspberry Pi 4 + WM8960 Audio HAT + 7" Touch-Display
#
#  Aufruf (im Projektordner, als normaler Benutzer mit sudo):
#      sudo ./install.sh              # fragt vor jeder Systemänderung nach
#      sudo ./install.sh --yes        # alles ohne Rückfrage
#
#  Optionen:
#      -y, --yes          alle Fragen mit "ja" beantworten
#      --no-voice         ohne Sprachsteuerung (kein Vosk/Piper/openWakeWord)
#      --no-kiosk         keine Vollbild-Oberfläche beim Booten
#      --no-boot-config   /boot/firmware/config.txt nicht anfassen
#      --no-streaming     ohne Music Assistant (Spotify/Tidal/YouTube Music am Display)
#      --no-tidal         ohne Tidal Connect (inoffiziell)
#      --no-bluetooth     ohne Bluetooth-Empfang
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

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP=/opt/soundpi
ETC=/etc/soundpi
DATA=/var/lib/soundpi
MUSIC=/srv/soundpi/music
LOG=/var/log/soundpi-install.log

VOSK_URL="https://alphacephei.com/vosk/models/vosk-model-small-de-0.15.zip"
PIPER_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/de/de_DE/thorsten/medium"
PIPER_VOICE="de_DE-thorsten-medium"

YES=0; VOICE=1; KIOSK=1; BOOTCFG=1; STREAMING=1; TIDAL=1; BT=1; TARGET_USER="${SUDO_USER:-}"
UPDATE=0; AUTO_UPDATE=1
TIDAL_REPO="https://github.com/GioF71/tidal-connect.git"
TIDAL_COMMIT="05ea5d780df4496f1f071278cf967cff44a4cc9e"   # geprüfter Stand (2026-03-31)
REBOOT_NEEDED=0
declare -a RESULTS=()

# --- Ausgabe ------------------------------------------------------------------
if [ -t 1 ]; then B=$'\e[1m'; G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; C=$'\e[36m'; N=$'\e[0m'
else B=""; G=""; Y=""; R=""; C=""; N=""; fi
step() { echo; echo "${B}${C}==> $*${N}"; }
info() { echo "    $*"; }
ok()   { echo "    ${G}✓${N} $*"; RESULTS+=("${G}✓${N} $*"); }
warn() { echo "    ${Y}!${N} $*"; RESULTS+=("${Y}!${N} $*"); }
fail() { echo "${R}✗ $*${N}" >&2; exit 1; }

confirm() {  # confirm "Frage" [j|n]
  local q="$1" def="${2:-j}" ans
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
    --no-voice) VOICE=0 ;;
    --no-kiosk) KIOSK=0 ;;
    --no-boot-config) BOOTCFG=0 ;;
    --no-streaming) STREAMING=0 ;;
    --no-tidal) TIDAL=0 ;;
    --no-bluetooth) BT=0 ;;
    --no-auto-update) AUTO_UPDATE=0 ;;
    --update) UPDATE=1; YES=1; BOOTCFG=0 ;;
    --user) TARGET_USER="$2"; shift ;;
    -h|--help) sed -n '2,29p' "$0"; exit 0 ;;
    *) fail "Unbekannte Option: $1 (siehe --help)" ;;
  esac
  shift
done

[ "$(id -u)" = 0 ] || fail "Bitte mit sudo starten:  sudo ./install.sh"
FIRST_INSTALL=1
if [ -f "$ETC/install.conf" ]; then
  FIRST_INSTALL=0
  if [ "$UPDATE" = 1 ]; then
    # Auswahl der Erstinstallation übernehmen (z. B. Tidal Connect ja/nein)
    # shellcheck source=/dev/null
    . "$ETC/install.conf"
  fi
fi
[ "$UPDATE" = 1 ] && [ "$FIRST_INSTALL" = 1 ] && fail "--update geht erst nach einer normalen Installation (sudo ./install.sh)"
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
curl -fsS -m 10 -o /dev/null https://deb.debian.org/ || fail "Keine Internetverbindung."
if [ -d /boot/firmware ]; then BOOT=/boot/firmware; else BOOT=/boot; fi

cat <<EOF

    ${B}Geplante Änderungen:${N}
      • Pakete: mpd, shairport-sync, raspotify, alsa-utils, python3-venv$( [ $KIOSK = 1 ] && echo ", chromium")
      • $( [ $BOOTCFG = 1 ] && echo "$BOOT/config.txt: WM8960-Overlay aktivieren (mit Rückfrage)" || echo "config.txt bleibt unverändert")
      • /etc/asound.conf, /etc/mpd.conf, /etc/shairport-sync.conf, /etc/raspotify/conf (mit .bak)
      • Programm nach $APP, Einstellungen in $ETC, Musik in $MUSIC
      • Dienste: soundpi-core$( [ $VOICE = 1 ] && echo ", soundpi-voice (offline Sprachsteuerung, ~150 MB Modelle)")
      • $( [ $KIOSK = 1 ] && echo "Vollbild-Oberfläche + automatische Anmeldung am Desktop" || echo "kein Kiosk-Modus")
      • $( [ $STREAMING = 1 ] && echo "Music Assistant (Docker) für Spotify, Tidal, YouTube Music + Player Squeezelite" || echo "kein Music Assistant")
      • $( [ $TIDAL = 1 ] && echo "Tidal Connect (inoffiziell, Docker, mit Rückfrage)" || echo "kein Tidal Connect")
      • $( [ $BT = 1 ] && echo "Bluetooth-Empfang (bluez-alsa), Kopplung über das Display" || echo "kein Bluetooth")

EOF
confirm "Installation starten?" j || { echo "Abgebrochen."; exit 0; }

# --- 1. Pakete --------------------------------------------------------------------
step "Pakete installieren"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
PKGS=(mpd mpc shairport-sync avahi-daemon alsa-utils python3-venv python3-dev curl ca-certificates
      unzip dbus rsync git)
[ "$STREAMING" = 1 ] && PKGS+=(squeezelite)
[ "$BT" = 1 ] && PKGS+=(bluez bluez-alsa-utils)
if [ "$STREAMING" = 1 ] || [ "$TIDAL" = 1 ]; then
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
install -d -o soundpi -g soundpi -m 0755 "$DATA"
install -d -m 0755 "$ETC" "$APP" /srv/soundpi
install -d -o "$TARGET_USER" -g audio -m 2775 "$MUSIC"
if [ ! -e "$TARGET_HOME/Musik" ]; then
  ln -s "$MUSIC" "$TARGET_HOME/Musik"
  chown -h "$TARGET_USER:" "$TARGET_HOME/Musik"
fi
ok "Benutzer 'soundpi', Musikordner $MUSIC (Verknüpfung ~/Musik)"

# --- 4. Programm + Python-Umgebung --------------------------------------------------------
step "Soundpi-Programm installieren"
rsync -a --delete "$REPO_DIR/soundpi/" "$APP/soundpi/" --exclude __pycache__
rsync -a --delete "$REPO_DIR/ui/" "$APP/ui/"
rsync -a --delete "$REPO_DIR/scripts/" "$APP/scripts/"
chmod 0755 "$APP"/scripts/*.sh
[ -x "$APP/venv/bin/python" ] || python3 -m venv "$APP/venv"
PIP="$APP/venv/bin/pip"
"$PIP" install -q --upgrade pip
"$PIP" install -q aiohttp python-mpd2 dbus-fast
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
if [ ! -f "$ETC/config.toml" ]; then
  install -m 0644 "$REPO_DIR/config/soundpi.toml" "$ETC/config.toml"
  ok "Einstellungen: $ETC/config.toml"
else
  ok "Einstellungen behalten: $ETC/config.toml (Vorlage: $REPO_DIR/config/soundpi.toml)"
fi
if [ "$VOICE" = 0 ]; then
  # nur im Abschnitt [voice] "enabled = false" setzen
  awk '/^\[/{s=($0=="[voice]")} s && /^enabled *=/{$0="enabled = false"} {print}' \
    "$ETC/config.toml" >"$ETC/config.toml.new" && mv "$ETC/config.toml.new" "$ETC/config.toml"
elif [ "$WAKE_ENGINE_OK" = vosk ]; then
  sed -i 's/^wake_engine = .*/wake_engine = "vosk"/' "$ETC/config.toml"
fi

put "$REPO_DIR/config/asound.conf" /etc/asound.conf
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

# --- 6. Dienste ------------------------------------------------------------------------
step "Dienste einrichten"
for unit in soundpi-core.service soundpi-voice.service soundpi-squeezelite.service \
            soundpi-music-assistant.service soundpi-tidal-connect.service; do
  put "$REPO_DIR/systemd/$unit" "/etc/systemd/system/$unit"
done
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
ExecStart=$APP/scripts/mixer-setup.sh
ExecStartPost=/usr/bin/touch $DATA/.mixer-done

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable -q mpd shairport-sync soundpi-core soundpi-mixer
dpkg -s raspotify >/dev/null 2>&1 && systemctl enable -q raspotify
if [ "$VOICE" = 1 ]; then systemctl enable -q soundpi-voice; else systemctl disable -q soundpi-voice 2>/dev/null || true; fi
if [ "$BT" = 1 ]; then
  systemctl enable -q bluetooth bluealsa bluealsa-aplay
  systemctl restart bluetooth bluealsa bluealsa-aplay || warn "Bluetooth-Dienste starten nach dem Neustart"
  ok "Bluetooth-Empfang eingerichtet (Koppeln: System → Bluetooth → Handy koppeln)"
fi

if aplay -l 2>/dev/null | grep -qi wm8960; then
  "$APP/scripts/mixer-setup.sh" && touch "$DATA/.mixer-done"
  for s in mpd shairport-sync raspotify soundpi-core soundpi-voice; do
    systemctl is-enabled -q "$s" 2>/dev/null && systemctl restart "$s" || true
  done
  ok "Dienste gestartet"
else
  warn "WM8960 noch nicht aktiv – Dienste starten nach dem Neustart"
  REBOOT_NEEDED=1
  systemctl restart soundpi-core || true
fi

# --- 6b. Streaming: Music Assistant + Tidal Connect -------------------------------------------
if { [ "$STREAMING" = 1 ] || [ "$TIDAL" = 1 ]; } && ! command -v docker >/dev/null; then
  warn "Docker fehlt (sudo apt install docker.io docker-cli) – Music Assistant und Tidal Connect übersprungen"
  STREAMING=0; TIDAL=0
fi
if [ "$STREAMING" = 1 ]; then
  step "Music Assistant (Spotify, Tidal, YouTube Music)"
  # Der Debian-Squeezelite-Dienst würde als zweiter Player "$(hostname)" auftauchen
  systemctl disable --now squeezelite >/dev/null 2>&1 || true
  install -d -m 0755 "$DATA/music-assistant"
  info "Lade Music Assistant (~600 MB, dauert beim ersten Mal einige Minuten) …"
  docker pull -q ghcr.io/music-assistant/server:stable >/dev/null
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
    install -m 0644 "$REPO_DIR/config/asound.conf" "$APP/tidal-connect/userconfig/asound.conf"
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
Exec=$APP/scripts/kiosk.sh
X-GNOME-Autostart-enabled=true
EOF
  chown "$TARGET_USER:" "$AUTOSTART/soundpi-kiosk.desktop"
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

  Sofort-Updates (optional): im GitHub-Repo unter Settings → Secrets and variables → Actions
  das Secret SOUNDPI_NTFY_TOPIC = $UPDATE_TOPIC anlegen.
EOF
if [ "$REBOOT_NEEDED" = 1 ] && [ "$UPDATE" = 1 ]; then
  info "Neustart nötig – wird beim Update nicht automatisch ausgelöst"
elif [ "$REBOOT_NEEDED" = 1 ]; then
  echo
  if confirm "Jetzt neu starten (nötig für HAT/Display)?" j; then reboot; fi
  echo "  ${Y}Bitte später neu starten: sudo reboot${N}"
fi
