# Fahrplan: mobiles DJ-Setup, Stems vom PC, Tidal, Beamer-Modul

Stand 2026-12-07. Das ist ein **Fahrplan**, kein Bauplan: Nichts davon ist umgesetzt. Er hält fest,
was mit der vorhandenen Plattform (Pi 4/5, Koffer, Music Assistant, CamillaDSP, Snapcast, API)
sinnvoll geht, was nicht geht und in welcher Reihenfolge es sich lohnt. Reihenfolge und Umfang
entscheidet der Betreiber – hinter jedem Abschnitt stehen A/B/C-Optionen.

## 0. Platz auf dem 120-GB-Stick

Der Stick ist für alles unten mehr als genug. Grobe Richtwerte:

| Posten | Platz |
|---|---|
| Raspberry Pi OS + Soundpi + Music Assistant (nativ, mit Übersetzungs-Cache) | ca. 8 GB |
| 1 000 Titel FLAC 44,1 kHz/16 bit | ca. 30 GB (MP3 320: ca. 10 GB) |
| Stems (4 Spuren) zu 300 Titeln als FLAC | ca. 35 GB (als Opus 160k: ca. 5 GB) |
| Analyse-Dateien (BPM, Tonart, Beatgrid, Wellenform-Vorschau) | unter 1 GB |

Die Vorprüfung des Installers verlangt 4 GB unter `/opt` und 3 GB unter `/var/lib`; die Grenzen bleiben
so, sie sind ein Mindestmaß, keine Empfehlung. Musik gehört nach `/srv/soundpi/music`.

## 1. Mobiles DJ-Setup auf dem Koffer

Der Pi ist kein Rechner für zwei Decks mit Zeitdehnung in Echtzeit **plus** Oberfläche **plus** Streaming.
Realistisch sind zwei Stufen:

**Stufe 1 – „Auflegen light“ (Pi allein):** Warteschlange mit Übergang (Crossfade, Beat-nah geschnitten),
Tempo-Anzeige, Tonart-Anzeige, Cue-Punkte, Hot-Start, Lautstärke-Kurve je Titel. Das deckt Party, Vereinsfest,
Hochzeit ab. Technisch: MPD-Crossfade reicht nicht (kein Beat-Bezug) → eigener Abspieler über
GStreamer oder PipeWire-Filter-Chain mit zwei Decks, Mischung in CamillaDSP (zwei Eingänge → Mixer-Stufe,
Fader über Websocket; die Pipeline-Struktur ist dafür vorbereitet).

**Stufe 2 – „echtes Auflegen“:** zwei Decks mit Zeitdehnung, Loops, Effekten, Controller (USB-MIDI).
Dafür gibt es fertige Software, die der Pi 5 mit 8 GB schafft:

| Option | Was | Für Soundpi |
|---|---|---|
| A: **Mixxx** auf dem Pi 5 | freies DJ-Programm, läuft auf Raspberry Pi OS (Paket `mixxx`), USB-Controller, 4 Decks, Stems ab 2.5 (Vorverarbeitung nötig) | Soundpi startet Mixxx als Vollbild-Programm („Betriebsart DJ“), Ausgabe über die ALSA-Geräte `music`/`voice` des Koffers, Soundpi bleibt im Hintergrund (Klangprozessor, Einmessen, Lautstärke, Multiroom). Touch-Bedienung von Mixxx ist mäßig, ein Controller ist Pflicht. |
| B: **Eigener Abspieler in Soundpi** (Stufe 1) | zwei Decks ohne Zeitdehnung, Beat-Übergang, Stems ein/aus | Lässt sich am Touch bedienen, passt zur Oberfläche. Begrenzt (kein Scratchen, kein Sync bei großen Tempounterschieden). |
| C: **Laptop legt auf, Koffer ist Verstärker/Klang** | DJ-Software auf dem Laptop (Mixxx, rekordbox, Traktor), Audio per USB-Interface oder AirPlay/Snapcast in den Koffer | Sofort nutzbar, keine neue Software auf dem Pi. Der Koffer liefert Einmessen, Raum-EQ, Limiter, Multiroom. |

