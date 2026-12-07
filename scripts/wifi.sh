#!/bin/bash
# =============================================================================
#  Soundpi WLAN-Helfer – der einzige Weg, auf dem soundpi-core WLAN-Einstellungen ändert.
#
#  Läuft als root:   sudo -n /opt/soundpi/scripts/wifi.sh <verb> ...
#  Es gibt nur diese Verben; nichts wird ungeprüft an nmcli durchgereicht:
#
#    status                           Verbindungszustand (zur Fehlersuche)
#    saved                            gespeicherte WLANs, je Zeile  UUID:AKTIV:GETAKTET:NAME:SSID
#    scan                             Netze suchen, je Zeile        AKTIV:SIGNAL:SICHERHEIT:SSID
#    connect <ssid> [metered|normal] [hidden]
#                                     verbinden; das Passwort (falls nötig) kommt als erste
#                                     Zeile über die Standardeingabe – nie als Argument.
#                                     "hidden" = Netz sendet seinen Namen nicht
#    forget <profilname>              gespeichertes WLAN löschen
#    metered <profilname> yes|no      WLAN als getaktet markieren (Handy-Hotspot)
#    hotspot on <ssid> [<passwort>]   eigenes WLAN (Access Point) aufspannen, Profil "soundpi-hotspot",
#                                     Pi-Adresse 10.42.0.1; Passwort möglichst über die Standard-
#                                     eingabe (sudo schreibt Argumente ins Journal), sonst 3. Argument
#    hotspot off                      eigenes WLAN beenden, wieder mit bekannten Netzen verbinden
#
#  Ausgaben im "terse"-Format von nmcli: Felder mit ":" getrennt, ":" und "\" in Werten
#  sind mit "\" maskiert. Es werden ausschließlich WLAN-Profile angefasst (kein Ethernet).
#  Rückgabe: 0 = ok, 1 = nmcli meldet einen Fehler, 2 = Aufruf abgelehnt, 3 = Zeitüberschreitung.
# =============================================================================
set -euo pipefail

# Englische Meldungen (soundpi-core übersetzt sie), aber UTF-8 für Netznamen mit Umlauten.
export LC_ALL=C.UTF-8
# Nur für Tests. Über sudo kommt die Variable nicht an (env_reset ist die Vorgabe von sudo).
NMCLI="${SOUNDPI_NMCLI:-nmcli}"

PRIO_HOME=20        # Heim-WLAN gewinnt, wenn beide sichtbar sind (Einfahrt -> Updates)
PRIO_METERED=10     # Handy-Hotspot
CONNECT_WAIT=45     # Sekunden, die nmcli auf die Verbindung wartet
HOTSPOT=soundpi-hotspot   # Profilname des eigenen WLANs (fest; taucht nie unter "saved" auf)
HOTSPOT_IP=10.42.0.1      # Adresse des Pi im eigenen WLAN (Vorgabe von NetworkManager "shared")

die() { echo "wifi.sh: $*" >&2; exit 2; }
usage() { die "Aufruf: wifi.sh status | saved | scan | connect <ssid> [metered|normal] [hidden] | forget <name> | metered <name> yes|no | hotspot on <ssid> [<passwort>] | hotspot off"; }

nm() { "$NMCLI" "$@"; }

# Maskierung von nmcli -t zurücknehmen ("\:" -> ":", "\\" -> "\")
unescape() {
  local s="$1"
  s="${s//\\:/:}"
  s="${s//\\\\/\\}"
  printf '%s' "$s"
}

# Freitext (Netzname, Profilname, Passwort) prüfen: nicht leer, keine Steuerzeichen, Länge in Bytes
check_text() {  # check_text <bezeichnung> <wert> <min-bytes> <max-bytes>
  local what="$1" value="$2" min="$3" max="$4" bytes
  [ -n "$value" ] || die "$what fehlt"
  case "$value" in *[[:cntrl:]]*) die "$what enthält unerlaubte Zeichen" ;; esac
  bytes="$(LC_ALL=C; printf '%s' "${#value}")"   # Länge in Bytes (Umlaute zählen doppelt)
  if [ "$bytes" -lt "$min" ] || [ "$bytes" -gt "$max" ]; then
    die "$what muss $min bis $max Zeichen haben"
  fi
}

# Alle WLAN-Profile, je Zeile "UUID:GERÄT:NAME" (NAME noch maskiert, GERÄT leer = nicht aktiv).
# Das eigene Hotspot-Profil zählt nicht dazu – es ist kein Netz, mit dem man sich verbindet.
wifi_profiles() {
  local line uuid rest type
  while IFS= read -r line; do
    uuid="${line%%:*}"; rest="${line#*:}"
    type="${rest%%:*}"; rest="${rest#*:}"
    [ "${rest#*:}" != "$HOTSPOT" ] || continue
    case "$type" in
      802-11-wireless|wifi) printf '%s:%s\n' "$uuid" "$rest" ;;
    esac
  done < <(nm -t -f UUID,TYPE,DEVICE,NAME connection show)
}

