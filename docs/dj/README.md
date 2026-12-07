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
| **C: Mixxx am Laptop, Mix per WLAN zum Pi** (umgesetzt 2026-12-07) | Mixxx am Laptop (volle CPU, Controller am Laptop), „Live-Übertragung“ (Icecast 2) an `soundpi:8097/dj/stream`; der Pi zeigt Titel + echte Pegel auf dem Beamer und spielt den Mix auf Wunsch über die Anlage | Kein Kabel zum Koffer, Beamer zeigt den Titel aus Mixxx, Wünsche über die Wunschbox | Ogg Vorbis über WLAN, ca. 0,5–1 s Verzögerung bei der Wiedergabe (nur Vorhören im Kopfhörer am Laptop); keine Streaming-Dienste in Mixxx |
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

## 2. Songanalyse und Stems zuhause am PC – umgesetzt

Rechenlast gehört auf den PC, der Pi spielt nur ab. **Sidecar-Dateien neben dem Titel**, der Pi liest sie.

```
/srv/soundpi/music/Album/01 Titel.flac
/srv/soundpi/music/Album/01 Titel.soundpi.json      # BPM (+Konfidenz, erster Schlag), Tonart (Camelot, deutsch, englisch),
                                                    # LUFS, Spitzenpegel, gain_db auf -14 LUFS, Intro-Ende/Outro-Beginn,
                                                    # Wellenform (240 Punkte 0..100), Energie je 2 s, Tags, Stems-Verweis
/srv/soundpi/music/Album/01 Titel.stems/vocals.mp3  # optional: Demucs htdemucs → vocals, drums, bass, other
/srv/soundpi/music/Album/01 Titel.lrc               # optional: Liedtext, hat Vorrang vor LRCLIB
```

`scripts/pc/analyse.py` (nur numpy + ffmpeg, kein librosa/essentia – damit es auf jedem PC in einer Minute
eingerichtet ist): Onset-Kurve aus spektralem Fluss → Autokorrelation mit Tempo-Vorliebe um 120 BPM, Verfeinerung
über 16 Vielfache der Periode (auf 0,1 BPM genau); Tonart über Chromagramm + Krumhansl-Profile; Lautheit nach
ITU-R BS.1770 (K-Bewertung, Gate). Geprüft an synthetischen Klick-Spuren (128/95 BPM, A-Moll/C-Dur) und einem
997-Hz-Kalibriersinus. Stems über Demucs (`--stems`, `pip install demucs`; GPU empfohlen).
`scripts/pc/sync.sh` kopiert per rsync (`--sidecars` nur Analyse-Dateien). Windows: WSL oder Netzlaufwerk.

Am Pi (`soundpi/sidecar.py`): `now` trägt `bpm/camelot/key/lufs/beat_offset/stems/analysed`, Vorschläge
„Passt danach“ (Camelot-Regeln: gleich 1,0 · Nachbar 0,9 · Dur/Moll-Partner 0,8; Tempo ±8 %, halb/doppelt ×0,6),
Einreihen hinter den laufenden Titel (MPD `addid +0`), Beamer-Pegel zum echten Takt. **Auto-DJ**: alle 2 s prüft der
Core den laufenden Titel; ist er analysiert, hat keinen Nachfolger in der Warteschlange und bleiben weniger als
`lead` s (bzw. ab `outro_start`), wird der beste Kandidat außerhalb der letzten 25 eingereiht; MPD-`crossfade`
übernimmt die Überblendung (kein eigener Mixer nötig). Wellenform aus dem Sidecar im Fortschrittsbalken.

**Karaoke** statt Stems-Mischer: `--karaoke` (Demucs `--two-stems vocals`) bzw. `--stems` rendern per ffmpeg
`Titel.karaoke.mp3` (Genre Karaoke); der Pi tauscht die Datei an gleicher Stelle (MPD `addid +0`, `next`, `seekcur`)
und schaltet den Beamer auf Liedtext. Vier Stems live über CamillaDSP zu mischen bleibt offen (braucht die
ungetestete DSP-Kette); das Ergebnis am PC vorzurendern ist robuster und läuft auf jedem Pi.

Noch nicht gebaut: Stems live mischen (Fader je Spur), Beatgrid-Übergänge
in der Warteschlange, Wellenform am Touch.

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
das Set komplett am Laptop mit Tidal-DJ.

**Umgesetzt (B + C):** In der Streaming-Ansicht hat jede Playlist-/Album-/Künstler-Kachel das Zeichen **≡** →
Abgleich gegen die Bibliothek (`soundpi/compare.py`: Titel über `music/playlists/playlist_tracks` bzw.
`album_tracks`/`artist_tracks`, Vergleich über normalisierte Titel/Interpreten; feat./Remaster/Edit egal, Live
getrennt) mit ✓/– je Titel und **Einkaufsliste in den Musikordner** (`Einkaufsliste – <Name>.txt`, am PC über das
Netzlaufwerk). Die MA-Befehlsnamen sind gegen den nachgebauten Server getestet, nicht gegen echtes MA 2.10.

## 4. Zweites Modul für den Beamer – umgesetzt

