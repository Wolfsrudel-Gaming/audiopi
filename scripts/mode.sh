#!/bin/bash
# =============================================================================
#  Soundpi Betriebsart-Umschalter – der einzige Weg, auf dem soundpi-core die Installation ändert.
#
#  Läuft als root:   sudo -n /opt/soundpi/scripts/mode.sh <betriebsart> [--dsp|--no-dsp]
#                                                          [--multiroom off|server|client]
#
#  Betriebsart: home | car | case | satellite | full  (siehe soundpi/config.py PROFILES)
#
#  Startet den Installer im Hintergrund als systemd-Einheit "soundpi-mode" mit
#      install.sh --update --profile <betriebsart> …
#  Der übernimmt alles Übrige aus /etc/soundpi/install.conf (kein Neustart, keine Boot-Dateien,
#  keine neuen Paketquellen) und startet die Dienste neu – auch soundpi-core, deshalb kann der
#  Wechsel nicht in dessen Prozess laufen. Fortschritt: journalctl -u soundpi-mode -f
#  Rückgabe: 0 = gestartet, 2 = Aufruf abgelehnt, 3 = läuft schon.
# =============================================================================
set -euo pipefail

ETC=/etc/soundpi
die() { echo "mode.sh: $*" >&2; exit 2; }

[ $# -ge 1 ] || die "Aufruf: mode.sh <home|car|case|satellite|full> [--dsp|--no-dsp] [--multiroom off|server|client]"
MODE="$1"; shift
case "$MODE" in home|car|case|satellite|full) ;; *) die "Unbekannte Betriebsart '$MODE'" ;; esac

ARGS=(--update --profile "$MODE")
while [ $# -gt 0 ]; do
  case "$1" in
    --dsp|--no-dsp) ARGS+=("$1") ;;
    --multiroom)
      case "${2:-}" in off|server|client) ARGS+=(--multiroom "$2"); shift ;; *) die "Multiroom: off, server oder client" ;; esac ;;
    *) die "Unbekannte Option '$1'" ;;
  esac
  shift
done

[ -f "$ETC/install.conf" ] || die "Soundpi ist noch nicht installiert ($ETC/install.conf fehlt)"
REPO_DIR="$(sed -n 's/^REPO_DIR="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "$ETC/install.conf" | tail -n 1)"
[ -n "$REPO_DIR" ] && [ -x "$REPO_DIR/install.sh" ] || die "Installer nicht gefunden (REPO_DIR in install.conf)"

if systemctl is-active -q soundpi-mode.service 2>/dev/null; then
  echo "mode.sh: Ein Wechsel läuft bereits" >&2; exit 3
fi
systemctl reset-failed soundpi-mode.service 2>/dev/null || true
# --collect: Einheit nach dem Ende wieder entfernen; Ausgabe landet im Journal (journalctl -u soundpi-mode)
systemd-run --unit soundpi-mode --collect --quiet \
  --description "Soundpi: Betriebsart wechseln ($MODE)" \
  --property=KillMode=process \
  "$REPO_DIR/install.sh" "${ARGS[@]}"
echo "Betriebsart wird gewechselt: $MODE – Dienste starten gleich neu"
