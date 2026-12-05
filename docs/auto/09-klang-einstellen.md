# 09 – Klang einstellen

**Was:** Messen und Abstimmen in fester Reihenfolge: Polarität, Pegel, Hochpass, Laufzeit,
Fahrzeugkorrektur, Zielkurve, Geschmack, Loudness.
**Warum:** Im Auto sitzt du außermittig vor zwei kleinen Lautsprechern, die gegen die Scheibe
strahlen. Der Klangprozessor kann davon viel ausgleichen – aber nur in der richtigen
Reihenfolge und ohne die Lautsprecher zu überfordern.

Alles hier geschieht auf der Klangseite `/sound` – **im Stand, Motor aus**. Während der Fahrt
ist die Seite gesperrt.

*(Grundlage: kangoo-speakers.md §4, mit den Korrekturen der Gegenprüfung. Zahlen sind
Startwerte, keine Messwerte aus dem Kangoo.)*

---

## 0. Vorbereitung

- [ ] Motor aus, Fenster zu, Lüftung aus.
- [ ] Preset **„Neutral“**, Equalizer flach, **Loudness aus**.
- [ ] Balance mittig, Laufzeit 0 ms.
- [ ] Feste, mittlere Lautstärke – während einer Messung nicht verstellen.
- [ ] Pegelgrenze aus 05 §8 ist gesetzt.

Testsignale der Klangseite: Rosa Rauschen (beide / links / rechts), Sinus (Frequenz wählbar),
Sweep (20 Hz–20 kHz), Polaritätstest. Sie laufen durch den ganzen Klangprozessor und stoppen
nach 5 Minuten von selbst. Pegel: Standard −20 dB, höchstens −6 dB.

---

## 1. Polarität

Sind die beiden Lautsprecher gegeneinander verpolt, fehlt der Grundton und Stimmen „kleben“
an den Seiten.

1. Testsignal **Polaritätstest** starten. Es spielt kurze Impulse und einen 200-Hz-Ton:
   erst **links**, dann **rechts**, dann **beide zusammen**.
   - Beide zusammen klingen **voller und lauter** als jede Seite allein → Polarität stimmt.
   - Beide zusammen klingen **dünner oder leiser** → ein Lautsprecher ist verpolt.
   (Die Impulse sind für ein Polaritäts-Prüfgerät gedacht, falls du eines hast.)
2. Gegenprobe: eine Mono-Sprachaufnahme (Nachrichten im Radio). Die Stimme soll als **eine**
   Quelle zwischen den Lautsprechern stehen – vor der Laufzeitkorrektur noch zur nahen Seite
   verschoben, aber klar ortbar.
3. Klingt es diffus und dünn: an **einem** Lautsprecher Plus und Minus tauschen
   (am Verstärkerausgang, nicht im Fahrzeugkabelbaum).

- [ ] Polarität stimmt.

---

## 2. Pegel links/rechts

- Rosa Rauschen links, dann rechts. Vom Fahrersitz klingt die nahe (linke) Seite lauter –
  das ist normal.
- Größere Unterschiede in der Lautstärke (z. B. ein gealterter Lautsprecher) mit der
  Kanal-Absenkung (`gain_db`, 0 bis −12 dB) ausgleichen. Es wird nur **abgesenkt**, nie
  angehoben.
- Die Feinabstimmung der Mitte macht später die Laufzeit (§4), nicht die Balance.

- [ ] Pegel grob angeglichen.

---

## 3. Hochpass – der wichtigste Schutz

Ein **Hochpass** lässt nur Töne oberhalb einer Grenzfrequenz durch. Ein 10-cm-Lautsprecher
kann keinen Tiefbass; bekommt er ihn trotzdem, verzerrt er und geht kaputt.

*(kangoo-speakers.md §4.2)*

| Regel | Wert |
|---|---|
| Flankensteilheit | 24 dB/Oktave (Linkwitz-Riley, in Soundpi „Ordnung 4“) |
| Grenzfrequenz | an oder leicht **über** der Resonanzfrequenz (Fs) des Lautsprechers – **nie darunter** |
| Startwert ohne Subwoofer | 100–125 Hz (Soundpi-Standard: 110 Hz) |
| Startwert mit Subwoofer | 120–150 Hz |
| Beispiel | Audison APX 4: Fs 125 Hz → Hochpass mindestens 125 Hz |

Für die Originallautsprecher ist Fs **unbekannt**. Vorgehen:

1. Hochpass **einschalten** (Standard: aus!), 110 Hz, Ordnung 4.
2. Basslastige Musik, Lautstärke langsam erhöhen.
3. Schnarrt oder „ploppt“ es, bevor es dir laut genug ist: Grenzfrequenz in 10-Hz-Schritten
   erhöhen.
4. **Nicht** direkt oberhalb der Grenzfrequenz per Equalizer anheben.

- [ ] Hochpass aktiv, Frequenz: ______ Hz.

---

## 4. Laufzeit (mit dem Maßband)

