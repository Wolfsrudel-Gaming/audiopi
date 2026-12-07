#!/usr/bin/env bash
# Musik samt Sidecars (<Titel>.soundpi.json, <Titel>.stems/, <Titel>.lrc) vom PC auf den Pi kopieren.
#   ./sync.sh ~/Musik                      # nach soundpi.local:/srv/soundpi/music
#   ./sync.sh ~/Musik pi@soundpi.local      # anderer Benutzer/Host
#   ./sync.sh --dry ~/Musik                # nur zeigen, was kopiert würde
#   ./sync.sh --sidecars ~/Musik           # nur Analyse-Dateien (schnell, wenn die Musik schon drüben ist)
# Windows: im WSL-Terminal ausführen oder stattdessen den Ordner einfach auf das Netzlaufwerk
# \\soundpi\musik kopieren – der Pi liest die Sidecars direkt neben den Musikdateien.
set -euo pipefail

DRY=""; ONLY_SIDECARS=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dry|-n) DRY="--dry-run"; shift ;;
    --sidecars) ONLY_SIDECARS=1; shift ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) break ;;
  esac
done
SRC="${1:?Musikordner angeben, z. B. ~/Musik}"
TARGET="${2:-soundpi.local}"
case "$TARGET" in *:*) ;; *) TARGET="$TARGET:/srv/soundpi/music/" ;; esac
[ -d "$SRC" ] || { echo "Ordner nicht gefunden: $SRC" >&2; exit 1; }
command -v rsync >/dev/null || { echo "rsync fehlt (Linux: apt install rsync, macOS: vorhanden, Windows: WSL)" >&2; exit 1; }

FILTER=()
if [ "$ONLY_SIDECARS" = 1 ]; then
  FILTER=(--include='*/' --include='*.soundpi.json' --include='*.lrc' --include='*.stems/**' --exclude='*')
fi
# shellcheck disable=SC2086
rsync -rltv --progress --omit-dir-times --no-perms --no-owner --no-group $DRY "${FILTER[@]}" "${SRC%/}/" "$TARGET"
echo "fertig – der Pi übernimmt neue Sidecars beim nächsten Titelwechsel (MPD: Datenbank aktualisiert sich selbst)."
