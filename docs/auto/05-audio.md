# 05 – Audio: vom Pi bis zum Lautsprecher

**Was:** Line-Ausgang des WM8960, Takt-Test, Verstärkerwahl, Freigabeschaltung, Anschluss an die
Fahrzeuglautsprecher, Pegel einstellen.
**Warum:** Der HAT kann die Autolautsprecher nicht selbst treiben. Er liefert das Signal, ein
Verstärker die Leistung. Damit nichts knackt, schaltet der Pi den Verstärker erst frei, wenn der
Ton steht.

> Schaltungen in diesem Kapitel sind **Vorschläge aus Datenblattwerten**, nachgerechnet [R],
> nicht aufgebaut. Der Bericht audio-chain.md wurde nicht gegengeprüft.

---

## 1. Der Line-Ausgang des WM8960

*(audio-chain.md §2.1, §2.2 [B])*

- Benutzt wird die **3,5-mm-Kopfhörerbuchse** als Line-Ausgang: 1,0 Vrms bei Vollaussteuerung,
  Koppelkondensatoren 100 µF sind auf dem HAT.
- Der **Lautsprecherausgang** (Schraubklemmen/JST) bleibt frei: 1 W an 8 Ω, als Brücke
  geschaltet – nichts für 4-Ω-Autolautsprecher und nie an einen Verstärkereingang.
- Die Lautstärke regelt **nicht** der Codec, sondern der Klangprozessor (Main-Fader). Der Codec
  steht fest auf 0 dB.

Mixer-Stellung für den Line-Betrieb *(audio-chain.md §2.5; so setzt es auch
`scripts/mixer-setup.sh … line`)*:

| Regler | Wert | Warum |
|---|---|---|
| `Playback` | 255 | = 0 dB digital |
| `Headphone` | 121 | = 0 dB; **nie höher** (darüber verstärkt der Codec und verzerrt) |
| `Speaker` | 0 / stumm | Lautsprecherausgang unbenutzt |

Prüfen:

```bash
aplay -l                                   # Karte "wm8960soundcard" vorhanden?
amixer -c wm8960soundcard scontrols        # Reglernamen ansehen
amixer -c wm8960soundcard sget Headphone
sudo /opt/soundpi/scripts/mixer-setup.sh wm8960soundcard line   # bei Bedarf neu setzen
```

⚠ **Am Gerät prüfen:** Die Reglernamen sind auf echter Hardware noch nicht bestätigt
(offener Punkt in `CLAUDE.md`).

---

## 2. Takt-Test – vor allem anderen

**Worum es geht** *(audio-chain.md §2.4)*: Auf dem HAT sitzt laut Schaltplan ein
24-MHz-Oszillator, der Kernel-Treiber rechnet aber mit 12,288 MHz. Ob daraus hörbare Fehler
entstehen, ist **nicht geklärt** – es zeigt sich nur am Gerät. Ein 10-kHz-Sinus macht Taktfehler
hörbar.

```bash
sudo systemctl stop soundpi-camilladsp
/opt/soundpi/scripts/clock-test.sh        # spielt 1 kHz und 10 kHz je 6 s
sudo systemctl start soundpi-camilladsp
```

Von Hand geht es auch *(audio-chain.md §2.5)*:

```bash
speaker-test -D hw:wm8960soundcard -c 2 -r 48000 -F S16_LE -t sine -f 10000
```

Mit Kopfhörer an der Buchse hören (leise beginnen):

| Du hörst | Bedeutung | Weiter mit |
|---|---|---|
| einen einzelnen, sauberen, hohen Ton | Takt in Ordnung | §3 |
| zusätzliche tiefere Töne, Zwitschern, Rauhigkeit | Taktproblem | Plan B |

- [ ] Aufdruck des Oszillators notiert (24.000 oder 12.288): ________
- [ ] Ergebnis 10-kHz-Test: sauber / unsauber

### Plan B: USB-DAC

*(audio-chain.md §5)*

