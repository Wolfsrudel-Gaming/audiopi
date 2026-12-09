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
| **Beamer: Party-Modus** | **Beamer: Kontrast (kleiner Beamer)** | **Wunschbox am Handy** |
| ![](docs/screenshots/screen-party.png) | ![](docs/screenshots/screen-contrast.png) | ![](docs/screenshots/wish-guest.png) |
| **Wünsche am Display** | **Abgleich Tidal-Liste ↔ Bibliothek** | |
| ![](docs/screenshots/wish-touch.png) | ![](docs/screenshots/compare.png) | |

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
`--no-tidal` (ohne Tidal Connect), `--no-bluetooth`, `--no-auto-update`, `--ma-docker` (Music Assistant
in Docker statt in eigener Python-Umgebung). Entfernen: `sudo ./uninstall.sh`.

Rollen und Erweiterungen:

| Aufruf | Ergebnis |
|---|---|
| `sudo ./install.sh` | Zuhause (Standard): Lautsprecher mit Display, Sprache, Streaming |
| `sudo ./install.sh --dsp` | zusätzlich Klangprozessor (CamillaDSP: Equalizer, Weichen, Laufzeit, Einmessen) – Seite **Klang** (`/sound`) |
| `sudo ./install.sh --profile car` | Autoradio: Fahr-Ansicht als Startseite, Dienst `soundpi-car` (Zündung, Verstärker-Freigabe, Lenkradtasten), Klangprozessor an – [docs/auto](docs/auto/README.md) |
| `sudo ./install.sh --profile case` | Sound-Koffer: Klangprozessor an, Soundkarte und Live-Eingang am Display wählbar, Fahr-Ansicht per Schalter – [docs/koffer](docs/koffer/README.md) |
| `sudo ./install.sh --dj` | DJ-Modus: Mixxx mit USB-Controller, Start am Display unter System → DJ-Modus |
| `sudo ./install.sh --profile screen --screen-server soundpi.local` | Beamer-Pi: zeigt nur das Party-Bild (`/screen`) der Zentrale – Cover, Visualisierung, Liedtext, Diaschau |
| `sudo ./install.sh --multiroom server` | dieser Soundpi wird Multiroom-Zentrale (Snapcast) – [docs/multiroom](docs/multiroom/README.md) |
| `sudo ./install.sh --profile satellite --multiroom-server soundpi.local` | Empfänger in einem weiteren Raum (zweiter Pi; ESP32-Variante siehe Doku) |
| `sudo ./install.sh --profile full` | **Vollpaket:** alle Bausteine werden installiert (Klangprozessor, Fahrzeug-Dienst, Snapcast, Einmessen, Bluetooth-Ausgang, Freisprechen, Music Assistant). Die Betriebsart wird danach am Display gewählt – siehe unten |
| `sudo ./install.sh --full` | eine vorhandene (abgespeckte) Installation zum Vollpaket nachrüsten, Betriebsart bleibt – geht auch am Display |
| `sudo ./install.sh --tidal` / `--no-voice` … | einzelne Bausteine dazu- oder abschalten (`--voice`, `--streaming`, `--tidal`, `--bluetooth`, `--kiosk`, jeweils auch `--no-…`) – geht auch am Display |

Die Auswahl wird in `/etc/soundpi/install.conf` gemerkt; ein erneuter Aufruf ohne Optionen ist
ein Update mit denselben Einstellungen.

### Betriebsart und Bausteine am Display – ohne SSH

Unter **System → Betriebsart** lässt sich jederzeit zwischen *Zuhause*, *Auto*, *Koffer*,
*Raum-Empfänger* und *Vollpaket* umschalten, der Klangprozessor ein- und ausschalten und die
Multiroom-Rolle (aus / Zentrale / Empfänger) wählen. Darunter stehen die **Bausteine** mit je einem
Schalter: Sprachsteuerung, Streaming (Music Assistant), Tidal Connect und Bluetooth. Einschalten
lädt alles Fehlende nach (Pakete, Sprachmodelle, Music-Assistant-Umgebung – Internet nötig),
Ausschalten stoppt nur die Dienste, Programmdateien bleiben. **„Vollpaket nachrüsten“** macht aus
einer abgespeckten Installation in einem Rutsch das Vollpaket (bis zu 2 GB); danach ist jede
Betriebsart sofort da.

Dahinter läuft `install.sh --update` mit der neuen Auswahl als Hintergrund-Einheit `soundpi-mode`.
Das Display zeigt währenddessen die letzten Zeilen des Installer-Protokolls
(`/var/log/soundpi-install.log`, auch `journalctl -u soundpi-mode`), danach Hinweise des Laufs
und – falls nötig – einen Knopf **„Jetzt neu starten“** (z. B. wenn die Loopback-Karte neue
Parameter braucht). Dienste und `/etc/asound.conf` werden umgestellt, der Core startet neu – ein
bis zwei Minuten (mit Nachladen länger), die Musik stoppt kurz. Boot-Dateien werden dabei nie
angefasst; für das echte Autoradio (gpio-poweroff) einmal `sudo ./install.sh --profile car` von
Hand ausführen. Neue Versionen des Programms kommen weiter über das automatische Update auf alle
Geräte – die Bausteine, die ein Gerät gewählt hat, behält es dabei.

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

