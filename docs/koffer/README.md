# Sound-Koffer: tragbare Audio-Zentrale

Ein Koffer mit Raspberry Pi, Klangprozessor, Display und Soundkarte. Er kann

- **auf Veranstaltungen** zwischen Mischpult und Endstufen/Aktivboxen hängen (Equalizer, Weiche,
  Laufzeit, Begrenzer – eingemessen mit dem eigenen Mikrofon) und die Pausenmusik liefern,
- **im Auto** am AUX-Eingang des Radios (Renkforce RF-ARA-300) oder an einer eigenen Endstufe spielen,
- **überall als Radio/Streaming-Box** dienen, mit eingebautem kleinen Verstärker oder an fremden Boxen.

Installation: `sudo ./install.sh --profile case` (Profil „Koffer“: Klangprozessor an, Soundkarte
am Display wählbar, Live-Eingang, Fahr-Ansicht per Schalter).

Kennzeichnung: **[belegt]** = in Hersteller-Doku gelesen, **[Erfahrungswert]** = übliche Praxis,
**[prüfen]** = an deiner Hardware nachmessen. Preise: grobe Spannen, Ende 2026.

## 1 Drei Ausbaustufen

| | **Minimal** | **Solide** (empfohlen) | **Profi** |
|---|---|---|---|
| Rechner | Pi 4 + WM8960-HAT (vorhanden) | Pi 5 oder Pi 4 | Pi 5 + Lüfter |
| Ton raus | 3,5-mm-Klinke (Stereo) | 4× symmetrisch (UMC404HD gebraucht) | 8–10× symmetrisch (UMC1820 gebraucht) |
| Ton rein | – (Mikros des HAT) | 4 Eingänge: Mischpult L/R, Messmikro | 8 Eingänge |
| Strom | Kfz-USB-Wandler 5 V/3 A oder Netzteil | 11–21 V-Schiene, Wandler 5 V/5 A | wie Solide + Akku (LiFePO4) |
| Gehäuse | vorhandener Koffer/Eurobox | Outdoor-Case + Alu-Frontplatte | 19"-Rack 3 HE |
| Kann | Auto (AUX), Radio | + Veranstaltung Stereo/2.1/2-Wege, Einmessen | + 3–4 Wege, Zonen, netzunabhängig |
| Zukauf | 30–60 € | 150–250 € | 400–650 € |

Fang mit **Minimal** an (alles vorhanden, zeigt den Nutzen im Auto) und bau den Koffer dann als
**Solide**. Die Software ist dieselbe; die Soundkarte stellst du am Display um.

## 2 Aufbau „Solide“

### 2.1 Strom: eine Gleichspannungs-Schiene, keine Netzspannung im Koffer

```
 DC-Eingang 11–21 V  (XT60-Einbaubuchse)
      │
      ├── Sicherung 5 A träge (Kfz-Flachsicherung im Halter, direkt hinter der Buchse)
      │
      ├── TVS-Diode 1.5KE27A (einseitig) zwischen Plus und Minus, Ring an Plus
      │      · kappt Spannungsspitzen aus dem Bordnetz
      │      · bei Verpolung leitet sie und die Sicherung löst aus
      │
      ├── Hauptschalter (Wippe, ≥ 6 A Gleichstrom)
      │
      ├──► Abwärtswandler 5,1 V / ≥ 5 A ──┬─► Pi (USB-C)
      │                                    └─► Display 5 V (direkt, nicht über den Pi)
      │
      └──► optional: Verstärker TPA3116 (für 12–24 V gebaut) ──► Abhör-Lautsprecher im Deckel
```

Die Schiene nimmt alles, was 11–21 V liefert – du brauchst nur Adapterkabel auf XT60:

| Quelle | Kabel | Hinweis |
|---|---|---|
| Steckdose 230 V | altes Laptop-Netzteil 19 V / ≥ 3 A | Netzspannung bleibt außerhalb des Koffers |
| Auto 12 V | Kfz-Stecker mit eigener Sicherung | **erst Motor starten, dann Koffer einschalten** – beim Anlassen bricht die Spannung auf 6–9 V ein **[Erfahrungswert]** |
| USB-C-Powerbank/-Netzteil | „PD-Trigger“-Kabel auf 15 oder 20 V (3–8 €) | Powerbank muss ≥ 45 W können |
| Akku | LiFePO4 12,8 V 6–7 Ah **mit BMS** | ca. 3–4 h bei 20–25 W; eigene Sicherung direkt am Akku |
| Werkzeug-Akku 18 V | Adapterplatte | nur mit Unterspannungs-Abschaltung, sonst stirbt der Akku |

Über 21 V (24-V-Netzteile, Lkw-Bordnetz) **nicht** anschließen – die Schutzdiode ist auf diesen Bereich ausgelegt.

Wandler 5 V **[prüfen]**: ein Modul, das dauerhaft 5 A kann (z. B. Pololu D36V50F5 oder ein
Kfz-USB-C-Wandler „5 V/5 A“). Billige „8-A“-Platinen schaffen real 4–5 A. Vor dem Anschließen
des Pi mit dem Multimeter 5,1–5,2 V einstellen/prüfen, danach unter Last
`vcgencmd get_throttled` → muss `0x0` zeigen.

Pi 5 am Wandler ohne USB-PD **[belegt, Raspberry-Pi-Doku]**:
`sudo rpi-eeprom-config --edit` → `PSU_MAX_CURRENT=5000` (sonst bekommen die USB-Buchsen nur
600 mA und die Soundkarte fällt aus) und `POWER_OFF_ON_HALT=1`.
Das UMC404HD hat ein eigenes Netzteil (12 V **[prüfen]**: Aufdruck am Gerät) – wenn es 12 V sind
und du im 12-V-Betrieb bleibst, kann es an die Schiene; sonst eigenes Netzteil mitnehmen.

Ausschalten: am Display „Herunterfahren“, dann Hauptschalter. Pi 5: ein Taster an den Lötpads
„J2“ fährt ihn sauber herunter und startet ihn wieder.

### 2.2 Ton

```
            ┌──────────── Frontplatte ────────────┐
 Mischpult ─┤ XLR In 1/2 ──► Soundkarte In 1/2 ──┐│
 Messmikro ─┤ XLR In 3 (48 V) ► Soundkarte In 3  ││      ┌──────────────┐
            │                                    ├┼─USB─►│ Pi           │
 Endstufen ◄┤ XLR Out 1–4 ◄── Soundkarte Out 1–4 ┘│      │ CamillaDSP   │
 Autoradio ◄┤ Klinke 3,5 ◄── Massetrennfilter ◄── Out 1/2 (Y-Abgriff)   │
            │ USB-A (Stick), Netzwerk, DC-Eingang │      │ + Quellen    │
            └─────────────────────────────────────┘      └──────────────┘
```

- **Zuspieler** (Spotify, Radio, Bluetooth, USB-Stick) und **Live-Eingang** (Mischpult) laufen
  beide durch denselben Klangprozessor. Umschalten am Display: **Klang → Eingang**.
- Im Live-Betrieb geht der Ton direkt von der Soundkarte durch CamillaDSP zurück zur Soundkarte.
  Mit derselben Karte für Ein- und Ausgang sind etwa 5–10 ms Verzögerung erreichbar
  (Forenmessung: 4–5 ms mit UMC1820 **[belegt, diyAudio]**); für die Saal-Beschallung unkritisch
  (10 ms = 3,4 m Schallweg), für Bühnenmonitore knapp.
- Pegel: Profi-Pulte liefern +4 dBu (1,23 V), Spitzen deutlich mehr. Eingangsregler der
  Soundkarte so stellen, dass die Pult-Anzeige „0 dB“ am Display etwa −18 dB ergibt und die
  Clip-LED nie leuchtet.
