# Soundpi – smarter Lautsprecher mit Touch-Display

Raspberry Pi 4 + WM8960 Audio HAT + 7"-Touch-Display (1024×600) als eigenständiger
Lautsprecher: **Spotify, Tidal, YouTube Music, AirPlay, Bluetooth, Webradio, eigene Musik** –
bedienbar per Touch und per **Sprache, komplett offline** (kein Google, keine Amazon-Cloud).

Daraus ist eine **Audio-Zentrale** geworden, die sich in vier Rollen installieren lässt
(`--profile`): **Zuhause** (`home`), **Autoradio** (`car`, Renault Kangoo mit Zündung, Fahr-Ansicht,
Lenkradtasten), **Sound-Koffer** (`case`, tragbar, USB-Interface, Einmessen auf Veranstaltungen,
am Autoradio-AUX) und **Satellit** (`satellite`, Multiroom-Empfänger für weitere Räume). Dazu:
Klangprozessor (CamillaDSP) mit Equalizer, aktiven Weichen bis 8 Kanäle und Laufzeitkorrektur,
**Einmessen** mit beliebigem Mikrofon, **Multiroom** über Snapcast (auch ESP32 an alten Boxen).
Baupläne und Hintergründe: [docs/](docs/README.md).

![Jetzt läuft](docs/screenshots/now.png)

| Streaming | Suche | Ruhebildschirm |
|---|---|---|
| ![](docs/screenshots/streaming.png) | ![](docs/screenshots/keyboard.png) | ![](docs/screenshots/idle.png) |
| **Radio** | **Sprachbefehl** | **Bluetooth** |
| ![](docs/screenshots/radio.png) | ![](docs/screenshots/voice.png) | ![](docs/screenshots/bluetooth.png) |
| **Kindermodus** | **Kindermodus: Ruhebild** | **Kachel für Kinder anlegen** |
| ![](docs/screenshots/kids.png) | ![](docs/screenshots/kids-calm.png) | ![](docs/screenshots/kids-add.png) |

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
`--no-boot-config` (config.txt nicht anfassen), `--no-streaming` (ohne Music Assistant),
`--no-tidal` (ohne Tidal Connect), `--no-bluetooth`, `--no-auto-update`. Entfernen: `sudo ./uninstall.sh`.

Rollen und Erweiterungen:

| Aufruf | Ergebnis |
|---|---|
| `sudo ./install.sh` | Zuhause (Standard): Lautsprecher mit Display, Sprache, Streaming |
| `sudo ./install.sh --dsp` | zusätzlich Klangprozessor (CamillaDSP: Equalizer, Weichen, Laufzeit, Einmessen) – Seite **Klang** (`/sound`) |
| `sudo ./install.sh --profile car` | Autoradio: Fahr-Ansicht als Startseite, Dienst `soundpi-car` (Zündung, Verstärker-Freigabe, Lenkradtasten), Klangprozessor an – [docs/auto](docs/auto/README.md) |
| `sudo ./install.sh --profile case` | Sound-Koffer: Klangprozessor an, Soundkarte und Live-Eingang am Display wählbar, Fahr-Ansicht per Schalter – [docs/koffer](docs/koffer/README.md) |
| `sudo ./install.sh --multiroom server` | dieser Soundpi wird Multiroom-Zentrale (Snapcast) – [docs/multiroom](docs/multiroom/README.md) |
| `sudo ./install.sh --profile satellite --multiroom-server soundpi.local` | Empfänger in einem weiteren Raum (zweiter Pi; ESP32-Variante siehe Doku) |

Die Auswahl wird in `/etc/soundpi/install.conf` gemerkt; ein erneuter Aufruf ohne Optionen ist
ein Update mit denselben Einstellungen.

### Automatische Updates

Der Soundpi spielt neue Versionen selbst ein – aber nie, während jemand ihn benutzt:

- **Nur nach 5 Minuten Ruhe:** keine Musik (egal welche Quelle) und keine Berührung am Display
  (Eltern- oder Kinderansicht) und kein Sprachbefehl in den letzten 5 Minuten.