- Kleiner USB-DAC (z. B. Apple USB-C-Kopfhöreradapter, 48 kHz – passt; Richtwert 10–15 €).
  Die EU-Version liefert eventuell nur ca. 0,5 Vrms (unbelegt) → Pegel neu einstellen (§8).
- Der WM8960 bleibt aufgesteckt und liefert weiter die **Mikrofone**.
  Ein zweiter I2S-HAT geht nicht (gleiche Pins).
- Umstellen in `/etc/soundpi/config.toml`:

  ```toml
  [dsp]
  playback_device = "hw:<Kartenname>,0"   # Name aus `aplay -l`
  playback_format = "S16_LE"              # oder "S24_3_LE"; leer = CamillaDSP wählt selbst
  ```

  Danach `sudo systemctl restart soundpi-core soundpi-camilladsp` und in
  `journalctl -u soundpi-camilladsp -n 30` nach Fehlern sehen.

---

## 3. Verstärker wählen

Gebraucht werden für die 10-cm-Lautsprecher **2 × 15–25 W** *(audio-chain.md §3.1)*.

*(audio-chain.md §3.2, §3.3 – Datenblattwerte [B], Preise und Platinen-Eigenschaften dort als
Annahme/Suchtreffer)*

| | **A: TPA3116D2-Platine** | **B: TDA7850-/TDA7388-Platine** | **C: fertige Kompakt-Endstufe** | **D: vorhandenes Radio mit AUX** |
|---|---|---|---|---|
| Bauart | Class D, 2 Kanäle | Class AB, 4 Kanäle, Autoradio-IC | meist Class D, 4 Kanäle, Gehäuse | – |
| Richtwert | 8–15 € | 12–25 € | ca. 80–120 € (z. B. Pioneer GM-D1004 ca. 119 €), No-Name ab ca. 50 € | 0 € |
| Bordnetz-Festigkeit | **keine**: höchstens 30 V, kein Verpolschutz | Lastabwurf 50 V/50 ms, Verpolung, offene Masse – im IC | Sache des Herstellers | – |
| Ruhestrom (IC) | 20 mA | ca. 0,18 A | Herstellerangabe | – |
| Standby (IC) | < 50 µA | höchstens 10–20 µA | Herstellerangabe | – |
| Wärme | kaum | deutlich – **Kühlkörper Pflicht** | gering | – |
| Verstärkung | einstellbar, 20 dB empfohlen | fest 26 dB | Regler am Gerät | – |
| Einschalten vom Pi | SDZ/MUTE mit 3,3 V schaltbar – aber nur, wenn die Pins herausgeführt sind | ST-BY/MUTE brauchen ≥ 2,75 V bzw. ≥ 3,5 V → Transistorstufe | Remote-Eingang (+12 V) | nicht schaltbar |
| Risiken | Billigplatinen oft ohne zugängliche Pins und ohne ordentliche Ausgangsfilter; Funkstörungen möglich | Fälschungsrisiko bei China-Platinen [A]; Platz für Kühlkörper | Preis, Platz | Das Werksradio „Tuner List“ hat laut Bericht **keinen** AUX-Eingang (nur „Update List“, *kangoo-radio.md §2.4*) |

Reihenfolge der Empfehlung laut Bericht *(audio-chain.md §3.4)*:

1. **B (TDA7850-Platine)**, wenn Platz für den Kühlkörper da ist – elektrisch am besten fürs
   Bordnetz.
2. **A (TPA3116D2)**, wenn es klein und kühl sein muss – nur mit Sicherung, Verpolschutz und
   Überspannungsbegrenzung und nur mit herausgeführtem SDZ- oder MUTE-Pin.
3. **C (fertige Endstufe)**, wenn du nichts löten willst.

**Vorsicht bei A [R]:** Die in 04 §3.3 genannte 24-V-TVS begrenzt laut Bericht erst bei knapp
40 V. Das liegt **über** den 30 V, die der TPA3116D2 höchstens verträgt. Ein ausreichender
Schutz dieser Platine ist damit **nicht nachgewiesen** – im schlimmsten Fall stirbt die Platine
(die Sicherung schützt weiterhin die Leitung). Auch deshalb steht B vorn.

