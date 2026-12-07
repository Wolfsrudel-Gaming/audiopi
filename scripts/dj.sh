#!/bin/bash
# =============================================================================
#  Soundpi DJ-Modus – Mixxx mit USB-Controller (z. B. Numark Mixtrack Platinum/FX) am Display starten.
#
#  Läuft als root:   sudo -n /opt/soundpi/scripts/dj.sh <verb>
#
#    status    Zeilen key=value: installed=1|0  version=<x>  running=1|0  session=1|0
#              controller=<USB-Name|->  card=<ALSA-Karte des Controllers|->  midi=<Mixxx-Gerätename|->
#              mapping=<Mapping-Datei|->  music=<Musikordner>  user=<Desktop-Benutzer>
#    start     Mixxx im Vollbild in der Desktop-Sitzung starten (Einstellungen beim ersten Mal anlegen:
#              Audio über den Controller, sonst über das Soundpi-Gerät "music"; Controller-Mapping)
#    stop      Mixxx beenden
#    setup     nur die Einstellungen anlegen/ergänzen (ohne Start)
#
#  Übertragung an Soundpi (Beamer zeigt Titel + echte Pegel): steht auf stdin eine Zeile
#  "broadcast <port> <passwort>", schreibt setup/start das Mixxx-Profil ~/.mixxx/broadcast_profiles/
#  Soundpi.bcp.xml (Icecast 2, 127.0.0.1:<port>/dj/stream, Ogg Vorbis 128 kbit/s, Titel dynamisch).
#  Einschalten muss man die Live-Übertragung in Mixxx selbst (Optionen → Live-Übertragung, Strg+L).
#
#  Die Mixxx-Einstellungen liegen beim Desktop-Benutzer in ~/.mixxx. Vorhandene Dateien werden nicht
#  überschrieben – nur fehlende Einträge ergänzt. Rückgabe: 0 = ok, 1 = nicht möglich, 2 = Aufruf abgelehnt.
# =============================================================================
# shellcheck disable=SC1111
set -euo pipefail

ETC=/etc/soundpi
MUSIC_DIR="${SOUNDPI_MUSIC_DIR:-/srv/soundpi/music}"
USB_SYS="${SOUNDPI_USB_SYS:-/sys/bus/usb/devices}"           # Testbarkeit: Attrappen-Pfade
ASOUND_CARDS="${SOUNDPI_ASOUND_CARDS:-/proc/asound/cards}"
SEQ_CLIENTS="${SOUNDPI_SEQ_CLIENTS:-/proc/asound/seq/clients}"
MIXXX_RES="${SOUNDPI_MIXXX_RES:-/usr/share/mixxx/controllers}"
die() { echo "dj.sh: $*" >&2; exit 2; }

[ $# -ge 1 ] || die "Aufruf: dj.sh status | start | stop | setup"
VERB="$1"

USER_NAME="$(sed -n 's/^TARGET_USER="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "$ETC/install.conf" 2>/dev/null | tail -n 1)"
if [ -z "$USER_NAME" ] || ! id "$USER_NAME" >/dev/null 2>&1; then die "Desktop-Benutzer unbekannt (TARGET_USER in install.conf)"; fi
USER_UID="$(id -u "$USER_NAME")"
USER_HOME="$(getent passwd "$USER_NAME" | cut -d: -f6)"
RUNTIME="${SOUNDPI_RUNTIME_DIR:-/run/user/$USER_UID}"
MIXXX_DIR="${SOUNDPI_MIXXX_DIR:-$USER_HOME/.mixxx}"

