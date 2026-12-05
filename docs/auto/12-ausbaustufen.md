# 12 – Ausbaustufen (später)

**Was:** Was nach dem Grundausbau möglich ist – jeweils mit Aufwand, Richtkosten und dem, was die
Software schon vorbereitet hat.
**Warum:** Damit du jetzt nichts verbaust, was später im Weg ist, und weißt, was sich lohnt.

Aufwand: **klein** = ein Nachmittag · **mittel** = ein Wochenende · **groß** = mehrere
Wochenenden mit offenem Ausgang. Kosten sind Richtwerte laut Recherche.

---

## Übersicht

| # | Ausbau | Aufwand | Kosten | Software vorbereitet? | Lohnt es? |
|---|---|---|---|---|---|
| 1 | Subwoofer unter dem Sitz | mittel | 130–200 € | teilweise | ja – einziger Weg zu echtem Bass |
| 2 | Mehrkanal (aktive Weiche, 4 Kanäle) | mittel–groß | Mehrkanal-DAC (nicht recherchiert) | ja (`layout`) | nur mit Subwoofer oder hinteren Lautsprechern |
| 3 | Bessere 10-cm-Lautsprecher, Dämmung | klein | 45–100 € / 30–100 € | – | nach dem Einmessen entscheiden |
| 4 | Tempo-Lautstärke per GPS | klein | 10–20 € | **ja** | ja |
| 5 | DAB+/UKW per SDR-Stick | mittel | 18–55 € | nein | nur als Offline-Radio |
| 6 | Freisprechen | groß | externes Mikrofon | nein (bewusst) | eher nicht |
| 7 | Werksdisplay als Textanzeige, Lenkrad über das Display | groß | Pegelwandler, Kleinteile | nein | Liebhaberei |
| 8 | Rückfahrkamera | unbekannt | – | nein | **nicht recherchiert** |
| 9 | Motor-läuft-Erkennung | mittel | AD-Wandler | nein | für eine genauere Fahrsperre |
| 10 | Display-Dimmung | klein–mittel | – | Nacht-Design ja | ja, wenn das Display nachts blendet |
| 11 | Schreibgeschütztes System | mittel | – | teilweise | wenn SD-Karten-Fehler auftreten |
| 12 | Überwachung gegen Hänger (Watchdog) | klein–mittel | – | nein | ja – schließt die Lücke aus 04 §5.6 |
| 13 | Home Assistant, Multiroom, Fernbedienung | – | – | ja (API) | Projektphasen 3 und 4 |

---

## 1. Subwoofer unter dem Sitz

*(kangoo-speakers.md §3.2, §4.2, §5, §7 und Gegenprüfung)*

- Aktiver Untersitz-Subwoofer (Verstärker eingebaut), Richtwert 130–200 €.
- Tiefpass am Subwoofer 80–110 Hz, Subsonic-Filter 25–30 Hz.
- **Vorher messen:** freie Höhe unter den Sitzen – für dieses Fahrzeug **nicht** belegt.
- **Sicherheit:** Unter den Sitzen können gelbe Stecker der Gurtstraffer liegen. Nicht öffnen,
  nicht ziehen, nicht quetschen. Sitzausbau = Werkstatt. Der Subwoofer muss verschraubt sein.
- Strom: eigene Leitung von der Batterie mit Sicherung am Pluspol (05 §5, Variante 2).
  Einschalten über die Freigabe (GPIO 25) oder die Signalerkennung des Geräts.

**Ohne Mehrkanal-DAC** (der WM8960 hat nur zwei Kanäle):

- Der Subwoofer bekommt dasselbe Stereosignal wie der Verstärker und filtert selbst.
- Der Hochpass im Klangprozessor würde auch dem Subwoofer den Bass nehmen. Deshalb: Hochpass
  in Soundpi **aus** und die kleinen Lautsprecher **passiv** schützen – ein bipolarer
  Kondensator in Reihe zu jedem Lautsprecher. Für 125 Hz an 4 Ω: C = 1/(2π·f·R) ≈ 320 µF **[R]**
  *(Wert so auch in audio-chain.md)*. Das ist nur ein flacher Filter (6 dB/Oktave) – Lautstärke vorsichtig
  steigern.

**Mit Mehrkanal-DAC:** siehe 2.

## 2. Mehrkanal

Vorbereitet in `soundpi/config.py`:

```toml
[dsp]
layout = "front_sub"     # 4 Kanäle: vorn links, vorn rechts, Sub, Sub
# oder "front_rear"      # 4 Kanäle: vorn links/rechts, hinten links/rechts
```

Die Klangseite kennt dafür Subwoofer-Tiefpass, Subsonic-Filter (Standard 28 Hz), Fader und
Laufzeit/Pegel für vier Kanäle.

Nötig: ein DAC mit vier Ausgängen (USB) – **nicht recherchiert**, kein Typ geprüft. Der
WM8960 bleibt für die Mikrofone. Hintere Lautsprecher lohnen laut Bericht für den Fahrerplatz
nicht.

## 3. Lautsprecher und Dämmung

Siehe 05 §7 und 02 §4. Reihenfolge laut Bericht *(kangoo-speakers.md §5)*: erst Klangprozessor
und Abdichten, dann Lautsprecher, zuletzt Alubutyl.

## 4. Tempo-Lautstärke

*(car-sources.md §6)*

- USB-GPS-Empfänger (Richtwert 10–20 €) und das Paket `gpsd`. Kein Eingriff ins Fahrzeug.
- Vorbereitet:

  ```toml
  [car.speed_volume]
  enabled = true
  start_kmh = 40       # darunter keine Anhebung
  db_per_kmh = 0.1     # Anhebung je km/h darüber
  max_db = 8.0         # Obergrenze
  ```

