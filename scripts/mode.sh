#!/bin/bash
# =============================================================================
#  Soundpi Betriebsart- und Baustein-Umschalter – der einzige Weg, auf dem soundpi-core die
#  Installation ändert (Schalter am Display unter System → Betriebsart).
#
#  Läuft als root:   sudo -n /opt/soundpi/scripts/mode.sh [<betriebsart>] [Optionen]
#
#  Betriebsart: home | car | case | satellite | full  (siehe soundpi/config.py PROFILES);
#               weggelassen = bleibt, wie sie ist (nur Bausteine ändern)
#  Optionen:    --dsp | --no-dsp                 Klangprozessor
#               --multiroom off|server|client    Snapcast-Rolle
#               --voice | --no-voice             Sprachsteuerung
#               --streaming | --no-streaming     Music Assistant
#               --ma-docker                      Music Assistant über Docker statt eigener Python-Umgebung
#               --tidal | --no-tidal             Tidal Connect
#               --bluetooth | --no-bluetooth     Bluetooth (Empfang, Ausgang, Freisprechen)
#               --dj | --no-dj                   DJ-Modus (Mixxx + USB-Controller)
#               --full                           Vollpaket nachrüsten: alle Bausteine installieren
#
#  Startet den Installer im Hintergrund als systemd-Einheit "soundpi-mode" mit
#      install.sh --update [--profile <betriebsart>] …
#  Der übernimmt alles Übrige aus /etc/soundpi/install.conf (kein Neustart, keine Boot-Dateien,
#  keine neuen Paketquellen), lädt fehlende Bausteine nach und startet die Dienste neu – auch
#  soundpi-core, deshalb kann der Wechsel nicht in dessen Prozess laufen.
#  Fortschritt: journalctl -u soundpi-mode -f  bzw. /var/log/soundpi-install.log
#  Rückgabe: 0 = gestartet, 2 = Aufruf abgelehnt, 3 = läuft schon.
# =============================================================================
set -euo pipefail

ETC=/etc/soundpi
die() { echo "mode.sh: $*" >&2; exit 2; }
usage="Aufruf: mode.sh [home|car|case|satellite|full|screen] [--dsp|--no-dsp] [--multiroom off|server|client] [--voice|--no-voice] [--streaming|--no-streaming] [--tidal|--no-tidal] [--bluetooth|--no-bluetooth] [--dj|--no-dj] [--full] [--ma-docker]"

[ $# -ge 1 ] || die "$usage"
MODE=""
case "$1" in
  home|car|case|satellite|full|screen) MODE="$1"; shift ;;
  --*) ;;
  *) die "Unbekannte Betriebsart '$1'" ;;
esac

ARGS=(--update)
[ -n "$MODE" ] && ARGS+=(--profile "$MODE")
while [ $# -gt 0 ]; do
  case "$1" in
    --dsp|--no-dsp|--voice|--no-voice|--streaming|--no-streaming|--tidal|--no-tidal|--bluetooth|--no-bluetooth|--dj|--no-dj|--full|--ma-docker)
      ARGS+=("$1") ;;
    --multiroom)
      case "${2:-}" in off|server|client) ARGS+=(--multiroom "$2"); shift ;; *) die "Multiroom: off, server oder client" ;; esac ;;
    *) die "Unbekannte Option '$1'" ;;
  esac
  shift
done
[ ${#ARGS[@]} -gt 1 ] || die "$usage"

[ -f "$ETC/install.conf" ] || die "Soundpi ist noch nicht installiert ($ETC/install.conf fehlt)"
REPO_DIR="$(sed -n 's/^REPO_DIR="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "$ETC/install.conf" | tail -n 1)"
[ -n "$REPO_DIR" ] && [ -x "$REPO_DIR/install.sh" ] || die "Installer nicht gefunden (REPO_DIR in install.conf)"

if systemctl is-active -q soundpi-mode.service 2>/dev/null; then
  echo "mode.sh: Ein Wechsel läuft bereits" >&2; exit 3
fi
systemctl reset-failed soundpi-mode.service 2>/dev/null || true
# --collect: Einheit nach dem Ende wieder entfernen; Ausgabe landet im Journal (journalctl -u soundpi-mode)
systemd-run --unit soundpi-mode --collect --quiet \
  --description "Soundpi: Installation ändern (${MODE:-Bausteine})" \
  --property=KillMode=process \
  "$REPO_DIR/install.sh" "${ARGS[@]}"
echo "Installation wird geändert (${ARGS[*]}) – Dienste starten gleich neu"
