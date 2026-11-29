# Soundpi – Smarter Lautsprecher auf Raspberry-Pi-Basis

Projektkontext für Claude Code. Diese Datei liegt im Projektordner (`~/soundpi`) auf dem Pi
und wird bei jedem Start automatisch gelesen.

## Ziel

Ein kompakter smarter Lautsprecher mit Touch-Display: Musik streamen (Spotify Connect, AirPlay)
und per Touch steuern. Die Mikrofone sind schon an Bord und kommen später dran. Alles wird so
aufgebaut, dass es sich ohne Umbau auf Multiroom (Snapcast) und Home Assistant erweitern lässt.

## Hardware

| Pos. | Teil | Aufgabe |
|---|---|---|
| 1 | Raspberry Pi 4 B (4/8 GB) | Zentrale: Streaming, Oberfläche, später Voice |
| 2 | WM8960 Audio HAT | Audio: 2 Mikros, Kopfhörer-/Line-Out, Lautsprecher-Ausgang (ca. 1 W/Kanal) |
| 3 | Elecrow 7" Display-C, 1024×600, Rev 3.3 | HDMI-Bild + USB-Touch, Bedienoberfläche |
| 4 | Netzteil 5,1 V / 3 A+ (USB-C) | Versorgt Pi, HAT und Display |
| 5 | 2× Lautsprecher 8 Ω, ca. 1–3 W | Phase 1 direkt am HAT |
| 6 | Kühlkörper + Abstandshalter | Kühlung, HAT luftig montiert |

### Anschlüsse

```
            ┌──────── 7" Display ────────┐
            │  HDMI ◄── Micro-HDMI 0     │
            │  USB  ◄── USB-A (Touch)    │
            └────────────────────────────┘
                         ▲
┌───────────────┐   ┌────┴─────────────┐
│ 5,1V/3A USB-C ├──►│  Raspberry Pi 4  │
└───────────────┘   │  ┌────────────┐  │
                    │  │ WM8960 HAT │──┼──► Lautsprecher L/R (1 W)
                    │  │ (GPIO)     │──┼──► 3,5 mm Out → später Verstärker
                    │  └────────────┘  │
                    └──────────────────┘
```

### Belegte GPIOs (WM8960 HAT)

- I2C: GPIO 2 / 3 (Codec-Steuerung)
- I2S: GPIO 18 / 19 / 20 / 21 (Audiodaten)

Das Display braucht keine GPIOs (nur HDMI + USB), deshalb gibt es keinen Konflikt mit dem HAT.
Bevor zusätzliche GPIO-Hardware dazukommt, muss sie gegen diese Pins geprüft werden.

### Strom und Wärme

- Ein Netzteil für alles, das Display hängt am USB des Pi.
- Bei Unterspannung (`vcgencmd get_throttled` ≠ `0x0`) bekommt das Display ein separates 5-V-Netzteil.
- Joy-it StromPi V1.1 ist in Phase 1 **nicht** verbaut. Ob er 3 A liefert, ist noch ungeklärt.
- Der HAT sitzt über dem SoC: Kühlkörper drauf und mit Abstandshaltern montieren.
  Die Temperatur mit `vcgencmd measure_temp` im Blick behalten.

## Software-Stack

| Schicht | Lösung |
|---|---|
| OS | Raspberry Pi OS 64-bit (Desktop) |
| Audio-Treiber | WM8960-Overlay, als Standard-Soundkarte gesetzt |
| Streaming | `raspotify` (Spotify Connect), `shairport-sync` (AirPlay) |
| Oberfläche | Browser im Kiosk-Modus, Vollbild 1024×600 |
| Autostart | systemd-Dienste + Kiosk beim Boot |

## Aufgaben Phase 1

- [ ] WM8960 als Standard-Audiogerät einrichten (Ausgabe testen, Mikro-Aufnahme testen)
- [ ] Display: Auflösung 1024×600 sauber, Touch funktioniert und ist korrekt ausgerichtet
- [ ] Spotify Connect (`raspotify`) einrichten, Gerätename „Soundpi“
- [ ] AirPlay (`shairport-sync`) einrichten, Gerätename „Soundpi“
- [ ] Touch-Oberfläche: Cover, Titel/Interpret, Play/Pause, Skip, Lautstärke
- [ ] Kiosk-Modus + Autostart nach dem Booten
- [ ] Abschlusstest: Kaltstart → nach max. ca. 1 Minute bereit, Streaming von Handy klappt

## Ausbaustufen (später, jetzt nicht umsetzen)

