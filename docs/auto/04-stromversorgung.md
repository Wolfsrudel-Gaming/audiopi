# 04 – Stromversorgung

**Was:** Wie Pi, Display und Verstärker sicher aus dem 12-V-Bordnetz versorgt werden, wie der Pi
die Zündung erkennt und wie er sich nach dem Herunterfahren selbst abschaltet.
**Warum:** Ein Pi 4 braucht im angehaltenen Zustand weiter über 1 W. An Dauerplus leert er die
Batterie; an geschaltetem Plus wird ihm bei jedem Abstellen der Strom unter dem laufenden System
weggezogen. Die Lösung: Versorgung aus Dauerplus, eingeschaltet von der Zündung, gehalten vom Pi,
getrennt nach dem Herunterfahren.

> **Stand:** Alle Schaltungen hier sind aus den Berichten übernommen und **nachgerechnet [R]**,
> aber **nie aufgebaut**. Erst am Labornetzteil testen (§9), dann einbauen. Der Bericht
> car-power.md wurde nicht gegengeprüft.

---

## 1. Das 12-V-Bordnetz ist nicht 12 V

Begriffe: **Dauerplus** (Klemme 30) hat immer Spannung. **Geschaltetes Plus** kommt mit dem
Schlüssel; im Kangoo ist es am Radio ein **Zubehör-Plus**, das beim Anlassen wegfällt.
**Masse** (Klemme 31) ist die Karosserie.

Was ein Gerät am Bordnetz laut Norm aushalten muss *(car-power.md §1.1, dort aus einer
TI-Zusammenfassung von ISO 16750-2 / ISO 7637-2 [B])*:

| Zustand | Spannung |
|---|---|
| Normalbetrieb | 6–16 V |
| Reglerfehler | 18 V für 1 Stunde |
| Starthilfe mit 24 V | 24 V |
| Anlassen | Einbruch bis 3 V für 15 ms, dann 5–9,5 V |
| Lastabwurf („Load Dump“: Batterie löst sich bei laufender Lichtmaschine) | 35 V bei Fahrzeugen mit zentraler Begrenzung, sonst 79–101 V |
| Schaltspitzen | bis −150 V und +112 V, sehr kurz |

Ob der Kangoo den Lastabwurf zentral begrenzt, ist **unbekannt** *(car-power.md §9)*. Folgerung:
Der Wandler braucht einen weiten Eingangsbereich und möglichst Verpolschutz; davor gehört ein
Eingangsschutz (§3.3).

---

## 2. Wandler 12 V → 5 V

### 2.1 Bedarf

*(car-power.md §2.1)*

- Pi 4: bis 3 A empfohlen [B]; Display: ca. 1 A [A – ⚠ am Gerät messen] → Klasse **5 V / 5 A**.
- Eingangsstrom bei 20 W und 85 % Wirkungsgrad **[R]**: 20 W / 0,85 = 23,5 W →
  2,0 A bei 12 V · 2,6 A bei 9 V · 3,9 A bei 6 V.
- Ausgang auf **5,1–5,2 V** (der Pi meldet Unterspannung unter 4,63 V,
  *pi-shutdown-boot.md §5.1 [B]*).

### 2.2 Auswahl

*(car-power.md §2.2; Datenblattwerte dort gelesen [B], Preise = Richtwerte laut Recherche)*

| Wandler | Eingang | Ausgang | Dafür | Dagegen | Richtwert |
|---|---|---|---|---|---|
| **Pololu D36V50F5** | 5,5–50 V | 5 V / 5,5 A | läuft beim Anlassen weiter (bis ca. 5,5 V), Verpolschutz, 50 V Reserve, Freigabe-Pin (EN) | nicht galvanisch getrennt; Import | 44,95 US$ |
| **Mean Well DDR-30G-5** | 9–36 V, **schaltet bei ≤ 8,5 V ab** | 5 V / 6 A | galvanisch getrennt (hilft gegen Brummschleifen), Markenware | steigt beim Anlassen aus, wenn die Spannung unter 8,5 V fällt → Pi stürzt ab; 36 V knapp über dem begrenzten Lastabwurf | ca. 27 € |
| **No-Name „12/24 V → 5 V 5 A USB-C“** | laut Aufdruck 8–32 V | 5 V / 5 A | billig, fertig vergossen | kein Datenblatt, Verhalten bei Einbruch und Überspannung unbekannt → nur mit Eingangsschutz | 4–25 € |
| XL4015-Modul | – | einstellbar | – | Trimmer kann sich durch Vibration verstellen → 5-V-Schiene in Gefahr | – |
| LM2596-Modul | – | 3 A | – | zu schwach | – |

