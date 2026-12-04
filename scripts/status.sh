#!/bin/bash
# Schneller Überblick: Dienste, Strom, Temperatur, letzte Fehler.
for s in soundpi-core soundpi-camilladsp soundpi-car soundpi-voice mpd raspotify shairport-sync soundpi-music-assistant soundpi-squeezelite soundpi-tidal-connect bluealsa bluealsa-aplay; do
  printf "%-16s %s\n" "$s" "$(systemctl is-active "$s" 2>/dev/null)"
done
echo
command -v vcgencmd >/dev/null && { vcgencmd get_throttled; vcgencmd measure_temp; }
if curl -fs -m 3 -o /tmp/soundpi-state.$$ http://127.0.0.1:8080/api/state 2>/dev/null; then
  echo
  python3 - /tmp/soundpi-state.$$ <<'PY'
import json, sys
st = json.load(open(sys.argv[1]))
print("Profil:        ", st.get("profile"))
dsp, car, net = st.get("dsp"), st.get("car"), st.get("network")
if dsp:
    print("Klangprozessor:", dsp.get("state"), "| Preset:", dsp.get("preset") or "(eigene Einstellung)",
          "| Übersteuerungen:", dsp.get("clipped"))
if car:
    print("Fahrzeug:      ", "Dienst ok" if car.get("daemon") else "DIENST MELDET SICH NICHT",
          "| Zündung:", "an" if car.get("ignition") else "aus",
          "| Verstärker:", "an" if car.get("amp") else "aus")
if net:
    print("Netz:          ", "online" if net.get("online") else "offline", net.get("ssid") or "",
          "(getaktet)" if net.get("metered") else "")
PY
fi
rm -f /tmp/soundpi-state.$$
echo
echo "Letzte Fehler (soundpi):"
journalctl -u soundpi-core -u soundpi-voice -u soundpi-camilladsp -u soundpi-car -p warning -n 20 --no-pager 2>/dev/null