- **Phase 2 – Sound:** 3,5 mm Out → Class-D-Verstärker (z. B. TPA3116) → passive Boxen
- **Phase 3 – Smart:** Mikros aktivieren, Sprachsteuerung über Home Assistant (zweiter Pi 4 als Zentrale)
- **Phase 4 – Multiroom:** Snapcast; Pi Zero W + 3,5" XPT2046-Display als Fernbedienung

Entscheidungen in Phase 1 sollen diese Stufen nicht verbauen. Lieber Standarddienste
(PipeWire/ALSA, systemd) nutzen als Sonderlösungen.

## Arbeitsweise

- Schritt für Schritt arbeiten. Kurz erklären, **was** gemacht wird und **warum**.
- Vor größeren Änderungen nachfragen (z. B. `/boot/firmware/config.txt`, Kernel, Paketquellen, Audio-Stack tauschen).
- Nach jedem Schritt testen und das Ergebnis kurz melden.
- Antworten knapp und als Checkliste. Bei Entscheidungen Auswahloptionen (A/B/C) anbieten.
- Vor dem Ändern einer Systemdatei ein Backup als `<datei>.bak` anlegen.
- Fortschritt unten im Abschnitt „Stand“ pflegen.

## Projektstruktur

```
~/soundpi/                 # dieses Repo (git clone), Installation mit: sudo ./install.sh
├── CLAUDE.md              # diese Datei
├── README.md              # Bedienung, Sprachbefehle, Fehlersuche
├── install.sh             # Installer/Updater (fragt vor Systemänderungen, legt .bak an)
├── uninstall.sh
├── soundpi/               # Python: core (API+UI-Server), voice (Weckwort+STT), assistant,
│                          #   intents (deutsche Befehle), player, sources/ (mpd, airplay, spotify)
├── ui/                    # Touch-Oberfläche (HTML/CSS/JS, kein Build); kids.* = Kindermodus
├── config/                # Vorlagen: asound.conf, mpd.conf, shairport-sync.conf, raspotify, soundpi.toml
├── systemd/               # soundpi-core/-voice/-squeezelite/-music-assistant/-tidal-connect.service,
│                          #   dropins/ (bluealsa), tmpfiles, sudoers
├── scripts/               # kiosk.sh, mixer-setup.sh, audio-test.sh, status.sh, spotify-event.sh,
│                          #   ma-setup.py/.sh (Music-Assistant-Token), auto-update.sh
└── tests/                 # pytest
```

Auf dem Pi installiert: Programm `/opt/soundpi`, Einstellungen `/etc/soundpi/config.toml`,
Daten `/var/lib/soundpi`, Musik `/srv/soundpi/music` (Link `~/Musik`).

### Wichtige Entscheidungen

- **Audio:** ALSA dmix/dsnoop in `/etc/asound.conf` statt PipeWire für den HAT, weil alle Dienste
  Systemdienste sind. Geräte: `music` (Softvol „Soundpi Music“ → Ducking), `voice`, `mic`.
  PipeWire der Desktop-Sitzung ignoriert den WM8960 (WirePlumber-Regel).
- **Sprache offline:** openWakeWord („Hey Jarvis“) → Vosk small-de (zwei Erkenner parallel:
  frei + Befehlswortschatz) → regelbasierte Intents → Piper (thorsten-medium).
- **Spotify Connect:** raspotify zeigt Metadaten per onevent-Hook; keine lokale Steuerung möglich.
- **Streaming (Spotify/Tidal/YouTube Music am Display):** Music Assistant in Docker
  (`ghcr.io/music-assistant/server:stable`), Player = Squeezelite „Soundpi“ → ALSA `music`.
  Eigener WebSocket-Client `soundpi/ma_client.py`, weil `music-assistant-client` Python ≥ 3.13 braucht
  (Bookworm hat 3.11). Installer legt Admin `soundpi` per `POST /setup` an (nur in den ersten
  15 Min. nach MA-Start möglich), Token in `/var/lib/soundpi/ma-token` (1 Jahr, Core erneuert),
  Zugangsdaten in `/etc/soundpi/music-assistant.txt`.
- **Tidal Connect:** inoffiziell, GioF71/tidal-connect (gepinnter Commit) + Image
  `edgecrush3r/tidal-connect` (armhf), `--ipc host` für gemeinsames dmix, eigene asound.conf.
  Liefert keine Metadaten.
- **Bluetooth:** bluez-alsa (`bluealsa -p a2dp-sink`, `bluealsa-aplay --pcm=music`), Titel/Steuerung
  per dbus-fast über BlueZ MediaPlayer1, eigener Agent (NoInputNoOutput, nur im Kopplungsmodus).
  PipeWire-Bluetooth der Desktop-Sitzung ist abgeschaltet (WirePlumber).