### Unterwegs ohne Router: eigenes WLAN (Hotspot)

Auf Montage, im Auto oder auf der Baustelle gibt es kein Heimnetz. Dann spannt Soundpi ein
**eigenes WLAN** auf: **System → Netz / WLAN → „Eigenes WLAN (Hotspot)“** einschalten. Die Karte
zeigt Netzname, Passwort und einen **QR-Code** – mit der Handy-Kamera scannen, verbinden, dann
`http://10.42.0.1:8080` im Browser öffnen (Pi = 10.42.0.1). Name und Passwort lassen sich am
Display ändern; der Installer trägt beim ersten Lauf ein zufälliges Passwort in config.toml ein
(`[network] hotspot_password`).

Findet der Pi **90 s nach dem Start** weder WLAN noch Kabel (`hotspot_fallback = true`), schaltet er
das eigene WLAN **von selbst** ein – so bleibt er auch ohne Router immer erreichbar. Solange der
Hotspot läuft, ist das Heimnetz getrennt („Netze suchen“ gesperrt); ausschalten verbindet wieder.
Im eigenen WLAN hat der Pi **kein Internet**: AirPlay und Bluetooth vom Handy gehen, Spotify Connect
und Music Assistant nicht (dafür das Handy als Hotspot nutzen und den Pi damit verbinden).

### Ohne HAT: Kopfhörerbuchse, USB-Karte oder nur Bluetooth

Der Installer erkennt die Soundkarte selbst und trägt sie in `[audio] card` ein: WM8960-HAT,
sonst eine USB-/I2S-Karte, sonst die Kopfhörerbuchse des Pi 4 (`Headphones`), sonst HDMI. Ist
**gar keine** Karte da, läuft Soundpi trotzdem (Karte `Loopback`): der Ton geht dann nur über einen
Bluetooth-Lautsprecher oder -Kopfhörer (System → Bluetooth → „Lautsprecher suchen“ → „Als Ausgang“).
Karten ohne HAT-Regler bekommen den Software-Regler „Soundpi Master“; ohne Mikrofon-Eingang
(`capture_card = "none"`) hört die Sprachsteuerung nichts, stört aber nicht. Steckt der HAT
später, trägt das nächste Update ihn wieder ein.

### Service-Zugriff ohne SSH

Unter **System → Service / Zugriff**: **SSH-Zugang** ein-/ausschalten (Anmeldung mit Benutzer und
Passwort des Pi, die Karte zeigt `ssh <benutzer>@<hostname>.local`), **Terminal öffnen** (ein
Terminalfenster über der Oberfläche, am Display bedienbar), **Desktop zeigen** (beendet die
Vollbild-Oberfläche; zurück über das Symbol „Soundpi“ auf dem Desktop oder vom Handy aus über
„Oberfläche starten“). Raspberry Pi OS bleibt die Grundlage (Kernel, Treiber, Desktop) – Soundpi ist
die Oberfläche, die beim Start sofort erscheint und von der aus alles erreichbar ist.

### DJ-Modus: Mixxx mit USB-Controller

