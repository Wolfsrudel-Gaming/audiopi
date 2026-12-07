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
        # 0.0.0.0 = Oberfläche auch vom Handy/Laptop im selben Netz erreichbar (http://soundpi.local:8080)
        "http_host": "0.0.0.0",
        "http_port": 8080,
        "data_dir": "/var/lib/soundpi",
        # "home" = Lautsprecher im Zimmer, "car" = fest im Auto, "case" = Sound-Koffer,
        # "satellite" = Empfänger in einem weiteren Raum (siehe PROFILES unten)
        "profile": "home",
    },
    "audio": {
        # Soundkarte: der Installer trägt die erkannte Karte ein (wm8960soundcard, USB-Karte, "Headphones"
        # = Kopfhörerbuchse des Pi 4, "Loopback" = keine Karte, Ton nur über Bluetooth-Lautsprecher)
        "card": "wm8960soundcard",
        # Karte für Aufnahme/Mikrofon: "" = wie card, "none" = keine (Sprachsteuerung hört dann nichts)
        "capture_card": "",
        # Hardware-Lautstärke (wirkt auf Lautsprecher- und Kopfhörer-Ausgang)
        "master_control": "Playback",
        # Software-Regler aus asound.conf, nur für Musik (zum "Ducken" bei Sprache)
        "music_control": "Soundpi Music",
        # Karte, an der der Software-Regler hängt (leer = wie "card"; mit DSP: "Loopback")
        "music_control_card": "",
        "voice_device": "voice",
        "music_device": "music",
        "duck_percent": 25,
        "volume_step": 8,
        "max_volume": 100,
        "start_volume": 45,
        # Ausgang des Mischers ohne Klangprozessor: Die Datei legt pcm.soundpi_sink fest (HAT oder,
        # bei Bluetooth-Ausgang, der Loopback-Substream 2). Schreibt soundpi-core (btout.py).
        "sink_conf": "/etc/soundpi/asound-sink.conf",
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
    "bluetooth": {
        "enabled": True, "name": "", "pair_timeout": 120,
        # Hauptadapter für Handy-Kopplung/Sichtbarkeit ("hci0", "hci1" …; leer = hci0 bzw. der erste).
        # Weitere Adapter (USB-Stick) suchen mit und sind für Lautsprecher/Kopfhörer bevorzugt.
        "adapter": "",
        # Nach dem Start bekannte Handys von selbst verbinden (BlueZ tut das nach Kaltstart nicht)
        "autoconnect": True,
        # Nach dem Verbinden gleich "Play" ans Handy schicken
        "autoplay": False,
        # Bluetooth-Lautsprecher/-Kopfhörer als Ausgang (bluealsa -p a2dp-source + alsaloop).
        # Umschalten am Display: System → Bluetooth → „Ausgang“.
        "output": True,
        "loop_cmd": "alsaloop",
        "loop_opts": "-t 200000",        # 200 ms Puffer; bei Aussetzern 300000 … 500000
    },
    # Freisprechen: Der Soundpi ist die Freisprecheinrichtung des Handys (bluealsa -p hfp-hf).
    # Anruf-Ton über "voice" (ungeduckt), Mikrofon über "mic". Nur mit Bluetooth-Empfang.
    "handsfree": {
        "enabled": True,
        "speaker_device": "voice",
        "mic_device": "mic",
        "ring": True,                    # Klingelton über den Lautsprecher
    },
    # Klangprozessor CamillaDSP: Equalizer, Loudness, Weichen, Laufzeit, Begrenzer.
    # Alle Quellen -> ALSA "music"/"voice" -> dmix auf Loopback -> CamillaDSP -> DAC.
    "dsp": {
        "enabled": False,
        "url": "ws://127.0.0.1:1234",
        # Wird von soundpi-core geschrieben, von CamillaDSP beim Start gelesen (JSON ist gültiges YAML)
        "config_file": "/var/lib/soundpi/camilladsp.yml",
        "samplerate": 48000,
        "chunksize": 1024,
        "capture_device": "hw:Loopback,1,0",
        "capture_format": "S32_LE",
        # Der DAC. WM8960: "hw:wm8960soundcard,0"; USB-DAC z. B. "hw:DAC,0"
        "playback_device": "hw:wm8960soundcard,0",
        # WM8960: S32_LE (gleiche Wortbreite wie die Mikrofon-Aufnahme, siehe asound-dsp.conf).
        # Leer = CamillaDSP wählt selbst; USB-DACs brauchen oft "S16_LE" oder "S24_3_LE".
        "playback_format": "S32_LE",
        # Layout der Ausgänge: "stereo" (2), "stereo_sub" (4: L R Sub Sub; alter Name "front_sub"),
        # "front_rear" (4: VL VR HL HR), "front_rear_sub" (6), "two_way" (4: TT-L TT-R HT-L HT-R),
        # "two_way_sub" (6), "three_way" (6: TT MT HT). Alles hier ist nur der Startwert –
        # am Display geändert landet es in <data_dir>/dsp.json unter "hw".
        "layout": "stereo",
        # Kanäle der Karte (0 = so viele wie das Layout braucht) und Zuordnung logischer
        # Ausgang -> physischer Kanal (leer = 1:1), z. B. [0, 1, 4, 5]
        "playback_channels": 0,
        "playback_map": [],
        # Quelle: "player" = Loopback (alle Soundpi-Quellen), "live" = Line-In einer Karte
        "source": "player",
        # Live-Eingang: Gerät, Format, Kanalzahl, welche Kanäle links/rechts sind, Blockgröße
        # (dieselbe Karte wie playback_device: ein Takt, Latenz ~ 2*chunksize/samplerate)
        "live": {"device": "", "format": "", "channels": 2, "left": 0, "right": 1, "chunksize": 256},
        # Lautstärke 1 % ... 100 % = min_db ... max_db am Main-Fader (0 % = stumm)
        "min_db": -49.5,
        "max_db": 0.0,
        "service": "soundpi-camilladsp",
    },
    # Beamer-/Party-Bild unter /screen (Cover, Visualisierung, Liedtexte, Ankündigungen, Diaschau).
    # pictures_dir = Fotos für die Diaschau; lyrics = Liedtexte von LRCLIB holen (Internet);
    # server = Adresse der Zentrale, wenn dieser Pi nur das Bild zeigt (Profil "screen").
    "screen": {
        "pictures_dir": "/srv/soundpi/pictures",
        "lyrics": True,
        "server": "",
    },
    # DJ-Modus: Mixxx (Paket) mit USB-Controller, Start am Display (System → DJ-Modus). Baustein
    # "dj" des Installers (sudo ./install.sh --dj). Audio läuft über den Controller (Master + Vorhören)
    # oder, ohne eigenes Interface, über das Soundpi-Gerät "music".
    "dj": {
        "enabled": False,
        "music_dir": "/srv/soundpi/music",
        "stream_port": 8097,      # Mixxx-Übertragung (Icecast-kompatibel) an den Beamer; 0 = freier Port
        "stream_host": "0.0.0.0",
        "stream_always": False,   # Empfänger auch ohne Baustein DJ-Modus starten (Mixxx auf einem Laptop)
    },
    # Betrieb im Auto: Zündung, Verstärker-Freigabe, Lenkstock-Fernbedienung, Fahrsperre.
    # Die GPIOs bedient der eigene Dienst soundpi-car (System-Python + lgpio).
    "car": {
        "enabled": False,
        "gpio_chip": 0,
        # Zündplus über Optokoppler -> GPIO. -1 = nicht angeschlossen (dann gilt "immer an")
        "ignition_pin": 27,
        "ignition_active_low": True,
        "ignition_debounce": 3.0,     # s; Zubehör-Plus fällt beim Anlassen kurz weg
        "shutdown_delay": 30,         # s Nachlauf nach "Zündung aus", dann Herunterfahren
        "shutdown_extend": 600,       # s für die Taste "noch 10 Minuten an lassen"
        # Selbsthaltung der Stromversorgung: Diesen Pin schaltet der KERNEL beim Ausschalten
        # (dtoverlay=gpio-poweroff in config.txt, vom Installer eingetragen), nicht der Dienst.
        "hold_pin": 24,
        # Verstärker-Einschaltleitung (Remote). -1 = nicht angeschlossen
        "amp_pin": 25,
        "amp_active_low": False,
        "amp_on_delay": 1.0,          # s nach "Ton bereit" (knackfrei)
        # Fahrlicht (Radiostecker A6) über Optokoppler -> Nachtmodus. -1 = aus
        "light_pin": -1,
        "light_active_low": True,
        # Tag/Nacht: "auto" (Lichtsignal, sonst Uhrzeit), "day", "night"
        "theme": "auto",
        "night_from": "18:30",
        "night_to": "07:00",
        # Fahrsperre: bei Zündung an nur die Fahr-Ansicht; Entsperren nur bewusst im Stand
        "driving_lock": True,
        # true = kein Zündsignal: die Fahr-Ansicht wird am Display ein- und ausgeschaltet (Koffer)
        "manual": False,
        # Beim Start die zuletzt gehörte Quelle fortsetzen
        "resume": True,
        "start_volume_max": 40,       # nach dem Start nie lauter als das
        # Lenkstock-Fernbedienung (Renault, 3x3-Schaltmatrix), siehe docs/auto
        "steering": {
            "enabled": False,
            "cols": [5, 6, 26],
            "rows": [22, 23, 16],
            # "Spalte,Zeile" -> Taste; Rad = drei Kontakte einer Spalte/Zeile (am Auto ausmessen)
            "keys": {"0,0": "vol_up", "0,1": "vol_down", "0,2": "mute",
                     "1,0": "source_right", "1,1": "source_left", "1,2": "ok"},
            "wheel": ["2,0", "2,1", "2,2"],
            "wheel_invert": False,
            "long_press": 0.8,
            "repeat": 0.25,          # s; Wiederholung beim Halten (Lautstärke)
            "max_hold": 10.0,        # s; länger "gedrückt" = hängende Taste, keine Wiederholung mehr (0 = aus)
        },
        # Tasten-Aktionen (Name -> Aktion), getrennt für kurz und lang
        "actions": {
            "vol_up": "volume_up", "vol_down": "volume_down", "mute": "mute",
            "source_right": "next_source", "source_left": "prev_source", "ok": "toggle",
            "wheel_up": "next", "wheel_down": "prev",
            "ok_long": "voice", "mute_long": "pause",
            "source_right_long": "next_favorite", "source_left_long": "prev_favorite",
        },
        # Lautstärke mit dem Tempo anheben (braucht USB-GPS + gpsd)
        "speed_volume": {"enabled": False, "gpsd_host": "127.0.0.1", "gpsd_port": 2947,
                         "start_kmh": 40, "db_per_kmh": 0.1, "max_db": 8.0},
    },
    # Multiroom über Snapcast. "server" = diese Zentrale verteilt ihre Musik an alle Räume (und
    # spielt selbst über einen lokalen Empfänger mit, sonst wäre sie nicht synchron),
    # "client" = dieser Soundpi ist Empfänger. Umstellen mit: sudo ./install.sh --multiroom …
    "multiroom": {
        "role": "off",
        "server": "",            # nur Empfänger: Name/IP der Zentrale (leer = automatisch finden)
        "client_id": "",         # eigene Kennung beim Server (leer = soundpi-<Rechnername>)
        "rpc_url": "",           # Steuer-Schnittstelle des Servers (leer = Standard, Port 1780)
        "latency_ms": 0,         # Ausgleich für diesen Raum (z. B. Bluetooth-/Funk-Strecke dahinter)
        "buffer_ms": 600,        # Puffer des Servers; ESP32 ohne PSRAM schaffen höchstens ~750 ms
    },
    # Einmessen: Messmikrofon und Pegel. Das Mikrofon ist ein ALSA-Aufnahmegerät
    # ("mic" = die Mikrofone des HAT; USB-Mikro/-Interface z. B. "plughw:CARD=USB,DEV=0").
    "measure": {
        "mic_device": "mic",
        "mic_channel": 0,
        "mic_channels": 2,
        "mic_format": "S16_LE",
        "calibration": "flat",   # Name einer Kalibrierdatei (config/mics oder <data_dir>/mics)
        "level_db": -30.0,       # Lautstärke während der Messung (Main-Fader)
        "play_device": "voice",
    },
    # WLAN/Hotspot (NetworkManager). Bei getakteter Verbindung keine automatischen Updates.
    # Eigenes WLAN (Access Point) für Orte ohne Router: Name/Passwort; leeres Passwort = festes
    # Geräte-Passwort "soundpi-NNNN" (aus Rechnername/MAC abgeleitet, siehe net.py). Ist der Pi
    # hotspot_fallback_after Sekunden nach dem Start weder per WLAN noch Kabel verbunden, spannt
    # er das eigene WLAN von selbst auf (hotspot_fallback). Pi-Adresse im eigenen WLAN: 10.42.0.1.
    "network": {"manage": True, "poll": 15, "updates_on_metered": False,
                "hotspot_ssid": "Soundpi", "hotspot_password": "",
                "hotspot_fallback": True, "hotspot_fallback_after": 90},
    # USB-Stick mit Musik: wird nur lesend eingehängt
    "usb": {"mount_root": "/srv/soundpi/music/usb"},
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


# Abweichende Standardwerte je Profil. Die Datei config.toml hat immer das letzte Wort.
PROFILES: dict = {
    "home": {},
    "car": {
        "general": {"name": "Soundpi Auto"},
        "audio": {"music_control_card": "Loopback", "start_volume": 30},
        "dsp": {"enabled": True},
        "car": {"enabled": True},
        "ui": {"idle_clock_after": 0, "dim_after": 0},
        "weather": {"enabled": False},
    },
    # Sound-Koffer: tragbar, wechselnde Soundkarten, mal Veranstaltung, mal Auto, mal Radio.
    # Kein Zündsignal, keine GPIO-Schaltung – die Fahr-Ansicht schaltet man am Display ein.
    "case": {
        "general": {"name": "Soundpi Koffer"},
        "audio": {"music_control_card": "Loopback", "start_volume": 30},
        "dsp": {"enabled": True},
        "car": {"enabled": True, "manual": True, "ignition_pin": -1, "hold_pin": -1, "amp_pin": -1,
                "resume": False},
        "ui": {"idle_clock_after": 0, "dim_after": 0},
    },
    # Zweit-Pi als Empfänger in einem weiteren Raum (eigene Quellen bleiben nutzbar)
    "satellite": {
        "general": {"name": "Soundpi Raum"},
        "multiroom": {"role": "client"},
    },
    # Beamer-Pi: zeigt im Kiosk das Party-Bild (/screen) der Zentrale; eigene Quellen bleiben nutzbar,
    # Ton optional als Multiroom-Empfänger an den Lautsprechern des Beamers/Fernsehers.
    "screen": {
        "general": {"name": "Soundpi Beamer"},
        "voice": {"enabled": False},
        "bluetooth": {"enabled": False},
        "music_assistant": {"enabled": False},
        "weather": {"enabled": False},
    },
    # Vollpaket: alles installiert (sudo ./install.sh --profile full), die Betriebsart wird am
    # Display gewählt (System → Betriebsart). Verhält sich wie der Koffer: Klangprozessor an,
    # Fahr-Ansicht per Schalter, Multiroom-Zentrale nur, wenn am Display eingeschaltet.
    "full": {
        "audio": {"music_control_card": "Loopback", "start_volume": 35},
        "dsp": {"enabled": True},
        "car": {"enabled": True, "manual": True, "ignition_pin": -1, "hold_pin": -1, "amp_pin": -1,
                "resume": False},
    },
}

# Betriebsarten, die sich am Display umschalten lassen (scripts/mode.sh -> install.sh --update)
MODES: dict = {
    "home": "Lautsprecher zuhause",
    "car": "Autoradio (Zündung, Verstärker, Fahr-Ansicht)",
    "case": "Sound-Koffer (Soundkarte wählbar, Live-Eingang)",
    "satellite": "Empfänger in einem weiteren Raum",
    "full": "Vollpaket (alles an, Auswahl am Display)",
    "screen": "Beamer-Pi (zeigt das Party-Bild der Zentrale)",
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def defaults(profile: str = "home") -> dict:
    """Standardwerte eines Profils (für Tests und für den Demo-Modus)."""
    cfg = _merge(DEFAULTS, PROFILES[profile])
    cfg["general"]["profile"] = profile
    return cfg


def load(path: str | None = None) -> dict:
    path = path or os.environ.get("SOUNDPI_CONFIG", DEFAULT_PATH)
    cfg = copy.deepcopy(DEFAULTS)
    p = Path(path)
    if p.is_file():
        try:
            with p.open("rb") as fh:
                user = tomllib.load(fh)
            profile = str(user.get("general", {}).get("profile", "home"))
            if profile not in PROFILES:
                log.error("Unbekanntes Profil '%s', nutze 'home'", profile)
                profile = "home"
            cfg = _merge(_merge(cfg, PROFILES[profile]), user)
            cfg["general"]["profile"] = profile
            log.info("Konfiguration geladen: %s (Profil %s)", p, profile)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            log.error("Konfiguration %s fehlerhaft, nutze Standardwerte: %s", p, exc)
    else:
        log.warning("Keine Konfiguration unter %s, nutze Standardwerte", p)
        profile = os.environ.get("SOUNDPI_PROFILE", "home")
        if profile in PROFILES:
            cfg = defaults(profile)
    return cfg
