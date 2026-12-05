# 06 – Lenkradfernbedienung (optional, Stufe 3)

**Was:** Die Renault-Fernbedienung am Lenkstock („Satellit“) direkt vom Pi auslesen:
lauter/leiser, stumm, Quelle, nächster/voriger Titel.
**Warum:** Bedienung ohne Blick aufs Display ist das Sicherste, was es gibt. Der Satellit ist
ein reines Schalterfeld – der Pi kann es ohne Zusatzelektronik abfragen.

> **Stand:** Abfragelogik im Dienst soundpi-car vorhanden, **auf Hardware ungetestet**.
> Welche Ader was ist und wo sie im Kangoo ankommt, ist **nicht belegt** – du misst es selbst
> (§3). Standard: `enabled = false`.

---

## 1. Das Prinzip: 3 × 3-Matrix

*(steering-remote.md §2 – Prinzip aus einer Renault-Unterlage für eine andere Baureihe [B],
Bauform mit 6 Adern aus Bastelprojekten für Clio II/Twingo/Kangoo [F])*

- Sechs Adern: drei **Spalten**, drei **Zeilen**. Jede Taste verbindet genau eine Spalte mit
  einer Zeile. Kontakte haben ≈ 0 Ω, es gibt keine Widerstände.
- Das **Rad** ist kein Drehgeber, sondern ein Drehschalter mit drei Stellungen: Eine Zeile
  ist immer mit genau einer der drei Spalten verbunden; beim Drehen wandert die Verbindung
  weiter. Aus der Reihenfolge ergibt sich die Richtung.

Erwartete Zuordnung laut Bericht *(steering-remote.md §2.2 [F] – Aderfarben am
Satelliten-Kabel, nicht am Fahrzeugkabelbaum; ⚠ am Fahrzeug messen)*:

| | grün | blau | gelb |
|---|---|---|---|
| **rot** (gemeinsame Ader, Tastengruppe 1) | Taste unten (Modus/OK) | lauter | leiser |
| **schwarz** (gemeinsame Ader, Tastengruppe 2) | oben rechts (Quelle) | stumm | oben links (Quelle) |
| **braun** (gemeinsame Ader des Rads) | Rad, Stellung … | Rad, Stellung … | Rad, Stellung … |

Stiftnummern des 6-poligen Anschlusses sind im Bericht **nicht** zuverlässig zugeordnet.

**Benennung in Soundpi – bitte merken:**

- Die drei **gemeinsamen** Adern (im Bericht rot, schwarz, braun) heißen in der Konfiguration
  **Spalten** (`cols`). Der Pi zieht sie nacheinander auf LOW.
- Die drei **geteilten** Adern (im Bericht grün, blau, gelb) heißen **Zeilen** (`rows`). Der Pi
  liest sie über Pull-ups nach 3,3 V.
- Die gemeinsame Ader des **Rads** kommt an **Spalte 2**.

Der Bericht benennt Spalten und Zeilen umgekehrt; elektrisch ist das gleichwertig, weil die
Matrix nur aus Kontakten besteht. Kein Pin gibt je aktiv HIGH aus (`soundpi/car/matrix.py`).

---

## 2. Welche Variante hast du?

*(steering-remote.md §4, §5.6)*

| Variante | Erkennbar an | Was tun |
|---|---|---|
| **A – Satellit direkt am Radio** | sechs Adern im gelben Mini-ISO-Stecker (C1) am Radio; Radio mit eigenem Display | Adern dort abgreifen |
| **B – Tuner List mit separatem Display** (für 2005 wahrscheinlich) | Display oben auf dem Armaturenbrett; am gelben C1 liegen nur Datenleitungen (5 V) und eine 12-V-Freigabe | Die sechs Adern laufen zum **roten Stecker am Display**. Dort oder am Satelliten-Stecker unter der Lenksäulenverkleidung abgreifen – **und vom Display trennen**. |
| **C – Update List (CAN)** | Fahrzeuge ab ca. 09/2005, 24-poliger Displaystecker | nicht nach dieser Anleitung |

**Wichtigste Regel:** Pi und Display **niemals gleichzeitig** an den Matrixleitungen. Das
Display arbeitet mit 5 V, die GPIOs des Pi vertragen nur 3,3 V.

Folge bei Variante B: Trennst du den Satelliten vom Display, bedient er das Werksradio nicht
mehr (das ist ohnehin ausgebaut). Ob das Display dann weiter Uhr und Außentemperatur zeigt,
ist laut steering-remote.md **nicht belegt**; kangoo-radio.md berichtet es aus Foren für den
Betrieb ohne Radio. ⚠ Am Fahrzeug ausprobieren – rückbaubar ausführen (Zwischenstecker oder
Steckverbinder, kein Schnitt).

Alternative ohne Eingriff am Display: ein kleiner Mikrocontroller, der die Matrix abfragt und
sich als USB-Eingabegerät meldet *(steering-remote.md §5.5)* – nicht Teil dieser Anleitung.

