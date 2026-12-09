# Soundpi – Smarter Lautsprecher auf Raspberry-Pi-Basis

Projektkontext für Claude Code. Diese Datei liegt im Projektordner (`~/soundpi`) auf dem Pi
und wird bei jedem Start automatisch gelesen.

## Ziel

Ein kompakter smarter Lautsprecher mit Touch-Display: Musik streamen (Spotify Connect, AirPlay)
und per Touch steuern. Die Mikrofone sind schon an Bord und kommen später dran. Alles wird so
aufgebaut, dass es sich ohne Umbau auf Multiroom (Snapcast) und Home Assistant erweitern lässt.

Seit Dezember 2026 ist das Projekt eine **Audio-Plattform** mit dem Pi als Zentrale, vier
Installer-Profile (`home`, `car`, `case`, `satellite`): Lautsprecher zuhause, Autoradio im Renault
Kangoo (2005) am vorhandenen Renkforce RF-ARA-300 oder mit eigenem Verstärker, tragbarer
Sound-Koffer (Pi 5, USB-Interface, Einmessen auf Veranstaltungen) und Multiroom-Satelliten
(alte Pis oder ESP32 an alten Boxen). Leitlinie: alte Hardware weiterverwenden (Boxen, Verstärker,
Mikrofone), Klang per Software (CamillaDSP), Budget klein und erweiterbar. Baupläne in `docs/`.

## Hardware

| Pos. | Teil | Aufgabe |
|---|---|---|
| 1 | Raspberry Pi 4 B (4/8 GB) | Zentrale: Streaming, Oberfläche, später Voice |
| 2 | WM8960 Audio HAT | Audio: 2 Mikros, Kopfhörer-/Line-Out, Lautsprecher-Ausgang (ca. 1 W/Kanal) |
| 3 | Elecrow 7" Display-C, 1024×600, Rev 3.3 | HDMI-Bild + USB-Touch, Bedienoberfläche |
| 4 | Netzteil 5,1 V / 3 A+ (USB-C) | Versorgt Pi, HAT und Display |
| 5 | 2× Lautsprecher 8 Ω, ca. 1–3 W | Phase 1 direkt am HAT |
| 6 | Kühlkörper + Abstandshalter | Kühlung, HAT luftig montiert |
| 7 | weitere Pi 4 und ein Pi 5 (vorhanden) | Pi 5 → Koffer (USB-Interface, Einmessen); Pi 4 → Auto, Satelliten |
| 7a | Altgeräte-Bestand (actel SAT 1 Paar 4 Ω/60 W, Logitech-Satellit, Terris NRD 201 …) | Zuordnung in `docs/hardware/bestand.md` – Auto hat Vorrang |
| 8 | optional: USB-Interface (z. B. gebrauchtes Behringer UMC404HD), Class-D-Module (TPA3116/TPA3255), ESP32-WROVER + PCM5102A | Mehrkanal, Passivboxen, Satelliten – siehe `docs/hardware` |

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
| Klangprozessor (optional, `--dsp`, in `car`/`case` an) | CamillaDSP 4.1.3 hinter einer Loopback-Karte (`snd-aloop`), Konfiguration aus `soundpi/dsp` |
| Fahrzeug (`car`) | Root-Dienst `soundpi-car` (lgpio): Zündung, Verstärker-Freigabe, Lenkrad-Matrix, Nachlauf |
| Einmessen | `soundpi/measure` (numpy): Sweep → Impulsantwort → Auto-EQ, Mikrofon-Kurven in `config/mics` |
| Multiroom | Snapcast aus den Distributionspaketen (`snapserver`/`snapclient`), ESP32 mit CarlosDerSeher/snapclient |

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
- **Phase 5 – DJ und Bild:** mobiles DJ-Setup auf dem Koffer, Stems/Analyse am PC als Sidecar-Dateien,
  Beamer-Modul `/screen` (Profil `screen`, umgesetzt) – Fahrplan mit Optionen in `docs/dj/README.md`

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
│                          #   intents (deutsche Befehle), player, sources/ (mpd, airplay, spotify, bluetooth),
│                          #   bluealsa.py (D-Bus zu bluez-alsa), btout.py (BT-Lautsprecher als Ausgang),
│                          #   handsfree.py (Freisprechen HFP),
│                          #   dsp/ (CamillaDSP: model, build, manager, api, devices, rew),
│                          #   measure/ (sweep, calibration, eqfit, store, session, api),
│                          #   car/ (controller, api, daemon, gpio, matrix, power, speed),
│                          #   multiroom.py (Snapcast-RPC), net.py (WLAN/nmcli), usb.py (USB-Musik),
│                          #   dj.py (Mixxx), djstream.py (Mixxx-Übertragung → Beamer), screen.py (Beamer/Party-Bild), sidecar.py (BPM/Tonart vom PC), wishes.py (Wunschbox), party.py (Party-Modus), compare.py (Abgleich)
├── ui/                    # Touch-Oberfläche (HTML/CSS/JS, kein Build); kids.* Kindermodus,
│                          #   car.* Fahr-Ansicht, sound.* Klang/Einmessen/Räume, osk.js Tastatur,
│                          #   screen.* Beamer/Party-Bild (/screen), wish.html Gäste-Wunschbox (/wish)
├── config/                # Vorlagen: asound*.conf (4 Varianten: DSP × Multiroom) + asound-sink.conf, mpd.conf,
│                          #   shairport-sync.conf, raspotify, snapserver.conf, soundpi*.toml, mics/
├── systemd/               # soundpi-core/-voice/-camilladsp/-car/-squeezelite/-music-assistant/
│                          #   -tidal-connect/-update*.service, dropins/, tmpfiles, sudoers
├── scripts/               # kiosk.sh, mixer-setup.sh, audio-test.sh, status.sh, spotify-event.sh,
│                          #   ma-setup.py/.sh, ma-native.sh (MA ohne Docker), mode.sh (Betriebsart),
│                          #   auto-update.sh, wifi.sh, usb-music.sh, ignition-check.sh, dj.sh (Mixxx),
│                          #   pc/analyse.py + pc/sync.sh (Songanalyse am PC → Sidecars)
├── docs/                  # Baupläne: hardware, koffer, einmessen, multiroom, auto (13 Kapitel)
├── satellite/esp32/       # ESP32-Satellit: Firmware einrichten, Pin-Merkzettel
└── tests/                 # pytest (Demo-Modus, nachgebaute Dienste: CamillaDSP, BlueZ, Snapserver)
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
- **Streaming (Spotify/Tidal/YouTube Music am Display):** Music Assistant (ohne Docker, siehe unten;
  Rückfall Docker `ghcr.io/music-assistant/server:stable`), Player = Squeezelite „Soundpi“ → ALSA `music`.
  Eigener WebSocket-Client `soundpi/ma_client.py`, weil `music-assistant-client` Python ≥ 3.13 braucht
  (Bookworm hat 3.11). Installer legt Admin `soundpi` per `POST /setup` an (nur in den ersten
  15 Min. nach MA-Start möglich), Token in `/var/lib/soundpi/ma-token` (1 Jahr, Core erneuert),
  Zugangsdaten in `/etc/soundpi/music-assistant.txt`.