---

## 4. Verstärker freigeben (GPIO 25)

Grundsätze *(audio-chain.md §4.1, §4.2)*:

- Solange der Pi startet oder herunterfährt, muss der Verstärker **aus** sein – sonst knackt es.
- Reihenfolge ein: Ton bereit → `amp_on_delay` (1 s) warten → freigeben.
  Reihenfolge aus: Freigabe weg → kurz warten → herunterfahren. Das erledigt soundpi-car.
- Remote/Freigabe **nicht** einfach an Zündungsplus legen.
- Nie eine 12-V-Leitung (auch keinen 12-V-Pull-up) an einen GPIO.

Konfiguration: `amp_pin = 25`, `amp_active_low = false` → **HIGH = Verstärker an**.
GPIO 25 liegt auf Pin 22. Ein Optokoppler trennt Pi und 12-V-Seite; ist der Pi aus oder der
Pin hochohmig, leuchtet die LED nicht und der Verstärker ist sicher aus.

Damit das auch **während des Bootens** gilt: Der Pin ist bis zum Start von soundpi-car ein
hochohmiger Eingang. Ein **Pull-down 10 kΩ vom GPIO 25 nach GND** hält die Optokoppler-LED in
dieser Zeit sicher aus (bei `amp_active_low = true` entsprechend ein Pull-up nach 3,3 V).
Kann der Dienst den Pin nicht öffnen (lgpio fehlt, falscher `gpio_chip`), meldet er das im
Journal und läuft ohne Verstärker-Freigabe weiter – der Verstärker bleibt dann aus.

### 4.1 Variante für Remote-Eingang (Endstufe C) und Platinen mit „REM“/„ST-BY“-Eingang (B)

Eigener Vorschlag auf Basis von *audio-chain.md §4.4* (dort: „NPN → PNP-High-Side“), hier mit
Optokoppler statt NPN **[R, ungetestet]**:

```
 PI-SEITE                      │   12-V-SEITE
                               │
 GPIO 25 ──[R7 470 Ω]──(1)▼    │      +12 V Verstärker (hinter S2)
 (Pin 22)             LED      │        │              │
                      PC817    │     [R4 10 kΩ]        │ E
 Pi-GND ──────────────(2)      │        │              │
 (Pin 20)                      │        ├───── B ──  PNP  T1 (BC327 oder BC557)
 GPIO 25 ──[R8 100 kΩ]── GND   │        │              │ C
 (Pull-down, empfohlen)        │     [R5 10 kΩ]        ├──────────► REM-Eingang
                               │        │              │
                               │   (4) Kollektor    [R6 10 kΩ]
                               │   (3) Emitter         │
                               │        │              │
                               │  Fahrzeugmasse ───────┴──────────
```

Rechnung **[R]**:

- LED-Strom: (3,3 V − 1,2 V) / 470 Ω ≈ 4,5 mA – unter den 16 mA, die ein GPIO höchstens
  liefern soll [A].
- Basisstrom von T1: (12 V − 0,7 V − 0,2 V) / 10 kΩ ≈ 1,1 mA. Der Optokoppler muss also
  1,1 mA schalten; bei 4,5 mA LED-Strom genügt ein Übertragungsverhältnis von 25 %
  (Datenblatt: mindestens 50 % bei 5 mA [B]).
- Mit 1 mA Basisstrom schaltet T1 sicher einige zehn mA. Der Remote-Strom fertiger Endstufen
  liegt laut Bericht „im mA-Bereich“ [A] → ⚠ **am Gerät messen** (Multimeter in die
  Remote-Leitung).
- Pi aus → Optokoppler sperrt → R4 hält T1 zu → R6 zieht REM auf 0 V.

Für Platinen mit TDA7850/TDA7388 ohne fertigen REM-Eingang gehen von diesem geschalteten
12-V-Punkt Widerstand-Kondensator-Glieder an ST-BY und MUTE. Die Werte gibt das Datenblatt des
ICs vor (für den TDA7388 laut Bericht: MUTE-Vorwiderstand höchstens 70 kΩ mit ca. 1 µF;
ST-BY-Flanke langsamer als 2,5 V/ms) – am eigenen Board nachsehen, was schon bestückt ist.