**Entscheidung nach Messung (03 §2.1):**

- Kleinste Spannung beim Anlassen sicher über 9 V → beide Markenwandler möglich.
- Darunter oder unklar → Wandler mit weitem Eingang (Klasse Pololu).

Ein Kondensator vor dem Wandler überbrückt das Anlassen **nicht** **[R]**: 10 000 µF von 12 V
auf 6 V entladen liefern ½·C·(12² − 6²) = 0,54 J – bei 10 W sind das rund 54 ms.

### 2.3 Anschluss der 5-V-Seite

*(car-power.md §2.1, §2.3)*

```
Wandler 5 V ──┬── kurze USB-C-Leitung (≥ 0,5 mm², ≤ 30 cm) ──► Pi 4 (USB-C)
              ├── Micro-USB ──► Display, Buchse „Power“
              └── VCC des Relaismoduls K2
Wandler GND ──┴── gemeinsame Masse der 5-V-Seite

Pi USB-A ── USB-Kabel ──► Display, Buchse „Touch“ (Daten)
```

- [ ] ⚠ **Am Gerät messen:** Funktioniert Touch bei Fremdspeisung über „Power“? Fließt über das
      Touch-Kabel Strom zurück in den Pi? Beides ist im Bericht **ungeprüft**.
- [ ] Unter Last: `vcgencmd get_throttled` muss `throttled=0x0` zeigen.

---

## 3. Absicherung und Leitungen

### 3.1 Grundsätze

*(car-power.md §2.4 – Faustregeln ohne Normzitat [A])*

- Die Sicherung schützt die **Leitung**. Sie sitzt am **Abgriff**, nicht am Gerät.
- Sicherung ≤ Belastbarkeit der dünnsten Leitung dahinter.
- Keine Stromdiebe im Strompfad. Verbindungen crimpen oder löten und mit Schrumpfschlauch
  isolieren. Durch Blech nur mit Gummitülle.
- Nichts im Bereich von Airbags, Lenksäule, Pedalen verlegen.

Faustregel Querschnitt → größte Sicherung [A]:

| Querschnitt | Sicherung höchstens | Widerstand je Meter [F] |
|---|---|---|
| 0,75 mm² | 7,5 A | 24,7 mΩ |
| 1,0 mm² | 10 A | 18,5 mΩ |
| 1,5 mm² | 15 A | 12,7 mΩ |
| 2,5 mm² | 20–25 A | 7,6 mΩ |

### 3.2 Die Zweige in diesem Projekt

| Zweig | Abgriff | Sicherung | Leitung | Begründung |
|---|---|---|---|---|
| **S1 – Pi und Display** | ISO A4 (Dauerplus, hinter Werkssicherung F2 10 A) | **5 A** Flachsicherung im Zwischenstecker | 1,0–1,5 mm² | größter Eingangsstrom 3,9 A bei 6 V [R]; 5 A liegt unter der Werkssicherung und unter der Leitungsgrenze |
| **S3 – Zündsignal** | ISO A7 (Zubehör-Plus, hinter F25 15 A) | **1 A** | 0,5–0,75 mm² | Relaisspule K1 ca. 0,15 A [A] + Optokoppler ca. 3 mA [R] |
| **S2 – Verstärker** | siehe [05](05-audio.md) §5 | passend zum Verstärker | 1,5–2,5 mm² | je nach Variante vom Radio-Dauerplus oder eigene Leitung von der Batterie |
| Lichtsignal (optional) | ISO A6 | 1 A, oder Vorwiderstand R1 direkt am Abgriff | 0,5 mm² | nur ca. 3 mA |