- **Tidal Connect:** inoffiziell, GioF71/tidal-connect (gepinnter Commit) + Image
  `edgecrush3r/tidal-connect` (armhf), `--ipc host` für gemeinsames dmix, eigene asound.conf.
  Liefert keine Metadaten.
- **Bluetooth:** bluez-alsa (`bluealsa -S -p a2dp-sink -p a2dp-source -p hfp-hf`, `bluealsa-aplay
  --pcm=music`), Titel/Steuerung per dbus-fast über BlueZ MediaPlayer1, eigener Agent (NoInputNoOutput,
  nur im Kopplungsmodus oder für selbst angestoßene Kopplungen). Lautsprecher-Suche/Kopplung vom Pi
  aus (`scan`/`pair` in sources/bluetooth.py). PipeWire-Bluetooth der Desktop-Sitzung ist abgeschaltet
  (WirePlumber). Nie oFono installieren. Trixie: bluez-alsa 4.3 (mSBC, bluealsa-cli); Bookworm 4.0.
- **Bluetooth-Ausgang** (`soundpi/btout.py`, gemeinsamer D-Bus-Client `soundpi/bluealsa.py`): dmix kann
  nicht auf bluealsa spielen → Mischer-Ziel `pcm.soundpi_sink` in `/etc/soundpi/asound-sink.conf`
  (schreibt der Core, Besitzer soundpi) wird auf `hw:Loopback,0,2` gestellt, `alsaloop -C hw:Loopback,1,2
  -P bluealsa:DEV=…,PROFILE=a2dp` schiebt den Ton; danach `restart_audio()` (Audio-Dienste neu).
  Mit DSP: `Dsp.set_output_override({"device":"hw:Loopback,0,2",…})` (nicht in dsp.json, nur
  Layouts ≤ 2 Kanäle). Lautstärke: `Mixer.on_volume` → bluealsa `Volume` (A2DP 0–127). snd-aloop
  jetzt immer mit BT (`pcm_substreams=3`: 0 CamillaDSP, 1 Snapserver, 2 Bluetooth-Ausgang).
- **Freisprechen** (`soundpi/handsfree.py`): bluealsa RFCOMM1.Open() → AT-Kanal (RING, +CLIP, +CIEV;
  ATA, AT+CHUP, ATD, AT+BLDN; Init AT+CIND=?/AT+CIND?/AT+CLIP=1), SCO-PCMs `hfphf/source|sink`
  über zwei `arecord | aplay`-Ketten an `voice`/`mic` (S16_LE mono, Rate vom PCM), Klingelton
  `ring.wav`, Ducking an, `state.listen` False im Gespräch. API `/api/call/*`, Intents
  `call_answer|call_hangup|call_redial`. Pi-4-internes BT: SCO über HCI (bthelper); USB-Klon-Dongles
  liefern oft kein SCO.
- **Music Assistant ohne Docker** (`scripts/ma-native.sh`, Standard auf Trixie/aarch64, sonst
  `--ma-docker`): uv (`/opt/soundpi/venv/bin/uv`) installiert Python 3.14 + Wheel 2.10.15 aus dem
  GitHub-Release nach `/opt/soundpi/ma` (Besitzer soundpi, MA installiert Anbieter-Pakete zur Laufzeit
  selbst), go-librespot 0.9.0 (SHA-256 aus dem MA-Dockerfile) nach /usr/local/bin, cliairplay optional,
  torch-CPU-Index, ffmpeg ≥ 7 aus Trixie. Unit `soundpi-music-assistant.service` (nativ) bzw.
  `soundpi-music-assistant-docker.service`. Nie aus dem Git-Quelltext bauen (app_secrets.json fehlt).
  **Wheel allein startet nicht** (Webserver importiert `hass_client` u. a. Anbieter-Pakete): dazu
  `requirements_all.txt` des Tags (SHA-256 für 2.10.15 im Skript) – wie im Docker-Image. Übersetzt werden
  aiolibdatachannel (C++, libssl-dev, g++) und yappi; `TMPDIR` auf der SD-Karte (Trixie: /tmp = tmpfs),
  2 Compiler-Jobs, Wiederholungen, Protokoll `/var/log/soundpi-ma-install.log`, Vorprüfung (Platz, Internet,
  g++, uv ausführbar für soundpi). Scheitert nativ und Docker ist da → Installer weicht auf Docker aus;
  `mode.sh --ma-docker` / `POST /api/system/mode {"ma_docker": true}` (Knopf „Über Docker“ im Dialog).
- **Soundkarte erkennen / ohne HAT:** Installer (`detect_card`): config-Wunsch > `wm8960soundcard` > USB/I2S >
  `Headphones` (Pi 4) > `vc4hdmi*` > keine (→ `card = "Loopback"`, snd-aloop immer laden). Vorlagen
  `config/asound*.conf` nutzen `pcm.soundpi_capture` (Aufnahme) und `pcm.soundpi_sink` aus
  `/etc/soundpi/asound-sink.conf` (`btout.sink_conf_text(card, bluetooth, capture)`; `capture_card = "none"`
  → `type null`); `wm8960soundcard` in der Vorlage wird per sed durch die Regler-Karte ersetzt. Ohne HAT:
  `master_control = "Soundpi Master"` (Softvol vor dmix, in den Vorlagen ohne DSP), Mixer-Einheit nur für
  den HAT, Dienste starten auch ohne Karte. `http_host` jetzt `0.0.0.0` (Installer stellt 127.0.0.1 um).
