#!/bin/bash
# =============================================================================
#  Soundpi Auto-Update – holt neue Versionen vom GitHub-Branch und spielt sie ein.
#
#  Läuft als root über
#    - soundpi-update.timer        alle 10 Minuten (kurzer Abgleich, lädt nur bei Neuem),
#    - soundpi-update-listen       sofort, wenn GitHub per Push (ntfy) eine neue Version meldet,
#    - soundpi-update-now.service  "Jetzt nach Updates suchen" am Display (Option --now).
#
#  Ablauf: git ls-remote -> nichts Neues? fertig.
#          -> getaktete Verbindung (Handy-Hotspot im Auto)? warten (außer --now oder
#             [network] updates_on_metered = true in /etc/soundpi/config.toml)
#          -> lief in den letzten 5 Min. Musik oder wurde das Display bedient? warten (außer --now)
#          -> git fetch + merge --ff-only -> install.sh --update -> Core antwortet? fertig.
#          Sonst: zurück auf die vorige Version, erneut installieren, Fehler melden.
#  Ergebnis steht in /var/lib/soundpi/update.json (zeigt das Display unter System).
# =============================================================================
set -uo pipefail

CONF="${SOUNDPI_INSTALL_CONF:-/etc/soundpi/install.conf}"
STATUS="${SOUNDPI_UPDATE_STATUS:-/var/lib/soundpi/update.json}"
CORE_URL="${SOUNDPI_URL:-http://127.0.0.1:8080}"
LOCK="${SOUNDPI_UPDATE_LOCK:-/run/soundpi-update.lock}"
IDLE_SECONDS="${SOUNDPI_IDLE_SECONDS:-300}"   # so lange keine Musik/Bedienung vor einem Update
CONFIG="${SOUNDPI_CONFIG:-/etc/soundpi/config.toml}"
NOW=0
[ "${1:-}" = "--now" ] && NOW=1