- **Kindermodus:** eigene Seite `ui/kids.html` (Route `/kids`, `/` leitet um, solange aktiv),
  Logik in `soundpi/kids.py`, Einstellungen in `/var/lib/soundpi/kids.json`. Max. 6 Kacheln
  (radio/library/streaming), Lautstärke-Grenze in `Soundpi.set_volume`, Sprache aus über
  `state.listen`, Ruhebild nach `calm_after` s, Elternsperre: Schloss 3 s + Rechenaufgabe (nur UI).
  Leitlinie: bedienen statt fesseln – keine Animationen/Videos, wenige große Ziele.
- **Auto-Update:** `soundpi-update.timer` (alle 10 Min., git ls-remote) und Push über ntfy
  (`.github/workflows/soundpi-notify.yml` → geheimer Kanal aus `/etc/soundpi/update-topic` →
  `soundpi-update-listen` → startet `soundpi-update.service`) → `scripts/auto-update.sh`:
  nur wenn `/api/idle` ≥ 300 s (keine Musik, keine Berührung via `/api/activity`, kein Sprachbefehl;
  außer `--now` vom Display), nur Fast-Forward, dann `install.sh --update` (übernimmt Auswahl
  aus `/etc/soundpi/install.conf`, keine Boot-Dateien, kein Reboot, keine neuen Paketquellen).
  Core antwortet nicht → Rückfall auf vorigen Commit, `bad_commit` in `/var/lib/soundpi/update.json`.
  Version für das Display in `/opt/soundpi/VERSION.json`.
- **Erweiterbarkeit:** Alles über die HTTP/WebSocket-API von soundpi-core (`/api/...`, `/ws`) –
  Andockpunkt für Home Assistant (Phase 3) und Fernbedienung (Phase 4).

## Stand

- [x] Code für Phase 1 fertig: Installer, Core, Sprachdienst, Touch-Oberfläche (2026-11-29)
- [x] Getestet ohne Pi: Befehlserkennung + API (pytest), MPD/Radio/Spotify-Hook/AirPlay-Pipe
      gegen echte Dienste, Piper→Vosk-Kette mit synthetischer Sprache, Oberfläche 1024×600
- [ ] Auf dem Pi: `sudo ./install.sh`, Neustart, dann Aufgaben Phase 1 oben abhaken
- [x] Streaming: Music Assistant + Squeezelite, Tidal Connect, Bluetooth-Empfang, Streaming-Ansicht
      mit Bildschirmtastatur, Sprachbefehle „… auf Spotify/Tidal/YouTube“ (2026-11-29)
- [x] Getestet ohne Pi: MA-Einrichtung/Anmeldung/Suche/Abspielen gegen echten MA-Server 2.10.14
      (auch mit Python 3.11), Bluetooth-Logik gegen nachgebautes BlueZ (D-Bus)
- [x] Kindermodus: Kinderseite, Kacheln per Gedrückthalten, Einstellungen, Schlaf-Timer,
      Elternsperre (2026-11-29; im Browser durchgespielt, pytest)
- [x] Auto-Update mit Rückfall, Anzeige/Steuerung am Display (2026-11-29; getestet mit echtem
      Git-Remote, Ersatz-Installer und Ersatz-Core)
- [x] Auto-Update: 5-Min.-Ruhe-Regel, 10-Min.-Abgleich, Push über ntfy + GitHub Action
      (2026-11-29; Empfang mit echtem ntfy.sh getestet, Senden von hier gedrosselt – 429)
- [ ] Offen: GitHub-Secret `SOUNDPI_NTFY_TOPIC` setzen und Push-Meldung Ende-zu-Ende prüfen
- [x] Fix: Trixie braucht `docker-cli` zusätzlich zu `docker.io` (2026-11-29, auf dem Pi gefunden)
- [ ] Offen auf echter Hardware: Kindermodus mit echtem Kleinkind testen (Tippgenauigkeit,
      Ruhebild-Zeit, Lautstärke-Grenze am Lautsprecher)
- [ ] Offen auf echter Hardware: WM8960-Mixer-Reglernamen, Mikro-Pegel, Weckwort-Schwelle,
      Kaltstartzeit, Kiosk-Autostart unter labwc
- [ ] Offen auf echter Hardware: Tidal Connect (armhf-Image, nicht ausführbar getestet),
      bluez-alsa + Kopplung mit echtem Android-Handy, Spotify/Tidal/YT-Music-Konten in MA,
      RAM/CPU mit Music Assistant auf dem Pi 4