- **Eigenes WLAN (Hotspot):** NetworkManager-Profil `soundpi-hotspot` (`mode ap`, `ipv4.method shared`,
  Pi = 10.42.0.1, braucht `dnsmasq-base`) über `scripts/wifi.sh hotspot on <ssid> [pw]|off` (Passwort als
  erste stdin-Zeile, nicht im sudo-Journal). `soundpi/net.py`: `snapshot()["hotspot"]` (active, ssid,
  password, url, clients aus dnsmasq-Leases, qr), `hotspot_on/off`, Zugangsdaten in `data_dir/hotspot.json`
  (0600), Vorgaben `[network] hotspot_ssid/hotspot_password/hotspot_fallback/hotspot_fallback_after=90`;
  leeres Passwort → `soundpi-NNNN` aus sha256(hostname|MAC|machine-id), Installer trägt ein zufälliges ein.
  Rückfall: `hotspot_fallback_after` s nach dem Start ohne Netz → Hotspot automatisch. `POST
  /api/network/hotspot`, `GET /api/network/hotspot/qr.svg` (segno). Scan/Connect während Hotspot gesperrt.
  WLAN-Verbinden ohne `nmcli --ask` (`device wifi connect SSID password PW [hidden yes]`), Fehler bleiben
  in `#net-msg` stehen. soundpi in Gruppe `netdev` + polkit-Regel `50-soundpi-network.rules`.
- **Mehrere Bluetooth-Adapter:** `[bluetooth] adapter` (leer = hci0) ist der Hauptadapter für das Handy
  (A2DP-Sink/HFP); alle Adapter werden eingeschaltet, Suche läuft auf allen, Kopfhörer/Lautsprecher
  (A2DP-Quelle) bevorzugt auf dem zweiten Adapter (USB-Stick). `info()["adapters"]`, je Gerät `adapter`.
- **Music-Assistant-Diagnose am Display:** `Soundpi.streaming_health()` (`systemctl show` der Einheiten
  `soundpi-music-assistant[-docker]`, GET auf `music_assistant.url`, `journalctl -u … -n 12 -o cat` – soundpi in
  Gruppe `systemd-journal`, Installer-Warnungen aus install.json) → `GET /api/streaming/health` (+ `services`, `token`,
  `setup_done`, `installing`/`install_progress` aus `mode_switch_status()`, `providers` per MA-RPC, `qr`) auf der
  Vollbild-Seite `#ma-sheet` „Streaming einrichten“ (`openMaSetup/renderMaSetup` in app.js, alle 3 s neu; Schritte
  links, rechts Zustand: Installation läuft / läuft nicht mit Protokollen und „Neu starten“ (`POST
  /api/streaming/restart`, sudoers), „Nachinstallieren“ (`POST /api/system/mode {"streaming": true}`), „Über
  Docker“ / bereit mit URL, QR-Code `GET /api/streaming/qr.svg` (segno), Zugangsdaten, Dienst-Karten).
  `.fullsheet` liegt unter `.overlay` (z-index 15 < 20), damit Bestätigungsdialoge darüber erscheinen; kein
  `<main>` darin (globale `main`-Grid-Regel). `.dialog` ist scrollbar (`max-height: calc(100vh - 40px)`).
  „Verbindung abgelehnt“ auf :8095 = Dienst läuft nicht.
- **DJ-Modus** (`soundpi/dj.py`, `scripts/dj.sh`, Baustein `--dj`, Paket `mixxx`: Trixie 2.5, Bookworm 2.3):
  `dj.sh status|setup|start|stop` (sudoers `SOUNDPI_DJ`) erkennt den USB-Controller über `/sys/bus/usb/devices`
  (Hersteller-IDs 15e4 inMusic/Numark, 2b73 Pioneer DJ, 06f8 Hercules, 17cc NI, 09e8 Akai oder Name), die
  ALSA-Karte des Controllers (`/proc/asound/cards`), den Mixxx-Gerätenamen (`/proc/asound/seq/clients`,
  „Client: Port“ wie PortMidi) und das mitgelieferte Mapping (`/usr/share/mixxx/controllers/Numark Mixtrack
  Platinum[ FX].midi.xml`). `setup` ergänzt nur fehlende Einträge in `~/.mixxx/mixxx.cfg` (`[Playlist]
  Directory`, `[Library] KeyNotation Lancelot`, `[Controller] <Name> 1`, `[ControllerPreset] <Name> <Mapping>`)
  und schreibt `soundconfig.xml` einmalig (ALSA, Master `hw:<Karte>,0` Kanal 0/1 + Vorhören 2/3, sonst
  `music`). `start` = `mixxx -f` in der Desktop-Sitzung (runuser + Wayland-Umgebung wie service.sh), Soundpi
  pausiert vorher. API `GET/POST /api/dj` (`start|stop|setup`), `state.dj`, Karte System → DJ-Modus.
  Streaming-Dienste gehen in Mixxx nicht; Tidal-DJ-Abo nur mit Serato/VirtualDJ am Laptop (docs/dj).
- **Auto-DJ-Energie / Lichtorgel / Beamer dunkel:** `sidecar.MOODS` (auto None, calm 0.3, mid 0.55, high 0.85),
  `Sidecar.mean_energy(e)` (0,6·Kurve + 0,4·LUFS-Abbildung −20…−8 dB), `matching(mood=)` dämpft den Score bis −25 % bei
  falscher Energie, `autodj.mood` in autodj.json, `POST /api/sidecar/autodj {"mood"}` (400 bei unbekannt), Snapshot
  trägt `moods` (Labels); Party setzt `mood="high"` und stellt `before.mood` zurück; Chip `#np-mood`. Beamer: Visual
  `light` (drawLight: drei Radialfelder aus dem Pseudo-Spektrum, Farbwechsel je Schlag, Grundlicht mit Pegel),
  `screen.json → blackout` (body[data-blackout]: alles unsichtbar, draw() zeichnet nichts), Taste `0`, Knopf
  `#screen-blackout`. `Analyzer` in djstream.py rechnet mit numpy (0,02 ms je 20-ms-Block), Rückfall reine Python-Schleife.