- Verbindungen zum Pult und zu den Endstufen **symmetrisch** (XLR). Brummt es trotzdem:
  Line-Übertrager/DI-Box dazwischen, im Auto der Massetrennfilter.
- Masse im Koffer: ein Sternpunkt am DC-Eingang, XLR-Gehäuse an die Alu-Frontplatte, Wandler
  möglichst weit weg von den Tonleitungen.

### 2.3 Gehäuse und Frontplatte

- Outdoor-Case (Innenmaß ca. 33×28×12 cm, 25–50 €) oder vorhandener Koffer.
- Frontplatte Alu 2–3 mm (Prototyp: 6-mm-Sperrholz). Alle Neutrik-D-Buchsen haben dasselbe
  Lochbild (24 mm Loch + 2 Schrauben): XLR, USB-Durchführung, Netzwerk, speakON – also gleich
  2–3 Reservelöcher bohren und mit Blindplatten verschließen.
- Display 7" hinter einem Ausschnitt (aktive Fläche ca. 154×90 mm **[prüfen]**: am Display messen),
  HDMI/USB mit Winkelsteckern.
- Pi 5: aktiver Kühler; Lüftungsschlitze oder Deckel im Betrieb offen.
- Alles auf einer Grundplatte verschrauben (Abstandsbolzen), Kabel mit Zugentlastung –
  der Koffer wird getragen und fällt auch mal um.

### 2.4 Stückliste „Solide“

| Teil | vorhanden? | Zukauf ca. |
|---|---|---|
| Raspberry Pi 5 oder 4, SD-Karte | ja | – |
| 7"-Display | ja (oder zweites) | 0–45 € |
| Behringer UMC404HD, gebraucht | – | 70–100 € |
| Abwärtswandler 5 V/5 A | – | 10–25 € |
| Koffer | evtl. | 0–50 € |
| Alu-Platte, Bolzen, Schrauben | Werkstatt | 10–20 € |
| XT60-Einbaubuchse, Sicherungshalter, Schalter, TVS-Diode | – | 10–15 € |
| 4–6 XLR-Einbaubuchsen, USB-/Netzwerk-Durchführung | – | 25–45 € |
| Massetrennfilter 3,5 mm | – | 8–15 € |
| Kabel: XLR-Stücke, USB kurz, Kfz-Stecker, altes Laptop-Netzteil | teils | 10–20 € |
| optional: TPA3116-Platine + 2 alte Breitbänder | teils | 8–20 € |

## 3 Im Auto am Renkforce RF-ARA-300

Das Radio bleibt, wie es ist. Der Koffer (oder die Minimal-Variante) ist der bessere Zuspieler
mit Klangprozessor.

Was die Anleitung des Radios hergibt **[belegt]**: AUX-Eingang vorn, ein Cinch-Line-Ausgang hinten,
Klangregler BAS/TRE/BAL/FAD, LOUD, EQ-Voreinstellungen, USB nur für Speichersticks (500 mA).
Nicht angegeben: Buchsenart und Pegel des AUX-Eingangs **[prüfen]** – üblich ist 3,5-mm-Stereoklinke.

- [ ] Koffer-Ausgang (3,5 mm) → **Massetrennfilter** → AUX vorn. Der Filter gehört immer dazu:
      Koffer und Radio hängen an derselben Fahrzeugmasse, ohne ihn pfeift die Lichtmaschine mit.
- [ ] Am Radio: Quelle AUX, **LOUD aus, EQ aus (FLAT), BAS/TRE auf 0**, BAL/FAD Mitte.
      Der Klang kommt aus dem Koffer.
- [ ] Pegel einmalig einstellen: Am Koffer **Klang → Lautsprecher → Testsignal 1 kHz**, Soundpi
      auf 100 %. Radio-Lautstärke langsam erhöhen, bis der Ton hörbar verzerrt, zwei Stufen
      zurück – diese Stellung merken (das ist die lauteste sinnvolle). Danach regelst du nur
      noch am Koffer.