Seite `/screen` (jeder Soundpi liefert sie), Steuerung über **System → Beamer / Party-Bild**:

- **Anzeige:** Automatisch (Cover bei Musik, sonst Diaschau oder Uhr), Cover, Visualisierung, Liedtext,
  Diaschau, Uhr; dazu Ankündigungs-Text (60 s groß, per Bildschirmtastatur).
- **Visualisierung:** Balken, Ringe, Funken, Welle, Tunnel (Canvas 2D, auf 1920 px begrenzt, damit auch ein
  Pi 4 flüssig bleibt); Farbwelten Neon, Warm, Eis, Schwarz-weiß, Regenbogen. Pegel kommen alle 80 ms per
  WebSocket (`/ws?role=screen`): mit Klangprozessor echte RMS/Peak-Werte aus CamillaDSP, sonst zum Takt
  (BPM aus dem Sidecar, sonst 120) nachgebildet. Das Cover „atmet“ im Takt.
- **Liedtext:** LRCLIB (frei, zeitsynchron), Treffer in `/var/lib/soundpi/lyrics`; Vorgänger-/Nachfolger-Zeile
  gedimmt. Fehlt ein Text, bleibt der Cover-Modus.
- **Diaschau:** `/srv/soundpi/pictures` (JPG/PNG/WebP + stumme Clips MP4/WebM, laufen bis zum Ende), Überblendung, Dauer einstellbar.
- **DJ-Modus:** läuft Mixxx, zeigt der Beamer „DJ legt auf“ und Visualisierung im festen Takt (124 BPM), Wunschbox bleibt.

Drei Wege (alle dieselbe Seite):

| Weg | Stand |
|---|---|
| A: zweiter HDMI des Zentral-Pi | `service.sh screen on|off` (Knopf **Beamer-Fenster**): zweites Chromium-Profil `soundpi-screen`, Fenster bei x=1024 (Breite des Touch-Displays), 1920×1080. **Offen:** Fensterplatzierung unter labwc/Xwayland auf echter Hardware prüfen. |
| B: Beamer-Pi | Profil `screen`: `sudo ./install.sh --profile screen --screen-server soundpi.local` – nur Kiosk auf `<Zentrale>/screen`, keine Audio-Dienste. |
| C: Browser des Beamers/Fernsehers | Adresse öffnen, `f` = Vollbild. |

- **Wunschbox:** QR-Code unten links auf dem Beamer → Gäste-Seite `/wish` (Name + Titel, ohne App), Treffer
  aus der Bibliothek **und von Tidal/Spotify über Music Assistant**, am Display **Musik → Wünsche** mit
  Einreihen (MPD bzw. MA-Warteschlange)/Erledigt; Gäste stimmen mit 👍, Beamer zeigt Top-Wunsch und die
  letzten offenen Wünsche im Wechsel. 15 s Sperre je Handy, Wunschbox schließbar.

- **Party-Modus:** ein Schalter (Pille unter Jetzt, Beamer-Karte, Sprache) für Beamer (Cover/Visualisierung im
  Wechsel, Visualisierungen rotieren, Intensität 1,4), Auto-DJ und Wunschbox; „beenden“ stellt alles zurück.
- **Kleiner Beamer:** Boost (reines Schwarz, kräftige Farben, dicke Linien) + Farbschema Kontrast – für den
  kleinen LED-Beamer im hellen Raum.
- **Energie-Kurve:** Sidecar-Lautheit je 2 s steuert Intensität, Aufbau (Ringe zittern, Tunnel beschleunigt)
  und Drop (Blitz).
- **Kinder-Ruhebild:** Kindermodus an → Beamer zeigt nur Uhr, gedimmt.

Noch nicht gebaut: WebGL-Shader, Stems-Anzeige, Mixxx-Titel auf dem Beamer (Mixxx meldet nichts nach außen).

## 5. Reihenfolge (Vorschlag)

1. ~~`/screen` als Seite + Profil `screen` (Beamer-Pi)~~ – umgesetzt (Abschnitt 4).
2. ~~Sidecar-Format + PC-Skript `scripts/pc/analyse.py`~~ – umgesetzt (Abschnitt 2).
3. ~~Bibliothek: BPM/Tonart anzeigen, „passende Titel“, Warteschlange mit Übergang~~ – umgesetzt (Auto-DJ + MPD-Crossfade; echtes Beatmatching bleibt Mixxx).
4. ~~Stems abspielen~~ – als Karaoke-Datei umgesetzt (`--karaoke`/`--stems`); Live-Mischer offen.
5. ~~Betriebsart `dj`: Mixxx auf dem Pi 5 starten~~ – umgesetzt als Baustein `--dj` (System → DJ-Modus).
6. ~~Tidal-Abgleich und Einkaufsliste~~ – umgesetzt (Abschnitt 3).

Was vorher auf echter Hardware geklärt sein muss: CamillaDSP-Kette läuft (bisher nur statisch geprüft),
Pi 5 im Koffer mit USB-Interface, Last mit Music Assistant. Ohne das bleibt der Fahrplan Papier.