- **Countdown:** `screen.json → countdown_at` (Unix-Sekunden, 0 = aus; Vergangenheit > 2 Min. wird verworfen/aus
  `brief()` entfernt) + `countdown_text`; screen.js `tickCountdown()` alle 250 ms: > 10 Min. nichts, Ecke „noch m:ss“,
  ≤ 60 s `.big` (46vh), ≤ 0 `.done` (Text + `spawnConfetti()` 220 Teilchen im Canvas, 75 s). Dialog `#cd-overlay`
  (Presets Mitternacht/5/15/60 Min/Uhrzeit per Tastatur), Knopf `#screen-countdown`.
- **Mixxx-Übertragung** (`soundpi/djstream.py`): eigener asyncio-Server (kein aiohttp – libshout schickt `PUT`/`SOURCE`
  ohne Content-Length) auf `[dj] stream_port` 8097, Mount `/dj/stream`, Basic-Auth `source:<data_dir/dj-stream.json>`,
  `Expect: 100-continue` → `100 Continue`, sonst `200 OK`; Titel über `GET /admin/metadata?mode=updinfo&song=…`
  (+`artist`/`title` bei Ogg dynamisch) wie Icecast. ffmpeg (`-probesize 65536 -analyzeduration 0 … -f s16le -ac 2
  -ar 48000`) → `Analyzer` (RMS/Spitze 80 ms mit Nachlauf, Onset-Beat, BPM per Autokorrelation 6 s, Blöcke 20 ms);
  `levels()` → `Screen.levels()` liefert `source="stream"`, `dj=True`; `Screen._dj_running()` auch bei verbundenem
  Stream. `play` (POST `/api/dj/stream`) → PCM zusätzlich an `aplay -D music` (Soundpi pausiert vorher; nie, wenn Mixxx
  lokal läuft). `state.dj.stream = brief()`; Beamer zeigt Titel/Interpret/„live vom DJ“; DJ-Karte `#dj-stream` mit
  Zugangsdaten. `dj.sh setup|start` liest `broadcast <port> <pw>` von stdin (dj.py gibt es mit) und schreibt
  `~/.mixxx/broadcast_profiles/Soundpi.bcp.xml` (Icecast2, OGG 128, `$artist - $title`, OggDynamicUpdate); `status`
  meldet `broadcast=1|0`. Einschalten in Mixxx: Optionen → Live-Übertragung (Strg+L). Installer `--dj` zieht ffmpeg +
  alsa-utils nach. Server schließt offene Verbindungen in `close()` (sonst hängt `wait_closed()` unter 3.12+).
- **Sidecars / PC-Analyse** (`scripts/pc/analyse.py`, `soundpi/sidecar.py`): `<Titel>.soundpi.json` neben der Musikdatei
  (Endung ersetzt), Felder `bpm, bpm_confidence, beat_offset, key (A-Moll), key_en, camelot (8A), lufs, peak_db, gain_db,
  intro_end, outro_start, waveform[240], energy[], tags, stems{dir,files}`. Analyse nur numpy + ffmpeg (Onset-Fluss →
  Autokorrelation + Vielfachen-Verfeinerung; Chroma + Krumhansl; BS.1770 K-Bewertung per FFT); Stems über Demucs
  (`SOUNDPI_DEMUCS` für Tests). Pi: `Soundpi.now()` = Player-Snapshot + `Sidecar.for_now()` (nur `extra.file` der
  MPD-/Demo-Quelle), Index `os.walk` über `*.soundpi.json` (60 s Cache), `matching()` (Camelot 1/0,9/0,8 × Tempo ±8 %),
  `play()` → `Source.play_file(uri, enqueue)` (MPD `addid uri +0`), `.lrc` neben der Datei → `Screen.lyrics(file=)`.
  API `/api/sidecar[/matching|/stats|/play|/autodj]`. Demo: `sidecar.DEMO` (6 Titel, synthetische Wellenform). Beamer-Pegel
  nutzen `bpm`/`beat_offset`. **Auto-DJ** (`Sidecar.autodj`, `data_dir/autodj.json`: on/crossfade/lead): Task alle 2 s →
  `autodj_step()` reiht `matching()[0]` (ohne die letzten 25) per `play_file(enqueue=True)` ein, sobald `duration-pos <
  lead` (oder ab `outro_start`) und `now.next_file` leer; Ein/Aus setzt `Source.set_crossfade()` (MPD `crossfade`).
  **Karaoke:** `analyse.py --karaoke|--stems` → `render_karaoke()` (ffmpeg amix bzw. Demucs `no_vocals`) schreibt
  `<Titel>.karaoke.mp3` (Tags „(Karaoke)“, Genre Karaoke) + Sidecar `karaoke`; Pi: `Sidecar.is_karaoke/original_for/
  karaoke_for`, `for_now` liefert `karaoke`, `karaoke_on`, `original`; `set_karaoke(on)` → `Source.swap_file(uri)`
  (MPD: `addid +0`, `next`, `seekcur`, Pause bleibt) + Beamer-Modus `lyrics` (vorheriger Modus wird zurückgesetzt);
  `POST /api/sidecar/karaoke`, Intent `karaoke(on)`, Knopf `#np-karaoke`. `play_library()` ohne Filter nutzt
  `findadd '(genre != "Karaoke")'` (Rückfall `add /`). Liedtext für Karaoke-Fassung über das Original.
  MPD-Snapshot trägt `next_file/next_title/next_artist/crossfade` (`status.nextsong` + `playlistinfo`), Demo-Quelle
  hat `queued`. `state.autodj` = Snapshot (+`available`). Jetzt-Ansicht: Wellenform-Canvas (`#np-wave`) statt Balken.