F2 und F25 teilst du dir mit anderen Verbrauchern *(kangoo-radio.md §5)*. Löst eine
Werkssicherung aus, ist der Zweig überlastet – **nicht** größer absichern, sondern den
Verstärker auf eine eigene Leitung legen.

Spannungsabfall im Pi-Zweig **[R]**: 1,5 m hin + 1,5 m zurück in 1,5 mm² = 3 m × 12,7 mΩ ≈
38 mΩ. Bei 2,6 A: 0,10 V; bei 3,9 A: 0,15 V. Unkritisch.

### 3.3 Eingangsschutz vor dem Wandler

*(car-power.md §2.5 – „empfohlen bei No-Name-Modulen, sinnvoll bei allen“)*

```
(von K1/K2) ──┬──[ Drossel 22–47 µH, ≥ 5 A ]──┬──────────► Wandler +
              │                               │
          [ TVS 24 V                   [ Elko 1000–2200 µF / 35 V,
            bidirektional ]              Low-ESR ] ‖ [ 100 nF ]
              │                               │
Masse ────────┴───────────────────────────────┴──────────► Wandler −
```

- Die **TVS-Diode** (Überspannungs-Begrenzer, Klasse SMBJ24CA) sperrt bis 24 V und begrenzt
  laut Bericht auf knapp 40 V [A – Datenblatt des gekauften Typs prüfen]. Passt zu einem
  50-V-Wandler; für einen 36-V-Wandler ist das **knapp**.
- Drossel + Elko bilden ein Filter mit Eckfrequenz ≈ 720 Hz (22 µH, 2200 µF) [R].
- Hat der Wandler keinen Verpolschutz: Schottky-Diode ≥ 5 A in Reihe (kostet ca. 0,4 V) [A].
- Die Sicherung S1 sitzt **vor** allem.

---

## 4. Zündung erkennen: Optokoppler

Ein **Optokoppler** überträgt ein Signal mit Licht: innen eine Leuchtdiode, gegenüber ein
Fototransistor. 12-V-Seite und Pi sind elektrisch getrennt. Ein GPIO verträgt höchstens 3,3 V –
12 V direkt zerstören den Pi.

### 4.1 Schaltung

*(car-power.md §4.1; Pin laut Spec: GPIO 27. R3 gegenüber dem Bericht von 10 kΩ auf 22 kΩ
geändert – Begründung in §4.2.)*

```
 FAHRZEUGSEITE (12 V)                              ║   PI-SEITE (3,3 V)
                                                   ║
 A7 ─[S3 1 A]─[R1 2,2 kΩ]─┬─[R2 2,2 kΩ]─┬────────┐ ║        3V3 (Pin 1)
                          │             │        │ ║           │
                         C1            D1     Pin 1 (Anode)  [R3 22 kΩ]
                       100 nF        1N4148      │ ║           │
                       ≥ 50 V       (Kathode   LED ▼  PC817    ├─────► GPIO 27 (Pin 13)
                          │           oben)      │ ║         Pin 4 (Kollektor)
                          │             │     Pin 2 (Kathode)
                          │             │        │ ║         Pin 3 (Emitter)
 Fahrzeugmasse ───────────┴─────────────┴────────┘ ║           │
                                                   ║        GND (Pin 14)
```

In Worten:

- R1 und R2 in Reihe von A7 zur LED-Anode (PC817 Pin 1). LED-Kathode (Pin 2) an Fahrzeugmasse.
- C1 vom Knoten zwischen R1 und R2 nach Fahrzeugmasse (dämpft Störspitzen).
- D1 **antiparallel** zur LED: Kathode an Pin 1, Anode an Pin 2 (schützt die LED bei negativen
  Spitzen).
- Pi-Seite: Kollektor (Pin 4) an GPIO 27 und über R3 an 3,3 V; Emitter (Pin 3) an Pi-Masse.
- **Zündung an = GPIO 27 LOW.** So steht es auch in der Konfiguration:
  `ignition_pin = 27`, `ignition_active_low = true`.