# Name des WLAN-Geräts (meist wlan0)
wifi_ifname() {
  local line dev type
  while IFS= read -r line; do
    dev="${line%%:*}"; type="${line#*:}"
    [ "$type" = wifi ] && { printf '%s' "$dev"; return 0; }
  done < <(nm -t -f DEVICE,TYPE device status)
  printf 'wlan0'
}

# UUIDs der WLAN-Profile mit genau diesem Namen
uuids_by_name() {
  local want="$1" line uuid rest
  while IFS= read -r line; do
    uuid="${line%%:*}"; rest="${line#*:}"
    [ "$(unescape "${rest#*:}")" = "$want" ] && printf '%s\n' "$uuid"
  done < <(wifi_profiles)
  return 0
}

cmd_status() {
  printf 'connectivity:%s\n' "$(nm -t -f CONNECTIVITY general status)"
  nm -t -f DEVICE,TYPE,STATE,CONNECTION device status
}

cmd_saved() {
  local line uuid rest dev name active metered ssid
  while IFS= read -r line; do
    uuid="${line%%:*}"; rest="${line#*:}"
    dev="${rest%%:*}"; name="${rest#*:}"
    active=no; [ -n "$dev" ] && active=yes
    metered="$(nm -g connection.metered connection show uuid "$uuid" 2>/dev/null || true)"
    ssid="$(nm -g 802-11-wireless.ssid connection show uuid "$uuid" 2>/dev/null || true)"
    printf '%s:%s:%s:%s:%s\n' "$uuid" "$active" "${metered:-unknown}" "$name" "$ssid"
  done < <(wifi_profiles)
}

cmd_scan() {
  # Neue Suche anstoßen und abwarten; lehnt das WLAN-Gerät die Suche gerade ab, die letzte Liste
  nm -t -f ACTIVE,SIGNAL,SECURITY,SSID device wifi list --rescan yes 2>/dev/null \
    || nm -t -f ACTIVE,SIGNAL,SECURITY,SSID device wifi list --rescan no
}

# UUIDs der WLAN-Profile für diesen Netznamen (SSID), das gerade aktive zuerst
uuids_by_ssid() {
  local want="$1" line uuid rest active="" idle=""
  while IFS= read -r line; do
    uuid="${line%%:*}"; rest="${line#*:}"
    [ "$(unescape "$(nm -g 802-11-wireless.ssid connection show uuid "$uuid" 2>/dev/null || true)")" = "$want" ] \
      || continue
    if [ -n "${rest%%:*}" ]; then active+="$uuid"$'\n'; else idle+="$uuid"$'\n'; fi
  done < <(wifi_profiles)
  printf '%s%s' "$active" "$idle"
}

cmd_connect() {
  local ssid="$1" mode="" hidden=() pw="" before old rc=0 out="" uuid="" u opt
  shift
  check_text "Der Netzname" "$ssid" 1 32
  for opt in "$@"; do
    case "$opt" in
      "") ;;
      metered|normal) [ -z "$mode" ] || die "metered/normal nur einmal angeben"; mode="$opt" ;;
      hidden) hidden=(hidden yes) ;;
      *) die "Unbekannte Option '$opt' (erlaubt: metered, normal, hidden)" ;;
    esac
  done
  IFS= read -r pw || true   # erste Zeile der Standardeingabe; ohne Eingabe bleibt es leer
  # WPA: 8 bis 63 Zeichen (oder 64 Hex-Ziffern). Leer = offenes Netz oder gespeichertes Profil.
  [ -z "$pw" ] || check_text "Das Passwort" "$pw" 8 64

  before="$(wifi_profiles | cut -d: -f1)"
  old="$(uuids_by_ssid "$ssid")"   # schon gespeicherte Profile für dieses Netz
  if [ -z "$pw" ] && [ -n "$old" ]; then
    # Gespeichertes Netz ohne neues Passwort: einfach das Profil aktivieren
    uuid="${old%%$'\n'*}"
    out="$(timeout "$((CONNECT_WAIT + 15))" "$NMCLI" --wait "$CONNECT_WAIT" \
             connection up uuid "$uuid" </dev/null 2>&1)" || rc=$?
  elif [ -n "$pw" ]; then
    # Passwort als Argument an nmcli: `nmcli --ask` liest nur von einem Terminal, nicht aus einer
    # Pipe – das war der Grund, warum Verbinden vom Display nicht klappte. Für die Dauer des
    # Aufrufs steht das Passwort damit in der Prozessliste (ps); auf dem Pi gibt es nur den einen
    # Benutzer, und in das sudo-Journal gelangt es nicht (dort stehen nur die Argumente von wifi.sh).
    out="$(timeout "$((CONNECT_WAIT + 15))" "$NMCLI" --wait "$CONNECT_WAIT" \
             device wifi connect "$ssid" password "$pw" "${hidden[@]}" </dev/null 2>&1)" || rc=$?
    out="${out//"$pw"/***}"
  else
    out="$(timeout "$((CONNECT_WAIT + 15))" "$NMCLI" --wait "$CONNECT_WAIT" \
             device wifi connect "$ssid" "${hidden[@]}" </dev/null 2>&1)" || rc=$?
  fi

  if [ "$rc" != 0 ]; then
    # Ein dabei neu angelegtes, unbrauchbares Profil (falsches Passwort) wieder entfernen;
    # ältere Profile bleiben unangetastet.
    while IFS= read -r u; do
      [ -n "$u" ] || continue
      grep -qxF "$u" <<<"$before" || nm connection delete uuid "$u" >/dev/null 2>&1 || true
    done < <(wifi_profiles | cut -d: -f1)
    printf '%s\n' "$out" >&2
    case "$rc" in 3|124) exit 3 ;; esac
    exit 1
  fi

  # Welches Profil ist es geworden? nmcli nennt die UUID; sonst das aktive Profil mit dieser SSID.
  if [ -z "$uuid" ] && [[ "$out" =~ ([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}) ]]; then
    uuid="${BASH_REMATCH[1]}"
  fi
  if [ -z "$uuid" ] || ! wifi_profiles | cut -d: -f1 | grep -qxF "$uuid"; then
    uuid="$(uuids_by_ssid "$ssid")"
    uuid="${uuid%%$'\n'*}"
  fi
  [ -n "$uuid" ] || { echo "verbunden, aber Profil nicht gefunden – Einstellungen unverändert"; exit 0; }

  # Hat nmcli ein zweites Profil für dasselbe Netz angelegt (neues Passwort), das alte entfernen.
  # Ohne ausdrückliche Angabe bleibt dabei "getaktet" erhalten.
  while IFS= read -r u; do
    [ -n "$u" ] && [ "$u" != "$uuid" ] || continue
    if [ -z "$mode" ] && [ "$(nm -g connection.metered connection show uuid "$u" 2>/dev/null || true)" = yes ]; then
      mode=metered
    fi
    nm connection delete uuid "$u" >/dev/null 2>&1 || true
  done <<<"$old"

  # Von selbst wieder verbinden, und zwar beliebig oft: der Hotspot erscheint im Auto oft erst
  # nach dem Start des Pi (autoconnect-retries 0 = unbegrenzt).
  local args=(connection.autoconnect yes connection.autoconnect-retries 0)
  case "$mode" in
    metered) args+=(connection.metered yes connection.autoconnect-priority "$PRIO_METERED") ;;
    # "unknown" = NetworkManager erkennt Handy-Hotspots weiterhin selbst als getaktet
    normal)  args+=(connection.metered unknown connection.autoconnect-priority "$PRIO_HOME") ;;
    "")      grep -qxF "$uuid" <<<"$before" || args+=(connection.autoconnect-priority "$PRIO_HOME") ;;
  esac
  nm connection modify uuid "$uuid" "${args[@]}"
  echo "ok $uuid"
}