- **Beamer-/Party-Bild** (`soundpi/screen.py`, `ui/screen.*`, Route `/screen`): Einstellungen in
  `/var/lib/soundpi/screen.json` (`mode` auto|cover|visual|lyrics|text|slideshow|clock, `theme`, `visual`
  bars|rings|particles|wave|tunnel, `text`+`text_until`, `slideshow_seconds`, `intensity`, `lyrics`, `show_next`),
  `GET/POST /api/screen`, `state.screen` = `brief()`. Pegel: WebSocket `/ws?role=screen` (oder
  `{"type":"subscribe","levels":true}`) → `{"type":"levels","rms":[..],"peak":[..],"beat":0..1}` alle 80 ms;
  Quelle CamillaDSP `GetPlaybackSignalRms/Peak` wenn DSP läuft, sonst synthetisch aus Position×BPM.
  Liedtexte: `GET /api/screen/lyrics?artist=&title=&duration=` → LRCLIB (`https://lrclib.net/api/get`),
  Cache `data_dir/lyrics/<sha>.json`, Demo liefert feste Zeilen. Bilder: `[screen] pictures_dir`
  (`/srv/soundpi/pictures`, Installer legt an), `GET /api/screen/pictures`, `GET /pictures/<name>` (nur Dateien
  aus der Liste). Zweiter HDMI: `service.sh screen on|off` (zweites Chromium-Profil `soundpi-screen`,
  `--ozone-platform=x11 --window-position=1024,0 --window-size=1920,1080`, `SOUNDPI_SCREEN_OFFSET`), API
  `POST /api/system/service {"action":"screen-on"}`. Profil `screen` (Beamer-Pi): Installer `--profile screen
  --screen-server <zentrale>` → `SCREEN_SERVER` in install.conf, Kiosk startet mit
  `SOUNDPI_URL=<server>/screen` (kiosk.sh wartet auf `<base>/api/state`), alle Audio-Bausteine aus.
- **Wunschbox** (`soundpi/wishes.py`, Gäste-Seite `ui/wish.html` unter `/wish`): Daten in `data_dir/wishes.json`
  (`settings` enabled/show_on_screen, `items` id/text/name/at/status open|queued|done/by/matches/file, max. 200).
  Gäste: `GET/POST /api/wish` (öffentlich; 403 geschlossen, 429 Ratenbegrenzung 15 s je sha1(Absender-IP+UA),
  400 zu kurz), `GET /api/wish/qr.svg` (segno, URL = Hotspot > `system_info().url` > `hostname.local:port`).
  Treffer über `Source.search(text, limit)` (MPD `search title|artist|any|file`, Demo-Quelle nach Titel/Interpret),
  `*.karaoke.*` ausgenommen, danach Streaming: `MusicAssistantSource.search_tracks(text, limit)` (nur Titel, Dienst-
  Rang aus der Config; Demo: `wishes.DEMO_TRACKS`); Match-Felder `source` library|streaming, `file` oder `uri`,
  `service_label`. Einreihen: Bibliothek → `Sidecar.play(enqueue)`, Streaming → `ma.play_uri(uri, option="next")`
  (`player_queues/play_media option=next`; Demo: lesbarer Eintrag in `queued`). Stimmen: `POST /api/wish/{id}/vote`
  (je sha1(Absender) einmal, nur offene Wünsche, `voters` nie nach außen – `host_view()`), `brief()["top"]` =
  offener Wunsch mit den meisten Stimmen (Beamer-Ecke zeigt ihn im Wechsel), Gäste-/Display-Liste nach Stimmen. Gastgeber: `GET /api/wishes`, `POST /api/wishes/settings|clear|{id}/queue|{id}/status`,
  `DELETE /api/wishes/{id}`; Einreihen = `Sidecar.play(file, enqueue=True)`. `state.wishes = brief()` (open, total,
  latest 3 offene, `queued` {file|uri → Gastname} → „Danach: … · Wunsch von Anna“ in app.js/screen.js), Display-Knopf
  `#lib-wishes` mit Zähler + Dialog `#wish-dialog`; Beamer `#wishbox` (QR + letzter Wunsch im Wechsel), ausblendbar über
  `screen.json → wishes`. Intents `wishes(on)` → `_i_wishes`, `wish_queue` → `Wishes.queue_next()` (meiste Stimmen, dann
  ältester offener Wunsch mit Treffer). Beamer-Bildrate: screen.js `watchFps()` misst alle 2 s, < 24 fps zweimal in Folge
  → Canvas-Breite 1920 → 1280 → 960 (`?width=` fest, `?fps=1` Anzeige in `#corner-fps`).
- **Party-Modus / Beamer-Boost / Energie** (`soundpi/party.py`): `Party.set(on, visual, theme)` merkt vorherige
  Beamer-Einstellungen (SCREEN_KEYS), Auto-DJ und Wunschbox in `data_dir/party.json → before`, setzt
  `PARTY_SCREEN` (mode auto, intensity 1.4, show_next, wishes, party, lyrics), `set_autodj(on=True)` nur wenn
  `available`, `wishes.update_settings(enabled)`; aus → alles zurück. `GET/POST /api/party`, `state.party`
  (on, since), Intent `party(on)` → `_i_party`, Pille `#np-party`, Knopf `#screen-party`. screen.json neu:
  `boost` (CSS `body[data-boost]`: Hintergründe aus, contrast/saturate-Filter, `lwf()` dickere Linien),
  `kids_calm` (Kindermodus an → `effectiveMode()` = clock, `body[data-calm]`, Wunschbox aus), `energy`,
  `party` (screen.js: alle 30 s `partyPhase++`, Cover ↔ Visualisierung, `currentVisual()` rotiert), Theme
  `contrast`. Energie: `Sidecar.energy_at(file, t)` (Kurve `energy[]` je ENERGY_STEP = 2 s, Karaoke → Original)
  → `Screen.levels()` skaliert synthetische Pegel und sendet `energy/ahead/build/drop` (drop = Sprung ≥ 0,25 in den
  ersten 0,4 s eines Abschnitts); screen.js: Intensität ×(0,55 + 0,75·energy), `build` → Ringe zittern/Tunnel
  schneller, `drop` → Blitz (`drawFlash`). Demo-Sidecars haben `_demo_energy` (Aufbau, Drop bei ~1/3). Diaschau nimmt
  auch `VIDEO_SUFFIXES` (`<video muted>` `#slide-video`, Timer pausiert bis `ended`); `GET /api/screen/pictures` liefert
  zusätzlich `videos`. DJ-Modus: `Screen._dj_running()` → `levels()` tut so, als liefe Musik mit `DJ_BPM` (124), Feld
  `dj`; screen.js `djRunning()` → Betriebsart visual + Streifen `#djstrip`. Checkliste `docs/party.md`.