Stiftnummern der Pi-Leiste sind die der Standardbelegung – mit dem Befehl `pinout` auf dem Pi
gegenprüfen.

### 4.2 Rechnung

Datenblattwerte PC817 *(laut car-power.md §4.1 [B])*: LED-Strom höchstens 50 mA, Sperrspannung
der LED höchstens 6 V, Flussspannung typ. 1,2 V, Übertragungsverhältnis (CTR) mindestens 50 %
bei 5 mA.

LED-Strom I = (U − 1,2 V) / 4,4 kΩ **[R]**:

| Bordspannung U | LED-Strom | Verlustleistung R1 + R2 | Bewertung |
|---|---|---|---|
| 6 V | 1,1 mA | 5 mW | reicht (siehe unten) |
| 9 V | 1,8 mA | 14 mW | ok |
| 12,6 V | 2,6 mA | 30 mW | Normalfall |
| 14,4 V | 3,0 mA | 40 mW | ok |
| 24 V (Starthilfe) | 5,2 mA | 118 mW | ok |
| 35 V (Lastabwurf, begrenzt) | 7,7 mA | 260 mW, je Widerstand 130 mW | 0,25-W-Widerstände genügen |
| +112 V (kurze Spitze) | 25 mA | – | unter 50 mA |
| −150 V (kurze Spitze) | 34 mA durch D1 | – | LED sieht nur ca. −0,7 V |

Ausgangsseite: Der Fototransistor muss den Strom durch R3 nach Masse ziehen.

- Mit R3 = 10 kΩ (Bericht): 3,3 V / 10 kΩ = 0,33 mA. Bei 9 V stehen mit einem vorsichtig
  angenommenen CTR von 20 % (bei kleinem LED-Strom sinkt das Übertragungsverhältnis [A]) nur
  1,8 mA × 0,2 = 0,35 mA zur Verfügung – **zu knapp**.
- Mit **R3 = 22 kΩ**: 0,15 mA nötig. Bei 9 V reicht ein CTR von 9 %, bei 6 V von 14 %.
  Der Dienst soundpi-car schaltet zusätzlich den internen Pull-up des Pi ein; das ändert die
  Größenordnung nicht.

C1 muss mindestens 50 V vertragen. C1 **entprellt nicht** – das macht die Software.

### 4.3 Software-Seite

`/etc/soundpi/config.toml`, Abschnitt `[car]` (Standardwerte aus `soundpi/config.py`):

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `gpio_chip` | 0 | gpiochip-Nummer für lgpio; Pi 4: 0. **Pi 5: 4** (die 40 GPIOs liegen dort auf `gpiochip4`; ab Kernel 6.6.47 teils als `gpiochip0` gespiegelt – mit `gpioinfo` prüfen) |
| `ignition_pin` | 27 | GPIO für das Zündsignal; −1 = nicht angeschlossen („immer an“) |
| `ignition_active_low` | true | LOW = Zündung an (passend zur Schaltung oben) |
| `ignition_debounce` | 3.0 | Sekunden, die „aus“ anliegen muss, bevor es gilt (Anlassen!) |
| `shutdown_delay` | 30 | Sekunden Nachlauf, dann Herunterfahren |
| `shutdown_extend` | 600 | Sekunden für die Taste „noch 10 Minuten“ |

Dauert die A7-Unterbrechung beim Anlassen länger als 3 s (03 §2.1), beginnt der Nachlauf zu
zählen und wird abgebrochen, sobald A7 zurück ist – harmlos. Stört dich die Anzeige, setze
`ignition_debounce` höher (die Berichte nennen 5–10 s als üblich, *car-power.md §4.3*).

Das **Lichtsignal** (A6 → Nachtmodus) nutzt dieselbe Schaltung mit einem zweiten Optokoppler an
GPIO 12 (Pin 32); in der Konfiguration `light_pin = 12`.

---

## 5. Selbsthaltung mit zwei Relais

### 5.1 Prinzip

