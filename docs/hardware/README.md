# Hardware: alte Lautsprecher, Verstärker und Soundkarten wiederverwenden

Der konkrete Bestand und seine Zuordnung: [bestand.md](bestand.md).

Dieses Kapitel gilt für alle Einsatzarten (Raum, Auto, Koffer, Satellit). Es beantwortet:
Was kann ich an den Pi hängen, was davon liegt vielleicht schon im Keller, und was muss ich
beachten, damit nichts kaputtgeht?

Kennzeichnung: **[belegt]** = in Hersteller-Doku/Quelle gelesen, **[Erfahrungswert]** = übliche
Praxis, nicht an deiner Hardware geprüft. Preise sind grobe Spannen (Ende 2026, nicht geprüft).

## 1 Die Kette im Überblick

```
Quellen (Spotify, AirPlay, Bluetooth, Radio, USB, Line-In)
        │
        ▼
  Klangprozessor im Pi (CamillaDSP): Equalizer, Weiche, Laufzeit, Pegel, Begrenzer
        │
        ▼
  DAC / Soundkarte  ──►  Verstärker  ──►  Lautsprecher
  (2, 4 oder 8 Kanäle)   (alt oder Modul)   (alt, passiv oder aktiv)
```

Der Pi rechnet alles, was früher Aufgabe von Frequenzweiche, Equalizer und Loudness-Taste war.
Deshalb darf der Rest einfach sein: ein sauberer DAC, ein Verstärker ohne Klangregelung, alte Boxen.

## 2 Welcher Pi wofür

| Aufgabe | Empfehlung | Grund |
|---|---|---|
| Lautsprecher im Raum, Stereo | Pi 4 + WM8960-HAT | reicht völlig, Mikrofone an Bord |
| Auto fest verbaut | Pi 4 | 5 V/3 A genügen, startet an einfachem Kfz-Wandler |
| Sound-Koffer | Pi 5 (oder Pi 4) | Pi 5: kürzere Latenz im Live-Betrieb, Ein-Taster, Uhr an Bord |
| 6–8 Kanäle (3-Wege aktiv) | Pi 5 + HiFiBerry DAC8x | der DAC8x läuft nur am Pi 5 **[belegt]** |
| Empfänger in weiteren Räumen | alter Pi / Pi 4 / ESP32 | siehe [Multiroom](../multiroom/README.md) |

Rechenleistung ist kein Engpass: CamillaDSP schafft auf dem Pi 4 acht Kanäle mit sehr langen
FIR-Filtern bei 192 kHz mit etwa halber CPU **[belegt, CamillaDSP-README]** – Soundpi braucht einen Bruchteil davon.

Besonderheiten Pi 5 **[belegt, Raspberry-Pi-Doku]**:

- Keine 3,5-mm-Buchse – Ton nur über HAT, USB oder HDMI.
- Will 5 V/5 A. An einem Wandler ohne USB-PD: im EEPROM `PSU_MAX_CURRENT=5000` setzen
  (`sudo rpi-eeprom-config --edit`), sonst gibt er den USB-Buchsen nur 600 mA.
- `POWER_OFF_ON_HALT=1` im EEPROM: nach dem Herunterfahren fast kein Verbrauch mehr.
- GPIO-Chip heißt `gpiochip0` (alte Systeme: 4) – Soundpi fragt das selbst ab (`[car] gpio_chip`).
- WM8960-HAT am Pi 5: Treiber ist im Kernel, **auf dem Pi 5 aber noch nicht von uns geprüft**.

## 3 DAC / Soundkarte

| Kanäle | Lösung | Preis gebraucht | Urteil |
|---|---|---|---|
| 2 | WM8960-HAT (vorhanden) | 0 € | Line-Out ca. 1 Vrms, fest 48 kHz; 1 W-Lautsprecherausgang nur für Kleinstboxen |
| 2 | beliebiger USB-DAC / altes USB-Audio-Interface | 0–30 € | fast alles „class compliant“ läuft ohne Treiber |
| 4 | **Behringer UMC204HD** (2 Ein, 4 Aus) | 45–70 € | beste Wahl für wenig Geld: 2.1, 2-Wege aktiv, 4 Lautsprecher im Auto; 2 Eingänge für Mischpult/Messmikro **[belegt: läuft unter Linux]** |
| 4 | Behringer UMC404HD (4 Ein, 4 Aus, eigenes Netzteil) | 70–100 € | wie oben, alle Ausgänge symmetrisch – erste Wahl für den Koffer |
| 8+ | Behringer UMC1820, Focusrite 18i20 | 120–250 € | 3–4 Wege, mehrere Zonen, 19" |
| 8 | HiFiBerry DAC8x (nur Pi 5) | 65–75 € neu | 3-Wege aktiv; belegt die I2S-Pins (kein WM8960 gleichzeitig) |
| 6–8 | alter AV-Receiver mit HDMI-Eingang | 0–50 € | DAC **und** 5–7 Endstufen in einem; Modus „Direct“, Bassmanagement aus **[Erfahrungswert]** |