session_env() {
  local wl
  wl="$(find "$RUNTIME" -maxdepth 1 -name 'wayland-[0-9]*' ! -name '*.lock' -printf '%f\n' 2>/dev/null | head -n 1 || true)"
  printf '%s\n' "XDG_RUNTIME_DIR=$RUNTIME" "HOME=$USER_HOME" "USER=$USER_NAME" "LOGNAME=$USER_NAME" "DISPLAY=:0"
  [ -n "$wl" ] && printf '%s\n' "WAYLAND_DISPLAY=$wl"
  return 0
}
has_session() { [ -d "$RUNTIME" ] && { ls "$RUNTIME"/wayland-[0-9]* >/dev/null 2>&1 || [ -S /tmp/.X11-unix/X0 ]; }; }
as_user() {
  local -a envv
  mapfile -t envv < <(session_env)
  runuser -u "$USER_NAME" -- env "${envv[@]}" setsid -f "$@" >/dev/null 2>&1 </dev/null
}
mixxx_running() { pgrep -u "$USER_NAME" -x mixxx >/dev/null 2>&1; }
mixxx_version() { mixxx --version 2>/dev/null | sed -n 's/^Mixxx \([0-9.]*\).*/\1/p' | head -n 1; }

# --- Controller erkennen: USB-Gerät eines DJ-Herstellers oder mit DJ-typischem Namen -----------------
# Numark/Denon DJ/Rane (inMusic) 15e4, Pioneer DJ/AlphaTheta 2b73, Hercules 06f8, Native Instruments 17cc,
# Reloop 1bcf? (nein: nur Name), Akai 09e8
DJ_VENDORS="15e4 2b73 06f8 17cc 09e8"
controller_name() {
  local d vid prod manu
  for d in "$USB_SYS"/*; do
    [ -f "$d/idVendor" ] || continue
    vid="$(cat "$d/idVendor" 2>/dev/null || true)"
    prod="$(cat "$d/product" 2>/dev/null || true)"
    manu="$(cat "$d/manufacturer" 2>/dev/null || true)"
    case " $DJ_VENDORS " in *" $vid "*) echo "${prod:-$manu}"; return 0 ;; esac
    case "$prod" in *Mixtrack*|*"DJ Control"*|*DDJ*|*Traktor*|*Reloop*|*"Party Mix"*) echo "$prod"; return 0 ;; esac
  done
  echo "-"
}
# ALSA-Karte, die zum Controller gehört (USB-Audio-Interface des Controllers)
controller_card() {  # controller_card <USB-Name>
  local name="$1" id
  [ "$name" != "-" ] && [ -f "$ASOUND_CARDS" ] || { echo "-"; return 0; }
  # Zeilenform: " 2 [PlatinumFX     ]: USB-Audio - Mixtrack Platinum FX"
  id="$(sed -n "s/^ *[0-9]* \[\([^ ]*\) *\]: .*- *${name//\//\\/}.*/\1/p" "$ASOUND_CARDS" | head -n 1 || true)"
  if [ -z "$id" ]; then id="$(sed -n 's/^ *[0-9]* \[\([^ ]*\) *\]: USB-Audio - .*/\1/p' "$ASOUND_CARDS" | head -n 1 || true)"; fi
  echo "${id:--}"
}
# Gerätename, unter dem Mixxx (PortMidi über ALSA-Sequencer) den Controller führt: "<Client>: <Port>"
midi_name() {  # midi_name <USB-Name>
  local name="$1" client port
  [ "$name" != "-" ] && [ -f "$SEQ_CLIENTS" ] || { echo "-"; return 0; }
  client="$(sed -n "s/^Client *[0-9]* : \"\(${name//\//\\/}[^\"]*\)\".*/\1/p" "$SEQ_CLIENTS" | head -n 1 || true)"
  [ -n "$client" ] || { echo "-"; return 0; }
  port="$(awk -v c="$client" '$0 ~ "^Client" {hit = index($0, "\"" c "\"") > 0} hit && /^  Port/ {match($0, /"[^"]*"/); print substr($0, RSTART+1, RLENGTH-2); exit}' "$SEQ_CLIENTS" || true)"
  [ -n "$port" ] && echo "$client: $port" || echo "$client"
}
# Mitgeliefertes Mapping zum Controller (Name wie in /usr/share/mixxx/controllers)
mapping_file() {  # mapping_file <USB-Name>
  local name="$1" f
  [ "$name" != "-" ] && [ -d "$MIXXX_RES" ] || { echo "-"; return 0; }
  case "$name" in
    *"Mixtrack Platinum FX"*) f="Numark Mixtrack Platinum FX.midi.xml" ;;
    *"Mixtrack Platinum"*) f="Numark Mixtrack Platinum.midi.xml" ;;
    *) f="$(find "$MIXXX_RES" -maxdepth 1 -iname "*${name%% *}*.midi.xml" -printf '%f\n' 2>/dev/null | sort | head -n 1 || true)" ;;
  esac
  [ -n "$f" ] && [ -f "$MIXXX_RES/$f" ] && echo "$f" || echo "-"
}

