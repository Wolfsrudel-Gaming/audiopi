#!/bin/bash
# =============================================================================
#  Soundpi USB-Musik – hängt die Partitionen eines USB-Sticks NUR LESEND ein.
#
#  Aufruf (durch udev über systemd-run, als root; siehe config/99-soundpi-usb.rules):
#    usb-music.sh add <gerät>      z. B. sda1 – einhängen nach <usb.mount_root>/<LABEL oder UUID>,
#                                  dann MPD nur diesen Ordner einlesen lassen und soundpi-core melden
#    usb-music.sh remove <gerät>   aushängen, Ordner entfernen, soundpi-core melden
#
#  Nur lesend (ro) heißt: Der Stick darf jederzeit abgezogen werden – auch wenn mit der Zündung
#  einfach der Strom weg ist –, ohne dass sein Dateisystem Schaden nimmt.
#  Angefasst werden ausschließlich USB-Geräte mit Dateisystem (ID_BUS=usb,
#  ID_FS_USAGE=filesystem), nie die Systemplatte und nichts, was schon eingehängt ist.
#
#  Testen ohne Stick:  SOUNDPI_USB_DRYRUN=1 ID_BUS=usb ID_FS_USAGE=filesystem ID_FS_TYPE=vfat \
#                      ID_FS_LABEL=MUSIK scripts/usb-music.sh add sda1
#  gibt die Befehle nur aus ("+ …"), statt sie auszuführen.
# =============================================================================
set -euo pipefail
export LC_ALL=C.UTF-8   # damit Umlaute im Namen als ein Zeichen zählen

CONFIG="${SOUNDPI_CONFIG:-/etc/soundpi/config.toml}"
CORE_URL="${SOUNDPI_URL:-http://127.0.0.1:8080}"
MUSIC_DIR="${SOUNDPI_MUSIC_DIR:-/srv/soundpi/music}"   # music_directory von MPD
STATE_DIR="${SOUNDPI_USB_STATE:-/run/soundpi-usb}"     # merkt sich: Gerät -> Ordner
DRY="${SOUNDPI_USB_DRYRUN:-0}"
BASE_OPTS="ro,nosuid,nodev,noexec"

say() { echo "usb-music: $*"; }
die() { echo "usb-music: $*" >&2; exit 2; }

run() {  # Befehl ausführen – im Trockenlauf nur ausgeben
  if [ "$DRY" = 1 ]; then
    printf '+ %s\n' "$*"
    return 0
  fi
  "$@"
}

retry() {  # retry <versuche> <pause in s> <befehl …>   (nach dem Booten sind MPD/Core evtl. noch nicht da)
  local n="$1" pause="$2" i
  shift 2
  if [ "$DRY" = 1 ]; then
    run "$@"
    return 0
  fi
  for ((i = 1; i <= n; i++)); do
    "$@" && return 0
    [ "$i" -lt "$n" ] && sleep "$pause"
  done
  return 1
}