cmd_forget() {
  local name="$1" found=0 uuid
  check_text "Der Profilname" "$name" 1 128
  while IFS= read -r uuid; do
    nm connection delete uuid "$uuid" >/dev/null
    found=1
  done < <(uuids_by_name "$name")
  [ "$found" = 1 ] || die "Kein gespeichertes WLAN mit diesem Namen"
  echo "ok"
}

cmd_metered() {
  local name="$1" value="$2" found=0 uuid prio
  check_text "Der Profilname" "$name" 1 128
  case "$value" in
    yes) prio="$PRIO_METERED" ;;
    no)  prio="$PRIO_HOME" ;;
    *)   die "Wert muss yes oder no sein" ;;
  esac
  while IFS= read -r uuid; do
    # Wirkt bei einem aktiven Profil sofort (laut NetworkManager-Doku zu connection.metered)
    nm connection modify uuid "$uuid" connection.metered "$value" connection.autoconnect-priority "$prio"
    found=1
  done < <(uuids_by_name "$name")
  [ "$found" = 1 ] || die "Kein gespeichertes WLAN mit diesem Namen"
  echo "ok"
}


# -- Eigenes WLAN (Access Point) --------------------------------------------------------------
# NetworkManager baut mit ipv4.method shared selbst DHCP/DNS (dnsmasq-base) und NAT auf; der Pi
# ist dann unter 10.42.0.1 erreichbar. Das Funkmodul kann dabei weder suchen noch selbst verbunden
# sein, deshalb wird ein aktives WLAN vorher getrennt und beim Ausschalten wieder freigegeben.
cmd_hotspot_on() {
  local ssid="$1" pw="${2:-}" ifname rc=0 out="" props
  check_text "Der Netzname" "$ssid" 1 32
  if [ -z "$pw" ]; then IFS= read -r pw || true; fi   # bevorzugt über die Standardeingabe
  check_text "Das Passwort" "$pw" 8 63
  ifname="$(wifi_ifname)"

  # Ein verbundenes WLAN trennen; "device disconnect" hält auch das automatische Wiederverbinden
  # an, bis "device set … autoconnect yes" (beim Ausschalten) es wieder erlaubt.
  nm device disconnect "$ifname" >/dev/null 2>&1 || true

  # Feste Adresse 10.42.0.1 (NetworkManager würde sonst bei Adresskonflikten ein anderes
  # 10.42.x.0/24 wählen), nur WPA2-CCMP (iPhones und ältere Androids mögen kein TKIP), 2,4 GHz.
  props=(802-11-wireless.mode ap 802-11-wireless.band bg 802-11-wireless.ssid "$ssid"
         ipv4.method shared ipv4.addresses "$HOTSPOT_IP/24" ipv6.method disabled
         wifi-sec.key-mgmt wpa-psk wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp
         wifi-sec.psk "$pw" connection.autoconnect no connection.interface-name "$ifname")
  if nm -t -f NAME connection show | grep -qxF "$HOTSPOT"; then
    out="$(nm connection modify id "$HOTSPOT" "${props[@]}" 2>&1)" || rc=$?
  else
    out="$(nm connection add type wifi ifname "$ifname" con-name "$HOTSPOT" autoconnect no \
             ssid "$ssid" -- "${props[@]}" 2>&1)" || rc=$?
  fi
  if [ "$rc" = 0 ]; then
    out="$(timeout "$((CONNECT_WAIT + 15))" "$NMCLI" --wait "$CONNECT_WAIT" \
             connection up id "$HOTSPOT" </dev/null 2>&1)" || rc=$?
  fi
  if [ "$rc" != 0 ]; then
    printf '%s\n' "${out//"$pw"/***}" >&2
    # Funk wieder freigeben, sonst bliebe der Pi ganz ohne Netz
    nm device set "$ifname" autoconnect yes >/dev/null 2>&1 || true
    case "$rc" in 3|124) exit 3 ;; esac
    exit 1
  fi
  echo "ok $HOTSPOT_IP"
}