### 4.2 Variante TPA3116D2 (SDZ-Pin)

*(audio-chain.md §4.4 [dort als Rechnung/Annahme])*

```
 GPIO 25 ──[470 Ω]──(1)▼ PC817 (2)── Pi-GND

 +12 V geschaltet ── (4) Kollektor
                     (3) Emitter ──[100 kΩ]──┬──► SDZ der Platine
                                             │
                                          [220 kΩ]
                                             │
                                           Masse
```

- Pegel an SDZ: 12 V × 220/320 = 8,3 V; bei 9 V Bordspannung 6,2 V (Schwelle: 2 V).
- Den Pull-up der Platine von SDZ nach 12 V **entfernen** – sonst wäre der Verstärker immer an.
- Geht nur, wenn SDZ zugänglich ist. Sonst andere Platine.

### 4.3 Test (auf dem Tisch)

- [ ] Pi aus: Spannung am REM/SDZ-Punkt = 0 V.
- [ ] Pi startet: bleibt 0 V, bis Ton bereit ist.
- [ ] Danach ca. 12 V an REM (bzw. > 2 V an SDZ).
- [ ] `/opt/soundpi/scripts/status.sh` zeigt „Verstärker: an“.
- [ ] Beim Herunterfahren fällt die Spannung **vor** dem Abschalten des Pi auf 0 V – kein Knacken.

Antwortet soundpi-core 20 s lang nicht, schaltet soundpi-car den Verstärker bei eingeschalteter
Zündung trotzdem frei (Notbetrieb, laut Quelltext `soundpi/car/daemon.py`).

---

## 5. Stromversorgung des Verstärkers

Der Verstärker läuft **nicht** über die Relais K1/K2 (04 §5.2), sondern bekommt eigenes Plus mit
eigener Sicherung S2.

| | Variante 1: vom Radio-Dauerplus (A4) | Variante 2: eigene Leitung von der Batterie |
|---|---|---|
| Für | kleine Verstärker bis etwa 2 × 15–20 W *(kangoo-radio.md §7)* | alles darüber, 4-Kanal-Betrieb, fertige Endstufen |
| Leitung | 1,5 mm², kurz | 2,5 mm² |
| Sicherung S2 | 5 A am Abgriff | höchstens ca. 30 cm vom Pluspol; Wert nach Herstellerangabe, für 2,5 mm² höchstens 20 A [A] |
| Masse | A8 – gleicher Punkt wie der Wandler | blanker Karosseriebolzen; **Wandler-Minus dann an denselben Bolzen** |
| Haken | F2 (10 A) wird mit dem Pi-Zweig und anderen Verbrauchern geteilt. Löst F2 aus → Variante 2, **nicht** größer absichern. | Durchführung durch die Spritzwand ist **nicht recherchiert** – vorhandene Gummitülle suchen oder Werkstatt fragen. ⚠ |

Abschätzung des Strombedarfs **[R]** (Sinus-Vollaussteuerung; Musik liegt im Mittel weit darunter):

- TPA3116D2, 2 × 14 W an 12 V, Wirkungsgrad ca. 90 %: 28 W / 0,9 ≈ 31 W → ca. 2,6 A → S2 5 A.
- TDA7850, zwei Kanäle je 23 W an 14,4 V, Wirkungsgrad Class AB *angenommen* 60 %:
  46 W / 0,6 ≈ 77 W → ca. 5,3 A, dazu 0,18 A Ruhestrom → S2 10 A, eigene Leitung empfohlen.

**Standby-Strom:** Die IC-Werte (Tabelle §3) sind winzig, aber eine Platine hat oft LEDs und
Spannungsregler. ⚠ **Am Gerät messen:** Multimeter in die Plusleitung, Freigabe aus.

