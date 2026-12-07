#!/bin/bash
# =============================================================================
#  Music Assistant ohne Docker – eigene Python-Umgebung unter /opt/soundpi/ma
#
#  Aufruf (root, vom Installer):  ma-native.sh install      Umgebung anlegen/aktualisieren
#                                 ma-native.sh check        0 = einsatzbereit, sonst Grund auf stdout
#
#  Warum so: Music Assistant gibt es nicht auf PyPI, sondern als Wheel im GitHub-Release
#  (enthält app_secrets.json für Spotify – nie aus dem Git-Quelltext bauen). Es verlangt
#  Python >= 3.14 (Trixie hat 3.13) – uv lädt dafür eine fertige Python-Version nach
#  (python-build-standalone). Zur Laufzeit installiert MA Zusatzpakete einzelner Anbieter
#  selbst mit uv in seine Umgebung, deshalb gehört /opt/soundpi/ma dem Dienstbenutzer soundpi.
#  ffmpeg >= 7 kommt aus Debian Trixie; auf Bookworm (ffmpeg 5) bleibt es beim Docker-Weg.
#
#  Versionen sind fest (Prüfsummen für Binärdateien); Aktualisieren = Werte hier anpassen.
# =============================================================================
set -euo pipefail
umask 022   # alles unter /opt/soundpi/ma muss der Dienstbenutzer lesen/ausführen können

APP=/opt/soundpi
MA="$APP/ma"
DATA=/var/lib/soundpi/music-assistant
UV="$APP/venv/bin/uv"
PY_VERSION="3.14"
MA_VERSION="${MA_VERSION:-2.10.15}"
MA_WHEEL_URL="https://github.com/music-assistant/server/releases/download/${MA_VERSION}/music_assistant-${MA_VERSION}-py3-none-any.whl"
# Das Wheel allein startet nicht: der Webserver importiert Anbieter-Pakete (z. B. hass_client), die nur in
# requirements_all.txt stehen – das Docker-Image installiert genau diese Datei. Also hier genauso.
MA_REQS_URL="https://raw.githubusercontent.com/music-assistant/server/${MA_VERSION}/requirements_all.txt"
MA_REQS_SHA256="684ce1619e99f0d49325399a5627e8674ab42077d1c2074956f3e98bfd2ebc2d"   # für 2.10.15; bei anderer MA_VERSION leer lassen (dann ungeprüft)
[ "$MA_VERSION" = 2.10.15 ] || MA_REQS_SHA256=""
# Spotify-Wiedergabe: go-librespot (Werte aus dem Dockerfile.base von Music Assistant ${MA_VERSION})
LIBRESPOT_VERSION="0.9.0"
LIBRESPOT_URL="https://github.com/devgianlu/go-librespot/releases/download/v${LIBRESPOT_VERSION}/go-librespot_linux_arm64.tar.gz"
LIBRESPOT_SHA256="79b80bb3723b7973165d2d94c428676b8582780aeca7c54694589206ab741e91"
# AirPlay-Sender (Musik vom Soundpi an AirPlay-Lautsprecher schicken) – optional
CLIAIRPLAY_VERSION="v0.5.19"
CLIAIRPLAY_BASE="https://github.com/music-assistant/airplay-cli/releases/download/${CLIAIRPLAY_VERSION}"
CLIAIRPLAY_SUMS_SHA256="020d12399021781c0c19bd5e857a28fa4bc8d61e47ef355e658cec04a985afe3"

LOG=/var/log/soundpi-ma-install.log       # eigenes Protokoll (Display: Dialog „Konten verbinden“)

export UV_PYTHON_INSTALL_DIR="$MA/python"
export UV_CACHE_DIR="$DATA/.uv-cache"
export URLLIB3_NO_OVERRIDE=1
# Übersetzen (aiolibdatachannel, C++) auf der SD-Karte statt in /tmp: Trixie hängt /tmp als tmpfs
# im RAM ein – auf einem Pi 4 läuft das beim Bauen voll. Zwei Compiler-Jobs statt vier (Speicher).
export TMPDIR="$DATA/.tmp"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-2}"
export MAKEFLAGS="-j${CMAKE_BUILD_PARALLEL_LEVEL}"
export UV_HTTP_TIMEOUT="${UV_HTTP_TIMEOUT:-600}"   # große Wheels (torch ~100 MB) über langsames WLAN

info() { echo "    $*"; }
warn() { echo "    ! $*"; }
die()  { echo "ma-native.sh: $*" >&2; exit 1; }

ENV_VARS=(UV_PYTHON_INSTALL_DIR UV_CACHE_DIR URLLIB3_NO_OVERRIDE TMPDIR CMAKE_BUILD_PARALLEL_LEVEL MAKEFLAGS UV_HTTP_TIMEOUT)
# Proxy/Zertifikate (falls gesetzt) an den Dienstbenutzer weiterreichen – sudo räumt die Umgebung sonst ab
for v in HTTP_PROXY HTTPS_PROXY NO_PROXY http_proxy https_proxy no_proxy SSL_CERT_FILE SSL_CERT_DIR \
         REQUESTS_CA_BUNDLE UV_SYSTEM_CERTS UV_NATIVE_TLS; do
  [ -n "${!v:-}" ] && ENV_VARS+=("$v")
