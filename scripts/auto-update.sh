#!/bin/bash
# =============================================================================
#  Soundpi Auto-Update – holt neue Versionen vom GitHub-Branch und spielt sie ein.
#
#  Läuft als root über soundpi-update.timer (nachts) oder soundpi-update-now.service
#  ("Jetzt aktualisieren" am Display, Option --now).
#
#  Ablauf: git fetch -> nichts Neues? fertig. -> spielt Musik? verschieben (außer --now)
#          -> git merge --ff-only -> install.sh --update -> Core antwortet? fertig.
#          Sonst: zurück auf die vorige Version, erneut installieren, Fehler melden.
#  Ergebnis steht in /var/lib/soundpi/update.json (zeigt das Display unter System).
# =============================================================================
set -uo pipefail

CONF="${SOUNDPI_INSTALL_CONF:-/etc/soundpi/install.conf}"
STATUS="${SOUNDPI_UPDATE_STATUS:-/var/lib/soundpi/update.json}"
CORE_URL="${SOUNDPI_URL:-http://127.0.0.1:8080}"
LOCK="${SOUNDPI_UPDATE_LOCK:-/run/soundpi-update.lock}"
NOW=0
[ "${1:-}" = "--now" ] && NOW=1

status() {  # status <ergebnis> <meldung> [commit]
  python3 - "$STATUS" "$1" "$2" "${3:-}" <<'PY'
import json, sys, time
path, result, message, commit = sys.argv[1:5]
try:
    data = json.load(open(path))
except (OSError, ValueError):
    data = {}
data.update(result=result, message=message, checked_at=time.time())
if commit and result in ("current", "updated", "postponed"):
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
if ! g -c credential.interactive=never fetch -q origin "$BRANCH" 2>/tmp/soundpi-fetch.err; then
  status error "GitHub nicht erreichbar oder Anmeldung fehlt ($(head -c 120 /tmp/soundpi-fetch.err | tr '\n' ' '))"
  exit 1
fi
OLD="$(g rev-parse HEAD)"
NEW="$(g rev-parse "origin/$BRANCH")"
SHORT="${NEW:0:7}"

if [ "$OLD" = "$NEW" ]; then
  status current "Soundpi ist aktuell" "$OLD"
  exit 0
fi
BAD="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("bad_commit",""))' "$STATUS" 2>/dev/null || true)"
if [ "$NEW" = "$BAD" ] && [ "$NOW" = 0 ]; then
  status failed "Version $SHORT ließ sich nicht installieren – warte auf eine neuere" "$NEW"
  exit 0
fi
if [ -n "$(g status --porcelain --untracked-files=no)" ]; then
  status error "Lokale Änderungen im Projektordner $REPO_DIR – automatisches Update übersprungen"
  exit 1
fi
if ! g merge-base --is-ancestor "$OLD" "$NEW"; then
  status error "Der Branch $BRANCH wurde umgeschrieben – bitte einmal von Hand aktualisieren"
  exit 1
fi
if [ "$NOW" = 0 ]; then
  if curl -fs -m 5 "$CORE_URL/api/state" | python3 -c \
      'import json,sys; sys.exit(0 if json.load(sys.stdin)["now"].get("status") == "play" else 1)' 2>/dev/null; then
    status postponed "Neue Version $SHORT bereit – verschoben, weil gerade Musik läuft" "$OLD"
    exit 0
  fi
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