- [ ] Strom: Kfz-Stecker in die 12-V-Dose. Sicherung der Dose im Kangoo **[prüfen]** (Deckel des
      Sicherungskastens; die Tabellen nennen 10 oder 15 A) – der Koffer braucht 2–3 A.
      Ob die Dose mit der Zündung schaltet: ausprobieren. Koffer **nicht** aus dem USB des Radios
      versorgen.
- [ ] Am Display **Fahr-Ansicht** einschalten (große Tasten, Fahrsperre). Koffer so verstauen,
      dass er bei einer Vollbremsung nicht fliegt (Gurt/Antirutschmatte, nicht auf dem Armaturenbrett).
- [ ] Einmessen im Auto: [docs/einmessen](../einmessen/README.md), Zielkurve „Auto“.

Mehr als die Radio-Endstufe (eigene 4-Kanal-Endstufe, vier Lautsprecher, Radio als Quelle am
Eingang der Soundkarte): [Hardware, Abschnitt 7](../hardware/README.md) und [docs/auto](../auto/README.md).

## 4 Auf einer Veranstaltung

```
Mikrofone/Instrumente ─► Mischpult ─► Koffer In 1/2 ─► [EQ · Weiche · Laufzeit · Begrenzer] ─► Out ─► Endstufen/Aktivboxen
```

Ablauf beim Aufbau:

- [ ] Boxen stellen, verkabeln, Koffer einschalten, **Klang → Lautsprecher**: passendes System
      wählen (Stereo, Stereo + Sub, 2-Wege aktiv). Für wiederkehrende Anlagen ein eigenes
      Profil speichern („Aktivboxen Verein“, „Auto“, „Werkstatt“).
- [ ] Messmikrofon aufstellen, **Klang → Einmessen**: Pegel prüfen, je Box messen, Vorschlag
      ansehen, übernehmen, Kontrollmessung. Dauert 5–10 Minuten.
- [ ] **Klang → Eingang → Live** einschalten, Pult-Pegel prüfen.
- [ ] Begrenzer anlassen – er schützt Boxen und Ohren, wenn am Pult jemand übertreibt.

Was passiert, wenn der Pi ausfällt? Dann ist der Ton weg. Deshalb:

- Zwei kurze XLR-Kupplungen bereithalten: Pult direkt an die Boxen umstecken dauert 20 Sekunden.
- **Nur** im Stereo-Betrieb ohne Weiche zulässig. Bei aktiver Weiche (Hochtöner am eigenen
  Verstärkerkanal) niemals umstecken – der Hochtöner bekäme das volle Signal.
- Ausbaustufe „Profi“: Umgehungs-Relais (stromlos = Eingang direkt auf Ausgang), vom Pi gehalten.

## 5 Als Radio irgendwo

- Mit TPA3116-Platine an der Schiene und zwei alten Breitbändern im Deckel spielt der Koffer
  ohne Zubehör: Netzteil oder Akku dran, fertig. Verstärker über einen Schalter abschaltbar machen.
- Kleines Gehäusevolumen → Hochpass ca. 100 Hz einstellen, dann einmessen.
- Internetradio, Spotify, AirPlay, Bluetooth und USB-Stick sind an Bord. DAB+ ist als spätere
  Erweiterung möglich (USB-Empfänger RTL-SDR + `welle-cli`), im Auto liefert es das Radio.

## 6 Sicherheit

- Keine Netzspannung im Koffer – nur fertige, geprüfte Netzteile außerhalb.
- Jede Stromquelle bekommt ihre eigene Sicherung nahe an der Quelle (Akku: direkt am Pluspol).
- LiFePO4 nur mit BMS und passendem Ladegerät; keine losen Li-Ion-Zellen.
- Lautsprecher-Ausgänge von Class-D-Verstärkern nie mit Masse verbinden.
- Auf Veranstaltungen: Kabel abkleben, Koffer standsicher, Begrenzer an; als Betreiber bist du
  für die Lautstärke verantwortlich (Richtwert für Publikum: DIN 15905-5, 99 dB(A) über 30 Minuten).