Empfehlung: **C sofort**, **B als nächste Soundpi-Stufe** (Warteschlange mit Übergang ist auch zuhause
nützlich), **A** wenn ein Controller gekauft wird. Hardware-Hinweis: Ein USB-Interface mit 4 Ausgängen
(z. B. UMC404HD aus der Koffer-Stückliste) gibt Master + Vorhören auf dem Kopfhörer – für Auflegen Pflicht.

## 2. Songanalyse und Stems zuhause am PC vorbereiten

Rechenlast gehört auf den PC, der Pi spielt nur ab. Prinzip: **Sidecar-Dateien neben dem Titel**,
der Pi liest sie, rechnet nichts nach.

```
/srv/soundpi/music/Album/01 Titel.flac
/srv/soundpi/music/Album/01 Titel.soundpi.json      # BPM, Tonart (Camelot), Beatgrid, Cue-Punkte,
                                                    # Lautheit (LUFS), Wellenform-Vorschau (Base64, 2000 Punkte)
/srv/soundpi/music/Album/01 Titel.stems/vocals.opus # Stems: vocals, drums, bass, other
/srv/soundpi/music/Album/01 Titel.stems/drums.opus
```

Werkzeuge auf dem PC (alle frei, Python):

| Aufgabe | Werkzeug | Hinweis |
|---|---|---|
| Stems trennen | **Demucs** (htdemucs, 4 oder 6 Spuren) | GPU stark empfohlen (RTX: ~10 s/Titel, CPU: Minuten). Ausgabe als WAV → Opus/FLAC umwandeln. |
| BPM, Beatgrid | **librosa** `beat_track` oder **madmom** (genauer bei elektronischer Musik) | Beatgrid = Liste der Schlagzeiten in Sekunden |
| Tonart | **essentia** `KeyExtractor` oder **keyfinder-cli** | als Camelot-Code speichern (8A, 8B …) für Harmonie-Mischen |
| Lautheit/Replay-Gain | **ffmpeg** `loudnorm` (zweiter Durchlauf) oder `rsgain` | gleichmäßige Lautstärke im Set |
| Wellenform-Vorschau | ffmpeg → RMS je 100 ms | Anzeige am Touch |

Abgleich auf den Pi: **A** `rsync -av --delete ~/Musik/ pi:/srv/soundpi/music/` über WLAN (beim Koffer
im Heimnetz, `hostname.local`), **B** USB-Stick (vorhandene USB-Musik-Erkennung `scripts/usb-music.sh`
um „Sidecars übernehmen“ ergänzen), **C** Syncthing (läuft dauernd, auch für den Beamer-Pi). Empfehlung
**A** mit einem kleinen Skript `scripts/pc/analyse.py` im Repo (Stems + Analyse + Sidecar in einem Lauf).

Auf dem Pi: Bibliothek zeigt BPM/Tonart als Spalte und erlaubt „passende Titel“ (gleiche Tonart ±1 Camelot,
Tempo ±6 %); Stems werden als vier synchron laufende Spuren über CamillaDSP gemischt (Mixer-Stufe,
Fader je Stem) – „Gesang raus“ auf Knopfdruck, auch im Kindermodus/Karaoke nutzbar.

## 3. DJ-Material über Tidal

Was geht, was nicht – ehrlich:

- **Geht:** Tidal-Bibliothek, Playlists, Suche und Abspielen über Music Assistant (bereits eingebaut),
  Tidal Connect als Direktweg vom Handy. Music Assistant liefert den Strom in Soundpi hinein, dort
  greifen Klangprozessor und Lautstärke wie bei jeder Quelle.
- **Geht nicht:** Tidal-Dateien liegen nicht als Datei auf dem Pi (DRM, Lizenz). Keine Stems, kein
  Beatgrid vom PC, kein Vorhören eines zweiten Titels aus demselben Konto, kein Zeitdehnen. Tidal hat die
  DJ-Schnittstelle (für Serato/rekordbox) 2024 abgeschaltet; Mixxx unterstützt Tidal nicht.
- **Rechtlich:** öffentliches Auflegen von Streams verstößt gegen die Tidal-Nutzungsbedingungen; für
  Veranstaltungen braucht es ohnehin GEMA-Anmeldung, unabhängig von der Quelle.

