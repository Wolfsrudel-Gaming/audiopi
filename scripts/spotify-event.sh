#!/bin/sh
# Von librespot (raspotify) bei jedem Player-Ereignis aufgerufen (LIBRESPOT_ONEVENT).
# Leitet das Ereignis an soundpi-core weiter. Darf nie blockieren oder fehlschlagen.
curl -s -m 2 -o /dev/null -X POST "http://127.0.0.1:${SOUNDPI_PORT:-8080}/api/hooks/spotify" \
  --data-urlencode "event=${PLAYER_EVENT}" \
  --data-urlencode "track_id=${TRACK_ID}" \
  --data-urlencode "name=${NAME}" \
  --data-urlencode "artists=${ARTISTS}" \
  --data-urlencode "album=${ALBUM}" \
  --data-urlencode "covers=${COVERS}" \
  --data-urlencode "duration_ms=${DURATION_MS}" \
  --data-urlencode "position_ms=${POSITION_MS}" \
  --data-urlencode "user_name=${USER_NAME}" || true
exit 0