Der linke Lautsprecher ist dir näher – sein Schall kommt früher an. Eine kleine Verzögerung
des näheren Lautsprechers rückt die Bühne in die Mitte.

*(kangoo-speakers.md §4.4)*

1. Abstand von der **Mitte jeder Membran** bis zu deiner Kopfposition messen (Punkt zwischen
   den Ohren, normale Sitzhaltung).
2. Der **weiter entfernte** Lautsprecher bekommt 0 ms.
3. Der nähere: Verzögerung = Wegdifferenz / 343 m/s. Faustwert: **1 cm = 0,029 ms**,
   34,3 cm = 1 ms.

| | Abstand | Verzögerung |
|---|---|---|
| links | ______ cm | ______ ms |
| rechts | ______ cm | 0 ms (wenn weiter entfernt) |

Rechenbeispiel mit **angenommenen** Abständen (nicht gemessen): links 0,85 m, rechts 1,35 m →
Differenz 0,50 m → 0,50 / 343 = 1,46 ms auf dem linken Kanal.

- Nach Gehör **nicht** nachregeln – das Maßband ist genauer.
- Die Einstellung gilt nur für **einen** Sitzplatz. Presets speichern die Laufzeit **nicht**
  (sie gehört zum Fahrzeug). Soll es für den Beifahrer ebenso gut klingen, stellst du die
  Laufzeit von Hand auf 0.
- Kontrolle: Mono-Stimme steht jetzt ungefähr mittig vor dir.

- [ ] Laufzeit eingetragen; Stimme mittig.

---

## 5. Fahrzeugkorrektur

Bis zu 12 parametrische Filter gleichen aus, was Lautsprecher und Innenraum verbiegen. Sie
sind getrennt vom 10-Band-Equalizer (der bleibt für den Geschmack).

### Weg A – mit Messmikrofon und Room EQ Wizard (empfohlen)

Du brauchst: Laptop mit REW (für den Pi gibt es keine Version), Messmikrofon (02 §3).
Soundpi spielt das Rauschen, der Laptop misst nur.

*(kangoo-speakers.md §4.5, §4.6, Gegenprüfung)*

**Einstellungen in REW** (Echtzeit-Analysator, „RTA“):

- Fenster: **Hann** (nicht „Rectangular“ – das gilt nur, wenn REW selbst das Signal erzeugt).
- Lange Mittelung („forever“), feine Auflösung (z. B. 1/48 Oktave, FFT-Länge 128k);
  geglättet wird hinterher.
- UMIK-1: Spitze **nach oben**, dazu die **90°-Kalibrierdatei** laden.

**Messen:**

1. Testsignal **Rosa Rauschen links**, Pegel so, dass am Kopf etwa 75 dB anliegen.
2. Mikrofon während der Mittelung langsam an 4–8 Punkten **rund um die Kopfposition**
   bewegen (räumliche Mittelung). Nicht an einem Punkt festhalten.
3. Kurve speichern. Dasselbe mit **rechts**.
4. Zum Schluss beide zusammen als Kontrolle.

**Auswerten:**

1. Zuerst **links** an die Zielkurve (§6) anpassen.
2. Dann **rechts an links** angleichen.
3. Beide zusammen prüfen.

Regeln für die Filter:

| Tun | Lassen |
|---|---|
| breite Abweichungen ab etwa 3 dB korrigieren | schmale Einbrüche auffüllen – das sind Auslöschungen, Anheben kostet nur Leistung |
| Überhöhungen **absenken** | Filter mit Güte (Q) über 6 – Warnzeichen für Überkorrektur |
| wenige, breite Filter | Bass unterhalb des Hochpasses „erzwingen“ |
| je Seite getrennt (Kanal links/rechts) | Einbruch über 9 dB mit EQ bekämpfen, wenn er nur bei beiden Seiten gemeinsam auftritt – das ist ein Laufzeit- oder Polaritätsfehler |

**Übertragen nach Soundpi:**

- In REW die Filter als Text exportieren („Filter Settings“). Zeilen sehen so aus:

  ```
  Filter  1: ON  PK       Fc    63.0 Hz  Gain  -5.0 dB  Q  4.00
  ```

- Auf `/sound` unter Fahrzeugkorrektur **REW-Import** wählen und den Kanal angeben (beide /
  links / rechts).
- Übernommen werden: Glocke (PK), Kuhschwanzfilter (LS/HS, LSQ/HSQ), Kerbfilter (NO mit Q).
  Alles andere (Hoch-/Tiefpässe, Allpässe, ausgeschaltete Filter) wird übersprungen und
  **gemeldet**. Höchstens 12 Filter.
- Die Umrechnung der einfachen Kuhschwanzfilter (LS/HS ohne Q) ist eine **Annahme** und nicht
  gegen REW geprüft – nach dem Import nachmessen.

- [ ] Nach dem Import erneut messen: Kurve liegt näher am Ziel.

### Weg B – nach Gehör mit Testsignalen (ohne Mikrofon)

Ungenauer, aber besser als nichts:

1. **Sweep** langsam anhören. Frequenzen, die deutlich herausspringen (Dröhnen, Schärfe),
   notieren.
2. Mit dem **Sinus** die Stelle eingrenzen (Frequenz am Display ändern).
3. Dort ein Glockenfilter mit −3 bis −6 dB und mittlerer Güte (Q 2–4) setzen.
4. Nur **absenken**. Höchstens drei bis vier Filter.
5. Mit vertrauter Musik und Sprache gegenprüfen.

---

## 6. Zielkurve

Ein Auto soll **nicht** linealglatt klingen.

*(kangoo-speakers.md §4.1 – Zielkurve nach Audiofrog, dort gelesen)*

| Bereich | Ziel mit Subwoofer | Ziel **ohne** Subwoofer (dieses Auto in Stufe 1/2) |
|---|---|---|
| unter 60 Hz | ca. +10 dB | nichts erzwingen – der Hochpass schneidet hier |
| 60–160 Hz | Übergang | allenfalls +2–3 dB als **breite** Anhebung bei 120–250 Hz |
| 150 Hz–2 kHz | flach | flach |
| darüber | sanft fallend bis etwa −6 dB bei 20 kHz | sanft fallend |

Größere Innenräume brauchen weniger Bassanhebung als kleine.

---

## 7. Geschmack: 10-Band-Equalizer und Presets

- Erst jetzt den 10-Band-Equalizer (31,5 Hz–16 kHz, ±12 dB in 0,5-dB-Schritten) und
  Bass/Höhen benutzen.
- Lieber **absenken**, was stört, als anheben, was fehlt.
- Mitgelieferte Presets: **Neutral, Fahrt, Leise, Bass, Stimme**. Bis zu 12 eigene.
- Ein Preset setzt nur den „Geschmacks-Teil“: Equalizer, Bass/Höhen und Loudness.
  Hochpass, Laufzeit, Pegel und Fahrzeugkorrektur gehören zum Fahrzeug und bleiben beim
  Presetwechsel stehen (`soundpi/dsp/model.py`).

---

## 8. Loudness

**Loudness** hebt bei leiser Wiedergabe Bässe und Höhen an, weil das Ohr sie leise schlechter
hört. Sie hängt an der Lautstärke (Main-Fader) und nimmt mit steigender Lautstärke ab.

*(kangoo-speakers.md §4.3; camilladsp.md §2.3)*

- Die Eckfrequenzen sind in CamillaDSP 4.x fest: 70 Hz und 3500 Hz.
- Soundpi-Standard: Bezug −15 dB, Bass +6 dB, Höhen +4 dB.
- **Ohne Subwoofer die Bassanhebung klein halten: 0–4 dB.** Die 70 Hz liegen unter dem
  Hochpass; die Anhebung kostet Aussteuerungsreserve und belastet die kleinen Lautsprecher.

- [ ] Loudness: Bass ______ dB, Höhen ______ dB.

---

## 9. Aussteuerungsreserve und Übersteuerungs-Anzeige

- **Headroom „auto“:** Der Klangprozessor rechnet aus allen Filtern die größte Anhebung aus
  und senkt den Gesamtpegel entsprechend. Folge: Viel Anhebung = insgesamt leiser.
- Der **Begrenzer** (Standard −1 dB) kappt, was trotzdem zu hoch ist.
- Die Klangseite zeigt, ob übersteuert wurde; die Anzeige lässt sich zurücksetzen.

Test:

1. Anzeige zurücksetzen.
2. Laute, dichte Musik bei 100 % Lautstärke, 2 Minuten.
3. Anzeige prüfen.

| Anzeige | Bedeutung | Was tun |
|---|---|---|
| bleibt aus | alles gut | – |
| leuchtet | irgendwo wird zu viel angehoben | Anhebungen im Equalizer zurücknehmen; Loudness-Bass verkleinern |
| aus, aber es klingt verzerrt | der **Verstärker** oder die **Lautsprecher** sind am Ende | `max_db` senken (05 §8); Hochpass höher (§3) |

---

## 10. Was du NICHT tun solltest

- Schmale Einbrüche mit dem Equalizer auffüllen.
- Tiefbass aus 10-cm-Lautsprechern erzwingen.
- Den Hochpass unter die Resonanzfrequenz legen oder ausschalten.
- Mit eingeschalteter Loudness oder wechselnder Lautstärke messen.
- Mit laufendem Motor oder offener Tür messen.
- Laufzeiten nach Gehör „verbessern“.
- Während der Fahrt einstellen.

## Ergebnis prüfen

- [ ] Mono-Stimme steht mittig vor dem Fahrer.
- [ ] Hochpass aktiv, nichts schnarrt bei voller Lautstärke.
- [ ] Fahrzeugkorrektur: wenige, breite, überwiegend absenkende Filter; kein Q über 6.
- [ ] Übersteuerungs-Anzeige bleibt bei 100 % aus.
- [ ] Eigenes Preset gespeichert.
- [ ] Nach einer Woche Alltag noch einmal kritisch hören und nur kleine Änderungen machen.