# Steht in der Konfiguration  [network] updates_on_metered = true ?  (fehlt die Datei: nein)
updates_on_metered() {
  [ -r "$CONFIG" ] || return 1
  awk '
    /^[ \t]*\[/ { sec = $0; sub(/#.*/, "", sec); gsub(/[ \t]/, "", sec); next }
    sec == "[network]" && /^[ \t]*updates_on_metered[ \t]*=/ {
      v = $0; sub(/^[^=]*=[ \t]*/, "", v); sub(/[ \t]*(#.*)?$/, "", v)
      found = (v == "true")
    }
    END { exit found ? 0 : 1 }' "$CONFIG" 2>/dev/null
}

status() {  # status <ergebnis> <meldung> [commit]
  python3 - "$STATUS" "$1" "$2" "${3:-}" <<'PY'
import json, sys, time
path, result, message, commit = sys.argv[1:5]
try:
    data = json.load(open(path))
except (OSError, ValueError):
    data = {}
data.update(result=result, message=message, checked_at=time.time())
if commit and result in ("current", "updated", "waiting"):
    data["commit"] = commit  # installierte Version
if result == "updated":
    data["updated_at"] = time.time()
if result == "failed":
    data["bad_commit"] = commit
tmp = path + ".tmp"
json.dump(data, open(tmp, "w"), ensure_ascii=False)
import os; os.replace(tmp, path); os.chmod(path, 0o644)
PY
  echo "[soundpi-update] $1: $2"
}

exec 9>"$LOCK"
flock -n 9 || { echo "Update läuft bereits"; exit 0; }

[ -f "$CONF" ] || { status error "Keine Installationsdaten ($CONF) – bitte einmal sudo ./install.sh ausführen"; exit 1; }
# shellcheck source=/dev/null
. "$CONF"
: "${REPO_DIR:?}" "${TARGET_USER:?}"

g() { sudo -u "$TARGET_USER" git -C "$REPO_DIR" "$@"; }

[ -d "$REPO_DIR/.git" ] || { status error "Projektordner $REPO_DIR ist kein Git-Repository"; exit 1; }
BRANCH="$(g rev-parse --abbrev-ref HEAD)"
OLD="$(g rev-parse HEAD)"
# 1) Kurzer Abgleich ohne Download
if ! REMOTE="$(g -c credential.interactive=never ls-remote origin "refs/heads/$BRANCH" 2>/tmp/soundpi-fetch.err)"; then
  status error "GitHub nicht erreichbar oder Anmeldung fehlt ($(head -c 120 /tmp/soundpi-fetch.err | tr '\n' ' '))"
  exit 1
fi
REMOTE="${REMOTE%%[[:space:]]*}"
if [ -z "$REMOTE" ]; then
  status error "Branch $BRANCH gibt es auf GitHub nicht mehr"
  exit 1
fi
if [ "$REMOTE" = "$OLD" ]; then
  status current "Soundpi ist aktuell" "$OLD"
  exit 0
fi
NEW="$REMOTE"
SHORT="${NEW:0:7}"
BAD="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("bad_commit",""))' "$STATUS" 2>/dev/null || true)"
if [ "$NEW" = "$BAD" ] && [ "$NOW" = 0 ]; then
  status failed "Version $SHORT ließ sich nicht installieren – warte auf eine neuere" "$NEW"
  exit 0
fi
# 2) Nur einspielen, wenn gerade niemand Musik hört oder das Display bedient –
#    und nicht über eine getaktete Verbindung (das Datenvolumen des Handys gehört der Musik).
#    Antwortet der Core nicht oder kennt er "metered" nicht, gilt: nicht getaktet.
if [ "$NOW" = 0 ]; then
  IDLE=unknown; METERED=0
  read -r IDLE METERED < <(curl -fs -m 5 "$CORE_URL/api/idle" | python3 -c '
import json, sys
d = json.load(sys.stdin)
print(int(d.get("idle_for", 0)), 1 if d.get("metered") is True else 0)' 2>/dev/null || echo "unknown 0") || true
  if [ "$METERED" = 1 ] && ! updates_on_metered; then
    status waiting "Neue Version $SHORT bereit – getaktete Verbindung (Handy-Hotspot): wird erst im WLAN zu Hause eingespielt, oder am Display mit: Jetzt nach Updates suchen" "$OLD"
    exit 0
  fi
  if [ "$IDLE" != unknown ] && [ "$IDLE" -lt "$IDLE_SECONDS" ]; then
    status waiting "Neue Version $SHORT bereit – wird eingespielt, sobald $((IDLE_SECONDS / 60)) Minuten keine Musik lief und niemand das Display bedient hat" "$OLD"
    exit 0
  fi
fi

if ! g -c credential.interactive=never fetch -q origin "$BRANCH" 2>/tmp/soundpi-fetch.err; then
  status error "Download von GitHub fehlgeschlagen ($(head -c 120 /tmp/soundpi-fetch.err | tr '\n' ' '))"
  exit 1
fi
if [ "$(g rev-parse "origin/$BRANCH")" != "$NEW" ]; then
  NEW="$(g rev-parse "origin/$BRANCH")"; SHORT="${NEW:0:7}"
fi
if [ -n "$(g status --porcelain --untracked-files=no)" ]; then
  status error "Lokale Änderungen im Projektordner $REPO_DIR – automatisches Update übersprungen"
  exit 1
fi
if ! g merge-base --is-ancestor "$OLD" "$NEW"; then
  status error "Der Branch $BRANCH wurde umgeschrieben – bitte einmal von Hand aktualisieren"
  exit 1
fi
SUBJECT="$(g log -1 --format=%s "$NEW")"
echo "[soundpi-update] $OLD -> $NEW: $SUBJECT"
g merge -q --ff-only "origin/$BRANCH"

core_ok() {
  for _ in $(seq 1 60); do
    curl -fs -m 3 -o /dev/null "$CORE_URL/api/state" && return 0
    sleep 2
  done
  return 1
}

if "$REPO_DIR/install.sh" --update && core_ok; then
  status updated "Aktualisiert auf $SHORT: $SUBJECT" "$NEW"
  exit 0
fi

# Rückfall auf die vorige Version
echo "[soundpi-update] Fehler – zurück auf ${OLD:0:7}"
g checkout -q -B "$BRANCH" "$OLD"
g branch -q --set-upstream-to="origin/$BRANCH" "$BRANCH" 2>/dev/null || true
"$REPO_DIR/install.sh" --update || true
status failed "Update auf $SHORT fehlgeschlagen – vorige Version wiederhergestellt" "$NEW"
exit 1