- **Abgleich / Einkaufsliste** (`soundpi/compare.py`): `Compare.tracks(uri)` holt Titel einer Streaming-Liste über den
  MA-Client (`music/playlists/playlist_tracks` | `music/albums/album_tracks` | `music/artists/artist_tracks` mit
  `item_id`, `provider_instance_id_or_domain` aus `tidal://playlist/<id>`; Demo: `DEMO_LISTS`), `compare(uri, name)`
  prüft je Titel über `library.search()` + `norm_title/norm_artist` (feat./Remaster/Edit/Radio weg, Live bleibt
  eigener Titel), Cache 5 Min.; `export()` schreibt `music_dir/Einkaufsliste – <Name>.txt` (fehlende Titel).
  `GET /api/compare?uri=&name=&force=1`, `POST /api/compare/export`; Streaming-Kachel `.cmp` (≡) → `#cmp-dialog`.
- **Service-Zugriff ohne SSH:** `scripts/service.sh status|ssh on|off|terminal|desktop|kiosk` (sudoers
  `SOUNDPI_SERVICE`), startet Programme in der Desktop-Sitzung von `TARGET_USER` (runuser + WAYLAND_DISPLAY
  aus `/run/user/<uid>`); `GET/POST /api/system/service`; Desktop-Symbol `~/Desktop/soundpi.desktop` führt
  zurück zur Oberfläche. Kiosk: `--touch-events=enabled --simulate-touch-screen-with-mouse`, dazu
  `initDragScroll()` in app.js (Ziehen mit Maus-artigem Zeiger scrollt, unterdrückt den Klick danach).
- **Bausteine am Display:** `POST /api/system/mode` nimmt neben `profile/dsp/multiroom` auch
  `voice|streaming|tidal|bluetooth: bool` und `full: true` (Vollpaket nachrüsten) – `profile` ist
  optional. `mode.sh [betriebsart] [--voice|--no-voice …|--full]` → `install.sh --update …`; der
  Installer wendet Kommandozeilen-Schalter **nach** dem Einlesen von install.conf an (`*_CLI`),
  schreibt `enabled` in `[voice]/[music_assistant]/[bluetooth]` der config.toml (nur bei
  ausdrücklicher Wahl), stoppt abgewählte Dienste (`disable --now`), `FULL_NEW` (Vollpaket gerade
  neu) schaltet alle Bausteine an. Ergebnis in `/var/lib/soundpi/install.json` (Warnungen,
  `reboot_needed`) + Protokoll-Schwanz aus `/var/log/soundpi-install.log` → Display zeigt
  Fortschritt, Hinweise und „Jetzt neu starten“. Demo: `Soundpi.demo_install`.
- **Vollpaket + Betriebsart:** `install.sh --profile full` setzt `FULL=1` (bleibt) und installiert alle
  Bausteine unabhängig von der Betriebsart. Umschalten am Display: `POST /api/system/mode` →
  `sudo scripts/mode.sh <profil> [--dsp|--no-dsp] [--multiroom …]` → `systemd-run --unit soundpi-mode
  install.sh --update --profile …` (Kommandozeilen-Auswahl wird auch im Update in config.toml/
  install.conf geschrieben). Profil `full` in config.py = wie `case` (DSP an, Fahr-Ansicht per
  Schalter); `config.MODES` listet die Betriebsarten.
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
- **Profile:** `general.profile` in config.toml (`home|car|case|satellite`), Vorgaben in
  `soundpi/config.py` PROFILES; der Installer merkt sich Auswahl in `/etc/soundpi/install.conf`.
  `case` = Koffer: DSP an, `[car] enabled + manual` (Fahr-Ansicht per Schalter, keine GPIO-Pins).
- **Klangprozessor:** CamillaDSP 4.1.3 (aarch64-Binary, `/usr/local/bin/camilladsp`, Dienst
  `soundpi-camilladsp` als User soundpi, Websocket 127.0.0.1:1234). Alle Quellen → dmix 48 kHz
  S32_LE → `hw:Loopback,0,0`; CamillaDSP liest `hw:Loopback,1,0`, spielt auf den DAC aus
  `dsp.json → hw` (HAT, USB-DAC, Mehrkanal-Interface). Master-Lautstärke = Main-Fader (`DspMixer`),
  Ducking weiter per Softvol. Pipeline-Struktur fest (Parameter-Updates statt Neuaufbau),
  Konfiguration = JSON (gültiges YAML) in `/var/lib/soundpi/camilladsp.yml`, erst nach statischer
  Schema-Prüfung (`soundpi/dsp/schema.py`, aus dem Rust-Quelltext abgeleitet) geschrieben.
  Layouts stereo … three_way (bis 8 Kanäle), Weichen LR/BW, Hochtöner-Hochpass nie abschaltbar.
  **CamillaDSP ist hier nie gelaufen** – nur statisch geprüft.
- **Fahrzeug:** GPIOs bedient ausschließlich der Root-Dienst `soundpi-car` (lgpio, `gpio_chip`
  0 auf Pi 4 / 4 auf Pi 5), meldet Ereignisse an `POST /api/car/event` (nur localhost) und holt
  Ausgänge (`amp`, `extend`) von `GET /api/car/outputs`; letzte gute Konfiguration in
  `/var/lib/soundpi-car`. Zündung aus → Nachlauf → `poweroff`; Selbsthaltung über
  `gpio-poweroff` (Polung am Tisch prüfen). Fahrsperre: nur `/car`, Entsperren im Stand.
  Im Kangoo bleibt das RF-ARA-300: Weg A = Soundpi/Koffer am AUX, Weg B = eigener Verstärker.
- **Einmessen:** ESS-Sweep mit Zeitreferenz-Chirps (relative Laufzeit trotz getrennter Takte),
  Farina-Entfaltung, frequenzabhängiges Fenster, 1/24-Oktav-Raster; Mikrofon-Kurven im
  REW-Format (`trust` measured/generic/none, gültiger Bereich begrenzt den Auto-EQ);
  Auto-EQ senkt Überhöhungen, füllt keine Einbrüche. Läuft über `Dsp.measure_begin/measure_end`.