- Unter 1 mA → Verstärker darf dauerhaft an seinem Plus bleiben.
- Darüber → zusätzliches Relais K3 [A, eigener Vorschlag]: Spule zwischen dem Punkt hinter
  K1/K2 (vor dem Wandler) und Masse, Freilaufdiode wie bei K1; der Schließer sitzt in der
  Plusleitung des Verstärkers hinter S2. Dann ist der Verstärker stromlos, sobald der Pi aus ist.
  Am Tisch auf Knacken prüfen.

---

## 6. Anschluss an die Fahrzeuglautsprecher (ISO B)

*(kangoo-radio.md §2.3 [B Norm]; kangoo-speakers.md §2)*

```
 Verstärker L+ ──► B5        Verstärker R+ ──► B3
 Verstärker L− ──► B6        Verstärker R− ──► B4
                 (vorn links)                (vorn rechts)
```

- Über einen ISO-Zwischenstecker: Buchse zum Fahrzeug, Leitungen zum Verstärker. Kein Schnitt
  im Kabelbaum.
- **Brückenverstärker** (alle hier genannten): Kein Lautsprecherpol darf an Fahrzeugmasse
  liegen, Minuspole nie zusammenlegen *(audio-chain.md §9)*. Deshalb die Prüfung in 03 §4.
- Die Belegung an **deinem** Stecker vorher mit der 1,5-V-Probe bestätigen (03 §4).
- Nicht zwei 4-Ω-Lautsprecher parallel an einen Kanal, wenn der Verstärker dafür nicht
  freigegeben ist *(kangoo-speakers.md §3.3)*.
- Die hinteren Kammern (B1/B2, B7/B8) bleiben frei. Hintere Lautsprecher lohnen laut Bericht
  nicht.

---

## 7. Die Lautsprecher

*(kangoo-speakers.md – gegengeprüft; Angaben aus Foren [F], teils ein einzelner Nutzer)*

- Ab Werk: **10-cm-Rundlautsprecher oben im Armaturenbrett**, links und rechts. Keine
  Türlautsprecher. Kein Platz für 13 oder 16,5 cm ohne Umbau.
- Die Lautsprecher strahlen nach oben gegen die Scheibe; hinter ihnen ist das Armaturenbrett
  offen. Folge: dünner Grundton.

### 7.1 Hohlraum abdichten (Stufe 2, unter 20 €)

- [ ] Abdeckung abclipsen, vier Schrauben lösen, Lautsprecher herausnehmen.
- [ ] Spalten rund um den Lautsprecherkorb mit **Moosgummi** schließen, damit Schall von der
      Rückseite nicht nach vorn kommt.
- [ ] Wenn möglich den Raum dahinter mit einer steifen Platte begrenzen und locker mit
      Dämmwolle füllen.
- [ ] **Hitzefestes** Material verwenden – unter der Scheibe wird es sehr heiß. Kein billiges
      Bitumen/Butyl (das ist eine Folgerung des Berichts, kein Messwert).
- [ ] Nichts in Richtung Beifahrer-Airbag verbauen oder verkleben.

Wirkung laut Bericht: besserer Grundton – berichtet von einem einzelnen Forennutzer, ohne
Messung. Vorher/nachher selbst messen (09).

### 7.2 Neue Lautsprecher?

Erst einmessen, dann entscheiden. Wenn ja:

- [ ] Freie Tiefe und Magnetbreite gemessen (03 §5). Richtwert ≈ 45 mm, keine harte Grenze.
- [ ] Ausschnitt ca. 92–94 mm.
- [ ] Anschluss über Flachstecker (2,8 mm und breiter) – Adapter crimpen, Originalstecker
      nicht abschneiden.
- [ ] **Resonanzfrequenz (Fs)** aus dem Datenblatt notieren: Der Hochpass darf nie darunter
      liegen (09 §3). Beispiel Audison APX 4: Fs 125 Hz.

Kandidaten und Richtpreise stehen in 02 §4.

---

## 8. Pegel einstellen

**Ziel:** Bei 100 % Lautstärke soll der Verstärker gerade **nicht** übersteuern („clippen“).
Übersteuerung klingt hart und kann Hochtöner zerstören.