Zwei Schalter liegen **parallel** zwischen Dauerplus und Wandler. Strom fließt, wenn mindestens
einer geschlossen ist.

- **K1** (Kfz-Relais): schließt, solange A7 Spannung hat. Schaltet ein.
- **K2** (5-V-Relaismodul): schließt, solange der Pi GPIO 24 auf HIGH hält. Hält, bis der Pi
  fertig heruntergefahren ist.

### 5.2 Schaltung

*(car-power.md §5.3; Pin laut Spec: GPIO 24)*

```
 A4 Dauerplus ──[S1 5 A]──┬── K1: 30 ──o/ o── 87 ──┬──► Eingangsschutz (§3.3) ──► Wandler +
                          │                        │
                          └── K2: COM ─o/ o── NO ──┘

 A7 Zubehör-Plus ──[S3 1 A]──┬── K1 Spule 86 ───── 85 ──► Fahrzeugmasse
                             │        └──|◄──────┘
                             │        D2 1N4007 (Kathode an 86 = Plus-Seite)
                             └── Optokoppler-Eingang (§4)

 Relaismodul K2:  VCC ◄── 5 V vom Wandler      GND ◄── Masse der 5-V-Seite
                  IN  ◄── GPIO 24 (Pin 18)

 A8 Masse ──► Massepunkt: Wandler −, K1 Klemme 85, Optokoppler-Eingang
```

- D2 ist die **Freilaufdiode**: Sie schließt die Spannungsspitze kurz, die jede Spule beim
  Abschalten erzeugt.
- Der Verstärker wird **nicht** über diese Kontakte versorgt *(car-power.md §5.3)*.
- In `/boot/firmware/config.txt` steht (trägt der Installer nach Rückfrage und mit Backup ein):

  ```
  dtoverlay=gpio-poweroff,gpiopin=24,active_low=1
  ```

  Der Pin wird vom **Kernel** bedient, nicht vom Dienst soundpi-car.

  **Vor dem Einbau auf dem Tisch prüfen** (LED + Vorwiderstand statt K2 an GPIO 24): Nach dem
  Booten muss der Pin **HIGH** sein (LED an = K2 hält), erst ganz am Ende von `sudo poweroff`
  geht er auf **LOW** (LED aus = K2 fällt ab). Ist es umgekehrt, `active_low=1` entfernen – die
  Polung hängt an Kernel-Version und Pin, deshalb wird sie hier nicht als sicher angenommen.
  Ebenso beobachten, ob der Pin beim **Neustart** kurz auf LOW geht (siehe 5.6).

### 5.3 Das Relaismodul K2 – kritisch

*(car-power.md §5.3 [A])*

- Es **muss bei HIGH anziehen** und bei LOW **und** bei offenem Eingang sicher abgefallen sein.
- Ein Low-Trigger-Modul kehrt die Logik um: Im Betrieb hielte K2 nicht, nach dem Herunterfahren
  zöge es an und **hielte den Wandler dauerhaft an der Batterie**.
- Ob das Modul mit den 3,3 V des GPIO sicher schaltet, steht auf keinem Billigmodul.
  ⚠ **Am Gerät messen** (§9, Test 2).

### 5.4 Einschalten Schritt für Schritt

1. Schlüssel auf Zubehör/Zündung → A7 führt 12 V → K1 zieht an → Wandler läuft → Pi startet.
2. Der Kernel lädt das Overlay und setzt GPIO 24 auf HIGH → K2 zieht an. Ab jetzt hält der Pi
   sich selbst.
3. soundpi-car liest GPIO 27 = LOW → „Zündung an“. CamillaDSP startet leise (−40 dB),
   soundpi-core setzt die Lautstärke (höchstens `start_volume_max`).
4. Verstärker-Freigabe (GPIO 25) erst `amp_on_delay` = 1 s **nach** „Ton bereit“ → kein Knacken.
5. Anlassen: A7 fällt kurz weg → K1 fällt ab, **K2 hält**. Die Software wartet die
   Entprellzeit ab und merkt nichts.

### 5.5 Ausschalten Schritt für Schritt