Praktischer Weg: Tidal zum **Entdecken und für die Pausenmusik** (Music Assistant, Warteschlange, Übergang
aus Abschnitt 1 B), das **Set selbst aus eigenen Dateien** (gekauft, z. B. Bandcamp/Beatport, als FLAC) mit
Stems vom PC. Music Assistant kann eine Tidal-Playlist mit der eigenen Bibliothek abgleichen („welche
Titel habe ich schon als Datei“) – das wäre eine nützliche Anzeige in der Streaming-Ansicht.

Optionen: **A** nur Streaming + Warteschlange (keine Änderung nötig), **B** Abgleich Tidal-Playlist ↔
Bibliothek am Display, **C** Einkaufsliste exportieren (fehlende Titel als Textdatei fürs Kaufen am PC).

## 4. Zweites Modul für den Beamer

Ziel: Bild zum Ton – Cover und Titel groß, Texte (Lyrics), Visualisierung, später Fotos/Videos zur Feier.

| Option | Aufbau | Bewertung |
|---|---|---|
| A: **zweiter HDMI-Ausgang des Zentral-Pi** | Pi 4/5 haben zwei Micro-HDMI; zweites Chromium-Fenster im Kiosk auf Ausgang 1 mit Seite `/screen` | Billigste Lösung (nur Kabel). Pi 4 hat mit Display + Beamer + Streaming wenig Luft; Pi 5 im Koffer schafft es. Bild hängt am Pi, HDMI-Kabel bis zum Beamer (max. ~10 m, sonst HDMI-über-Netz). |
| B: **eigener Beamer-Pi** (Pi 4 aus dem Bestand) | kleines Profil `screen`: Chromium-Kiosk, verbindet sich per WebSocket `/ws` mit der Zentrale, zeigt `/screen`; Ton weiter aus dem Koffer oder als Snapcast-Satellit am Beamer-Lautsprecher | Entkoppelt (Beamer steht woanders, nur WLAN/LAN), keine Last auf der Zentrale, wiederverwendet alte Hardware. Das ist der Satelliten-Gedanke der Plattform. |
| C: **Fernseher/Beamer mit Chromecast/Browser** | Beamer öffnet `http://soundpi.local:8080/screen` selbst | Null Hardware, aber abhängig vom Beamer; viele Beamer haben keinen brauchbaren Browser. |

Empfehlung **B** (Profil `screen` als fünftes Installer-Profil, Pi 4 mit 2 GB reicht), **A** als Zwischenschritt
zum Ausprobieren, weil `/screen` in beiden Fällen dieselbe Seite ist.

Inhalt von `/screen` in Stufen: (1) Cover + Titel + Interpret + Fortschritt, Tag/Nacht; (2) Lyrics
(LRCLIB, frei, zeitsynchron; Sidecar `.lrc` neben der Datei hat Vorrang); (3) Visualisierung aus der
Pegel-/Spektrum-Meldung des Klangprozessors (CamillaDSP liefert Pegel per Websocket; Spektrum per
kleinem FFT im Core), WebGL-Shader im Browser; (4) Foto-Diaschau aus `/srv/soundpi/pictures` und
Ankündigungs-Texte („Gleich: …“) von der Touch-Oberfläche aus; (5) Kinder: Beamer als Ruhebild.

## 5. Reihenfolge (Vorschlag)

1. `/screen` als Seite + Profil `screen` (Beamer-Pi) – klein, nutzt nur vorhandene API.
2. Sidecar-Format + PC-Skript `scripts/pc/analyse.py` (BPM, Tonart, Lautheit, Wellenform; Stems optional).
3. Bibliothek: BPM/Tonart anzeigen, „passende Titel“, Warteschlange mit Beat-Übergang (Stufe 1 B).
4. Stems abspielen (vier Spuren über CamillaDSP-Mixer, Fader am Touch).
5. Betriebsart `dj`: Mixxx auf dem Pi 5 starten, Soundpi bleibt Klang/Verstärker im Hintergrund.
6. Tidal-Abgleich und Einkaufsliste.

Was vorher auf echter Hardware geklärt sein muss: CamillaDSP-Kette läuft (bisher nur statisch geprüft),
Pi 5 im Koffer mit USB-Interface, Last mit Music Assistant. Ohne das bleibt der Fahrplan Papier.