Der DAC liefert 1,0 Vrms. Die Verstärker brauchen weniger *(audio-chain.md §3.2 [B];
Umrechnung in dB [R])*:

| Verstärker | Volle Leistung bei Eingang | DAC liegt darüber um | Startwert für `max_db` |
|---|---|---|---|
| TDA7850 (26 dB fest), 14,4 V | 0,48 Vrms (23 W an 4 Ω) | 6,4 dB | **−8** (deckt auch 12 V ab) |
| TPA3116D2 bei 20 dB, 12 V | 0,75 Vrms (14 W an 4 Ω) | 2,5 dB | **−3** |
| TPA3116D2 bei 26 dB, 12 V | ca. 0,38 Vrms [R] | 8,5 dB | **−9** |
| Endstufe mit Regler | – | – | 0, Regler am Gerät (siehe unten) |

Einstellen in `/etc/soundpi/config.toml`:

```toml
[dsp]
max_db = -8.0     # 100 % Lautstärke entsprechen dann -8 dB am Main-Fader
```

Dann `sudo systemctl restart soundpi-core`.

### 8.1 Nachmessen mit dem Multimeter

Die Verstärkung messen, nicht schätzen:

1. Klangseite `/sound` → Testsignal **Sinus**, einige hundert Hz (viele Multimeter messen
   Wechselspannung nur bis etwa 400 Hz genau [A]). Leise beginnen.
2. Wechselspannung am **Verstärkereingang** messen (Spitze gegen Schirm des Kabels): U_ein.
3. Wechselspannung am **Verstärkerausgang** messen, **zwischen + und −** eines Kanals
   (nie gegen Masse): U_aus.
4. Verstärkung G = U_aus / U_ein.
5. Erlaubter Ausgang: U_max = √(P × R), z. B. √(23 W × 4 Ω) ≈ 9,6 V; bei 12 V Bordspannung
   ohne laufenden Motor weniger (ca. 7,9 V beim TDA7850 [R]).
6. Erlaubter Eingang: U_max / G. Daraus `max_db` = 20 × log10(U_max / G / 1,0 V).

### 8.2 Endstufe mit Pegelregler

1. Regler („Gain“) auf Minimum.
2. Soundpi auf ca. 80 % Lautstärke, Musik mit viel Dynamik.
3. Regler langsam aufdrehen, bis es so laut ist, wie du es je brauchst – oder bis es hörbar
   verzerrt; dann ein Stück zurück.

### 8.3 Was die Software zusätzlich tut

- **Headroom „auto“:** Hebst du im Equalizer an, senkt der Klangprozessor den Gesamtpegel
  entsprechend ab, damit digital nichts übersteuert.
- **Begrenzer** (Standard: an, −1 dB) fängt Spitzen ab.
- Die Klangseite zeigt eine **Übersteuerungs-Anzeige** (zurücksetzbar). Leuchtet sie im
  Alltag, ist etwas zu hoch angehoben (09 §9).

---

## 9. Störgeräusche – kurzer Test

- [ ] Motor aus, Lautstärke 0, Ohr an den Lautsprecher: nur ganz leises Rauschen.
- [ ] Motor an, Drehzahl ändern: kein Pfeifen, das mit der Drehzahl mitgeht.
- [ ] Ein- und Ausschalten: kein Knacken.

Wenn doch: [10 – Fehlersuche](10-fehlersuche.md).

## Ergebnis prüfen

- [ ] Takt-Test sauber – oder Plan B (USB-DAC) eingerichtet.
- [ ] Mixer: Headphone 121, Playback 255, Speaker stumm.
- [ ] Verstärker gewählt; bei TPA3116D2 das Restrisiko (30 V) verstanden.
- [ ] Freigabeschaltung am Tisch getestet: Pi aus = 0 V am Freigabe-Eingang.
- [ ] S2 sitzt am Abgriff; Standby-Strom der Verstärkerplatine gemessen.
- [ ] Lautsprecher polrichtig an B3/B4 und B5/B6, kein Pol an Masse.
- [ ] `max_db` gesetzt bzw. Pegelregler eingestellt; bei 100 % verzerrt nichts.