- Die Werte sind Startwerte [A] – auf der Autobahn ausprobieren.
- Das Geschwindigkeitssignal des Fahrzeugs wird **nicht** benutzt: am Radiostecker nicht
  verdrahtet, zwei widersprüchliche Abgriffpunkte in den Quellen, Abgriff nahe ABS tabu
  *(kangoo-radio.md §2.5)*.

## 5. DAB+ / UKW

*(car-sources.md §5)*

- RTL-SDR-Stick (15–45 €) + Antennenadapter (3–10 €), Software `welle-cli`.
- DAB+ sendet meist mit 48–112 kbit/s – kein Klanggewinn gegenüber Webradio. Kostet bis zu
  einen Prozessorkern.
- ⚠ Antennenstecker im Kangoo nicht belegt (vermutlich passive Stabantenne mit DIN-Stecker).
  **Nie 12 V Phantomspeisung in den Stick.**
- Software: nicht vorbereitet.

## 6. Freisprechen

*(car-sources.md §2)*

- Technisch möglich (oFono + bluez-alsa). Das Schwierige ist die Echo-Unterdrückung und der
  Mikrofonplatz; die HAT-Mikrofone hinter der Blende taugen dafür nicht → externes Mikrofon.
- Aufwandsschätzung des Berichts [A]: 4–8 Arbeitstage plus Abstimmung, größtes Einzelrisiko
  des ganzen Projekts.
- Soundpi meldet sich bewusst nicht als Freisprecheinrichtung.

## 7. Werksdisplay und Lenkrad über das Display

*(steering-remote.md §5.6; kangoo-radio.md §1.5)*

- Der Pi spielt gegenüber dem Display „Radio“ auf dem gelben Stecker C1: langsamer Datenbus
  (ca. 7 kHz) mit Meldeleitung, **5-V-Pegel**, dazu eine 12-V-Freigabe.
- Gewinn: Titel als 8 Zeichen auf dem Originaldisplay; die Lenkradtasten kommen über das
  Display, ohne es abzutrennen.
- Nötig: Pegelwandler 5 V ↔ 3,3 V für drei Leitungen, eigener Bus auf freien Pins, geschaltete
  12 V. Laut einem Projektbericht ist das Rad auf diesem Weg unzuverlässig [F].
- Nur für „Tuner List“. Software: nicht vorbereitet.

## 8. Rückfahrkamera

**Nicht recherchiert** – weder Technik noch Recht. Einziger Anhaltspunkt: Die Richtlinien
nehmen das Rückfahrbild vom Video-Verbot aus *(car-hmi-legal.md §1.2)*. Vor einer Umsetzung
eigene Recherche nötig (Kameratyp, Latenz, Umschalten über das Rückfahrlicht mit Optokoppler).

## 9. Motor-läuft-Erkennung

*(car-hmi-legal.md §6.3)*

- Bordspannung messen: Lädt die Lichtmaschine (über ca. 13,5 V [A]), läuft der Motor. Bildet
  § 23 Abs. 1b genauer ab als das Zubehör-Plus.
- Braucht einen AD-Wandler mit Schutzbeschaltung. Software: nicht vorbereitet.

## 10. Display-Dimmung

Siehe 07 §1. Vorbereitet: Nacht-Design über Lichtsignal (GPIO 12, `light_pin`) oder Uhrzeit.
Echte Dimmung der Hintergrundbeleuchtung: am Gerät zu klären.

## 11. Schreibgeschütztes System

*(pi-shutdown-boot.md §3.5)*

Stufe 1 (jetzt sinnvoll, kleine Eingriffe – vorher fragen/Backup, Projektregel):

- sauberes Herunterfahren (ist gebaut), gute Karte, Ersatzkarte;
- Einhängeoptionen `noatime`, `commit=30`; Journal drosseln;
- Boot-Partition nur lesend: `sudo raspi-config nonint enable_bootro` – vor einem
  `apt full-upgrade` wieder aufheben.

Stufe 2 (später): Root-Dateisystem als Overlay im Arbeitsspeicher mit eigener Datenpartition
für `/var/lib/soundpi`, Musik und Docker. Das Standard-Overlay aus `raspi-config` passt
**nicht** (Auto-Update, Bluetooth-Kopplungen und Music-Assistant-Daten gingen bei jedem
Neustart verloren).

## 12. Überwachung gegen Hänger

Offener Punkt aus 04 §5.6: Hängt der Pi, hält K2 den Wandler an der Batterie. Denkbar ist der
Hardware-Watchdog des Pi (startet bei Stillstand neu) – **nicht recherchiert, nicht
vorbereitet**. Bis dahin: Sicherung S1 erreichbar halten.

## 13. Home Assistant, Multiroom, Fernbedienung

Alles läuft über die HTTP-/WebSocket-Schnittstelle von soundpi-core (`/api/...`, `/ws`) –
derselbe Andockpunkt wie beim Heim-Soundpi (Projektphasen 3 und 4 in `CLAUDE.md`). Im
Auto-Profil lauscht der Dienst nur lokal (`http_host = "127.0.0.1"`).

---

## Ergebnis prüfen

- [ ] Grundausbau (Stufen 0–2) ist abgenommen, bevor eine Ausbaustufe beginnt.
- [ ] Für den gewählten Ausbau ist klar, was gemessen werden muss (⚠) und was nicht
      recherchiert ist.
- [ ] Änderungen an `config.txt`, Paketen oder am Audio-Stack: vorher fragen, Backup anlegen.
