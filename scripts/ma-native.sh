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

APP=/opt/soundpi
MA="$APP/ma"
DATA=/var/lib/soundpi/music-assistant
UV="$APP/venv/bin/uv"
PY_VERSION="3.14"
MA_VERSION="${MA_VERSION:-2.10.15}"
MA_WHEEL_URL="https://github.com/music-assistant/server/releases/download/${MA_VERSION}/music_assistant-${MA_VERSION}-py3-none-any.whl"
# Spotify-Wiedergabe: go-librespot (Werte aus dem Dockerfile.base von Music Assistant ${MA_VERSION})
LIBRESPOT_VERSION="0.9.0"
LIBRESPOT_URL="https://github.com/devgianlu/go-librespot/releases/download/v${LIBRESPOT_VERSION}/go-librespot_linux_arm64.tar.gz"
LIBRESPOT_SHA256="79b80bb3723b7973165d2d94c428676b8582780aeca7c54694589206ab741e91"
# AirPlay-Sender (Musik vom Soundpi an AirPlay-Lautsprecher schicken) – optional
CLIAIRPLAY_VERSION="v0.5.19"
CLIAIRPLAY_BASE="https://github.com/music-assistant/airplay-cli/releases/download/${CLIAIRPLAY_VERSION}"
CLIAIRPLAY_SUMS_SHA256="020d12399021781c0c19bd5e857a28fa4bc8d61e47ef355e658cec04a985afe3"

export UV_PYTHON_INSTALL_DIR="$MA/python"
export UV_CACHE_DIR="$DATA/.uv-cache"
export URLLIB3_NO_OVERRIDE=1

info() { echo "    $*"; }
die()  { echo "ma-native.sh: $*" >&2; exit 1; }

ffmpeg_ok() {  # ffmpeg >= 7 vorhanden?
  local v
  v="$(ffmpeg -version 2>/dev/null | sed -n 's/^ffmpeg version \([0-9]*\).*/\1/p' | head -n 1)"
  [ -n "$v" ] && [ "$v" -ge 7 ] 2>/dev/null
}

as_soundpi() { sudo -u soundpi env UV_PYTHON_INSTALL_DIR="$UV_PYTHON_INSTALL_DIR" UV_CACHE_DIR="$UV_CACHE_DIR" \
  URLLIB3_NO_OVERRIDE=1 HOME="$DATA" "$@"; }

cmd_check() {
  [ "$(uname -m)" = aarch64 ] || { echo "nur 64-Bit (aarch64)"; return 1; }
  ffmpeg_ok || { echo "ffmpeg >= 7 fehlt (Debian Trixie nötig)"; return 1; }
  [ -x "$MA/venv/bin/mass" ] || { echo "noch nicht installiert"; return 1; }
  [ -x /usr/local/bin/go-librespot ] || { echo "go-librespot fehlt (Spotify)"; return 1; }
  echo "bereit (Music Assistant $("$MA/venv/bin/python" -c 'import importlib.metadata as m; print(m.version("music_assistant"))' 2>/dev/null || echo '?'))"
}

cmd_install() {
  [ "$(id -u)" = 0 ] || die "als root aufrufen"
  [ "$(uname -m)" = aarch64 ] || die "Music Assistant ohne Docker nur auf 64-Bit (aarch64)"
  ffmpeg_ok || die "ffmpeg >= 7 fehlt – Debian Trixie nötig (Bookworm: Docker-Weg, install.sh --ma-docker)"
  id soundpi >/dev/null 2>&1 || die "Benutzer soundpi fehlt (erst install.sh)"
  [ -x "$UV" ] || die "uv fehlt ($UV) – install.sh legt es an"
  install -d -o soundpi -g soundpi -m 0755 "$MA" "$DATA" "$DATA/.cache" "$DATA/.uv-cache"

  info "Python $PY_VERSION für Music Assistant (uv, fertige Version, ~40 MB) …"
  as_soundpi "$UV" python install "$PY_VERSION" --quiet
  if [ ! -x "$MA/venv/bin/python" ]; then
    as_soundpi "$UV" venv --quiet --python "$PY_VERSION" --managed-python "$MA/venv"
  fi

  info "Music Assistant $MA_VERSION installieren (Wheel aus dem GitHub-Release, viele Pakete, dauert) …"
  # torch/torchaudio: CPU-Varianten aus dem PyTorch-Index; aiolibdatachannel kommt aus Git (cmake/g++)
  as_soundpi "$UV" pip install --quiet --python "$MA/venv/bin/python" \
    --index-strategy unsafe-best-match \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    --no-binary urllib3-future \
    "music-assistant@${MA_WHEEL_URL}"
  as_soundpi "$UV" pip install --quiet --python "$MA/venv/bin/python" "uv>=0.8.0"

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
      echo "    ! go-librespot: Download fehlgeschlagen oder Prüfsumme falsch – Spotify über Music Assistant geht so nicht"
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
      echo "    ! cliairplay nicht geladen – nur das Senden an AirPlay-Lautsprecher fehlt"
    fi
    rm -rf "$tmp2"
  fi
  chown -R soundpi:soundpi "$MA"
  cmd_check
}

case "${1:-}" in
  install) cmd_install ;;
  check) cmd_check ;;
  *) die "Aufruf: ma-native.sh install | check" ;;
esac