Nicht empfohlen: billige 7.1-USB-Karten (CM6206: Berichte über Verzerrungen am Pi) und mehrere
Stereo-USB-DACs für eine Weiche – jeder hat seinen eigenen Takt, die Kanäle laufen auseinander.

Bekannte Macke UMC204HD/404HD: wird nach einem Neustart manchmal nicht erkannt – USB neu
stecken hilft **[belegt, Ardour-Forum]**. Für fest verbaute Geräte vorher eine Woche testen.

Am Display unter **Klang → Lautsprecher** wählst du die Karte, die Zahl der Kanäle und die
Aufteilung (Stereo, Stereo + Sub, vorn/hinten, 2-Wege aktiv …). Bei Soundkarten mit mehr Kanälen
als benötigt bleiben die übrigen stumm.

## 4 Verstärker

### Alten HiFi-Verstärker oder Receiver weiterverwenden (0 €)

- Eingang AUX, CD oder Tape nehmen – **nie Phono**. Empfindlichkeit ca. 150–200 mV, der Pi liefert genug.
- Klangregler auf Mitte, Loudness aus, Lautstärke auf einen festen Wert (z. B. 12 Uhr) –
  geregelt wird am Pi.
- Leerlauf 10–30 W: über eine schaltbare Steckdose mitschalten (siehe Multiroom, „automatisch ein/aus“).
- Kratzende Potis/Relais: Kontaktspray (z. B. Kontakt 61) und ein paar Mal durchdrehen.

### Class-D-Modul für Passivboxen (8–25 €)

| Modul | Versorgung | Leistung (realistisch) | Passt zu |
|---|---|---|---|
| TPA3116D2 (2 Kanäle) | 12–24 V | 12 V: 2×15 W/4 Ω · 19 V: 2×35 W/4 Ω, 2×18 W/8 Ω | Regalboxen, Koffer; **altes 19-V-Laptop-Netzteil** als Versorgung |
| TPA3118 | 12–24 V | bis ca. 2×30 W | kleine Boxen, Satelliten |
| TDA7850 / TDA7388 (4 Kanäle) | 12–14,4 V | 4×20–30 W/4 Ω | Auto, 4 Lautsprecher, braucht Kühlkörper |
| gebrauchte 4-Kanal-Auto-Endstufe | 12 V | 4×40–75 W | robusteste Lösung im Auto, hat Remote-Eingang |

Faustformel: P ≈ (0,9 · U)² / (2 · R). Mehr Spannung = mehr Leistung, aber nie über die
Grenze des Moduls.

**Vier Regeln für Class-D-Module:**

1. Lautsprecher-Minus **nie** mit Masse oder mit dem Minus des anderen Kanals verbinden
   (Brückenendstufe!). Alte Auto-Verkabelung mit gemeinsamer Masse vorher auftrennen.
2. Verstärkung der Platine niedrig wählen (20–26 dB). Platinen mit 32–36 dB rauschen hörbar.
3. Einschaltreihenfolge: erst Pi/DAC, dann Verstärker; aus in umgekehrter Reihenfolge. Sonst knackt es.
   Der Pi kann das selbst (Mute-/Shutdown-Pin des Moduls bzw. Remote-Leitung der Endstufe).
4. Eine Sicherung in der Plusleitung, bemessen nach dem Kabel, nicht nach dem Verstärker.

## 5 Alte Passivboxen prüfen (10 Minuten)

- [ ] **Sicken:** Membran rundum ansehen. Schaumstoff-Sicken zerbröseln nach 20–30 Jahren
      (Gummi und Gewebe halten). Neue Sicken kosten 10–20 € pro Paar und lassen sich kleben.
- [ ] **Schwingspule:** Membran mit gespreizten Fingern gleichmäßig eindrücken – kein Kratzen, kein Haken.
- [ ] **Impedanz:** Multimeter an die Klemmen. 3–3,8 Ω → 4-Ω-Box, 5,5–7 Ω → 8-Ω-Box.
      Unendlich = Weiche oder Chassis defekt.
