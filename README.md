# Soundpi – smarter Lautsprecher mit Touch-Display

Raspberry Pi 4 + WM8960 Audio HAT + 7"-Touch-Display (1024×600) als eigenständiger
Lautsprecher: **Spotify Connect, AirPlay, Webradio, eigene Musik** – bedienbar per Touch
und per **Sprache, komplett offline** (kein Google, keine Amazon-Cloud).

![Jetzt läuft](docs/screenshots/now.png)

| Ruhebildschirm | Radio | Sprachbefehl |
|---|---|---|
| ![](docs/screenshots/idle.png) | ![](docs/screenshots/radio.png) | ![](docs/screenshots/voice.png) |

## Installation

Voraussetzung: Raspberry Pi OS **64-bit mit Desktop** (Bookworm oder Trixie), Internet.

```bash
git clone https://github.com/wolfsrudel-gaming/audiopi.git ~/soundpi
cd ~/soundpi
sudo ./install.sh
```

Der Installer fragt vor jeder Systemänderung nach (`--yes` für ohne Rückfrage), sichert jede
geänderte Systemdatei als `<datei>.bak` und kann jederzeit erneut ausgeführt werden (= Update,
eigene Einstellungen bleiben). Danach einmal neu starten – fertig.

Optionen: `--no-voice` (ohne Sprachsteuerung), `--no-kiosk` (keine Vollbild-Oberfläche),
`--no-boot-config` (config.txt nicht anfassen). Entfernen: `sudo ./uninstall.sh`.

## Bedienen

- **Spotify / AirPlay:** Am Handy als Lautsprecher „Soundpi“ wählen. Titel, Cover und
  Fortschritt erscheinen auf dem Display.
- **Radio:** Sender antippen oder sagen. Sender in `/etc/soundpi/config.toml` anpassen.
- **Eigene Musik:** Dateien nach `/srv/soundpi/music` (bzw. `~/Musik`) kopieren – die Bibliothek
  aktualisiert sich automatisch.
- **Lautstärke:** Leiste unten ist immer sichtbar.
- **Timer:** Voreinstellungen antippen oder per Sprache.

### Sprachbefehle

Weckwort sagen (**„Hey Jarvis“**), Signalton abwarten, Befehl sprechen – oder auf das
Mikrofon-Symbol tippen.

| Was | Beispiele |
|---|---|
| Radio | „Spiel Deutschlandfunk“, „Spiel Radio Eins Live“, „Mach Radio an“ |
| Musik | „Spiel Musik“, „Spiel Queen“, „Spiel das Album Abbey Road“, „Spiel die Playlist Sonntag“ |
| Steuerung | „Stopp“, „Pause“, „Weiter“, „Nächstes Lied“, „Vorheriges Lied“ |
| Lautstärke | „Lauter“, „Viel leiser“, „Lautstärke auf vierzig“, „Stumm“ |
| Timer | „Stell einen Timer auf fünf Minuten“, „Timer eine halbe Stunde“, „Wie lange noch?“, „Timer abbrechen“ |
| Info | „Wie spät ist es?“, „Welches Datum haben wir?“, „Wie wird das Wetter morgen?“, „Was läuft gerade?“ |

Ein anderes Weckwort: in `config.toml` `wake_model = "alexa"` oder `"hey_mycroft"`, oder
`wake_engine = "vosk"` mit einem deutschen Wort in `vosk_wake_words` (z. B. „computer“;
braucht mehr CPU und ist weniger treffsicher). Das Mikrofon lässt sich unter **System**
abschalten – dann wird nichts aufgenommen.

## Wie es aufgebaut ist

```
 Handy ──Spotify──► raspotify ──┐                         ┌──────────── Display (Chromium-Kiosk)
 Handy ──AirPlay──► shairport ──┼─► ALSA "music" ─┐       │  HTTP + WebSocket
 Radio/Dateien ──► MPD ─────────┘  (Softvol,      ├─dmix─► WM8960 ─► Lautsprecher / 3,5 mm
                                     Ducking)     │
                   soundpi-core ─► ALSA "voice" ──┘       ▲
                     │  ▲  (Player, API, Assistent, Piper-TTS)
          Metadaten ─┘  │
                   soundpi-voice ◄── ALSA "mic" (dsnoop) ◄── WM8960-Mikrofone
                   (openWakeWord + Vosk, offline)
```