done

ffmpeg_ok() {  # ffmpeg >= 7 vorhanden?
  local v
  v="$(ffmpeg -version 2>/dev/null | sed -n 's/^ffmpeg version \([0-9]*\).*/\1/p' | head -n 1)"
  [ -n "$v" ] && [ "$v" -ge 7 ] 2>/dev/null
}

as_soundpi() {
  local vars=() v
  for v in "${ENV_VARS[@]}"; do vars+=("$v=${!v}"); done
  sudo -u soundpi env "${vars[@]}" HOME="$DATA" "$@"
}

# Mit Wiederholung: ein abgebrochener Download (WLAN) soll nicht die ganze Installation kippen
retry() {  # retry <versuche> <befehl …>
  local n=$1 i; shift
  for ((i = 1; i <= n; i++)); do
    "$@" && return 0
    [ "$i" -lt "$n" ] && { warn "Versuch $i von $n fehlgeschlagen – noch einmal in 10 s …"; sleep 10; }
  done
  return 1
}

free_mb() { df -Pm "$1" 2>/dev/null | awk 'NR==2 {print $4}'; }

cmd_check() {
  [ "$(uname -m)" = aarch64 ] || { echo "nur 64-Bit (aarch64)"; return 1; }
  ffmpeg_ok || { echo "ffmpeg >= 7 fehlt (Debian Trixie nötig)"; return 1; }
  [ -x "$MA/venv/bin/mass" ] || { echo "noch nicht installiert"; return 1; }
  "$MA/venv/bin/python" -c 'import music_assistant.controllers.webserver' 2>/dev/null \
    || { echo "Python-Umgebung unvollständig (Webserver lädt nicht – requirements_all.txt fehlt?)"; return 1; }
  local note=""
  [ -x /usr/local/bin/go-librespot ] || note=" – go-librespot fehlt (Spotify über Music Assistant geht so nicht)"
  echo "bereit (Music Assistant $("$MA/venv/bin/python" -c 'import importlib.metadata as m; print(m.version("music_assistant"))' 2>/dev/null || echo '?'))$note"
}