- [ ] **Polung:** 1,5-V-Batterie kurz an die Klemmen: Membran kommt heraus → der Draht am Pluspol
      ist Plus. Beide Boxen gleich markieren.
- [ ] **Belastbarkeit:** Typenschild. Ohne Angabe: Verstärker bis ca. 30 W, Begrenzer im Pi anlassen.
- [ ] **Erster Test leise**, mit eingeschaltetem Hochpass (Klang → Lautsprecher), dann langsam lauter.

Kleine Boxen klingen mit Hochpass besser und lauter: Stell ihn knapp unter die Frequenz, ab der
die Box ohnehin nichts mehr liefert (10-cm-Chassis: 100–150 Hz, Regalbox: 50–70 Hz).

## 6 Eingebaute Weiche lassen – oder aktiv trennen?

| | Weiche bleibt drin (Standard) | Aktiv (jedes Chassis eigener Kanal) |
|---|---|---|
| Kanäle | 1 pro Box | 2–3 pro Box |
| Braucht | nichts | Mehrkanal-DAC, mehr Verstärkerkanäle, **Messmikrofon** |
| Bringt | EQ, Hochpass, Raumkorrektur | zusätzlich steilere Trennung, Laufzeit je Chassis, Pegel je Chassis |
| Risiko | keins | Hochtöner stirbt bei falscher Einstellung |

Empfehlung: Erst mit eingebauter Weiche einmessen. Aktiv nur, wenn dich das Basteln reizt oder die
alte Weiche hinüber ist (ausgetrocknete Elkos).

### Pflicht bei Aktivbetrieb: Schutzkondensator vor dem Hochtöner

Ein Kondensator in Reihe zum Hochtöner hält Gleichspannung, Einschaltknackser und tiefe Töne
fern – auch wenn die Software einmal falsch eingestellt ist.

```
Verstärker + ──┤├── Hochtöner +        C = 1 / (2π · f · R)
Verstärker − ────── Hochtöner −        f = ein Viertel der Trennfrequenz
```

| Trennfrequenz | Hochtöner 8 Ω | Hochtöner 4 Ω |
|---|---|---|
| 2 kHz | 33–47 µF | 68–100 µF |
| 3 kHz | 22 µF | 47 µF |
| 5 kHz | 15 µF | 33 µF |

Folienkondensator (MKP/MKT) oder bipolarer Elko, mindestens 50 V. Soundpi schaltet den Hochpass
eines Hochtöner-Kanals zusätzlich nie ab – auch nicht beim Messen.

## 7 Mehr als zwei Lautsprecher im Auto (Kangoo)

Ab Werk sitzen im Kangoo I nur zwei 10-cm-Lautsprecher im Armaturenbrett. Mit dem vorhandenen
Radio (Renkforce RF-ARA-300: 4×40 W max., ein Cinch-Line-Ausgang, AUX-Eingang vorn) gibt es drei Wege:

| Weg | Aufbau | Der Pi kontrolliert | Zukauf |
|---|---|---|---|
| **A** | Pi/Koffer → AUX des Radios → Radio-Endstufe → Lautsprecher | Gesamtklang (EQ, Loudness), nicht einzelne Lautsprecher | Massetrennfilter 8–15 € |
| **B** | Pi → 4-Kanal-DAC → eigene 4-Kanal-Endstufe → Lautsprecher | alles: Hochpass, Laufzeit, Pegel je Lautsprecher | DAC 45–70 €, Endstufe 20–60 € gebraucht |
| **B+** | wie B, zusätzlich Radio-Line-Out → Eingang der Soundkarte | wie B; Radio (DAB+/UKW) bleibt als Quelle | wie B + Cinch-Kabel |

Sinnvolle Bestückung für B: Kanal 1/2 = Armaturenbrett (10 cm, Hochpass 150–200 Hz),
Kanal 3/4 = 16,5-cm-Tiefmitteltöner in den Türen oder hinten. Einbauplätze und Einbautiefe am
Fahrzeug messen – ab Werk gibt es dort keine Öffnungen. Ein kompakter Aktiv-Subwoofer unter dem
Sitz kann per High-Level-Eingang parallel an Kanal 3/4.

Start mit Weg A (kostet fast nichts und zeigt, was der Klangprozessor bringt), später B.
Verkabelung, Sicherungen und Zündsignal: [docs/auto](../auto/README.md).
