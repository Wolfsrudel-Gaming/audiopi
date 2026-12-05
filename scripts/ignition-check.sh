#!/bin/sh
# Soundpi Auto – Haken für /usr/lib/systemd/system-shutdown/
#
# EXPERIMENTELL, auf Hardware UNGETESTET. Nur einbauen, wenn der unten beschriebene Fall wirklich
# auftritt.
#
# Wozu: Die Stromversorgung hält sich über zwei Relais selbst (siehe docs/auto). Wird die Zündung
# genau in den Sekunden des Herunterfahrens wieder eingeschaltet, bliebe der Pi angehalten, aber
# über das Zündungsrelais weiter versorgt – er startet dann nicht von selbst neu.
# systemd ruft alle Programme in /usr/lib/systemd/system-shutdown/ unmittelbar vor dem Ausschalten
# auf ($1 = halt | poweroff | reboot | kexec). Dieses Skript liest dann den Zündungs-Pin und startet
# neu statt auszuschalten, wenn die Zündung inzwischen wieder an ist.
#
# Jeder Fehler (Datei fehlt, pinctrl fehlt, Ausgabe unverständlich) -> nichts tun = normales
# Ausschalten.
#
# NEBENWIRKUNG: Das Skript weiß nicht, WER ausschaltet. Auch "Ausschalten" am Display bei
# eingeschalteter Zündung endet mit diesem Haken in einem Neustart.
#
# Einstellungen in /etc/soundpi/car-ignition.env (schreibt der Installer aus [car]):
#   IGNITION_PIN=27
#   IGNITION_ACTIVE_LOW=1
#
# ANNAHMEN (auf dem Pi prüfen):
# - "pinctrl get <pin>" (Raspberry Pi OS, Paket raspi-utils) gibt eine Zeile wie
#   "27: ip    pu | lo // GPIO27 = input" aus; ausgewertet wird nur "| hi" bzw. "| lo".
# - "reboot -ff" funktioniert in dieser späten Phase (dann gibt es kein systemd mehr als PID 1;
#   -ff ruft den Neustart direkt beim Kernel auf, die Dateisysteme sind zu diesem Zeitpunkt
#   bereits ausgehängt oder nur lesbar).

[ "${1:-}" = "poweroff" ] || exit 0

# In dieser späten Phase ist PATH womöglich leer oder knapp
PATH="${PATH:+$PATH:}/usr/sbin:/usr/bin:/sbin:/bin"

ENV_FILE="${SOUNDPI_IGNITION_ENV:-/etc/soundpi/car-ignition.env}"
[ -r "$ENV_FILE" ] || exit 0

# Die Datei wird gelesen, nicht ausgeführt
PIN=$(sed -n 's/^IGNITION_PIN=\([0-9][0-9]*\)[[:space:]]*$/\1/p' "$ENV_FILE" | head -n 1)
ACTIVE_LOW=$(sed -n 's/^IGNITION_ACTIVE_LOW=\([01]\)[[:space:]]*$/\1/p' "$ENV_FILE" | head -n 1)
[ -n "$PIN" ] || exit 0
[ -n "$ACTIVE_LOW" ] || ACTIVE_LOW=1

command -v pinctrl >/dev/null 2>&1 || exit 0

# Den internen Widerstand auf den Ruhepegel ("Zündung aus") legen, wie es soundpi-car tut. Der Dienst
# ist jetzt schon beendet; lief er in diesem Betrieb gar nicht (z. B. python3-lgpio fehlt), hat
# GPIO 9-27 noch den Pull-down vom Einschalten. Ein aktiv-LOW-Eingang ohne externen Pull-up läse
# dann dauerhaft "Zündung an" - und jedes Ausschalten würde zum Neustart.
# ANNAHME: "pinctrl set <pin> pu|pd" ändert nur den Widerstand, nicht die Funktion des Pins.
if [ "$ACTIVE_LOW" = "1" ]; then IDLE_PULL=pu; else IDLE_PULL=pd; fi
pinctrl set "$PIN" "$IDLE_PULL" >/dev/null 2>&1 || true
sleep 0.05 2>/dev/null || true

# 0 = Zündung an, 1 = aus, 2 = nicht lesbar
ignition_on() {
    out=$(pinctrl get "$PIN" 2>/dev/null) || return 2
    case "$out" in
        *"| hi"*) level=1 ;;
        *"| lo"*) level=0 ;;
        *) return 2 ;;
    esac
    if [ "$ACTIVE_LOW" = "1" ]; then
        [ "$level" = "0" ]
    else
        [ "$level" = "1" ]
    fi
}

# Dreimal im Abstand lesen: nur wenn die Zündung jedes Mal an ist, neu starten
for _ in 1 2 3; do
    ignition_on || exit 0
    sleep 0.2 2>/dev/null || sleep 1
done

msg="soundpi: Zuendung ist wieder an - Neustart statt Ausschalten"
KMSG="${SOUNDPI_KMSG:-/dev/kmsg}"
if [ -w "$KMSG" ]; then echo "$msg" >"$KMSG"; else echo "$msg" >&2; fi
reboot -ff
exit 0