# --- Einstellungen anlegen (nur fehlende Teile) ------------------------------------------------------
cfg_has() { grep -qsF "$1" "$MIXXX_DIR/mixxx.cfg"; }
cfg_add() {  # cfg_add <Gruppe> <Schlüssel> <Wert> – Eintrag ergänzen, falls Schlüssel in der Gruppe fehlt
  local group="$1" key="$2" value="$3" f="$MIXXX_DIR/mixxx.cfg"
  touch "$f"
  if awk -v g="$group" -v k="$key" '$0==g{s=1;next} /^\[/{s=0} s && $1==k{found=1} END{exit !found}' "$f"; then return 0; fi
  if grep -qxF "$group" "$f"; then
    awk -v g="$group" -v line="$key $value" '{print} $0==g{print line}' "$f" >"$f.new" && mv "$f.new" "$f"
  else
    printf '%s\n%s %s\n' "$group" "$key" "$value" >>"$f"
  fi
}
write_setup() {
  local name card midi map music_out
  name="$(controller_name)"; card="$(controller_card "$name")"; midi="$(midi_name "$name")"; map="$(mapping_file "$name")"
  mkdir -p "$MIXXX_DIR/controllers"
  # Bibliothek: Musikordner von Soundpi, Tonart als Camelot ("Open Key"/Lancelot), kein Neu-Scan beim Start
  cfg_add "[Playlist]" "Directory" "$MUSIC_DIR"
  cfg_add "[Library]" "KeyNotation" "Lancelot"
  cfg_add "[Library]" "RescanOnStartup" "1"
  cfg_add "[Config]" "Locale" "de_DE"
  # Controller: einschalten + mitgeliefertes Mapping zuordnen (Mixxx merkt sich beides unter dem Gerätenamen)
  if [ "$midi" != "-" ]; then
    local san="${midi// /_}"; san="${san//\//_}"
    cfg_add "[Controller]" "$san" "1"
    [ "$map" != "-" ] && cfg_add "[ControllerPreset]" "$san" "$map"
  fi
  # Audio: Master auf den Controller (Kanal 1/2) + Vorhören (3/4), sonst Soundpi-Gerät "music" (nur Master)
  if [ ! -f "$MIXXX_DIR/soundconfig.xml" ]; then
    if [ "$card" != "-" ]; then music_out="hw:$card,0"; else music_out="music"; fi
    {
      echo '<?xml version="1.0" encoding="UTF-8"?>'
      echo "<SoundManagerConfig api=\"ALSA\" samplerate=\"48000\" latency=\"5\" sync_buffers=\"2\" deck_count=\"2\">"
      echo "    <SoundDevice name=\"$music_out\">"
      echo '        <output channel="0" channel_count="2" index="0" type="0"/>'
      [ "$card" != "-" ] && echo '        <output channel="2" channel_count="2" index="0" type="1"/>'
      echo '    </SoundDevice>'
      echo '</SoundManagerConfig>'
    } >"$MIXXX_DIR/soundconfig.xml"
  fi
  write_broadcast
  chown -R "$USER_NAME" "$MIXXX_DIR"
  echo "Einstellungen in $MIXXX_DIR (Audio: ${card:--}, Controller: $midi, Mapping: $map${BC_PORT:+, Übertragung :$BC_PORT})"
}
# Soundpi-Empfänger für die Live-Übertragung (Stichwort + Port + Passwort kommen auf stdin, nie als Argument)
BC_PORT="" BC_PW=""
read_broadcast() {
  local tag
  [ -t 0 ] && return 0
  IFS=' ' read -r -t 2 tag BC_PORT BC_PW || true
  [ "$tag" = "broadcast" ] && [ -n "$BC_PORT" ] && [ -n "$BC_PW" ] || { BC_PORT=""; BC_PW=""; }
  return 0
}
write_broadcast() {
  [ -n "$BC_PORT" ] || return 0
  mkdir -p "$MIXXX_DIR/broadcast_profiles"
  cat >"$MIXXX_DIR/broadcast_profiles/Soundpi.bcp.xml" <<EOF2
<!DOCTYPE broadcastprofile>
<BroadcastProfile>
    <ProfileName>Soundpi</ProfileName>
    <SecureCredentialsStorage>0</SecureCredentialsStorage>
    <Enabled>1</Enabled>
    <Host>127.0.0.1</Host>
    <Port>$BC_PORT</Port>
    <Servertype>Icecast2</Servertype>
    <Login>source</Login>
    <Password>$BC_PW</Password>
    <EnableReconnect>1</EnableReconnect>
    <ReconnectPeriod>5</ReconnectPeriod>
    <LimitReconnects>0</LimitReconnects>
    <MaximumRetries>10</MaximumRetries>
    <NoDelayFirstReconnect>1</NoDelayFirstReconnect>
    <ReconnectFirstDelay>0</ReconnectFirstDelay>
    <Mountpoint>/dj/stream</Mountpoint>
    <StreamName>Soundpi DJ</StreamName>
    <StreamDesc>Mixxx an den Soundpi-Beamer</StreamDesc>
    <StreamGenre>Live Mix</StreamGenre>
    <StreamPublic>0</StreamPublic>
    <StreamWebsite></StreamWebsite>
    <StreamIRC></StreamIRC>
    <StreamAIM></StreamAIM>
    <StreamICQ></StreamICQ>
    <Format>OGG</Format>
    <Bitrate>128</Bitrate>
    <Channels>2</Channels>
    <EnableMetadata>0</EnableMetadata>
    <MetadataCharset></MetadataCharset>
    <CustomArtist></CustomArtist>
    <CustomTitle></CustomTitle>
    <MetadataFormat>\$artist - \$title</MetadataFormat>
    <OggDynamicUpdate>1</OggDynamicUpdate>
</BroadcastProfile>
EOF2
}