- **Alle 10 Minuten** ein winziger Abgleich mit GitHub (lädt nur, wenn es wirklich Neues gibt).
- **Sofort-Meldung (optional):** Bei jedem Push auf GitHub meldet eine GitHub Action die neue
  Version über einen geheimen [ntfy](https://ntfy.sh)-Kanal; der Soundpi lauscht darauf und prüft sofort.
  Einrichtung einmalig: Am Display unter **System → Updates** steht der Kanalname. Im GitHub-Repo
  unter *Settings → Secrets and variables → Actions* ein Secret **`SOUNDPI_NTFY_TOPIC`** mit diesem
  Namen anlegen. (Eigener ntfy-Server: Variable `SOUNDPI_NTFY_SERVER` in GitHub und
  `push_server` unter `[update]` in `/etc/soundpi/config.toml`.)
- **Sicher:** keine Änderungen an Boot-Dateien, kein automatischer Neustart; deine Auswahl bei der
  Installation und alle Einstellungen bleiben. Startet der Soundpi nach einem Update nicht sauber,
  wird automatisch die vorige Version wiederhergestellt und die fehlerhafte nicht erneut versucht.
- Am Display unter **System → Updates**: Version, Ergebnis, Automatik an/aus,
  „Jetzt nach Updates suchen“ (spielt sofort ein, auch wenn gerade Musik läuft).
- Von Hand: `sudo /opt/soundpi/scripts/auto-update.sh --now`, Protokoll:
  `journalctl -u soundpi-update -u soundpi-update-now -u soundpi-update-listen`.
- Ist das GitHub-Repo privat, muss der Pi sich ohne Rückfrage anmelden können – einmal:
  `git config --global credential.helper store && git -C ~/soundpi pull` (Token eingeben).
- Lokale Änderungen im Ordner `~/soundpi` blockieren das automatische Update (wird am Display angezeigt).

### WLAN und Adresse im Heimnetz

Am Display **System → Netz / WLAN**: „Netze suchen“, Netz antippen, **Verbinden** (Passwort über
die Bildschirmtastatur), gespeicherte Netze vergessen oder als **getaktet** markieren
(Handy-Hotspot: dann keine automatischen Updates). Die Karte zeigt die aktuelle Adresse und den
Namen `http://<hostname>.local`, unter dem Soundpi vom Handy oder PC erreichbar ist.

Der Installer ändert **nichts** an WLAN, Hostname oder IP: er nutzt den NetworkManager, den
Raspberry Pi OS mitbringt, nur lesend und über `scripts/wifi.sh` (sudo, nur WLAN-Profile). Eine
feste Adresse vergibt man am besten als **DHCP-Reservierung im Router** (FRITZ!Box: Heimnetz →
Netzwerk → Gerät → „immer die gleiche IPv4-Adresse zuweisen“). Was der Installer am Netz
zusätzlich einrichtet: Docker (Netzbrücke `docker0`, 172.17.0.0/16 – kollidiert nur, wenn das
Heimnetz denselben Bereich nutzt) und Avahi (für `.local`-Namen).

### Umzug auf einen anderen Pi (z. B. Pi 4 → Pi 5)

Das 64-bit-Raspberry-Pi-OS-Image startet auf Pi 4 und Pi 5 gleichermaßen; der Datenträger
(microSD oder USB) kann umgesteckt werden. Vorher: `sudo apt full-upgrade` auf dem alten Pi
(Kernel und Firmware aktuell), Image sichern. Danach auf dem neuen Pi `sudo ./install.sh`
erneut ausführen (gleiche Auswahl aus `install.conf`), damit Dienste und Overlay zur Hardware
passen. Am Pi 5 beachten: 5-V/5-A-Netzteil, sonst liefert der USB nur 600 mA (Display mit
eigenem Netzteil versorgen); der WM8960-HAT ist am Pi 5 **ungetestet**; Fahrzeug-Dienst:
`[car] gpio_chip = 4`.

### Einmalig: Streaming-Konten verbinden

Spotify, Tidal und YouTube Music laufen über [Music Assistant](https://www.music-assistant.io/)
(Docker, installiert der Installer). Die Konten verbindest du einmal am Handy oder PC:

1. Am Display **System → Streaming-Konten → Konten verbinden …** antippen – dort stehen
   Adresse (`http://<IP>:8095`) und Zugangsdaten.
2. Im Browser anmelden → *Einstellungen → Musikanbieter* → Spotify, Tidal, YouTube Music hinzufügen
   und jeweils mit deinem (Premium-)Konto anmelden.
3. Fertig: Playlists, Alben und Künstler erscheinen am Display unter **Streaming**.

YouTube Music hat keine offizielle Schnittstelle. Music Assistant braucht dafür ein Browser-Cookie
(und ggf. ein „PO-Token“), siehe [Anleitung](https://www.music-assistant.io/music-providers/youtube-music/).
Diese Anmeldung läuft gelegentlich ab und muss dann erneuert werden.

## Bedienen

- **Streaming (Spotify, Tidal, YouTube Music):** Am Display unter **Streaming** Playlists/Alben
  antippen oder suchen (Bildschirmtastatur) – oder per Sprache. Spielt direkt auf dem Soundpi,
  das Handy wird nicht gebraucht.
- **Vom Handy senden:**
  - Spotify-App → Geräte → „Soundpi“ (Spotify Connect)
  - Tidal-App → Gerät auswählen → „Soundpi“ (Tidal Connect, inoffiziell; ohne Titelanzeige)
  - **Bluetooth** (z. B. YouTube Music am Android-Handy): einmal **System → Bluetooth → Handy
    koppeln** antippen (oder „Bluetooth koppeln“ sagen), dann am Handy „Soundpi“ wählen.
    Danach verbindet sich das Handy direkt. Titel, Play/Pause und Skip gehen auch am Display.
  - AirPlay (iPhone/Mac): „Soundpi“ wählen.
- **Radio:** Sender antippen oder sagen. Sender in `/etc/soundpi/config.toml` anpassen.
- **Eigene Musik:** Dateien nach `/srv/soundpi/music` (bzw. `~/Musik`) kopieren – die Bibliothek
  aktualisiert sich automatisch.
- **Lautstärke:** Leiste unten ist immer sichtbar.
- **Timer:** Voreinstellungen antippen oder per Sprache.

### Kindermodus

Eine zweite, ganz einfache Oberfläche für kleine Kinder (gedacht ab ca. 2–3 Jahren):

- **Bis zu 6 große Bildkacheln**, die du festlegst: Radiosender, Alben/Künstler aus der eigenen
  Musik oder Playlists/Alben aus Spotify, Tidal, YouTube Music. Antippen → Musik läuft.
  Dazu große Knöpfe für Pause, Weiter, Leiser/Lauter. Kein Text, kein Blättern, keine Suche.
- **Bedienen statt fesseln:** Nach 15 Sekunden ohne Berührung wird der Bildschirm zu einem ruhigen,
  dunklen Bild (nur ein schwaches Symbol der laufenden Kachel). Keine Animationen, kein Video,
  kein Fortschrittsbalken.
- **Kleinkind-fest:** Mehrfaches Tippen startet nichts neu, mehrere Finger gleichzeitig werden
  ignoriert, Lautstärke ist begrenzt (Standard 50 %, gilt auch für Handy-Streaming und Sprache).
- **Schlaf-Timer** (optional): Musik blendet nach X Minuten sanft aus.
- **Sprachsteuerung** ist im Kindermodus standardmäßig aus.

So richtest du ihn ein:

1. Unter **Radio, Musik oder Streaming** eine Kachel **gedrückt halten** → „Für Kinder: als Kachel
   hinzufügen“. Unter **System → Kindermodus** Reihenfolge, Bildsymbol (Tiere, Fahrzeuge …),
   Höchstlautstärke, Schlaf-Timer und Ruhebild einstellen.
2. Oben auf **🧸 Kindermodus** tippen. Der Modus bleibt auch nach einem Neustart aktiv.
3. **Zurück:** das kleine Schloss oben rechts **3 Sekunden gedrückt halten** und eine kurze
   Rechenaufgabe lösen.

### Sprachbefehle

Weckwort sagen (**„Hey Jarvis“**), Signalton abwarten, Befehl sprechen – oder auf das
Mikrofon-Symbol tippen.

| Was | Beispiele |
|---|---|
| Radio | „Spiel Deutschlandfunk“, „Spiel Radio Eins Live“, „Mach Radio an“ |
| Musik | „Spiel Musik“, „Spiel Queen“, „Spiel das Album Abbey Road“, „Spiel die Playlist Sonntag“ |
| Streaming | „Spiel Queen auf Spotify“, „Spiel Adele auf Tidal“, „Spiel die Playlist Chill bei YouTube Music“ |
| Bluetooth | „Bluetooth koppeln“, „Bluetooth trennen“ |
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
 Spotify/Tidal/YT Music ─► Music Assistant ─► Squeezelite ─┐
 Handy ──Tidal Connect──► tidal-connect (Docker) ──────────┤
 Handy ──Bluetooth──────► bluez-alsa ──────────────────────┤      ┌──── Display (Chromium-Kiosk)
 Handy ──Spotify──► raspotify ──┐                          │      │  HTTP + WebSocket
 Handy ──AirPlay──► shairport ──┼─► ALSA "music" ◄─────────┘      │
 Radio/Dateien ──► MPD ─────────┘  (Softvol,      ┐               │
                                     Ducking)     ├─dmix─► WM8960 ─► Lautsprecher / 3,5 mm
                                     Ducking)     │
                   soundpi-core ─► ALSA "voice" ──┘       ▲
                     │  ▲  (Player, API, Assistent, Piper-TTS)
          Metadaten ─┘  │
                   soundpi-voice ◄── ALSA "mic" (dsnoop) ◄── WM8960-Mikrofone
                   (openWakeWord + Vosk, offline)
```

- **soundpi-core** (`soundpi/core.py`): Web-Oberfläche, REST/WebSocket-API, verwaltet die Quellen
  (pausiert die anderen, wenn eine startet), führt Sprachbefehle aus und antwortet mit Piper.
- **Music Assistant** (Docker, `soundpi-music-assistant`): hält die Streaming-Konten; spielt auf
  dem Player „Soundpi“ (`soundpi-squeezelite` → ALSA „music“). soundpi-core spricht dessen
  WebSocket-API über einen eigenen kleinen Client (`soundpi/ma_client.py`, läuft ab Python 3.11).
- **Bluetooth** (`soundpi/sources/bluetooth.py`): Ton über bluez-alsa, Titel/Steuerung über
  BlueZ (AVRCP). Gekoppelt wird nur im Kopplungsmodus (2 Minuten), danach gilt das Gerät als vertraut.
- **soundpi-voice** (`soundpi/voice.py`): Mikrofon → Weckwort → Spracherkennung → `POST /api/voice/command`.
  Zwei Erkenner laufen parallel (freier Text + fester Befehlswortschatz), das macht kurze
  Befehle wie „Stopp“ deutlich zuverlässiger.
- **ALSA statt PipeWire für den HAT:** Die Dienste laufen als Systemdienste ohne Desktop-Sitzung;
  dmix/dsnoop teilen die Karte. Musik läuft über einen eigenen Software-Regler, der beim
  Zuhören abgesenkt wird – die Sprachantwort bleibt laut.
- **Klangprozessor** (`soundpi/dsp/`, optional): Alle Quellen spielen auf eine Loopback-Karte,
  [CamillaDSP](https://github.com/HEnquist/camilladsp) liest sie, filtert (Equalizer, Presets,
  Loudness, Hochpass, Weichen, Laufzeit, Polung, bis zu 24 parametrische Filter, Begrenzer) und
  spielt auf den gewählten DAC – vom HAT bis zum 8-Kanal-USB-Interface. Die Lautstärke ist dann
  dessen Hauptregler. Konfiguration wird aus `dsp.json` erzeugt und live nachgeladen.
- **Einmessen** (`soundpi/measure/`): Sweep über den Klangprozessor, Aufnahme über ein beliebiges
  Mikrofon, Frequenzgang/Laufzeit/Polung, Auto-EQ-Vorschlag, Kalibrierkurven – [docs/einmessen](docs/einmessen/README.md).
- **Auto** (`soundpi/car/`, Profil `car`/`case`): Fahr-Ansicht `/car`, Favoriten, Tag/Nacht,
  Fahrsperre; der Root-Dienst `soundpi-car` bedient GPIOs (Zündung, Verstärker, Lenkrad-Matrix)
  und spricht nur über die lokale API mit dem Core.
- **Multiroom** (`soundpi/multiroom.py`): Snapcast-Server auf der Zentrale, Empfänger auf Pis oder
  ESP32; Räume und Lautstärken unter **Klang → Räume**.
- Alles Standarddienste (systemd, ALSA, MPD, Snapcast) – Home Assistant lässt sich später
  ergänzen. Die API (`/api/...`) ist die Andockstelle.

### Projektstruktur

```
install.sh / uninstall.sh   Installation, Update, Entfernen
soundpi/                    Python-Paket (core, voice, assistant, intents, player, sources/,
                              dsp/ Klangprozessor, measure/ Einmessen, car/ Fahrzeug, multiroom, net, usb)
ui/                         Touch-Oberfläche (HTML/CSS/JS, ohne Build-Schritt); car.* Fahr-Ansicht,
                              sound.* Klang, kids.* Kindermodus, osk.js Bildschirmtastatur
config/                     Vorlagen: asound*.conf (mit/ohne DSP, Multiroom), mpd, shairport-sync,
                              raspotify, snapserver, soundpi*.toml, mics/ Mikrofon-Kurven
systemd/                    Dienste (core, voice, camilladsp, car, update), tmpfiles, sudoers
scripts/                    kiosk.sh, mixer-setup.sh, audio-test.sh, status.sh, wifi.sh, usb-music.sh, auto-update.sh
docs/                       Baupläne: hardware, koffer, einmessen, multiroom, auto
satellite/esp32/            ESP32-Satellit (Snapclient-Firmware einrichten)
tests/                      pytest (ohne Pi: Demo-Modus, nachgebaute Dienste)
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
| Streaming-Ansicht leer / „nicht verbunden“ | `systemctl status soundpi-music-assistant soundpi-squeezelite`; Token neu: `sudo /opt/soundpi/scripts/ma-setup.sh` |
| Tidal Connect taucht nicht auf | `journalctl -u soundpi-tidal-connect -n 50` (inoffiziell – kann durch Tidal-Änderungen ausfallen) |
| Bluetooth-Ton stockt | WLAN und Bluetooth teilen sich die Antenne des Pi 4 – 5-GHz-WLAN nutzen oder Abstand verringern |
| Überblick | `/opt/soundpi/scripts/status.sh` |

## Grenzen (bewusst)

- **Spotify Connect** (vom Handy aus) lässt sich lokal nur anzeigen, nicht pausieren/skippen –
  gesteuert wird in der Spotify-App. Startet eine andere Quelle, wird Spotify getrennt.
  Volle Steuerung am Display und per Sprache gibt es über die **Streaming**-Ansicht (Music Assistant).
- **Tidal Connect** ist inoffiziell (Programmdateien eines Hardware-Herstellers im Community-Projekt
  [GioF71/tidal-connect](https://github.com/GioF71/tidal-connect)): keine Titelanzeige, kann jederzeit
  ausfallen. Stabiler ist Tidal über die Streaming-Ansicht.
- **YouTube Music** hat keine offizielle Schnittstelle (Cookie-Anmeldung in Music Assistant, die ab und
  zu erneuert werden muss). Zuverlässig vom Android-Handy: Bluetooth.
- Sprachbefehle verstehen nur die oben genannten Muster (regelbasiert, offline). Freie Fragen
  („Wer war Goethe?“) gehen nicht – das ist ein Kandidat für Phase 3 mit Home Assistant.
- Das kleine Vosk-Modell versteht deutliche Sprache aus 1–3 m gut; bei Musik in voller Lautstärke
  wird es schwerer (die Musik wird beim Zuhören abgesenkt).
- **Noch nicht auf echter Hardware gelaufen:** Klangprozessor (CamillaDSP auf dem Pi), Fahrzeug-GPIOs,
  Einmessen mit echtem Mikrofon, Multiroom-Kette, Pi 5 im Koffer. Alles ist gegen nachgebaute Dienste
  getestet; die offenen Prüfpunkte stehen in der CLAUDE.md unter „Stand“ und am Ende der Doku-Kapitel.