1. Zündung aus → K1 fällt ab, K2 hält. Optokoppler dunkel → GPIO 27 HIGH.
2. Nach 3 s Entprellzeit beginnt der Nachlauf (30 s). Das Display zeigt ihn an; dort kann man
   verlängern („noch 10 Minuten“).
3. Zündung in dieser Zeit wieder an → Nachlauf abgebrochen, alles läuft weiter.
4. Nachlauf zu Ende → soundpi-car nimmt die Verstärker-Freigabe weg, wartet kurz und ruft
   `systemctl poweroff` auf.
5. Ganz am Ende des Herunterfahrens zieht der Kernel GPIO 24 auf LOW → K2 fällt ab → Wandler,
   Pi und Display sind **stromlos**. Ruhestrom des Zweigs: 0 mA.

Laut Overlay-Dokumentation *(pi-shutdown-boot.md §2.2 [B])* darf die Versorgung ab dem ersten
Aktivwerden des Pins jederzeit getrennt werden; das Overlay **verlangt** sogar, dass die
Versorgung dann wirklich getrennt wird.

### 5.6 Grenzfälle – bitte lesen

| Fall | Was passiert | Was tun |
|---|---|---|
| **Zündung wieder an, während der Pi gerade herunterfährt** | Der Pi hält an, K2 fällt ab, aber K1 versorgt ihn weiter. Er steht „aus, aber unter Strom“ und startet nicht von selbst. *(car-power.md §5.3)* | Zündung aus, ca. 5 s warten, wieder an. Optional bietet der Installer einen Hilfsbaustein an („soundpi-ignition-check“: startet neu statt abzuschalten, wenn die Zündung an ist) – **experimentell, auf Hardware nicht erprobt**, Standard: aus. soundpi-car selbst prüft 90 s nach dem Abschaltbefehl noch einmal und kehrt bei „Zündung an“ in den Normalbetrieb zurück, falls der Pi dann noch läuft. |
| **Anlassen in den ersten Sekunden nach dem Einschalten** | GPIO 24 ist erst HIGH, wenn der Kernel das Overlay geladen hat. Fällt A7 vorher weg (Anlassen), fällt K1 ab und **nichts hält** → Strom weg mitten im Start. | ⚠ **Am Gerät messen:** Zeit vom Einschalten bis K2 klickt (§9, Test 3). Abhilfen in §5.7. |
| **Neustart (`sudo reboot`) bei Zündung aus** | Mit `active_low` zieht auch ein Neustart den Pin kurz auf LOW *(pi-shutdown-boot.md §2.2 [B])* → K2 fällt ab → Pi bleibt aus bis zur nächsten Zündung. | Neustarts nur bei eingeschalteter Zündung. |
| **Pi hängt fest (reagiert nicht)** | GPIO 24 bleibt HIGH → K2 hält → Wandler bleibt an Dauerplus → Batterie wird entladen. | Sicherung S1 ziehen (deshalb **erreichbar** einbauen). Eine automatische Überwachung (Hardware-Watchdog) ist nicht Teil dieser Anleitung – offener Punkt. |
| **Zündsignal nie erkannt** (Optokoppler falsch gepolt, Kabel lose) | soundpi-car sieht „Zündung aus“ seit dem Start. Schutzregel: Der erste Nachlauf dauert dann mindestens 5 Minuten, damit du eingreifen kannst. | Signal prüfen (§9, Test 1). Auch am Tisch: Ohne Zündsignal fährt der Pi nach ca. 5 Minuten herunter. |
| **Batterie abgeklemmt / Sicherung gezogen im Betrieb** | Harter Stromausfall. Meist folgenlos, selten Dateisystemschaden. | Ersatz-SD-Karte mit Abbild bereithalten (02 §3). |

### 5.7 Abhilfen für die Lücke beim Anlassen (Vorschläge, ungetestet)

In dieser Reihenfolge probieren:

1. **Gewohnheit:** Erst anlassen, dann läuft der Pi ohnehin erst danach hoch – das ist der
   Normalfall, wenn du den Schlüssel in einem Zug durchdrehst: A7 kommt, fällt beim Anlassen
   weg (Pi kaum gestartet, nichts geschrieben), kommt wieder. Ein Stromausfall in den
   allerersten Sekunden trifft das Dateisystem meist noch im Nur-Lese-Zustand [A].