case "$VERB" in
  status)
    NAME="$(controller_name)"
    echo "installed=$(command -v mixxx >/dev/null 2>&1 && echo 1 || echo 0)"
    echo "version=$(mixxx_version)"
    echo "running=$(mixxx_running && echo 1 || echo 0)"
    echo "session=$(has_session && echo 1 || echo 0)"
    echo "controller=$NAME"
    echo "card=$(controller_card "$NAME")"
    echo "midi=$(midi_name "$NAME")"
    echo "mapping=$(mapping_file "$NAME")"
    echo "music=$MUSIC_DIR"
    echo "user=$USER_NAME"
    echo "configured=$( [ -f "$MIXXX_DIR/soundconfig.xml" ] && echo 1 || echo 0)"
    echo "broadcast=$( [ -f "$MIXXX_DIR/broadcast_profiles/Soundpi.bcp.xml" ] && echo 1 || echo 0)"
    ;;
  setup)
    command -v mixxx >/dev/null 2>&1 || { echo "Mixxx ist nicht installiert (Baustein DJ-Modus dazuschalten)" >&2; exit 1; }
    read_broadcast
    write_setup
    ;;
  start)
    command -v mixxx >/dev/null 2>&1 || { echo "Mixxx ist nicht installiert (Baustein DJ-Modus dazuschalten)" >&2; exit 1; }
    has_session || { echo "Keine Desktop-Sitzung – Mixxx läuft nur am Display" >&2; exit 1; }
    if mixxx_running; then echo "Mixxx läuft schon"; exit 0; fi
    read_broadcast
    write_setup >/dev/null
    as_user mixxx -f
    echo "Mixxx startet im Vollbild – Beenden bringt die Oberfläche zurück"
    ;;
  stop)
    if mixxx_running; then pkill -u "$USER_NAME" -x mixxx || true; echo "Mixxx beendet"; else echo "Mixxx läuft nicht"; fi
    ;;
  *) die "Unbekanntes Verb '$VERB'" ;;
esac