---

## 3. Ausmessen mit dem Durchgangsprüfer

*(steering-remote.md §7)*

**Sicherheit zuerst:**

- [ ] Batterie abklemmen und warten (Wartezeit laut Renault-Handbuch), bevor die
      Lenksäulenverkleidung geöffnet wird.
- [ ] **Gelbe/orange Stecker (Airbag) nicht anfassen, nicht messen.**
- [ ] Stecker des Satelliten **abziehen** – gemessen wird nur am abgezogenen Satelliten.

**Vorprüfungen:**

- [ ] Kein Kontakt des Satelliten hat Durchgang zur Karosserie.
- [ ] Am fahrzeugseitigen Gegenstecker liegt bei Zündung an **keine** Spannung an, die du
      nicht erwartest (nur zur Kenntnis; angeschlossen wird nur der Satellit).

**Schritt 1 – Ruhezustand:** Alle 15 Paarungen der sechs Kontakte prüfen. Genau **ein** Paar
hat Durchgang: das ist das Rad.

| | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|
| **1** | | | | | |
| **2** | – | | | | |
| **3** | – | – | | | |
| **4** | – | – | – | | |
| **5** | – | – | – | – | |

(Kontakte selbst durchnummerieren, Aderfarbe notieren: 1 = ______ 2 = ______ 3 = ______
4 = ______ 5 = ______ 6 = ______)

**Schritt 2 – Rad:** Rad rastweise drehen. Der Durchgang springt zwischen drei Paaren. Der
Kontakt, der in **allen drei** vorkommt, ist die **gemeinsame Ader des Rads** (→ Spalte 2).
Die drei Partner sind die **Zeilen** 0, 1, 2 – in der Reihenfolge, in der sie beim Drehen
nach oben drankommen.

| Rad-Raste | Durchgang zwischen |
|---|---|
| Ausgangsstellung | ____ – ____ |
| eine Raste nach oben | ____ – ____ |
| zwei Rasten nach oben | ____ – ____ |
| drei Rasten nach oben | ____ – ____ (wie Ausgangsstellung) |

**Schritt 3 – Tasten:** Jede Taste drücken, Paar notieren.

| Taste | Durchgang zwischen | Spalte (0/1/2) | Zeile (0/1/2) |
|---|---|---|---|
| lauter | ____ – ____ | | |
| leiser | ____ – ____ | | |
| stumm | ____ – ____ | | |
| oben rechts | ____ – ____ | | |
| oben links | ____ – ____ | | |
| unten | ____ – ____ | | |

Plausibilität: lauter, leiser und die untere Taste teilen sich eine gemeinsame Ader
(→ Spalte 0); stumm und die beiden oberen Tasten die andere (→ Spalte 1). Der jeweils zweite
Kontakt ist immer eine der drei Zeilen aus Schritt 2.

**Abbruchkriterium:** Zeigen gedrückte Tasten Werte deutlich über 0 Ω (einige hundert Ohm
oder Kiloohm), ist es eine andere, widerstandscodierte Bauart – **nicht** nach dieser
Anleitung anschließen.

---

## 4. Schutzbeschaltung und Anschluss

Pins laut Spec (GPIO 24 ist die Selbsthaltung – deshalb weicht die Zeilen-Belegung vom
Bericht ab):

| Funktion | GPIO | Pin der Stiftleiste (mit `pinout` prüfen) |
|---|---|---|
| Spalte 0 – gemeinsame Ader Tastengruppe 1 | 5 | 29 |
| Spalte 1 – gemeinsame Ader Tastengruppe 2 | 6 | 31 |
| Spalte 2 – gemeinsame Ader des Rads | 26 | 37 |
| Zeile 0 – geteilte Ader | 22 | 15 |
| Zeile 1 – geteilte Ader | 23 | 16 |
| Zeile 2 – geteilte Ader | 16 | 36 |

Tabu: GPIO 2/3 (I2C), 18–21 (I2S), 17 (Taster auf dem HAT).

Schutz je Leitung, nahe am Pi *(steering-remote.md §5.3)*:

```
                                    3V3
                                     │
                                  [10 kΩ]   ← nur bei den drei ZEILEN
                                     │
 Ader vom Satelliten ────────────────┼──[1 kΩ]──┬──────────► GPIO
 (lange Leitung im Auto)                        │
                                             [10 nF]      BAT54S (Doppel-Schottky):
                                                │           eine Diode vom GPIO nach 3V3,
                                               GND          eine von GND zum GPIO
```

- Der Pull-up sitzt auf der **Stecker-Seite** des 1-kΩ-Widerstands.
- 1 kΩ begrenzt den Strom, 10 nF dämpft Störungen, die Schottky-Dioden klemmen Spitzen.

Rechnung **[R]**:

- LOW-Pegel an einer Zeile bei gedrückter Taste: 3,3 V × 1 kΩ / (10 kΩ + 1 kΩ) = 0,30 V –
  sicher unter der LOW-Schwelle von 0,8 V.
- Fehlerfall „14,4 V auf einer Ader“: (14,4 V − 3,6 V) / 1 kΩ ≈ 10,8 mA fließen über die
  Diode in die 3,3-V-Schiene; der Widerstand setzt dabei ca. 0,12 W um. Das hält die
  Schaltung kurz aus – ein Dauerzustand darf es nicht sein.

Mechanisch:

- [ ] Sechs Adern in einem gemeinsamen, geschirmten oder verdrillten Kabel, fern von
      Zündung und Stromleitungen.
- [ ] Steckverbinder mit Verriegelung zwischen Fahrzeug und Platine (rückbaubar).
- [ ] Schleift der HAT die 40 Stifte nicht durch: Stapelleiste verwenden (03 §9).

---

## 5. In die Konfiguration eintragen

`/etc/soundpi/config.toml`:

```toml
[car.steering]
enabled = true
cols = [5, 6, 26]          # Spalte 0, 1, 2
rows = [22, 23, 16]        # Zeile 0, 1, 2
# "Spalte,Zeile" = Taste – aus deiner Tabelle in §3
keys = { "0,0" = "vol_up", "0,1" = "vol_down", "0,2" = "mute", "1,0" = "source_right", "1,1" = "source_left", "1,2" = "ok" }
# Die drei Kontakte des Rads in der Reihenfolge beim Drehen nach oben
wheel = ["2,0", "2,1", "2,2"]
wheel_invert = false       # true, wenn das Rad falsch herum zählt
long_press = 0.8           # Sekunden für "lang gedrückt"
```

Die Werte oben sind **Platzhalter** aus `soundpi/config.py`. Trage deine gemessenen Paare ein.
Welche deiner Adern „Spalte 0“ heißt, legst du mit dem Anschluss an GPIO 5 fest.

**Halte dich an die Aufteilung „Tasten in Spalte 0 und 1, Rad in Spalte 2“** und trage alle
sechs Tasten-Positionen (`"0,0"` bis `"1,2"`) ein. Der Grund: Deine Datei wird mit den
Platzhaltern zusammengeführt, nicht ersetzt. Liegt bei dir ein Rad-Kontakt auf einer Position,
die in den Platzhaltern eine Taste ist, verweigert soundpi-car die Lenkstock-Abfrage mit der
Meldung „Kontakt … ist Taste und Rad zugleich“ (`journalctl -u soundpi-car`).

Was die Tasten tun (Standard, änderbar unter `[car.actions]`):

| Taste | kurz | lang |
|---|---|---|
| lauter / leiser | Lautstärke | wiederholt |
| stumm | stumm | Pause |
| Quelle rechts / links | nächste / vorige Quelle | nächster / voriger Favorit |
| OK (unten) | Play/Pause | Sprachbefehl |
| Rad | nächster / voriger Titel | – |

Danach: `sudo systemctl restart soundpi-core soundpi-car`

---

### Hängende Taste

Bleibt eine Taste länger als 10 s „gedrückt“ (korrodierter Kontakt, zwei Adern verbunden,
Wasser im Lenkstockschalter), wertet soundpi-car sie als **Störung**: keine Dauerwiederholung
mehr (sonst würde die Lautstärke bis zum Anschlag laufen), Meldung im Journal, die Taste wird
erst nach dem Loslassen wieder angenommen. Einstellung `max_hold` in `[car.steering]`
(Sekunden, 0 = aus). Die Wiederholung beim Halten (Lautstärke) ist eine Stufe
(`[audio] volume_step`, Standard 8 %) je `repeat` Sekunden (Standard 0,25) – Geschmackssache.

## 6. Test

- [ ] `journalctl -u soundpi-car -f` läuft mit; jede Taste erzeugt eine Meldung.
- [ ] Jede Taste löst **genau** ihre Aktion aus – keine „Geistertasten“.
      (Drückst du zwei Tasten zugleich, verwirft die Software alles, bis alle losgelassen sind.)
- [ ] Rad nach oben = nächster Titel. Wenn umgekehrt: `wheel_invert = true`.
- [ ] Lang drücken wird erkannt.
- [ ] Motor an, Blinker, Scheibenwischer, Lüftung: keine Fehlauslösungen.
- [ ] `/opt/soundpi/scripts/status.sh`: Dienst soundpi-car läuft.

## Ergebnis prüfen

- [ ] Variante (A/B/C) bestimmt; bei B ist der Satellit vom Display getrennt.
- [ ] Messtabellen aus §3 ausgefüllt; alle Kontakte ≈ 0 Ω, keiner an Masse.
- [ ] Schutzbeschaltung an allen sechs Leitungen.
- [ ] Alle Tasten und das Rad arbeiten wie in der Tabelle.