- **soundpi-core** (`soundpi/core.py`): Web-Oberfläche, REST/WebSocket-API, verwaltet die Quellen
  (pausiert die anderen, wenn eine startet), führt Sprachbefehle aus und antwortet mit Piper.
- **soundpi-voice** (`soundpi/voice.py`): Mikrofon → Weckwort → Spracherkennung → `POST /api/voice/command`.
  Zwei Erkenner laufen parallel (freier Text + fester Befehlswortschatz), das macht kurze
  Befehle wie „Stopp“ deutlich zuverlässiger.
- **ALSA statt PipeWire für den HAT:** Die Dienste laufen als Systemdienste ohne Desktop-Sitzung;
  dmix/dsnoop teilen die Karte. Musik läuft über einen eigenen Software-Regler, der beim
  Zuhören abgesenkt wird – die Sprachantwort bleibt laut.
- Alles Standarddienste (systemd, ALSA, MPD) – Snapcast und Home Assistant lassen sich später
  ergänzen. Die API (`/api/...`) ist die Andockstelle.

### Projektstruktur

```
install.sh / uninstall.sh   Installation, Update, Entfernen
soundpi/                    Python-Paket (core, voice, assistant, intents, player, sources/)
ui/                         Touch-Oberfläche (HTML/CSS/JS, ohne Build-Schritt)
config/                     Vorlagen: asound.conf, mpd.conf, shairport-sync.conf, raspotify, soundpi.toml
systemd/                    Dienste, tmpfiles, sudoers
scripts/                    kiosk.sh, mixer-setup.sh, audio-test.sh, status.sh, spotify-event.sh
tests/                      pytest (Befehlserkennung, API im Demo-Modus)
```

## Entwickeln am PC

```bash
pip install aiohttp python-mpd2 pytest
SOUNDPI_DEMO=1 python -m soundpi.core      # http://127.0.0.1:8080 – mit Demo-Titeln, ohne Audio
python -m pytest
```

Im Demo-Modus funktionieren Oberfläche, Timer, Wetter und die Befehlsauswertung (unter
**System → Testbefehle**). Änderungen auf den Pi bringen: `git pull && sudo ./install.sh`.

## Fehlersuche

| Problem | Prüfen |
|---|---|
| Kein Ton | `aplay -l` zeigt `wm8960soundcard`? Sonst Overlay in config.txt + Neustart. Dann `/opt/soundpi/scripts/audio-test.sh` |
| Ton nur leise | `alsamixer -c wm8960soundcard`: „Speaker“/„Headphone“ hoch, oder `sudo /opt/soundpi/scripts/mixer-setup.sh` |
| Weckwort reagiert schlecht | Mikro-Pegel in `alsamixer` (Capture), `wake_threshold` in config.toml anpassen |
| Display bleibt schwarz/Browser fehlt | `journalctl -u soundpi-core -n 50`; Kiosk-Start: `~/.config/autostart/soundpi-kiosk.desktop` |
| Gelbes Blitz-Symbol / Aussetzer | `vcgencmd get_throttled` ≠ `0x0` → Display separat mit 5 V versorgen |
| Überblick | `/opt/soundpi/scripts/status.sh` |

## Grenzen (bewusst)

- **Spotify** lässt sich lokal nur anzeigen, nicht pausieren/skippen (librespot bietet dafür keine
  Schnittstelle) – gesteuert wird in der Spotify-App. „Stopp“ per Sprache trennt Spotify nicht.
  Startet eine andere Quelle, wird Spotify getrennt.
- Sprachbefehle verstehen nur die oben genannten Muster (regelbasiert, offline). Freie Fragen
  („Wer war Goethe?“) gehen nicht – das ist ein Kandidat für Phase 3 mit Home Assistant.
- Das kleine Vosk-Modell versteht deutliche Sprache aus 1–3 m gut; bei Musik in voller Lautstärke
  wird es schwerer (die Musik wird beim Zuhören abgesenkt).
