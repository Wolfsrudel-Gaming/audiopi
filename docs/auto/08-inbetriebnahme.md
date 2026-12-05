# 08 – Inbetriebnahme: vom Tisch bis zur ersten Fahrt

**Was:** Schritt-für-Schritt-Ablauf mit Befehlen und erwarteten Ergebnissen, Stufe für Stufe.
**Warum:** Jeder Schritt wird einzeln geprüft. Ein Fehler, der auf dem Tisch fünf Minuten
kostet, kostet im Armaturenbrett einen Nachmittag.

> Die Software ist ohne Pi getestet (pytest, Ersatz-Dienste). **Auf echter Hardware ist noch
> nichts davon gelaufen.** Rechne damit, dass einzelne Schritte haken, und notiere, was du
> siehst.

---

## Stufe 0 – Tischaufbau

### 0.1 Installieren (am Heimnetzteil, mit Internet)

```bash
cd ~/soundpi
git pull
sudo ./install.sh --profile car
```

Der Installer fragt vor Systemänderungen. Für das Auto-Profil:

| Frage / Schritt | Was passiert | Empfehlung |
|---|---|---|
| Zeile `dtoverlay=gpio-poweroff,gpiopin=24,active_low=1` in `/boot/firmware/config.txt` | Selbsthaltung (04 §5); Backup `config.txt.bak` wird angelegt | ja |
| Kernel-Modul `snd-aloop` (Loopback-Karte) | Zwischenstation vor dem Klangprozessor | ja |
| Hilfsbaustein „soundpi-ignition-check“ | Neustart statt Abschalten, wenn die Zündung beim Herunterfahren wieder an ist | **nein** (experimentell, unerprobt) – erst später am Labornetzteil ausprobieren |

Danach neu starten.

**Wichtig für den Tisch:** Solange kein Zündsignal angeschlossen ist, liest der Pi „Zündung aus“
und fährt nach ca. 5 Minuten herunter (Schutzregel, 04 §5.6). Für die Tischphase in
`/etc/soundpi/config.toml` eintragen:

```toml
[car]
ignition_pin = -1      # kein Zündsignal: gilt als "immer an". Vor dem Einbau zurück auf 27!
```

und `sudo systemctl restart soundpi-car`. Am Heimnetzteil nach einem Herunterfahren den
Stecker ziehen – der Kernel erwartet, dass der Strom dann wegfällt.

### 0.2 Dienste und Karten prüfen

| Befehl | Erwartung | ok? |
|---|---|---|
| `systemctl status soundpi-core soundpi-camilladsp soundpi-car` | dreimal `active (running)` | ☐ |
| `/opt/soundpi/scripts/status.sh` | Klangprozessor mit Zustand, „Fahrzeug: Dienst ok“ | ☐ |
| `aplay -l` | Karten `wm8960soundcard` und `Loopback` | ☐ |
| `lsmod \| grep snd_aloop` | eine Zeile | ☐ |
| `sudo -u soundpi /usr/local/bin/camilladsp --check /var/lib/soundpi/camilladsp.yml` | Konfiguration gültig, kein Fehler (prüft nur die Datei, spielt nichts) | ☐ |
| `journalctl -u soundpi-camilladsp -n 30 --no-pager` | keine Fehlermeldungen | ☐ |
| `journalctl -u soundpi-car -n 30 --no-pager` | „lgpio“-Backend, Pins genannt, kein Fehler | ☐ |
| `vcgencmd get_throttled` | `throttled=0x0` | ☐ |
| `vcgencmd measure_temp` | notieren: ______ °C | ☐ |

Hinweise:

- Zustand **„Stalled“** des Klangprozessors ist normal, solange nichts spielt
  *(camilladsp.md §4.4)*.
- Endet `soundpi-car` mit Code 1, fehlt das Paket `python3-lgpio`.
- `soundpi-camilladsp` startet nur, wenn `/var/lib/soundpi/camilladsp.yml` existiert – die
  Datei schreibt soundpi-core beim ersten Start.

### 0.3 Ton

1. **Takt-Test** (05 §2) – Kopfhörer an die Klinkenbuchse.
2. Ton durch die ganze Kette:

   ```bash
   speaker-test -D music -c 2 -r 48000 -t pink -l 1
   ```

   Erwartung: Rauschen erst links, dann rechts.
3. Display: Fahr-Ansicht `http://127.0.0.1:8080/car`, Klangseite `/sound`, volle Oberfläche
   `/?full=1`.
4. Auf `/sound` einen Equalizer-Regler bewegen → Klang ändert sich **sofort**, ohne Aussetzer.
5. Testsignal „Rosa Rauschen links“ / „rechts“ → kommt auf der richtigen Seite.

- [ ] Takt-Test sauber (oder Plan B eingerichtet)
- [ ] Links/rechts richtig
- [ ] Equalizer wirkt
- [ ] Lautstärke am Display regelt (0 % = stumm)

