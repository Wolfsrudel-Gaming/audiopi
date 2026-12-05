# Soundpi Auto – Bau- und Einbauanleitung (Renault Kangoo I, Bj. 2005)

**Was:** Aus dem vorhandenen Soundpi (Raspberry Pi 4 + WM8960-HAT + 7"-Touch-Display) wird ein
Autoradio mit Klangprozessor: Streaming, Bluetooth, Internetradio, USB-Musik, Equalizer,
Loudness, Hochpass, Laufzeitkorrektur.

**Warum so:** Fast alles Nötige liegt schon in der Schublade. Neu gekauft werden nur ein
Verstärker, ein 12-V→5-V-Wandler und Kleinteile. Den Klang macht die Software (CamillaDSP),
nicht teure Hardware.

**Für wen:** Für dich als Besitzer – technisch interessiert, mit Multimeter und Lötkolben,
aber kein Kfz-Elektriker. Fachbegriffe werden beim ersten Auftreten erklärt.

> Diese Anleitung ist **nicht am Fahrzeug erprobt**. Sie fasst neun Recherche-Berichte zusammen
> und rechnet die sicherheitsrelevanten Schaltungen nach. Was am Auto oder am Gerät erst
> gemessen werden muss, ist deutlich markiert. Baue nichts ein, was du nicht vorher auf dem
> Tisch getestet hast.

---

## Zuerst lesen: Das Radio bleibt – zwei Wege

Seit der Erweiterung zur Plattform (Dezember 2026) ist der Plan nicht mehr, das Werksradio zu
ersetzen. Im Kangoo sitzt ein **Renkforce RF-ARA-300** mit AUX-Eingang vorn und einem
Cinch-Line-Ausgang hinten. Deshalb gibt es jetzt zwei Wege:

| Weg | Was | Aufwand | Wo beschrieben |
|---|---|---|---|
| **A – Soundpi/Koffer am AUX des Radios** | Pi (oder Sound-Koffer) spielt über AUX, das Radio verstärkt wie bisher; Massetrennfilter gegen Brummen; Pegel einmal einstellen. Kein Eingriff ins Fahrzeug außer 12-V-Versorgung. | 1 Nachmittag, ca. 15–40 € | [Koffer, Abschnitt 3](../koffer/README.md#3-im-auto-am-renkforce-rf-ara-300), [Hardware, Abschnitt 7](../hardware/README.md#7-mehr-als-zwei-lautsprecher-im-auto-kangoo) |
| **B – eigener Verstärker, Radio als Quelle/Bedienteil** | Pi mit Klangprozessor steuert einen 4-Kanal-Class-D-Verstärker, mehr als zwei Lautsprecher, Einmessen; das Radio liefert bei Bedarf Tuner/FM über seinen Line-Ausgang. Zündung, Nachlauf, Selbsthaltung, Lenkradtasten aus **dieser** Anleitung. | mehrere Wochenenden, 80–150 € | Kapitel 01–12 hier |

Empfehlung: **mit Weg A anfangen.** Alles, was dort entsteht (Pi-Profil `car` oder `case`,
Klangprofile, Einmess-Ergebnisse, Favoriten), wird in Weg B weiterverwendet. Die Kapitel 04
(Stromversorgung, Zündung, Selbsthaltung) und 06 (Lenkrad) sind für Weg A **optional**: Ohne
Zündungs-Pin (`[car] ignition_pin = -1`) läuft der Pi einfach, solange er Strom hat – dann muss
der Strom aber mit der Zündung geschaltet werden (Zigarettenanzünder-Dose oder ISO A7 über
einen 5-A-Wandler), sonst leert er die Batterie.

Nicht geklärt am RF-ARA-300 (am Gerät prüfen, Handbuch): Steckertyp und Pegel des AUX-Eingangs
(3,5 mm Klinke üblich), ob der AUX-Eingang „Loudness“/EQ des Radios durchläuft (für Weg A dann
Radio-EQ auf flach und die Klangarbeit im Soundpi), und ob der Cinch-Ausgang hinten bei AUX
das AUX-Signal ausgibt (nur für Weg B mit Radio als Quelle relevant).

---

## Die fünf wichtigsten Sicherheitsregeln

1. **Batterie abklemmen**, bevor du an der Fahrzeugelektrik arbeitest (Minuspol). Bei Arbeiten
   nahe Lenksäule, Armaturenbrett rechts oder unter den Sitzen danach einige Minuten warten;
   die genaue Wartezeit steht im Renault-Handbuch deines Fahrzeugs.
   *(steering-remote.md §7, dort als Allgemeinwissen markiert)*
2. **Jede Plusleitung nahe am Abgriff absichern.** Die Sicherung schützt die *Leitung*, nicht
   das Gerät. Bei einer Leitung direkt von der Batterie sitzt sie höchstens ca. 30 cm vom
   Pluspol. Nie eine Werkssicherung gegen eine größere tauschen.
   *(car-power.md §2.4, Faustregeln ohne Normzitat; kangoo-radio.md §5)*
3. **Nichts an Airbag, Gurtstraffer, ABS.** Gelbe Stecker und ihre Leitungen nicht messen,
   nicht öffnen, nicht quetschen. Kein Signal an ABS-Leitungen abgreifen. Nichts im Bereich
   des Beifahrer-Airbags montieren. Muss ein Sitz heraus, ist das Werkstattarbeit.
   *(kangoo-speakers.md, Gegenprüfung Nr. 18 und Punkt 7; kangoo-radio.md §2.5)*
4. **Erst am Labornetzteil testen, dann ins Auto.** Ein Labornetzteil mit Strombegrenzung
   verzeiht Verdrahtungsfehler. Die Autobatterie liefert im Kurzschluss mehrere hundert Ampere
   (Allgemeinwissen [A]; Testablauf in 04 §9).
5. **Bedienung während der Fahrt:** nur kurzer Blick und ein Tipp auf eine große Taste, oder
   Sprache. Alles andere (Suchen, Equalizer, Einmessen) nur im Stand bei ausgeschaltetem Motor.
   Die Fahr-Ansicht mit Fahrsperre hilft dabei, die Verantwortung bleibt bei dir.
   *(car-hmi-legal.md §2.1, § 23 Abs. 1a/1b StVO – keine Rechtsberatung)*

---

## Reihenfolge der Kapitel

| Nr. | Kapitel | Wann lesen |
|---|---|---|
| 01 | [Konzept](01-konzept.md) | zuerst – Zielbild, Stufenplan, was bewusst fehlt |
| 02 | [Teileliste](02-teileliste.md) | vor dem Einkauf |
| 03 | [Fahrzeug prüfen](03-fahrzeug-pruefen.md) | **vor dem Einkauf** – Messlisten zum Ausfüllen |
| 04 | [Stromversorgung](04-stromversorgung.md) | Wandler, Sicherungen, Zündung, Selbsthaltung |
| 05 | [Audio](05-audio.md) | Line-Ausgang, Verstärker, Lautsprecher |
| 06 | [Lenkradfernbedienung](06-lenkradfernbedienung.md) | optional, Stufe 3 |
| 07 | [Einbau](07-einbau.md) | Display-Ort, Befestigung, Kabel |
| 08 | [Inbetriebnahme](08-inbetriebnahme.md) | Schritt für Schritt vom Tisch bis zur ersten Fahrt |
| 09 | [Klang einstellen](09-klang-einstellen.md) | wenn alles spielt |
| 10 | [Fehlersuche](10-fehlersuche.md) | bei Problemen |
| 11 | [Recht und Sicherheit](11-recht-und-sicherheit.md) | vor dem Einbau des Displays |
| 12 | [Ausbaustufen](12-ausbaustufen.md) | später |
| 13 | [actel SAT 1 hinten](13-actel-sat1-hinten.md) | die zwei vorhandenen Satellitenboxen als hintere Lautsprecher – geht schon mit dem Werksradio (Weg A) |

Empfohlener Ablauf: 01 → 03 (messen!) → 02 (kaufen) → 04/05 auf dem Tisch → 08 Stufe 0 →
07 → 08 Stufe 1 → 09.

---

## Wie sicher sind die Angaben? (Legende)

Die Recherche-Berichte kennzeichnen jede Aussage. Diese Anleitung übernimmt das:

| Zeichen | Bedeutung |
|---|---|
| **[B]** | belegt: laut Bericht in einer Primärquelle gelesen (Datenblatt, Hersteller-Doku, Gesetz) |
| **[F]** | Forum, Händlerangabe oder Einzelfall – plausibel, aber nicht unabhängig bestätigt |
| **[A]** | Annahme oder Allgemeinwissen – **nicht belegt** |
| **[R]** | Rechnung – in dieser Anleitung aus belegten Werten nachgerechnet, Rechenweg steht dabei |
| **⚠ Am Fahrzeug messen** | fahrzeugspezifisch und ungeklärt – erst messen, dann entscheiden |
| **⚠ Am Gerät messen** | hängt an deiner Hardware – auf dem Tisch prüfen |

In Klammern steht jeweils der Bericht (z. B. *car-power.md §4.1*) und, wo es darauf ankommt,
die Quelle laut Bericht. Preise sind immer **Richtwerte laut Recherche** (Stand Dezember 2026),
nicht geprüfte Angebote.

Nur ein Bericht (kangoo-speakers.md) wurde von einem zweiten Rechercheur gegengeprüft; dessen
Korrekturen sind hier eingearbeitet. Die anderen acht Berichte sind **nicht gegengeprüft**.
Sicherungen, Querschnitte und die Relais-/Optokoppler-Schaltungen wurden deshalb für diese
Anleitung noch einmal nachgerechnet – aufgebaut und gemessen hat sie noch niemand.

### Stand der Gewissheit im Überblick

| Thema | Belegt | Offen – am Auto oder Gerät zu klären |
|---|---|---|
| Radioschacht | 1-DIN, ISO-Stecker A (Strom) und B (Lautsprecher), kein Fahrzeug-CAN am Radio [B/F] | Tiefe des Schachts, was über/unter der Öffnung liegt |
| ISO A | A4 Dauerplus, A7 geschaltetes Zubehör-Plus, A8 Masse, A6 Licht – an einem Kangoo gemessen [F] | Belegung und Aderfarben an **deinem** Stecker; Verhalten von A7 beim Anlassen |
| Sicherungen | F2 10 A (Dauerplus, geteilt), F25 15 A (Zubehör-Plus, geteilt) in allen gefundenen Varianten [B/F] | Legende im eigenen Sicherungsdeckel; Leitungsquerschnitte |
| Lautsprecher | vorn 10 cm im Armaturenbrett, keine Türlautsprecher – gegengeprüft [F, mehrfach] | Impedanz, Zustand, freie Einbautiefe, hintere Leitungen |
| Werksradio/Display | 2005 wahrscheinlich „Tuner List“ mit separatem Display [F] | Tuner List oder Update List? Zwei 15-polige oder ein 24-poliger Displaystecker? |
| Lenkradfernbedienung | passives 3×3-Schalterfeld, 6 Adern, ≈ 0 Ω [B Prinzip, F Bauform] | Wo liegen die 6 Adern, welche ist welche |
| Pi 4 | Halt-Verbrauch > 1 W, 0–50 °C empfohlen, drosselt ab 80 °C [B] | Strom, Temperatur und Startzeit im eigenen Aufbau |
| WM8960 als Line-Quelle | 1,0 Vrms, 99 dB(A), 100-µF-Koppelkondensatoren [B] | **Takt-Test** (24-MHz-Quarz gegen 12,288 MHz im Treiber) – siehe 05 |
| Schaltungen in Kapitel 04–06 | Bauteilwerte aus Datenblättern [B], Rechnung [R] | Aufbau und Funktion – noch nie gebaut |
| Software | pytest ohne Pi; CamillaDSP nur gegen Quelltext geprüft | Alles auf echter Hardware |

---

## Werkzeug

- [ ] Multimeter (Gleichspannung, Durchgang, Widerstand; schön: Min/Max-Speicher, Hz)
- [ ] Labornetzteil 0–15 V mit Strombegrenzung (mind. 3 A) – leihen genügt
- [ ] Lötkolben, Schrumpfschlauch, Crimpzange für Kfz-Flachstecker und Aderendhülsen
- [ ] 1,5-V-Batterie (AA) mit zwei Drähten – zum Lautsprecher-Test
- [ ] Maßband, Messschieber
- [ ] Radio-Ausziehbügel (VDO-Bügel) oder vier Nägel 3 mm × 6–8 cm *(kangoo-radio.md §4 [F])*
- [ ] Torx T20, Kreuzschlitz
- [ ] USB-Strommessadapter (schön, für die Stromaufnahme von Pi und Display)
- [ ] Laptop für die Einrichtung (SSH) und später für Room EQ Wizard

## Projektregeln, die auch hier gelten

- Vor Änderungen an `/boot/firmware/config.txt` fragt der Installer nach und legt ein Backup
  `<datei>.bak` an.
- Nach jedem Schritt testen – die Checklisten in den Kapiteln sind dafür da.
- Fortschritt im Abschnitt „Stand“ der `CLAUDE.md` nachtragen.

## Ergebnis prüfen

- [ ] Du kennst die fünf Sicherheitsregeln und weißt, wo die Batterie abgeklemmt wird.
- [ ] Du weißt, was die Zeichen [B], [F], [A], [R] und ⚠ bedeuten.
- [ ] Kapitel 03 ist als Nächstes dran – **vor** dem Einkauf.