preflight() {  # klare Gründe statt stiller Abbrüche
  local need=() cmd
  for cmd in git g++ curl tar; do command -v "$cmd" >/dev/null || need+=("$cmd"); done
  [ -f /usr/include/openssl/ssl.h ] || need+=(libssl-dev)
  [ ${#need[@]} = 0 ] || die "fehlt: ${need[*]} (apt-get install -y git g++ curl libssl-dev cmake pkg-config)"
  sudo -u soundpi test -x "$UV" || die "uv ($UV) ist für den Benutzer soundpi nicht ausführbar – Rechte unter $APP/venv prüfen (chmod -R a+rX $APP/venv)"
  local f
  f="$(free_mb "$APP")"; [ -z "$f" ] || [ "$f" -ge 4000 ] || die "zu wenig Platz unter $APP: ${f} MB frei, 4000 MB nötig"
  f="$(free_mb /var/lib)"; [ -z "$f" ] || [ "$f" -ge 3000 ] || die "zu wenig Platz unter /var/lib: ${f} MB frei, 3000 MB nötig (uv-Zwischenspeicher)"
  # nur die Verbindung zählt (ein 4xx vom Proxy/Server ist kein fehlendes Internet)
  curl -sS --max-time 20 -o /dev/null https://github.com/ \
    || die "kein Internet (github.com nicht erreichbar) – Music Assistant lädt ~1 GB Pakete"
}

cmd_install() {
  [ "$(id -u)" = 0 ] || die "als root aufrufen"
  [ "$(uname -m)" = aarch64 ] || die "Music Assistant ohne Docker nur auf 64-Bit (aarch64)"
  ffmpeg_ok || die "ffmpeg >= 7 fehlt – Debian Trixie nötig (Bookworm: Docker-Weg, install.sh --ma-docker)"
  id soundpi >/dev/null 2>&1 || die "Benutzer soundpi fehlt (erst install.sh)"
  [ -x "$UV" ] || die "uv fehlt ($UV) – install.sh legt es an"
  preflight
  install -d -o soundpi -g soundpi -m 0755 "$MA" "$DATA" "$DATA/.cache" "$DATA/.uv-cache" "$DATA/.tmp"
  info "Protokoll: $LOG"

  info "Python $PY_VERSION für Music Assistant (uv, fertige Version, ~40 MB) …"
  retry 3 as_soundpi "$UV" python install "$PY_VERSION" --quiet
  if [ ! -x "$MA/venv/bin/python" ]; then
    as_soundpi "$UV" venv --quiet --python "$PY_VERSION" --managed-python "$MA/venv"
  fi
  "$MA/venv/bin/python" -c 'import sys; print("    Python", sys.version.split()[0])'

  info "Paketliste requirements_all.txt für Music Assistant $MA_VERSION laden …"
  local reqs="$MA/requirements_all.txt"
  retry 3 curl -fsSL --max-time 120 -o "$reqs.new" "$MA_REQS_URL"
  if [ -n "$MA_REQS_SHA256" ] && ! echo "$MA_REQS_SHA256  $reqs.new" | sha256sum -c --status; then
    rm -f "$reqs.new"; die "requirements_all.txt: Prüfsumme falsch (Datei auf GitHub verändert?)"
  fi
  mv "$reqs.new" "$reqs"; chown soundpi:soundpi "$reqs"

  info "Music Assistant $MA_VERSION installieren (Wheel + requirements_all.txt, ~2 GB Pakete, dauert; zwei Pakete werden übersetzt) …"
  # torch/torchaudio: CPU-Varianten aus dem PyTorch-Index; aiolibdatachannel/yappi kommen aus Git (g++, libssl-dev)
  retry 2 as_soundpi "$UV" pip install --python "$MA/venv/bin/python" \
    --index-strategy unsafe-best-match \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    --no-binary urllib3-future \
    -r "$reqs" "music-assistant@${MA_WHEEL_URL}"
  as_soundpi "$UV" pip install --quiet --python "$MA/venv/bin/python" "uv>=0.8.0"
  rm -rf "$DATA/.tmp"/* 2>/dev/null || true

  # go-librespot (Spotify) nach /usr/local/bin – mit Prüfsumme aus dem MA-Dockerfile
  if ! { [ -x /usr/local/bin/go-librespot ] && /usr/local/bin/go-librespot --version 2>/dev/null | grep -q "$LIBRESPOT_VERSION"; }; then
    local tmp; tmp="$(mktemp -d)"
    info "Lade go-librespot $LIBRESPOT_VERSION (Spotify-Wiedergabe) …"
    if curl -fsSL -o "$tmp/go-librespot.tar.gz" "$LIBRESPOT_URL" \
       && echo "$LIBRESPOT_SHA256  $tmp/go-librespot.tar.gz" | sha256sum -c --status; then
      tar -xzf "$tmp/go-librespot.tar.gz" -C "$tmp" go-librespot
      install -m 0755 "$tmp/go-librespot" /usr/local/bin/go-librespot
      info "go-librespot installiert (Prüfsumme stimmt)"
    else
      warn "go-librespot: Download fehlgeschlagen oder Prüfsumme falsch – Spotify über Music Assistant geht so nicht (Rest läuft)"
    fi
    rm -rf "$tmp"
  fi

  # cliairplay (optional: Musik an AirPlay-Lautsprecher schicken) in die MA-Umgebung
  local site bindir tmp2
  site="$("$MA/venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
  bindir="$site/music_assistant/providers/airplay/bin"
  if [ ! -x "$bindir/cliairplay-linux-aarch64" ]; then
    tmp2="$(mktemp -d)"
    if curl -fsSL -o "$tmp2/SHA256SUMS" "$CLIAIRPLAY_BASE/SHA256SUMS" \
       && echo "$CLIAIRPLAY_SUMS_SHA256  $tmp2/SHA256SUMS" | sha256sum -c --status \
       && curl -fsSL -o "$tmp2/cliairplay-linux-aarch64" "$CLIAIRPLAY_BASE/cliairplay-linux-aarch64" \
       && (cd "$tmp2" && grep ' cliairplay-linux-aarch64$' SHA256SUMS | sha256sum -c --status); then
      install -d -o soundpi -g soundpi "$bindir"
      install -o soundpi -g soundpi -m 0755 "$tmp2/cliairplay-linux-aarch64" "$bindir/cliairplay-linux-aarch64"
      info "AirPlay-Sender (cliairplay $CLIAIRPLAY_VERSION) installiert"
    else
      warn "cliairplay nicht geladen – nur das Senden an AirPlay-Lautsprecher fehlt"
    fi
    rm -rf "$tmp2"
  fi
  chown -R soundpi:soundpi "$MA"
  cmd_check
}

case "${1:-}" in
  install)
    # alles zusätzlich ins eigene Protokoll (letzte Zeilen erscheinen am Display, wenn MA nicht läuft)
    { echo "--- ma-native.sh install $(date '+%F %T') (Music Assistant $MA_VERSION)"; } >>"$LOG" 2>/dev/null || LOG=/dev/null
    cmd_install 2>&1 | tee -a "$LOG"
    rc=${PIPESTATUS[0]}
    [ "$rc" = 0 ] && echo "--- fertig: ok" >>"$LOG" || echo "--- fertig: FEHLER (Code $rc)" >>"$LOG"
    exit "$rc" ;;
  check) cmd_check ;;
  *) die "Aufruf: ma-native.sh install | check" ;;
esac