### 0.4 Quellen

| Quelle | Test | ok? |
|---|---|---|
| Internetradio | Sender in der Fahr-Ansicht antippen | ☐ |
| Lokale Musik | Datei in `~/Musik`, abspielen | ☐ |
| USB-Stick (FAT32/exFAT) | einstecken → erscheint unter USB; abziehen ohne Abmelden ist erlaubt (nur lesend eingehängt) | ☐ |
| Bluetooth | Handy koppeln, abspielen; **Pi neu starten** → verbindet er sich von selbst wieder? (`[bluetooth] autoconnect = true`) | ☐ |
| Spotify Connect / AirPlay | Gerät „Soundpi“ bzw. „Soundpi Auto“ im Handy wählen (gleiches WLAN nötig – im Auto ist das der Hotspot des Handys) | ☐ |
| Music Assistant | Konto verbunden, Suche, abspielen | ☐ |
| Handy-Hotspot | Hotspot am Handy einschalten, in den WLAN-Einstellungen der Oberfläche verbinden und als **getaktet** markieren (dann keine automatischen Updates über Mobilfunk) | ☐ |

Prüfen: `sudo /opt/soundpi/scripts/wifi.sh status` und `wifi.sh saved`.

Erwartete Datenmenge *(car-sources.md §3.3)*: Spotify mit 320 kbit/s ca. 144 MB je Stunde,
Webradio mit 128 kbit/s ca. 58 MB je Stunde.

### 0.5 Stromversorgung und Verstärker am Labornetzteil

1. `ignition_pin` wieder auf **27** stellen, Dienst neu starten.
2. Alle Tests aus **04 §9** (Tabelle, 11 Punkte).
3. Verstärker-Freigabe: **05 §4.3**.
4. Pegel: **05 §8**.
5. Die kleinen 8-Ω-Lautsprecher als Testlast, leise.

- [ ] Zehnmal „Zündung“ ein/aus: jedes Mal Start, Ton ohne Knacken, am Ende 0,00 A.
- [ ] Zeit vom Einschalten bis zum ersten Ton: ______ s
- [ ] Zeit vom Einschalten bis K2 hält: ______ s
- [ ] Zeit vom Abschaltbefehl bis stromlos: ______ s

Startzeit messen:

```bash
systemd-analyze
systemd-analyze blame | head -20
```

Erwartung laut Bericht *(pi-shutdown-boot.md §4.2 – Schätzung [A], Vergleichswerte anderer
Projekte 23–55 s)*: lokale Musik nach 20–30 s, Oberfläche nach 25–45 s, Streaming-Dienste
20–60 s später.

### 0.6 Ersatzkarte

- [ ] Wenn alles läuft: Abbild der microSD auf eine zweite Karte schreiben. Beschriften.

**Stufe 0 ist fertig, wenn** alle Kästchen oben abgehakt sind.

---

## Stufe 1 – Minimal-Einbau

### 1.1 Vor dem Einbau

- [ ] Kapitel 03 vollständig ausgefüllt.
- [ ] Ruhestrom „vorher“ notiert (03 §8).
- [ ] Zwischenstecker fertig konfektioniert, **Sicherungen noch nicht eingesetzt**.
- [ ] Alle Baugruppen befestigungsfertig (07).

### 1.2 Anschließen

1. Zündung aus, Schlüssel ab. **Batterie-Minus abklemmen.**
2. Werksradio heraus, ISO A und ISO B abziehen. Display bleibt angeschlossen.
3. Zwischenstecker auf ISO A und ISO B stecken.
4. Baugruppen befestigen, Kabel nach 07 §5 verlegen.
5. Batterie anklemmen. **Sicherungen S1/S2/S3 sind noch draußen.**
6. Am Zwischenstecker messen (gegen Karosserie):

   | Punkt | Schlüssel ab | Zündung an | ok? |
   |---|---|---|---|
   | Eingang Sicherungshalter S1 (A4) | ca. 12,5 V | ca. 12,5 V | ☐ |
   | Eingang Sicherungshalter S3 (A7) | 0 V | ca. 12 V | ☐ |
   | Massepunkt gegen Karosserie | 0 Ω | – | ☐ |

7. Zündung aus. S3 einsetzen, dann S1, dann S2.

### 1.3 Erster Start im Auto – Motor aus

| Schritt | Erwartung | ok? |
|---|---|---|
| Schlüssel auf Zubehör/Zündung | K1 klickt, Display geht an, Pi startet | ☐ |
| nach dem Start | Fahr-Ansicht; letzte Quelle spielt (wenn `resume = true`), höchstens mit `start_volume_max` (40 %) | ☐ |
| `vcgencmd get_throttled` (per SSH über den Hotspot oder Tastatur) | `0x0` | ☐ |
| Ton links/rechts (Testsignal) | richtige Seite | ☐ |
| Zündung aus | nach 3 s Nachlauf-Anzeige, nach 30 s Herunterfahren, Display dunkel, K2 klickt | ☐ |
| 2 Minuten später: Hand an Wandler und Verstärker | kalt; nichts leuchtet | ☐ |