2. **K1 abfallverzögert machen** [A, eigener Vorschlag]: Diode (1N4007) in die Leitung von A7
   zur K1-Spule, dahinter ein Elko parallel zur Spule. Der Optokoppler bleibt **vor** der Diode
   an A7. Abschätzung [R] mit *angenommenen* 80 Ω Spulenwiderstand:
   t ≈ R·C·ln(U₀/U_Abfall) → 4700 µF ≈ 0,5 s, 10 000 µF ≈ 1,1 s (von 12 V bis 3 V).
   Spulenwiderstand und Abfallspannung des eigenen Relais messen; Elko mind. 25 V.
3. **Pin früher setzen** [A, ungetestet]: Eine `gpio=`-Zeile in `config.txt` könnte GPIO 24
   schon durch die Firmware auf HIGH legen. Ob sich das mit dem Overlay verträgt, ist nicht
   geprüft. Änderungen an `config.txt` nur mit Backup und nach Rückfrage (Projektregel).

---

## 6. Ruhestrom

*(car-power.md §6; pi-shutdown-boot.md §1.2)*

- Ziel für den Umbau: **unter 1 mA**, erreichbar sind 0 mA.
- Zum Vergleich **[R]**: Ein nur angehaltener Pi 4 braucht 1,35–1,85 W [F/B]. Über einen
  Wandler mit 85 % sind das 0,13–0,17 A an 12,6 V – in der Größenordnung, bei der laut ADAC
  (0,45 A → fünf Tage) eine kleine Batterie binnen ein bis zwei Wochen nicht mehr startet.
  Im Forum: Ein Radio an Dauerplus, das nicht richtig abschaltete, „leerte die Batterie in
  3–4 Tagen“ *(kangoo-radio.md [F])*.
- Nach dem Einbau nachmessen wie in 03 §8 und mit dem Vorher-Wert vergleichen.
- Der Verstärker hängt an eigenem Plus: seinen Standby-Strom **als ganze Platine** messen
  (05 §5).

---

## 7. Einfachere Alternativen – und ihr Preis

*(car-power.md §5.2, §5.4; pi-shutdown-boot.md §1.5)*

| Variante | Aufwand | Nachteil |
|---|---|---|
| **Pi direkt an geschaltetem Plus (A7)** | am kleinsten | Strom weg bei jedem Abstellen **und bei jedem Anlassen**, ohne Herunterfahren → Dateisystemschäden nur eine Frage der Zeit. Nicht empfohlen. |
| **Pi an Dauerplus, nur herunterfahren** | klein | 1,3–1,9 W Dauerverbrauch → Batterie leer. Das Overlay `gpio-poweroff` darf so nicht benutzt werden (es verlangt die Trennung). Nicht empfohlen. |
| **Zeitrelais mit Abfallverzögerung** (ersetzt K1 + K2) | klein, kein GPIO 24 | Feste Zeit: muss länger sein als Nachlauf + Herunterfahren + Reserve (Beispiel im Bericht: 60 s). „Noch 10 Minuten“ geht dann nicht. Vor dem Kauf prüfen: echte Abfallverzögerung, Eigenverbrauch in Ruhe, Kontaktstrom. Richtwert 4–15 €. |
| **Wandler mit Freigabe-Pin als Halteschaltung** (Pololu EN) | mittel | laut Bericht 0,2–0,4 mA Ruhestrom; Schaltung dort nur skizziert |
| **Fertiger Aufsatz** (CarPiHAT 77,60 £, Witty Pi 4 32,70 £) | Kauf statt Löten | belegt die Stiftleiste – Verträglichkeit mit dem WM8960-HAT prüfen; im Bericht nicht getestet |

---

## 8. Masse und Entstörung

*(car-power.md §7 – Maßnahmen in der Reihenfolge Aufwand/Nutzen)*