cmd_hotspot_off() {
  local ifname
  ifname="$(wifi_ifname)"
  # Profil bleibt gespeichert (Name/Passwort), nur die Verbindung wird beendet
  nm connection down id "$HOTSPOT" >/dev/null 2>&1 || true
  # NetworkManager darf sich wieder selbst mit bekannten Netzen verbinden; schlägt das sofort
  # fehl (kein bekanntes Netz in Reichweite), ist das kein Fehler – autoconnect probiert weiter.
  nm device set "$ifname" autoconnect yes
  timeout "$((CONNECT_WAIT + 15))" "$NMCLI" --wait "$CONNECT_WAIT" device connect "$ifname" \
    </dev/null >/dev/null 2>&1 || true
  echo "ok"
}

case "${1:-}" in
  status)  [ $# -eq 1 ] || usage; cmd_status ;;
  saved)   [ $# -eq 1 ] || usage; cmd_saved ;;
  scan)    [ $# -eq 1 ] || usage; cmd_scan ;;
  connect) [ $# -ge 2 ] && [ $# -le 4 ] || usage; cmd_connect "$2" "${3:-}" "${4:-}" ;;
  forget)  [ $# -eq 2 ] || usage; cmd_forget "$2" ;;
  metered) [ $# -eq 3 ] || usage; cmd_metered "$2" "$3" ;;
  hotspot)
    case "${2:-}" in
      on)  [ $# -eq 3 ] || [ $# -eq 4 ] || usage; cmd_hotspot_on "$3" "${4:-}" ;;
      off) [ $# -eq 2 ] || usage; cmd_hotspot_off ;;
      *)   usage ;;
    esac ;;
  *)       usage ;;
esac
