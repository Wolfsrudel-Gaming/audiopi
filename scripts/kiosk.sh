#!/bin/bash
# Startet die Oberfläche im Vollbild, sobald soundpi-core antwortet.
# Wird über ~/.config/autostart/soundpi-kiosk.desktop beim Desktop-Login gestartet.
URL="${SOUNDPI_URL:-http://127.0.0.1:8080/}"

for _ in $(seq 1 90); do
  curl -sf -o /dev/null "${URL}api/state" && break
  sleep 1
done

BROWSER=$(command -v chromium || command -v chromium-browser)
if [ -z "$BROWSER" ]; then
  echo "Chromium nicht gefunden" >&2
  exit 1
fi

PROFILE="$HOME/.config/soundpi-kiosk"
mkdir -p "$PROFILE"
# Absturz-Hinweis nach Stromausfall unterdrücken
sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[^"]*"/"exit_type":"Normal"/' \
  "$PROFILE/Default/Preferences" 2>/dev/null || true

exec "$BROWSER" \
  --kiosk "$URL" \
  --user-data-dir="$PROFILE" \
  --noerrdialogs --disable-infobars --no-first-run --disable-session-crashed-bubble \
  --disable-features=Translate,TouchpadOverscrollHistoryNavigation \
  --overscroll-history-navigation=0 --disable-pinch \
  --check-for-update-interval=31536000 --password-store=basic \
  --ozone-platform-hint=auto --autoplay-policy=no-user-gesture-required