1. **Sternförmige Masse:** Wandler-Minus und Verstärker-Minus am **selben** Punkt anschließen.
   Minimalvariante: beide an A8. Mit eigener Verstärkerleitung von der Batterie: beide an
   denselben blanken Karosseriebolzen.
2. Plus für Wandler und Verstärker möglichst am selben Abgriff.
3. Audiokabel kurz, geschirmt, getrennt von Stromleitungen.
4. Galvanisch getrennter Wandler **und** Optokoppler am Zündsignal (dann gibt es nur noch eine
   Masseverbindung: über das Audiokabel).
5. LC-Filter (§3.3).
6. Verstärker mit symmetrischem Eingang.
7. Massetrennfilter – letztes Mittel.

Ein großer Pufferkondensator („Powercap“) hilft laut Bericht nicht [F].

---

## 9. Test am Labornetzteil

Aufbau auf dem Tisch: Labornetzteil-Plus ersetzt A4; ein Kippschalter von dort ersetzt A7.
Strombegrenzung zuerst auf 0,5 A, mit Pi auf 3–4 A. Spannung 12,6 V.

Pegel eines GPIO ansehen: `pinctrl get 27` (zeigt `hi` oder `lo`).

| # | Test | Erwartung | ok? |
|---|---|---|---|
| 1 | **Optokoppler allein** (Pi am Heimnetzteil): Schalter „A7“ ein/aus, `pinctrl get 27` | ein → `lo`, aus → `hi` | ☐ |
| 2 | **Relaismodul allein:** IN offen / an GND / an 3,3 V (Pin 1) | offen und GND: abgefallen; 3,3 V: zieht hörbar an | ☐ |
| 3 | **Alles zusammen, Schalter ein:** K1 klickt, Pi startet. Stoppuhr: Zeit bis K2 klickt | ______ s notieren (wichtig für §5.6) | ☐ |
| 4 | Schalter für 2 s aus und wieder ein (simuliertes Anlassen im Betrieb) | Pi läuft weiter, kein Nachlauf oder Nachlauf wird abgebrochen | ☐ |
| 5 | Schalter aus | nach 3 s Nachlauf-Anzeige, nach weiteren 30 s Herunterfahren, dann klickt K2; Netzteil zeigt **0,00 A** | ☐ |
| 6 | Zeit vom Abschaltbefehl bis K2 abfällt | ______ s (mit Music Assistant/Docker länger) | ☐ |
| 7 | Spannung im Betrieb langsam auf 9 V, dann 6 V senken | Pi läuft weiter (Wandler mit weitem Eingang) bzw. steigt bei ca. 8,5 V aus (Mean Well); `vcgencmd get_throttled` = `0x0` | ☐ |
| 8 | Spannung 14,4 V, 30 Minuten Musik | nichts wird heiß; `vcgencmd measure_temp` notieren | ☐ |
| 9 | Schalter während des Herunterfahrens wieder ein | Pi bleibt aus, Netzteil zeigt weiter Strom (Grenzfall §5.6). Schalter aus → 0 A; wieder ein → Start | ☐ |
| 10 | `sudo reboot` bei Schalter ein | Neustart ohne Stromausfall | ☐ |
| 11 | Zehnmal ein/aus hintereinander | jedes Mal sauberer Start und 0,00 A am Ende | ☐ |

Verpolung **nicht** absichtlich testen, wenn der Wandler keinen Verpolschutz hat.

## Ergebnis prüfen

- [ ] Wandler nach dem Messwert aus 03 §2.1 gewählt.
- [ ] Drei Sicherungen eingeplant (S1 5 A, S3 1 A, S2 Verstärker), jede am Abgriff.
- [ ] Relaismodul zieht bei HIGH an und fällt bei offenem Eingang ab (Test 2).
- [ ] Am Labornetzteil: nach „Zündung aus“ fließen am Ende 0,00 A (Test 5 und 11).
- [ ] Zeit bis K2 hält ist bekannt (Test 3) und der Grenzfall „Anlassen beim Start“ verstanden.
- [ ] Sicherung S1 ist im Auto ohne Werkzeug erreichbar.