# [usb] mount_root aus der Soundpi-Konfiguration (einfacher Parser; fehlt die Datei: Standardwert)
mount_root() {
  local v=""
  if [ -n "${SOUNDPI_USB_ROOT:-}" ]; then
    v="$SOUNDPI_USB_ROOT"
  elif [ -r "$CONFIG" ]; then
    v="$(awk '
      /^[ \t]*\[/ { sec = $0; sub(/#.*/, "", sec); gsub(/[ \t]/, "", sec); next }
      sec == "[usb]" && /^[ \t]*mount_root[ \t]*=/ {
        v = $0; sub(/^[^=]*=[ \t]*/, "", v)
        if (match(v, /^"[^"]*"/) || match(v, /^\047[^\047]*\047/)) { print substr(v, 2, RLENGTH - 2); exit }
      }' "$CONFIG" 2>/dev/null || true)"
  fi
  v="${v%/}"
  case "$v" in
    /*/..|/*/../*|/..|/../*) v="" ;;   # kein Hochklettern
    /?*) ;;
    *) v="" ;;
  esac
  printf '%s' "${v:-/srv/soundpi/music/usb}"
}

# Namen für den Ordner: nur A–Z a–z 0–9 . _ -, höchstens 32 Zeichen (gleich wie soundpi/usb.py)
clean_label() {
  local s="$1"
  s="${s//ä/ae}"; s="${s//ö/oe}"; s="${s//ü/ue}"; s="${s//ß/ss}"
  s="${s//Ä/Ae}"; s="${s//Ö/Oe}"; s="${s//Ü/Ue}"
  s="${s//[^A-Za-z0-9._-]/_}"
  while [[ "$s" == *__* ]]; do s="${s//__/_}"; done
  while [[ "$s" == [._-]* ]]; do s="${s#?}"; done
  s="${s:0:32}"
  while [[ "$s" == *[._-] ]]; do s="${s%?}"; done
  printf '%s' "$s"
}

json_esc() {
  local s="$1"
  s="${s//\\/\\\\}"
  s="${s//\"/\\\"}"
  printf '%s' "$s"
}

declare -A PROP=()
load_props() {  # udev-Eigenschaften des Geräts lesen (ohne eval/source)
  local k v
  if [ "$DRY" = 1 ]; then   # Trockenlauf: Eigenschaften kommen aus der Umgebung
    for k in ID_BUS ID_FS_USAGE ID_FS_TYPE ID_FS_LABEL ID_FS_UUID; do
      PROP[$k]="${!k:-}"
    done
    return 0
  fi
  while IFS='=' read -r k v; do
    case "$k" in
      ID_BUS|ID_FS_USAGE|ID_FS_TYPE|ID_FS_LABEL|ID_FS_UUID) PROP[$k]="$v" ;;
    esac
  done < <(udevadm info --query=property --name="/dev/$DEV" 2>/dev/null || true)
}

# Liegt auf demselben Datenträger das laufende System (Pi startet von USB)?
on_system_disk() {
  local parent mp
  parent="$(lsblk -ndo PKNAME "/dev/$DEV" 2>/dev/null || true)"
  while IFS= read -r mp; do
    case "$mp" in
      /|/boot|/boot/*|/usr|/var|/home|"[SWAP]") return 0 ;;
    esac
  done < <(lsblk -nro MOUNTPOINT "/dev/${parent:-$DEV}" 2>/dev/null || true)
  return 1
}

notify() {  # notify add|remove <label> <pfad> <versuche>
  local body
  body="$(printf '{"action":"%s","label":"%s","path":"%s"}' "$1" "$(json_esc "$2")" "$(json_esc "$3")")"
  retry "$4" 5 curl -fs -m 5 -o /dev/null -H "Content-Type: application/json" --data "$body" \
    "$CORE_URL/api/usb/event" \
    || say "soundpi-core nicht erreichbar – der Stick wird bei dessen nächstem Start erkannt"
}

mpd_update() {  # nur den Ordner des Sticks einlesen, nicht die ganze Sammlung
  local target="$1" rel
  case "$target" in
    "$MUSIC_DIR"/*) rel="${target#"$MUSIC_DIR"/}" ;;
    *) say "$target liegt nicht im Musikordner $MUSIC_DIR – MPD wird nicht aktualisiert"; return 0 ;;
  esac
  if [ "$DRY" != 1 ] && ! command -v mpc >/dev/null; then
    say "mpc fehlt – MPD wird nicht aktualisiert"
    return 0
  fi
  retry 12 5 mpc -q update "$rel" || say "MPD nicht erreichbar – bitte später 'mpc update $rel'"
}

cmd_add() {
  local fstype opts label target n type_arg=()
  load_props
  [ "${PROP[ID_BUS]:-}" = usb ] || { say "$DEV ist kein USB-Gerät – nichts zu tun"; exit 0; }
  [ "${PROP[ID_FS_USAGE]:-}" = filesystem ] || { say "$DEV hat kein Dateisystem – nichts zu tun"; exit 0; }
  fstype="${PROP[ID_FS_TYPE]:-}"
  opts="$BASE_OPTS"
  case "$fstype" in
    vfat)       opts="$opts,utf8" ;;
    exfat|ext2) ;;
    # noload: auch ein "unsauberes" Journal wird nicht nachgespielt -> wirklich kein Schreibzugriff
    ext3|ext4)  opts="$opts,noload" ;;
    # ANNAHME: der Kernel von Raspberry Pi OS bringt den Treiber ntfs3 mit (auf dem Pi prüfen)
    ntfs)       type_arg=(-t ntfs3) ;;
    *) say "$DEV: Dateisystem '${fstype:-unbekannt}' wird nicht unterstützt (FAT32, exFAT, NTFS, ext)"; exit 0 ;;
  esac
  if [ "$DRY" != 1 ]; then
    if on_system_disk; then
      say "$DEV gehört zur Systemplatte – wird nicht angefasst"
      exit 0
    fi
    if findmnt -rn -S "/dev/$DEV" >/dev/null 2>&1; then
      say "$DEV ist schon eingehängt – nichts zu tun"
      exit 0
    fi
  fi

  label="$(clean_label "${PROP[ID_FS_LABEL]:-}")"
  [ -n "$label" ] || label="$(clean_label "${PROP[ID_FS_UUID]:-}")"
  [ -n "$label" ] || label="$(clean_label "$DEV")"
  [ -n "$label" ] || label="USB"
  # Zwei Sticks mit gleichem Namen: MUSIK, MUSIK-2, …
  target="$ROOT/$label"
  n=2
  while [ "$DRY" != 1 ] && mountpoint -q "$target" 2>/dev/null && [ "$n" -le 9 ]; do
    target="$ROOT/$label-$n"
    n=$((n + 1))
  done
  label="${target##*/}"

  run mkdir -p "$target"
  if ! run systemd-mount --collect --fsck=no --automount=no "${type_arg[@]}" -o "$opts" "/dev/$DEV" "$target"; then
    run rmdir "$target" 2>/dev/null || true
    echo "usb-music: $DEV ließ sich nicht einhängen" >&2
    exit 1
  fi
  if [ "$DRY" != 1 ] || [ -n "${SOUNDPI_USB_STATE:-}" ]; then
    mkdir -p "$STATE_DIR"
    printf '%s\n' "$target" > "$STATE_DIR/$DEV"
  fi
  say "$DEV nur lesend eingehängt: $target"
  mpd_update "$target"
  notify add "$label" "$target" 12
}

cmd_remove() {
  local target=""
  if [ -r "$STATE_DIR/$DEV" ]; then
    IFS= read -r target < "$STATE_DIR/$DEV" || true
  fi
  case "$target" in
    "$ROOT"/*/*|"$ROOT"/..|"$ROOT"/.) target="" ;;
    "$ROOT"/?*) ;;
    *) target="" ;;
  esac
  [ -n "$target" ] || { say "$DEV war nicht von Soundpi eingehängt – nichts zu tun"; exit 0; }
  # Meist hat systemd die Einhängung schon beendet, weil das Gerät weg ist
  if [ "$DRY" = 1 ] || mountpoint -q "$target" 2>/dev/null; then
    run systemd-umount "$target" || run umount -l "$target" || true
  fi
  run rmdir "$target" 2>/dev/null || true
  rm -f "$STATE_DIR/$DEV"
  say "$DEV entfernt: $target"
  # Bewusst kein 'mpc update': die Titel bleiben in der Datenbank und sind beim nächsten
  # Einstecken sofort wieder da (sonst müsste MPD jedes Mal alles neu lesen).
  notify remove "${target##*/}" "$target" 2
}

ACTION="${1:-}"
DEV="${2:-}"
DEV="${DEV#/dev/}"
[ $# -eq 2 ] || die "Aufruf: usb-music.sh add|remove <gerät>   (z. B. sda1)"
[[ "$DEV" =~ ^[A-Za-z0-9_-]+$ ]] || die "Ungültiger Gerätename"
ROOT="$(mount_root)"

case "$ACTION" in
  add)    cmd_add ;;
  remove) cmd_remove ;;
  *)      die "Aufruf: usb-music.sh add|remove <gerät>   (z. B. sda1)" ;;
esac
