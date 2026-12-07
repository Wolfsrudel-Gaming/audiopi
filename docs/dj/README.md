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

Vorhanden: ein USB-DJ-Controller (Numark Mixtrack Platinum / Platinum FX, eigenes Audio-Interface mit
Master- und Kopfhörerausgang), ein Tidal-Konto mit DJ-Abo (Serato, VirtualDJ am Laptop). Daraus ergeben
sich zwei Wege, die sich nicht ausschließen:

| Weg | Aufbau | Was geht | Stand |
|---|---|---|---|
| **A: Mixxx auf dem Pi** (Baustein `--dj`, umgesetzt 2026-12-07) | Controller per USB am Pi, Mixxx im Vollbild über der Soundpi-Oberfläche, Master vom Controller in den Live-Eingang des Koffers oder direkt in den Verstärker, Kopfhörer am Controller | Zwei Decks, Sync, Loops, Effekte, Mapping für Mixtrack Platinum/FX mitgeliefert, Musik aus `/srv/soundpi/music` (plus Sidecars aus Abschnitt 2). Keine Streaming-Dienste. | Karte System → DJ-Modus; auf echter Hardware noch nicht gelaufen (Pi 5 empfohlen, Pi 4 mit 4 GB geht für zwei Decks) |
| **B: Laptop legt auf, Koffer ist die Anlage** | Serato/VirtualDJ mit Tidal-DJ-Abo auf dem Laptop, Controller am Laptop, Master vom Controller in den Live-Eingang des Koffers | Tidal-Katalog, Stems in Serato (ab 3.1.3), alles, was die Programme können. Der Koffer liefert Einmessen, Raum-EQ, Limiter, Multiroom. | Sofort nutzbar, braucht nichts Neues auf dem Pi |

**Tidal-DJ-Abo auf dem Pi:** geht nicht. Die DJ-Schnittstelle von Tidal („DJ Extension“, 9 $/Monat)
ist nur für lizenzierte Partner-Programme offen (Serato, VirtualDJ, djay, rekordbox, Engine DJ,
DJUCED, edjing), und keins davon läuft unter Linux auf ARM. Mixxx hat keine Tidal-Anbindung (und wird
keine bekommen, solange Tidal die Schnittstelle nicht öffnet). Eine Nachbildung über die normale
Tidal-Schnittstelle wäre ein Verstoß gegen die Nutzungsbedingungen und technisch (DRM, Stream-Keys) nicht
sauber. Deshalb: Tidal-DJ am Laptop (Weg B), Mixxx auf dem Pi mit eigenen Dateien (Weg A).

Was sich für Weg A noch lohnt: **Stufe 2** – zwei Decks ohne Mixxx direkt in Soundpi (Warteschlange mit
Beat-Übergang, Stems ein/aus, am Touch bedienbar) für Partys, bei denen niemand „richtig“ auflegt.
Technisch: eigener Abspieler (GStreamer) mit zwei Decks, Mischung in CamillaDSP (Mixer-Stufe, Fader über
Websocket).

Hardware-Hinweis: Mixxx mit zwei Decks und Wellenformen braucht Grafikleistung – Pi 5 mit 8 GB ist die
richtige Wahl für den Koffer, auf dem Pi 4 die Wellenform-Darstellung auf „Simple“ stellen.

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

- **Geht:** Tidal-Bibliothek, Playlists, Suche und Abspielen über Music Assistant (eingebaut), Tidal Connect
  als Direktweg vom Handy. Music Assistant liefert den Strom in Soundpi hinein, dort greifen Klangprozessor
  und Lautstärke wie bei jeder Quelle. Mit dem **DJ-Abo**: Serato/VirtualDJ am Laptop (Weg B oben).
- **Geht nicht auf dem Pi:** Tidal-Dateien liegen nicht als Datei vor (DRM, Lizenz) – keine Stems vom PC,
  kein Beatgrid, kein Vorhören eines zweiten Titels aus demselben Konto, kein Zeitdehnen in Mixxx.
- **Rechtlich:** öffentliches Auflegen braucht GEMA-Anmeldung, unabhängig von der Quelle; das DJ-Abo deckt
  die Nutzung in den Partner-Programmen ab.

Praktischer Weg: Tidal zum **Entdecken und für die Pausenmusik** (Music Assistant, Warteschlange), das
**Set in Mixxx aus eigenen Dateien** (gekauft, z. B. Bandcamp/Beatport, als FLAC) mit Stems vom PC, oder
das Set komplett am Laptop mit Tidal-DJ. Music Assistant kann eine Tidal-Playlist mit der eigenen Bibliothek
abgleichen („welche Titel habe ich schon als Datei“) – das wäre eine nützliche Anzeige in der
Streaming-Ansicht.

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
5. ~~Betriebsart `dj`: Mixxx auf dem Pi 5 starten~~ – umgesetzt als Baustein `--dj` (System → DJ-Modus).
6. Tidal-Abgleich und Einkaufsliste.

Was vorher auf echter Hardware geklärt sein muss: CamillaDSP-Kette läuft (bisher nur statisch geprüft),
Pi 5 im Koffer mit USB-Interface, Last mit Music Assistant. Ohne das bleibt der Fahrplan Papier.