- **Multiroom:** Snapcast aus den Paketen (Bookworm 0.26, Trixie 0.31). Zentrale: `music` →
  dmix `soundpi_send` → Loopback-Substream → snapserver (FLAC 48k/16, 600 ms) → lokaler
  snapclient → `room`. `voice` bleibt lokal/unverzögert. Rolle statisch über den Installer
  (`--multiroom server|client|off`), Steuerung per JSON-RPC :1780 (`soundpi/multiroom.py`).
  ESP32: WROVER + PCM5102A (BCLK 26, LRCK 25, DATA 22), MA-eigenes Snapcast nicht einschalten.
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
- [ ] Offen: Touch des Elecrow-Displays funktioniert nicht (Diagnose-Schritte genannt, Rückmeldung fehlt)
- [x] Plattform-Umbau (2026-12-05): Profile home/car/case/satellite, Klangprozessor (CamillaDSP,
      Layouts bis 8 Kanäle, Weichen, Soundkarten-Wahl, Live-Eingang, Anlagen-Profile), Fahrzeug-
      Dienst + Fahr-Ansicht `/car` + Bildschirmtastatur, Einmessen (`soundpi/measure`), Multiroom
      (Snapcast + ESP32-Anleitung), Netz/USB-Musik, Doku `docs/` (hardware, koffer, einmessen,
      multiroom, auto). Getestet ohne Pi: pytest unter 3.13 und 3.11, Fake-CamillaDSP, Fake-Snapserver,
      Oberflächen 1024×600 in Chromium.
- [x] Hauptoberfläche: Karte „Netz / WLAN“ in System (Suchen, Verbinden mit Tastatur, Vergessen,
      Getaktet, Adresse + hostname.local, Hinweis DHCP-Reservierung); README: WLAN, Umzug Pi 4 → Pi 5
      (2026-12-05; Demo im Browser getestet)
- [x] Bluetooth-Lautsprecher als Ausgang, Freisprechen (HFP-HF), Music Assistant ohne Docker,
      Vollpaket `--profile full` + Betriebsart-Umschalter am Display, Speicheranzeige,
      Lautsprecher-Suche/Kopplung vom Pi aus (2026-12-07; pytest gegen nachgebautes bluealsa/
      Handy-Socket, Oberflächen im Browser)
- [x] Bausteine einzeln am Display dazu-/abschalten, „Vollpaket nachrüsten“ ohne SSH, Installer-
      Fortschritt/Hinweise/Neustart-Knopf am Display (2026-12-07; pytest mit Ersatz-systemd, Demo im
      Browser)
- [x] Ohne HAT hörbar (Soundkarte erkennen, Software-Master, nur Bluetooth), Oberfläche im Netz
      (`http_host 0.0.0.0`), Touch-Scrollen (Kiosk-Schalter + Zieh-Scrollen), Service-Karte (SSH/Terminal/
      Desktop ohne SSH), eigenes WLAN mit QR + Rückfall, WLAN-Verbinden ohne `--ask`, zwei Bluetooth-
      Adapter (JBL-Kopfhörer + Handy) (2026-12-07; pytest gegen nmcli-/BlueZ-Attrappen, Demo im Browser)
- [x] Music Assistant läuft nicht (Port 8095 „Verbindung abgelehnt“): Diagnose, Protokoll, Neustart und
      Nachinstallieren im Dialog „Konten verbinden“ (2026-12-07; pytest mit systemctl/journalctl-Attrappen, Demo)
- [x] Fehler gefunden: Music Assistant ohne Docker startete nie (`No module named 'hass_client'` – nur das
      Wheel ohne requirements_all.txt installiert). ma-native.sh installiert jetzt beide, robust mit Protokoll,
      Vorprüfung, tmp auf SD, Wiederholung; Ende-zu-Ende hier durchgespielt (Umgebung baut, `mass` startet)
      (2026-12-07)
- [x] Einrichtungsseite „Streaming einrichten“ als Vollbild statt Dialog (Schritte, QR-Code, Konten-Karten,
      Live-Installationsfortschritt, Protokolle, scrollbar), Dialoge scrollbar; Fahrplan `docs/dj/` (mobiles
      DJ-Setup, Stems/Analyse am PC als Sidecar-Dateien, Tidal-Grenzen, Beamer-Modul `/screen`) (2026-12-07;
      pytest, drei Zustände im Browser 1024×600 geprüft)
- [x] DJ-Modus: Baustein `--dj` (Mixxx), `scripts/dj.sh` (Controller/Karte/Mapping erkennen, Mixxx-Einstellungen,
      Vollbild-Start), `/api/dj`, Karte System → DJ-Modus (2026-12-07; pytest mit Attrappen für USB/ALSA/Sequencer,
      Demo im Browser). Offen auf echter Hardware: Gerätename von PortMidi, Mapping-Zuordnung, Latenz, Pi 4 vs. 5
- [x] Beamer/Party-Bild: Seite `/screen` (Cover, fünf Visualisierungen, Liedtext von LRCLIB, Diaschau, Uhr,
      Ankündigungen), Pegel per WebSocket (CamillaDSP oder Takt), Karte System → Beamer, zweiter HDMI
      (`service.sh screen`), Profil `screen` für einen Beamer-Pi (2026-12-07; pytest, alle Modi in Chromium
      1920×1080 geprüft, ~47 fps). Offen auf echter Hardware: Fensterplatz unter labwc, LRCLIB-Erreichbarkeit,
      Pegel aus echtem CamillaDSP, Last auf dem Pi 4 mit Display + Beamer
- [x] Karaoke: Karaoke-Datei am PC (Demucs zwei Stems + ffmpeg), Tausch an gleicher Stelle am Pi, Beamer auf Liedtext,
      Sprachbefehl „Gesang raus“ (2026-12-07; pytest mit Demucs-Attrappe, echtem mpd-Tausch, Demo im Browser). Offen:
      Demucs-Qualität/-Laufzeit mit echter Musik, MPD `findadd`-Filter auf Bookworm