Baustein **DJ-Modus** (`sudo ./install.sh --dj` oder Schalter unter System → Betriebsart) installiert
[Mixxx](https://mixxx.org) (freies DJ-Programm, Trixie: 2.5). Unter **System → DJ-Modus** zeigt die
Karte vier Punkte: Mixxx installiert, erkannter USB-Controller (z. B. Numark Mixtrack Platinum/FX –
Hersteller inMusic/Numark, Pioneer DJ, Hercules, Native Instruments, Akai werden erkannt), Audio
(über das Interface des Controllers: Master auf Kanal 1/2, Vorhören auf 3/4; ohne Controller-Audio über
das Soundpi-Gerät `music`) und die mitgelieferte Tastenbelegung (Mapping). **Mixxx starten** öffnet
Mixxx im Vollbild über der Oberfläche; Soundpi pausiert solange. Beim ersten Start legt `scripts/dj.sh`
die Mixxx-Einstellungen an (`~/.mixxx/mixxx.cfg`, `soundconfig.xml`: Musikordner `/srv/soundpi/music`,
Tonart als Camelot/„Lancelot“, Controller eingeschaltet, Mapping zugeordnet) – vorhandene Einstellungen
bleiben unangetastet. Zurück zur Oberfläche: Mixxx schließen oder **Mixxx beenden** (auch vom Handy aus).

Verkabelung Koffer: Master-Ausgang des Controllers → Live-Eingang des Koffers (oder direkt in den
Verstärker), Kopfhörer an den Controller. **Streaming-Dienste gehen in Mixxx nicht** (Tidal, Spotify):
Mixxx spielt Dateien. Wer mit dem **Tidal-DJ-Abo** auflegen will, nutzt Serato/VirtualDJ am Laptop und
den Koffer als Anlage – siehe [docs/dj](docs/dj/README.md).

**Übertragung an den Beamer:** Mixxx kann seinen Mix per „Live-Übertragung“ (Icecast 2) an Soundpi
schicken – dann zeigt der Beamer den laufenden Titel aus Mixxx und **echte Pegel** (Beat, BPM) statt
des festen Takts. Soundpi startet dafür einen kleinen Icecast-kompatiblen Empfänger auf Port `8097`
(`[dj] stream_port`, Mount `/dj/stream`, Login `source`, Passwort steht in der DJ-Karte). Beim ersten
Start legt `dj.sh` in Mixxx das Profil „Soundpi“ an (`~/.mixxx/broadcast_profiles/Soundpi.bcp.xml`,
Ogg Vorbis 128 kbit/s, Titel dynamisch); einschalten muss man die Übertragung in Mixxx einmal selbst
(**Optionen → Live-Übertragung**, Strg+L – Mixxx merkt es sich). Läuft Mixxx auf einem **Laptop im
WLAN**, trägt man die Adresse aus der Karte in Mixxx ein; mit **Über die Anlage spielen** gibt der Pi
den Mix zusätzlich über seine Anlage aus (`aplay -D music`, ca. 0,5–1 s Verzögerung, Vorhören bleibt am
Laptop). Läuft Mixxx auf dem Pi selbst, bleibt die Wiedergabe aus (der Ton kommt vom Controller).

### BPM, Tonart und passende Titel (Analyse am PC)

Der Pi rechnet nichts nach – die Analyse läuft zuhause am PC und wandert als **Sidecar-Datei** neben
die Musik (`Titel.flac` → `Titel.soundpi.json`). Einmal einrichten: Python 3 (≥ 3.10), `pip install numpy`,
[ffmpeg](https://ffmpeg.org) im PATH. Dann:

```
python3 scripts/pc/analyse.py ~/Musik            # neue Titel: BPM, Tonart (Camelot + A-Moll/C-Dur), Lautheit (LUFS),
                                                 #   Spitzenpegel, erster Schlag, Intro/Outro, Wellenform, Energieverlauf
python3 scripts/pc/analyse.py --stems Party/     # zusätzlich Stems (Gesang, Drums, Bass, Rest) – braucht `pip install demucs`,
                                                 #   Grafikkarte empfohlen (CPU: Minuten je Titel) → Titel.stems/*.mp3
scripts/pc/sync.sh ~/Musik                       # rsync nach soundpi.local:/srv/soundpi/music (oder Ordner aufs Netzlaufwerk kopieren)
```

Am Display erscheinen unter **Jetzt** die Chips `124 BPM · 8A · A-Moll · -10 LUFS`, der Fortschrittsbalken wird zur
**Wellenform** (mit Intro-/Outro-Marke) und darunter stehen **Passt danach:** zwei harmonisch passende Titel (gleiche Tonart, Nachbar im Camelot-Rad oder Dur/Moll-Partner, Tempo ±8 %,
halbes/doppeltes Tempo gedämpft) – antippen reiht den Titel direkt hinter den laufenden ein. Der Beamer bildet
die Pegel zum echten Takt nach (BPM + erster Schlag), **Musik** zeigt, wie viele Titel analysiert sind.
**Auto-DJ** (Chip in derselben Zeile) reiht kurz vor dem Ende jedes analysierten Titels automatisch den besten passenden
ein, meidet die letzten 25 gespielten und schaltet die MPD-Überblendung ein (4 s, `POST /api/sidecar/autodj
{"on": true, "crossfade": 4, "lead": 25}`; `lead` = Sekunden vor dem Ende, bei bekanntem Outro-Beginn entsprechend
früher). Der Beamer und die Jetzt-Ansicht zeigen „Danach: …“. Eine `Titel.lrc` neben der Datei hat beim Liedtext
Vorrang vor LRCLIB.

**Karaoke:** `python3 scripts/pc/analyse.py --karaoke Party/` trennt mit Demucs nur Gesang/Rest (schneller als
`--stems`) und legt `Titel.karaoke.mp3` daneben (Tags „Titel (Karaoke)“, Album „… (Karaoke)“, Genre Karaoke – MPD
zeigt sie als eigenes Karaoke-Album, „Alles zufällig“ lässt sie weg). Am Display erscheint dann oben der Knopf
**Karaoke**: Gesang raus an genau derselben Stelle, der Beamer springt auf den Liedtext; nochmal antippen holt
den Gesang zurück. Per Sprache: „Gesang raus“, „Karaoke aus“. Schnittstelle: `POST /api/sidecar/karaoke
{"on": true}`, `GET /api/sidecar`,
`GET /api/sidecar/matching?file=…`, `POST /api/sidecar/play {"file": …, "enqueue": true}`, `GET /api/sidecar/stats`.

### Beamer / Party-Bild (`/screen`)

Jeder Soundpi liefert unter `http://<name>.local:8080/screen` ein Vollbild für Beamer oder Fernseher:
Cover, Titel, Interpret, Fortschritt und „Gleich: …“, dazu Pegel-Balken im Takt. Die Karte
**System → Beamer / Party-Bild** steuert alles: **Anzeige** (Automatisch = Cover bei Musik, sonst Diaschau
oder Uhr; Cover; Visualisierung; Liedtext; Diaschau; Uhr), **Farben** (Neon, Warm, Eis, Schwarz-weiß,
Regenbogen), **Visualisierung** (Balken, Ringe, Funken, Welle, Tunnel) und **Ankündigung** (Text per
Bildschirmtastatur, erscheint 60 s groß auf dem Beamer, z. B. „Buffet ist eröffnet!“). Liedtexte kommen
zeitsynchron von [LRCLIB](https://lrclib.net) (frei, ohne Konto; braucht Internet, Treffer werden
gespeichert). Diaschau: Bilder (JPG/PNG/WebP) und stumme Videoclips (MP4/WebM, laufen bis zum Ende) nach
`/srv/soundpi/pictures` kopieren (Netzlaufwerk
`\\soundpi\musik` liegt daneben – oder per USB-Stick/`scp`). Mit Klangprozessor kommen die Pegel aus
CamillaDSP, sonst werden sie zum Takt nachgebildet. Tasten am Beamer-Browser: `1`–`5` Visualisierung,
`t` Farben, `f` Vollbild.

Drei Wege zum Beamer:

| Weg | Einrichtung |
|---|---|
| **Zweiter HDMI-Ausgang** desselben Pi (Pi 4/5 haben zwei Micro-HDMI) | Beamer an HDMI 1, dann **System → Beamer / Party-Bild → Beamer-Fenster an**: ein zweites Chromium-Fenster öffnet sich rechts neben dem Touch-Display (1920×1080). Pi 4 mit Display + Beamer + Streaming wird knapp, Pi 5 schafft es. |
| **Beamer-Pi** (alter Pi 4, 2 GB reichen) | `sudo ./install.sh --profile screen --screen-server soundpi.local` – nur Kiosk, keine Audio-Dienste; verbindet sich per WebSocket mit der Zentrale. Bild hängt nur noch am WLAN/LAN. |
| **Fernseher/Beamer mit Browser** oder Laptop | `http://soundpi.local:8080/screen` öffnen, `f` für Vollbild. |

### Wunschbox: Gäste wünschen sich Lieder per QR-Code

Auf einer Party scannen Gäste den QR-Code auf dem Beamer (Ecke unten links) oder im Dialog
**Musik → Wünsche** und landen auf `http://<name>.local:8080/wish`: eine kleine Handy-Seite mit Name
(optional) und Titel/Interpret, ohne Anmeldung und ohne App. Der Pi sucht sofort in der Bibliothek
(Titel, Interpret, Dateiname) **und bei Music Assistant** (Tidal, Spotify, YouTube Music – sobald die Konten
verbunden sind) und meldet dem Gast, was gefunden wurde („Bohemian Rhapsody – Queen (Tidal)“). Gäste
stimmen mit 👍 für Wünsche anderer (je Handy eine Stimme), der Beamer zeigt den Top-Wunsch, das Display
sortiert nach Stimmen. Am Touch-Display zeigt der Knopf
**Wünsche** die Zahl der offenen Wünsche; im Dialog gibt es je Wunsch **Einreihen** (Treffer hinter den
laufenden Titel: Bibliothek über MPD, Streaming über die Music-Assistant-Warteschlange – „Einreihen (Tidal)“),
**Erledigt** und Löschen, dazu **Wunschbox schließen** (Gäste
bekommen dann „gerade geschlossen“) und **Erledigte löschen**. Je Handy ist alle 15 s ein Wunsch möglich,
höchstens 200 werden behalten (`/var/lib/soundpi/wishes.json`). Läuft der eigene Hotspot, zeigt der
QR-Code dessen Adresse; der Beamer blendet die Ecke aus, wenn die Wunschbox geschlossen ist oder
**System → Beamer / Party-Bild → Wunschbox auf dem Beamer** aus ist. Gäste sehen die letzten 20 Wünsche
mit Status (offen, eingereiht, erledigt), aber keine Namen anderer Geräte oder Dateinamen.

### Party-Modus, kleiner Beamer, Energie-Kurve

**Party-Modus** ist ein Schalter für alles auf einmal: Pille **Party** unter Jetzt, Knopf **Party-Modus** in der
Beamer-Karte oder „Party-Modus an“ per Sprache. Der Beamer wechselt alle 30 s zwischen Cover und
Visualisierung und rotiert dabei durch alle fünf Visualisierungen, Intensität hoch, „Danach: …“ und die
Wunschbox-Ecke sind an; Auto-DJ läuft (wenn Sidecars da sind) und die Wunschbox ist geöffnet. **Party-Modus
beenden** stellt alle vorherigen Einstellungen zurück (gemerkt in `/var/lib/soundpi/party.json`).

**Kleiner Beamer: mehr Kontrast** (Beamer-Karte, Taste `b` am Beamer-Browser) holt aus einem schwachen
Beamer mehr heraus: reines Schwarz statt Farbverlauf und unscharfem Cover (dunkle Flächen fressen nur
Licht), kräftigere Farben, dickere Linien, harte Textschatten. Dazu passt das Farbschema **Kontrast**
(weiß/gelb/cyan). Tipp: im Beamer-Menü den Modus „Dynamisch/Hell“ und Lichtpegel „Hoch“ wählen.

**Energie-Kurve:** Titel mit Sidecar (siehe oben) tragen ihren Lautheitsverlauf je 2 s. Der Beamer nutzt
ihn: leise Stellen bleiben ruhig, laute werden wild, vor einem Aufbau zittern die Ringe und der Tunnel
beschleunigt, beim Drop blitzt das Bild kurz auf. Abschaltbar über `POST /api/screen {"energy": false}`.

**Kindermodus auf dem Beamer:** Ist der Kindermodus an, zeigt der Beamer ein ruhiges, dunkles Bild mit Uhr –
keine Visualisierung, keine Wunschbox (`{"kids_calm": false}` schaltet das ab).

**Lichtorgel und dunkel:** Die Visualisierung **Lichtorgel** macht aus dem Beamer ein Partylicht – drei
Farbfelder (Bass, Mitten, Höhen), die Farben wechseln mit jedem Schlag; den Beamer dafür auf eine helle
Wand oder die Decke richten (im Party-Modus rotiert sie mit). **Beamer dunkel** (Beamer-Karte, Taste `0`
auf der Beamer-Seite) schaltet das Bild für Reden, Pausen oder den Tortenanschnitt komplett schwarz.

**Countdown** (Beamer-Karte → Countdown …): Mitternacht, in 5/15/60 Minuten oder eine Uhrzeit. Ab zehn
Minuten vorher zählt der Beamer in der Ecke, die letzte Minute bildschirmfüllend, bei null regnet Konfetti
und der Text erscheint („Frohes neues Jahr!“, frei wählbar).

**Auto-DJ-Energie:** Neben **Auto-DJ** unter Jetzt steht ein Chip **Energie: halten / ruhig / mittel /
Party**. Der Auto-DJ zieht dann Titel mit passender Energie nach vorn (aus der Energie-Kurve und der
Lautheit der Sidecars) – „halten“ bleibt bei der Energie des laufenden Titels, der Party-Modus stellt
„Party“ ein und danach zurück.

**Eingereihte Wünsche** stehen am Display und auf dem Beamer hinter „Danach: …“ mit Namen („· Wunsch von Anna“).
**Bildrate:** Der Beamer misst seine Bilder pro Sekunde und schaltet bei dauerhaft unter 24 fps die Zeichenfläche
automatisch von 1920 auf 1280 und dann 960 Pixel Breite zurück (die Beamer-Auflösung bleibt, nur die Rechenlast
sinkt). `/screen?fps=1` zeigt Bildrate und Breite oben rechts, `/screen?width=1280` legt die Breite fest.

**DJ-Modus auf dem Beamer:** Läuft Mixxx (System → DJ-Modus), pausiert Soundpi – der Beamer läuft trotzdem
weiter: Visualisierung im festen Takt, oben „DJ legt auf“, Wunschbox-Ecke bleibt. Echte Pegel gibt es nur,
wenn der Controller-Master über den Live-Eingang des Klangprozessors läuft.

Für den ganzen Abend gibt es eine Checkliste: [docs/party.md](docs/party.md).

### Tidal-Playlist mit der Bibliothek abgleichen, Einkaufsliste

Für Mixxx braucht es Dateien, Tidal liefert nur Streams. Der Weg: in Tidal entdecken, als Datei kaufen
(Bandcamp, Beatport, Qobuz …), in Mixxx auflegen. Dafür gibt es in der Streaming-Ansicht auf jeder
Playlist-, Album- und Künstler-Kachel oben rechts das Zeichen **≡** → **Abgleich**: der Pi holt die Titel
der Liste über Music Assistant und prüft je Titel, ob er als Datei in `/srv/soundpi/music` liegt (Titel +
Interpret, „feat.“, „Remaster“ und „Radio Edit“ werden ignoriert, Live-Fassungen zählen nicht als vorhanden).
**Einkaufsliste in den Musikordner** schreibt die fehlenden Titel als `Einkaufsliste – <Name>.txt` neben
die Musik – am PC über das Netzlaufwerk `\\soundpi\musik` lesbar, zum Abhaken beim Kaufen.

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
(ohne Docker in eigener Python-Umgebung, installiert der Installer). Die Konten verbindest du einmal am Handy oder PC:

1. Am Display **System → Streaming-Konten → Konten verbinden …** antippen. Es öffnet sich die
   Vollbild-Seite „Streaming einrichten“: links fünf Schritte (installiert, Dienst läuft, antwortet,
   Soundpi angemeldet, Konten verbunden), rechts Adresse (`http://<IP>:8095`) groß, QR-Code zum
   Scannen mit der Handy-Kamera, Zugangsdaten (Passwort nur am Display selbst) und je Dienst die
   Klickfolge. Läuft Music Assistant nicht, zeigt die Seite stattdessen den Grund, das Dienst- und
   Installationsprotokoll und die Knöpfe **Neu starten**, **Nachinstallieren** und **Über Docker**;
   während einer Installation läuft der Fortschritt live mit. Die Seite ist scrollbar (ziehen).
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
- **Bluetooth-Lautsprecher oder Kopfhörer als Ausgang:** Lautsprecher in den Kopplungsmodus
  bringen, **System → Bluetooth → Lautsprecher suchen**, Treffer antippen (koppelt und verbindet),
  dann **„Als Ausgang“**. Ab da spielt alles (Radio, Streaming, Sprache) über den Bluetooth-
  Lautsprecher; die Lautstärke-Leiste regelt ihn mit. „Ausgang aus“ → wieder der eigene Lautsprecher.
  Die Wahl bleibt über Neustarts erhalten; ist der Lautsprecher aus, geht der Ton automatisch
  zurück an den HAT. (Verzögerung ca. 0,2–0,3 s – für Filme ungeeignet, für Musik egal.)
- **Freisprechen:** Ist ein Handy gekoppelt, meldet es Anrufe an den Soundpi (Telefonprofil HFP).
  Ein Anruf erscheint groß am Display – **Annehmen / Ablehnen / Auflegen** – oder per Sprache
  („Anruf annehmen“, „Auflegen“, „Wahlwiederholung“). Gesprächston über den Lautsprecher, die
  Mikrofone des HAT nehmen auf; Musik wird dabei leise, der Sprachassistent hört nicht mit.
  Im Auto ist das die nachgerüstete Freisprecheinrichtung – die Fahr-Ansicht zeigt den Anruf auch.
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
| Telefon | „Anruf annehmen“, „Rangehen“, „Auflegen“, „Anruf ablehnen“, „Wahlwiederholung“ |
| Karaoke | „Gesang raus“, „Karaoke“, „Karaoke aus“, „Gesang wieder rein“ (nur bei Titeln mit Karaoke-Datei) |
| Party | „Party-Modus an“, „lass uns feiern“, „Party aus“ (Beamer, Auto-DJ, Wunschbox auf einmal) |
| Wunschbox | „Wunschbox auf“ / „Wunschbox zu“, „nächsten Wunsch einreihen“ (Wunsch mit den meisten Stimmen, sonst der älteste) |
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
 Handy ──Telefonat (HFP)─► bluez-alsa ◄─► arecord/aplay ───┤  (Freisprechen: "voice" + "mic")
 Handy ──Spotify──► raspotify ──┐                          │      │  HTTP + WebSocket
 Handy ──AirPlay──► shairport ──┼─► ALSA "music" ◄─────────┘      │
 Radio/Dateien ──► MPD ─────────┘  (Softvol,      ┐               │
                                     Ducking)     ├─dmix─► pcm.soundpi_sink ─► WM8960 ─► Lautsprecher / 3,5 mm
                                                  │            └─► hw:Loopback,0,2 ─► alsaloop ─► bluealsa ─► BT-Lautsprecher
                   soundpi-core ─► ALSA "voice" ──┘       ▲
                     │  ▲  (Player, API, Assistent, Piper-TTS)
          Metadaten ─┘  │
                   soundpi-voice ◄── ALSA "mic" (dsnoop) ◄── WM8960-Mikrofone
                   (openWakeWord + Vosk, offline)
```

- **soundpi-core** (`soundpi/core.py`): Web-Oberfläche, REST/WebSocket-API, verwaltet die Quellen
  (pausiert die anderen, wenn eine startet), führt Sprachbefehle aus und antwortet mit Piper.
- **Music Assistant** (`soundpi-music-assistant`): hält die Streaming-Konten; spielt auf
  dem Player „Soundpi“ (`soundpi-squeezelite` → ALSA „music“). soundpi-core spricht dessen
  WebSocket-API über einen eigenen kleinen Client (`soundpi/ma_client.py`, läuft ab Python 3.11).
  Läuft **ohne Docker** in einer eigenen Python-3.14-Umgebung unter `/opt/soundpi/ma`
  (`scripts/ma-native.sh`: uv lädt Python 3.14 nach, das offizielle Wheel aus dem GitHub-Release,
  go-librespot für Spotify, ffmpeg aus Trixie). Auf Bookworm (ffmpeg 5) oder mit `--ma-docker`
  bleibt es beim Docker-Image. Tidal Connect bleibt Docker-only.
- **Bluetooth** (`soundpi/sources/bluetooth.py`, `soundpi/bluealsa.py`): Ton über bluez-alsa mit den
  Profilen a2dp-sink (Empfang), a2dp-source (Senden) und hfp-hf (Telefon); Titel/Steuerung über
  BlueZ (AVRCP). Gekoppelt wird nur im Kopplungsmodus (2 Minuten), danach gilt das Gerät als vertraut;
  Lautsprecher koppelt der Soundpi selbst (Suche → Pair → Trust → Connect).
  - **Bluetooth-Ausgang** (`soundpi/btout.py`): dmix kann nicht direkt auf bluealsa spielen, deshalb
    wird das Mischer-Ziel `pcm.soundpi_sink` (`/etc/soundpi/asound-sink.conf`) auf den Loopback-
    Substream 2 umgestellt und `alsaloop` schiebt den Ton zu `bluealsa:DEV=…,PROFILE=a2dp`; mit
    Klangprozessor leitet CamillaDSP seinen Ausgang auf denselben Loopback um. Lautstärke geht als
    AVRCP-Absolutlautstärke an den Lautsprecher.
  - **Freisprechen** (`soundpi/handsfree.py`): bluez-alsa stellt den RFCOMM-Kanal (AT-Befehle:
    RING/+CLIP/+CIEV lesen, ATA/AT+CHUP/AT+BLDN senden) und zwei SCO-PCMs; zwei kleine
    `arecord | aplay`-Ketten verbinden sie mit „voice“ und „mic“. Kein oFono.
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
| Kein Ton | `aplay -l` zeigt `wm8960soundcard`? Sonst Overlay in config.txt + Neustart. Ohne HAT: `[audio] card` in config.toml (Installer trägt die erkannte Karte ein) oder Bluetooth-Lautsprecher als Ausgang. Dann `/opt/soundpi/scripts/audio-test.sh` |
| Display zeigt eine andere IP als die FRITZ!Box | Kabel und WLAN gleichzeitig (zwei Adressen) oder alter Lease: System → Status zeigt jetzt alle Adressen, die an der Standardroute zuerst („Standard“); im Zweifel `http://<hostname>.local:8080` nutzen |
| Oberfläche vom Handy nicht erreichbar | `[general] http_host = "0.0.0.0"` in config.toml (der Installer stellt die alte Vorgabe 127.0.0.1 um), `sudo systemctl restart soundpi-core`, Adresse unter System → Status („Vom Handy“) |
| Scrollen mit dem Finger geht nicht | Kiosk startet Chromium mit `--simulate-touch-screen-with-mouse` (Display meldet sich als Maus); dazu scrollt die Oberfläche beim Ziehen selbst. Nach einem Update: Oberfläche neu starten (System → Service) |
| Terminal/Desktop vom Display geht nicht | `sudo /opt/soundpi/scripts/service.sh status`; braucht die Desktop-Sitzung des Benutzers aus install.conf (`TARGET_USER`) und ein Terminalprogramm (`lxterminal`) |
| Ton nur leise | `alsamixer -c wm8960soundcard`: „Speaker“/„Headphone“ hoch, oder `sudo /opt/soundpi/scripts/mixer-setup.sh` |
| Weckwort reagiert schlecht | Mikro-Pegel in `alsamixer` (Capture), `wake_threshold` in config.toml anpassen |
| Display bleibt schwarz/Browser fehlt | `journalctl -u soundpi-core -n 50`; Kiosk-Start: `~/.config/autostart/soundpi-kiosk.desktop` |
| Gelbes Blitz-Symbol / Aussetzer | `vcgencmd get_throttled` ≠ `0x0` → Display separat mit 5 V versorgen |
| Music Assistant startet nicht: `No module named 'hass_client'` | Alter Installer-Fehler (nur das Wheel installiert); seit 2026-12-07 installiert `ma-native.sh` zusätzlich `requirements_all.txt` der Version. Am Display „Konten verbinden“ → „Nachinstallieren“, Protokoll in `/var/log/soundpi-ma-install.log` |
| `http://<IP>:8095` – „Verbindung abgelehnt“ | Music Assistant läuft nicht. Am Display System → Streaming-Konten → „Konten verbinden …“ zeigt Dienst-Zustand und Protokoll mit „Neu starten“ und „Nachinstallieren“ (erster Start dauert Minuten; Installation ohne Docker braucht Internet) |
| Streaming-Ansicht leer / „nicht verbunden“ | `systemctl status soundpi-music-assistant soundpi-squeezelite`; Token neu: `sudo /opt/soundpi/scripts/ma-setup.sh` |
| Tidal Connect taucht nicht auf | `journalctl -u soundpi-tidal-connect -n 50` (inoffiziell – kann durch Tidal-Änderungen ausfallen) |
| WLAN verbinden schlägt fehl | Meldung bleibt in der Netz-Karte stehen (Passwort? Reichweite?); `sudo /opt/soundpi/scripts/wifi.sh status`; `journalctl -u NetworkManager -n 30` |
| Eigenes WLAN startet nicht | `dpkg -l dnsmasq-base` (NetworkManager braucht es für den Hotspot), `nmcli connection show soundpi-hotspot`, `journalctl -u NetworkManager -n 30`; Heimnetz kommt nach „aus“ nicht zurück → `nmcli device set wlan0 autoconnect yes` |
| Kopfhörer und Handy gleichzeitig per Bluetooth | Zweiten Adapter (USB-Stick) einstecken: Handy läuft über das interne Modul, Kopfhörer/Lautsprecher über den Stick (System → Bluetooth zeigt die Zuordnung); `[bluetooth] adapter` legt das Hauptmodul fest |
| Bluetooth-Ton stockt | WLAN und Bluetooth teilen sich die Antenne des Pi 4 – 5-GHz-WLAN nutzen oder Abstand verringern |
| Bluetooth-Lautsprecher wird nicht gefunden | Lautsprecher in den Kopplungsmodus (meist Bluetooth-Taste halten); `bluetoothctl scan on` zeigt ihn? Danach „Lautsprecher suchen“ erneut |
| Ton am Bluetooth-Lautsprecher setzt aus | `[bluetooth] loop_opts = "-t 400000"` in config.toml (größerer Puffer), Abstand verringern, 5-GHz-WLAN |
| Anruf erscheint nicht | Am Handy beim Soundpi „Anrufe/Telefonaudio“ erlauben; `bluealsa-cli list-pcms` muss `hfphf` zeigen; `dpkg -l ofono` darf nichts liefern (entfernen) |
| Gespräch ohne Ton | `hciconfig hci0` → SCO-Zähler steigen? Sonst Bluetooth-Firmware/USB-Stick (billige CSR-Klone liefern kein SCO) – Plan B: Original-Dongle |
| Music Assistant startet nicht (ohne Docker) | `journalctl -u soundpi-music-assistant -n 50`; `sudo /opt/soundpi/scripts/ma-native.sh check`; Protokoll `/var/log/soundpi-ma-install.log`; Ausweg am Display „Über Docker“ oder `sudo ./install.sh --ma-docker` |
| Music Assistant startet nicht (ohne Docker, alt) | `journalctl -u soundpi-music-assistant -n 50`; `sudo /opt/soundpi/scripts/ma-native.sh check`; Ausweg `sudo ./install.sh --ma-docker` |
| Betriebsart-Wechsel oder Baustein hängt | Protokoll am Display (System → Betriebsart) oder `journalctl -u soundpi-mode -n 80`; danach `sudo ./install.sh --update` von Hand |
| Baustein ist an, Dienst fehlt trotzdem | Schalter einmal aus und wieder an (lädt nach), oder `sudo ./install.sh --tidal` usw. mit Protokoll in `/var/log/soundpi-install.log` |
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
- **Freisprechen** ist Telefonieren über das gekoppelte Handy (kein eigener Mobilfunk); Telefonbuch
  und Wählen per Sprache gibt es nicht – nur Annehmen, Auflegen, Wahlwiederholung und Wählen über
  die API (`POST /api/call/dial`). Mikrofonqualität hängt am WM8960 (Echo im Auto möglich).
- **Noch nicht auf echter Hardware gelaufen:** Klangprozessor (CamillaDSP auf dem Pi), Fahrzeug-GPIOs,
  Einmessen mit echtem Mikrofon, Multiroom-Kette, Pi 5 im Koffer, Bluetooth-Ausgang und Freisprechen
  mit echtem Lautsprecher/Handy, Music Assistant ohne Docker. Alles ist gegen nachgebaute Dienste
  getestet; die offenen Prüfpunkte stehen in der CLAUDE.md unter „Stand“ und am Ende der Doku-Kapitel.
