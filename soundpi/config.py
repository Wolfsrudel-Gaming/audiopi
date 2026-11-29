"""Konfiguration laden: Standardwerte + /etc/soundpi/config.toml."""

from __future__ import annotations

import copy
import logging
import os
import tomllib
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULT_PATH = "/etc/soundpi/config.toml"

DEFAULTS: dict = {
    "general": {
        "name": "Soundpi",
        # 127.0.0.1 = nur das Display. 0.0.0.0 = auch vom Handy im WLAN erreichbar.
        "http_host": "127.0.0.1",
        "http_port": 8080,
        "data_dir": "/var/lib/soundpi",
    },
    "audio": {
        "card": "wm8960soundcard",
        # Hardware-Lautstärke (wirkt auf Lautsprecher- und Kopfhörer-Ausgang)
        "master_control": "Playback",
        # Software-Regler aus asound.conf, nur für Musik (zum "Ducken" bei Sprache)
        "music_control": "Soundpi Music",
        "voice_device": "voice",
        "music_device": "music",
        "duck_percent": 25,
        "volume_step": 8,
        "max_volume": 100,
        "start_volume": 45,
    },
    "mpd": {"host": "127.0.0.1", "port": 6600},
    "airplay": {
        "metadata_pipe": "/run/soundpi/shairport-metadata",
        "dbus_dest": "org.gnome.ShairportSync",
    },
    "spotify": {"service": "raspotify"},
    "music_assistant": {
        "enabled": True,
        "url": "http://127.0.0.1:8095",
        "token_file": "/var/lib/soundpi/ma-token",
        "credentials_file": "/etc/soundpi/music-assistant.txt",
        "player_provider": "squeezelite",
        "player_name": "Soundpi",
        # Reihenfolge = Vorrang bei "Spiel …" ohne Dienstangabe
        "services": ["spotify", "tidal", "ytmusic"],
    },
    "bluetooth": {"enabled": True, "name": "", "pair_timeout": 120},
    # Push-Meldung neuer Versionen (GitHub Action -> ntfy -> Pi); Kanalname in /etc/soundpi/update-topic
    "update": {"push": True, "push_server": "https://ntfy.sh"},
    "voice": {
        "enabled": True,
        # "openwakeword" (genauer) oder "vosk" (ohne Zusatzpakete)
        "wake_engine": "openwakeword",
        "wake_model": "hey_jarvis",
        "wake_threshold": 0.5,
        "vosk_wake_words": ["computer"],
        "vosk_model": "/opt/soundpi/models/vosk-de",
        "piper_model": "/opt/soundpi/models/piper/de_DE-thorsten-medium.onnx",
        "piper_bin": "/opt/soundpi/venv/bin/piper",
        "mic_device": "mic",
        "command_timeout": 7.0,
        "silence_timeout": 1.2,
    },
    "ui": {
        "idle_clock_after": 90,   # Sekunden ohne Wiedergabe -> Uhr-Anzeige
        "dim_after": 600,         # Sekunden ohne Berührung -> Display abdunkeln
        "accent": "#5eead4",
    },
    "weather": {"enabled": True, "place": "Berlin", "latitude": 52.52, "longitude": 13.41},
    "radio": [
        {"name": "Deutschlandfunk", "aliases": ["dlf", "deutschland funk"],
         "url": "https://st01.sslstream.dlf.de/dlf/01/128/mp3/stream.mp3"},
        {"name": "Deutschlandfunk Kultur", "aliases": ["kultur", "dlf kultur"],
         "url": "https://st02.sslstream.dlf.de/dlf/02/128/mp3/stream.mp3"},
        {"name": "Deutschlandfunk Nova", "aliases": ["nova"],
         "url": "https://st03.sslstream.dlf.de/dlf/03/128/mp3/stream.mp3"},
        {"name": "1LIVE", "aliases": ["eins live", "einslive", "one live"],
         "url": "https://wdr-1live-live.icecastssl.wdr.de/wdr/1live/live/mp3/128/stream.mp3"},
        {"name": "SWR3", "aliases": ["swr drei", "s w r drei"],
         "url": "https://liveradio.swr.de/sw282p3/swr3/play.mp3"},
        {"name": "Bayern 3", "aliases": ["bayern drei"],
         "url": "https://dispatcher.rndfnk.com/br/br3/live/mp3/mid"},
        {"name": "FluxFM", "aliases": ["flux", "flux fm"],
         "url": "https://streams.fluxfm.de/live/mp3-320/audio/"},
    ],
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load(path: str | None = None) -> dict:
    path = path or os.environ.get("SOUNDPI_CONFIG", DEFAULT_PATH)
    cfg = copy.deepcopy(DEFAULTS)
    p = Path(path)
    if p.is_file():
        try:
            with p.open("rb") as fh:
                cfg = _merge(cfg, tomllib.load(fh))
            log.info("Konfiguration geladen: %s", p)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            log.error("Konfiguration %s fehlerhaft, nutze Standardwerte: %s", p, exc)
    else:
        log.warning("Keine Konfiguration unter %s, nutze Standardwerte", p)
    return cfg