- [x] Auto-DJ (passenden Titel vor dem Ende einreihen, MPD-Crossfade, Verlauf), „Danach: …“ am Display und Beamer,
      Wellenform im Fortschrittsbalken (2026-12-07; pytest gegen echten mpd 0.23 mit null-Ausgabe: addid +0,
      nextsong, crossfade; Demo im Browser 1024×600)
- [x] Songanalyse am PC → Sidecars (`scripts/pc/analyse.py`: BPM, Tonart/Camelot, LUFS, Wellenform, Stems per Demucs;
      `sync.sh`), Pi liest sie (`soundpi/sidecar.py`): Chips unter Jetzt, „Passt danach“ mit Einreihen, Beamer-Takt,
      `.lrc`-Vorrang (2026-12-07; pytest mit synthetischen Klick-Spuren + Kalibriersinus, Demo im Browser). Offen:
      echte Musik (Genauigkeit BPM/Tonart bei Pop/Rock), Demucs-Laufzeit, MPD `addid +0` auf Bookworm 0.23
- [x] Wunschbox: Gäste-Seite `/wish` per QR-Code (Beamer-Ecke, Dialog Musik → Wünsche), Treffer aus der Bibliothek,
      Einreihen/Erledigt am Display, Ratenbegrenzung, Hotspot-Adresse (2026-12-07; pytest inkl. MPD-Dateinamensuche
      gegen echten mpd, Handy-/Touch-/Beamer-Ansicht in Chromium)
- [x] Wunschbox mit Streaming (Tidal/Spotify über Music Assistant: Titelsuche + Einreihen hinter den laufenden Titel)
      und Stimmen (👍 je Handy, Top-Wunsch auf dem Beamer, Sortierung) (2026-12-07; pytest gegen nachgebauten MA-Server
      und Demo, Handy/Touch/Beamer in Chromium). Offen auf echter Hardware: `option=next` bei MA 2.10 mit Squeezelite
- [x] Abgleich Tidal-/Spotify-Liste ↔ Bibliothek (≡ auf der Kachel, ✓/– je Titel) + Einkaufsliste als Textdatei im
      Musikordner (2026-12-07; pytest mit Demo und nachgebautem MA-Server, Dialog in Chromium). Offen: MA-Befehlsnamen
      `*_tracks` gegen echtes MA 2.10 prüfen
- [x] Beamer: Videoclips in der Diaschau, DJ-Modus (Visualisierung im festen Takt + „DJ legt auf“, während Mixxx läuft),
      Party-Checkliste `docs/party.md` (2026-12-07; pytest, Chromium mit WebM-Clip). Offen: H.264-Wiedergabe im Pi-Chromium
      (WebM/VP9 sicher), Last Beamer + Mixxx auf dem Pi 4
- [x] Party-Modus (ein Schalter für Beamer, Auto-DJ, Wunschbox; Rückstellung), Beamer-Boost „Kleiner Beamer“ +
      Farbschema Kontrast, Energie-Kurve aus Sidecars (Aufbau/Drop), Kinder-Ruhebild auf dem Beamer (2026-12-07;
      pytest, Beamer-Ansichten 1920×1080 und Touch 1024×600 in Chromium)
- [x] Feinschliff: Wünsche hinter „Danach“ mit Gastname, Sprachbefehle Wunschbox auf/zu + „nächsten Wunsch einreihen“,
      Beamer passt Canvas-Breite an die Bildrate an, Bildschirmfotos der neuen Ansichten im README (2026-12-07; pytest,
      Beamer + Touch in Chromium)
- [x] Mixxx-Übertragung an den Beamer (Icecast-kompatibler Empfänger, Titel aus Mixxx, echte Pegel/Beat/BPM per ffmpeg,
      Laptop-Mix über die Anlage per aplay, Mixxx-Profil aus dj.sh) (2026-12-07; pytest mit echtem Ogg-Stream + ffmpeg
      und aplay-Attrappe, Beamer/Display in Chromium mit Live-Stream). Offen auf echter Hardware: libshout PUT/SOURCE
      von Mixxx 2.5, Verzögerung aplay, Strg+L merkt sich Mixxx?
- [x] Countdown auf dem Beamer (Mitternacht/Uhrzeit/in n Min, Ecke → bildschirmfüllend → Konfetti + Text)
      (2026-12-07; pytest, drei Phasen in Chromium)
- [x] Auto-DJ mit Energie-Stimmung (halten/ruhig/mittel/Party, Party-Modus stellt Party ein), Beamer-Lichtorgel und
      „Beamer dunkel“, Stream-Analyse mit numpy (2026-12-07; pytest, Beamer/Display in Chromium)
- [ ] Offen auf echter Hardware: ma-native.sh auf dem Pi 4 (Dauer, RAM beim Übersetzen, SD-Platz ~4 GB),
      Journal-Leserecht der Gruppe systemd-journal
- [ ] Offen auf echter Hardware: Hotspot mit echtem NetworkManager (dnsmasq-base, Lease-Datei lesbar?,
      Heimnetz kehrt nach „aus“ zurück?), `--simulate-touch-screen-with-mouse` am Elecrow-Display, polkit-
      Regel, `Soundpi Master`-Softvol erscheint erst nach erstem Öffnen, USB-Bluetooth-Stick als A2DP-Quelle
      (`bluealsa:DEV=…` ohne HCI-Angabe), Kartenerkennung ohne HAT
- [ ] Offen auf echter Hardware: Bluetooth-Ausgang (alsaloop-Puffer, AVRCP-Lautstärke), Freisprechen
      (SCO am Pi-4-BT, Echo, Mikro-Pegel, +CLIP je Handy), ma-native.sh (Dauer der Installation,
      aiolibdatachannel-Übersetzung, go-librespot), mode.sh-Wechsel Ende-zu-Ende
- [ ] Offen auf echter Hardware (Plattform): CamillaDSP-Konfiguration vom echten Programm annehmen
      lassen, Loopback-Kette + Takt (S32_LE-Annahme des WM8960), lgpio/GPIO-Schaltungen, gpio-poweroff-
      Polung, nmcli/udev, Pi 5 im Koffer (gpiochip4, PSU_MAX_CURRENT), snapclient findet PCM `room`/`music`,
      Messung durch die Loopback-Kette mit echtem Mikrofon, RF-ARA-300 AUX-Stecker/Pegel/EQ-Durchlauf