### 1.4 Mit Motor

| Schritt | Erwartung | ok? |
|---|---|---|
| Zündung an, 30 s warten, **dann** anlassen | Pi läuft durch, Musik höchstens kurz unterbrochen | ☐ |
| Schlüssel in einem Zug bis zum Anlassen | Pi startet (eventuell erst nach dem Anlassen) – **Verhalten notieren** (04 §5.6) | ☐ |
| Motor läuft: `vcgencmd get_throttled` | `0x0` | ☐ |
| Drehzahl ändern, Licht, Lüftung, Heckscheibenheizung, Wischer | kein Pfeifen, Knacken, Brummen | ☐ |
| Motor aus, Schlüssel ab | Nachlauf, Herunterfahren, stromlos | ☐ |
| Sofort wieder Zündung an (während er herunterfährt) | Grenzfall 04 §5.6: Zündung aus, 5 s, wieder an → startet | ☐ |

### 1.5 Ruhestrom – nachher

Messung wie 03 §8, frühestens 25 Minuten nach dem Abschließen.

| | Wert |
|---|---|
| Ruhestrom vorher | ______ mA |
| Ruhestrom nachher | ______ mA |
| Differenz (Ziel: unter 1 mA) | ______ mA |

Ist die Differenz größer: S1 ziehen (Pi-Zweig), dann S2 (Verstärker) – so findest du den
Verursacher. Siehe [10](10-fehlersuche.md).

### 1.6 Erste Fahrt

Beifahrer bedient und beobachtet; du fährst.

- [ ] Fahr-Ansicht: große Tasten treffen ohne langes Hinsehen.
- [ ] Fahrsperre: Suche, Tastatur und Klangseite sind gesperrt; `/sound` führt zur Fahr-Ansicht.
- [ ] Kopfsteinpflaster/Schlagloch: kein Aussetzer, kein Neustart, Display flackert nicht.
- [ ] Nach 30 Minuten: `vcgencmd measure_temp` ______ °C, `get_throttled` = `0x0`.
- [ ] Bluetooth/Hotspot verbinden sich nach dem Start von selbst.
- [ ] Funkloch: Streaming stoppt sauber, Bluetooth/USB/lokale Musik laufen weiter.
- [ ] Nachts: Display blendet nicht (Nacht-Design aktiv).

---

## Stufe 2 und 3

- Stufe 2: [09 – Klang einstellen](09-klang-einstellen.md), Abdichten nach 05 §7.1.
- Stufe 3: [06 – Lenkradfernbedienung](06-lenkradfernbedienung.md), Lichtsignal (04 §4.3),
  [12 – Ausbaustufen](12-ausbaustufen.md).

---

## Abnahme-Checkliste

**Sicherheit**

- [ ] Jede Plusleitung hat ihre Sicherung am Abgriff; keine Werkssicherung wurde vergrößert.
- [ ] Nichts ist lose; Display verschraubt, Kanten rund, nichts im Airbag-/Kopfbereich.
- [ ] Keine Bedienelemente oder Anzeigen des Fahrzeugs verdeckt.
- [ ] Werksdisplay funktioniert wie vorher (Uhr, Warnlampen).
- [ ] Fahrsperre aktiv (`driving_lock = true`).

**Strom**

- [ ] Zehn Zündzyklen ohne Auffälligkeit.
- [ ] Ruhestrom-Differenz unter 1 mA.
- [ ] Anlassen bei laufendem Pi ohne Absturz; `get_throttled` = `0x0`.
- [ ] Nach drei Tagen Standzeit springt das Auto normal an.

**Ton**

- [ ] Kein Knacken beim Ein- und Ausschalten.
- [ ] Kein drehzahlabhängiges Pfeifen.
- [ ] Bei 100 % Lautstärke keine Verzerrung; Übersteuerungs-Anzeige bleibt aus.
- [ ] Hochpass aktiv (09 §3).

**Betrieb**

- [ ] Alle gewünschten Quellen spielen.
- [ ] Ersatz-microSD liegt im Auto.
- [ ] Stand in `CLAUDE.md` nachgetragen; Messwerte aus 03, 04 §9 und diesem Kapitel aufbewahrt.

## Ergebnis prüfen

- [ ] Stufe 0 komplett auf dem Tisch bestanden, bevor irgendetwas ins Auto kam.
- [ ] Stufe 1: Abnahme-Checkliste vollständig abgehakt.
- [ ] Alle „______“-Felder haben einen Messwert.
