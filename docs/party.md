# Party-Abend mit dem Soundpi – Checkliste

Alles, was der Soundpi für einen Abend mit Gästen kann, in der Reihenfolge, in der man es braucht.
Bedienung im Detail: [README](../README.md) (Abschnitte Beamer, Wunschbox, Party-Modus, DJ-Modus).

## Vorher zuhause (am PC, 30 Minuten)

- [ ] Musik als Dateien in `/srv/soundpi/music` (Netzlaufwerk `\\soundpi\musik`); Tidal-Playlists mit **≡ → Abgleich**
      prüfen, Einkaufsliste in den Musikordner schreiben, fehlende Titel kaufen (Bandcamp, Qobuz, Beatport)
- [ ] `python3 scripts/pc/analyse.py /pfad/zur/musik` (BPM, Tonart, Lautheit, Energie-Kurve) – mit `--karaoke`
      für die Mitsing-Titel (Demucs, dauert); `scripts/pc/sync.sh /pfad/zur/musik` kopiert alles auf den Pi
- [ ] Bilder/Clips für die Diaschau nach `/srv/soundpi/pictures` (JPG/PNG/WebP, MP4/WebM stumm)
- [ ] Streaming-Konten verbunden (System → Streaming-Konten), damit Gäste-Wünsche auch Tidal/Spotify treffen

## Aufbau vor Ort (15 Minuten)

- [ ] Strom, Boxen, Koffer; Beamer an HDMI 1 des Pi (**System → Beamer → Beamer am 2. HDMI**) oder ein alter
      Pi 4 als Beamer-Pi (`--profile screen`), oder einfach ein Fernseher mit Browser auf `http://soundpi.local:8080/screen`
- [ ] Kein WLAN vor Ort? **System → Netz → Eigenes WLAN** einschalten – der QR-Code auf dem Beamer zeigt dann
      die Hotspot-Adresse, Gäste sind ohne Internet dabei (Streaming geht dann nicht, eigene Dateien schon)
- [ ] Beamer-Karte: Farbschema, **Kleiner Beamer: mehr Kontrast** bei schwachem Beamer oder hellem Raum,
      Farbschema **Kontrast** für ganz schwache Geräte; Beamer-Menü auf „Dynamisch/Hell“
- [ ] Probelauf: ein Titel, Beamer zeigt Cover + Pegel, QR-Code unten links, Handy scannt → Wunschseite kommt

## Los geht's

- [ ] **Party** antippen (Pille unter Jetzt) oder „Party-Modus an“ sagen: Beamer wechselt Cover/Visualisierung,
      Auto-DJ reiht passende Titel ein, Wunschbox ist offen
- [ ] Gäste: QR scannen → Titel wünschen, 👍 für andere Wünsche; am Display **Musik → Wünsche** → **Einreihen**
      (Datei oder Tidal), **Erledigt**; der Beamer zeigt Top-Wunsch und neue Wünsche
- [ ] Ankündigungen (Beamer-Karte → **Ankündigung …**): „Buffet ist eröffnet“, 60 s groß auf dem Beamer
- [ ] Karaoke: Titel mit Karaoke-Datei → **Karaoke** antippen oder „Gesang raus“ – Beamer springt auf den Liedtext
- [ ] Jemand legt auf: **System → DJ-Modus → Mixxx starten** (Controller am Pi) – Soundpi pausiert, der Beamer läuft
      im DJ-Takt weiter, die Wunschbox bleibt offen (Wünsche dann per Hand in Mixxx suchen). Mit Tidal-DJ-Abo:
      Laptop mit Serato/VirtualDJ in den Live-Eingang des Koffers

## Danach

- [ ] **Party-Modus beenden** (stellt Beamer, Auto-DJ, Wunschbox zurück), **Erledigte löschen** in der Wunschbox
- [ ] Wunschliste als Anregung für die nächste Einkaufsliste: offene Wünsche ohne Treffer stehen noch im Dialog

## Wenn etwas hakt

| Problem | Griff |
|---|---|
| Beamer zeigt nur die Uhr | Kindermodus an? (Beamer zeigt dann absichtlich das Ruhebild) · Musik läuft nicht · Betriebsart auf „Automatisch“ stellen |
| Kein QR-Code in der Ecke | Wunschbox geschlossen oder in der Beamer-Karte aus · keine Netzadresse: WLAN oder Hotspot einschalten |
| Gast bekommt „bitte kurz warten“ | 15 s Sperre je Handy – gewollt |
| Wunsch findet nichts von Tidal | Streaming-Konten nicht verbunden oder Music Assistant läuft nicht (System → Streaming-Konten → Prüfen) |
| Liedtext fehlt | Kein Internet (LRCLIB) und keine `.lrc` neben der Datei |
| Beamer-Fenster erscheint auf dem Touch-Display | Bildschirme im Desktop nebeneinander anordnen (X11), Beamer rechts |
