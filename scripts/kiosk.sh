#!/bin/bash
# Startet die Oberfläche im Vollbild, sobald soundpi-core antwortet.
# --simulate-touch-screen-with-mouse: Manche Touch-Displays melden sich als Maus; dann scrollt ein
# Wisch mit dem Finger nur so wie ein Wisch auf dem Handy. Echte Touch-Eingaben bleiben unberührt.
# Wird über ~/.config/autostart/soundpi-kiosk.desktop beim Desktop-Login gestartet.
# SOUNDPI_URL: Seite (Standard: Hauptoberfläche; Beamer-Pi: http://<zentrale>:8080/screen).
# SOUNDPI_KIOSK_PROFILE: eigener Browser-Profilordner (zweites Fenster für den Beamer am selben Pi).
# SOUNDPI_KIOSK_FLAGS: zusätzliche Chromium-Schalter (z. B. --window-position=1024,0 für den zweiten HDMI).
URL="${SOUNDPI_URL:-http://127.0.0.1:8080/}"
BASE="${URL%%/screen*}"; BASE="${BASE%/}/"          # Wartezeit: antwortet die Zentrale?

for _ in $(seq 1 90); do
  curl -sf -o /dev/null "${BASE}api/state" && break
  sleep 1
done

BROWSER=$(command -v chromium || command -v chromium-browser)
if [ -z "$BROWSER" ]; then
  echo "Chromium nicht gefunden" >&2
  exit 1
fi

PROFILE="$HOME/.config/${SOUNDPI_KIOSK_PROFILE:-soundpi-kiosk}"
mkdir -p "$PROFILE"
# Absturz-Hinweis nach Stromausfall unterdrücken
sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[^"]*"/"exit_type":"Normal"/' \
  "$PROFILE/Default/Preferences" 2>/dev/null || true

# shellcheck disable=SC2086  # SOUNDPI_KIOSK_FLAGS soll in Wörter zerfallen
exec "$BROWSER" \
  --kiosk "$URL" \
  --user-data-dir="$PROFILE" \
  --noerrdialogs --disable-infobars --no-first-run --disable-session-crashed-bubble \
  --disable-features=Translate,TouchpadOverscrollHistoryNavigation \
  --overscroll-history-navigation=0 --disable-pinch \
  --touch-events=enabled --simulate-touch-screen-with-mouse \
  --check-for-update-interval=31536000 --password-store=basic \
  --ozone-platform-hint=auto --autoplay-policy=no-user-gesture-required \
  ${SOUNDPI_KIOSK_FLAGS:-}
