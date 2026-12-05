# 02 – Teileliste

**Was:** Was schon da ist und wofür es genutzt wird; was neu gekauft werden muss – getrennt nach
Pflicht, sinnvoll und optional.
**Warum:** Leitlinie ist „möglichst wenig kaufen, aber bestmöglicher Klang“. Der Klang kommt aus
dem Klangprozessor, das Geld geht in Verstärker, Stromversorgung und Kleinteile.

> **Erst messen, dann kaufen.** Mehrere Entscheidungen hängen an Kapitel 03 (Verhalten beim
> Anlassen → Wandler; Lautsprecher-Impedanz → Verstärker; Platz → Bauform). Alle Preise sind
> **Richtwerte laut Recherche**, keine geprüften Angebote.

---

## 1. Vorhanden – und wofür genutzt

| Teil | Im Auto genutzt? | Wofür |
|---|---|---|
| Raspberry Pi 4 B | ja | Zentrale: Quellen, Oberfläche, Klangprozessor |
| WM8960 Audio HAT | ja | Kopfhörer-Ausgang als **Line-Ausgang** zum Verstärker (1,0 Vrms); die zwei Mikrofone für Sprachbefehle. Der 1-W-Lautsprecherausgang bleibt **unbenutzt** (für 4-Ω-Autolautsprecher nicht ausgelegt). *(audio-chain.md §2.1 [B])* |
| Elecrow 7" HDMI-Display 1024×600, USB-Touch | ja | Bedienoberfläche. Helligkeit und Temperaturbereich sind vom Hersteller **nicht** angegeben – siehe Kapitel 07. *(car-hmi-legal.md §3)* |
| Kühlkörper + Abstandshalter | ja | Pflicht im Auto (Hitze, Vibration) |
| Netzteil 5,1 V / 3 A | nur zu Hause | Tischaufbau, Einrichtung, Updates |
| 2 kleine Lautsprecher 8 Ω | nur zu Hause | Funktionstest am Verstärker bei kleiner Lautstärke |
| **Joy-it StromPi V1.1** | **nein** | siehe unten |
| Pi Zero W + 3,5"-Display | nein | bleibt für Phase 4 (Fernbedienung) |
| Zweiter Pi 4 | nein | zu Hause als Testgerät oder für Home Assistant (Phase 3) |

### Warum der StromPi V1.1 nicht ins Auto kommt

*(car-power.md §3, dort aus Anleitung und Datenblatt gelesen [B])*

| Grund | Bedeutung |
|---|---|
| Ausgang 5 V / 2 A | Der Pi 4 allein soll 3 A bekommen, dazu kommt das Display. |
| Durchgeschleifte Stiftleiste nur 26-polig | Der WM8960-HAT braucht GPIO 19/20/21 (Pins 35/38/40) – die fehlen dann. |
| Eingang bis 36 V | Nur 1 V über dem begrenzten Lastabwurf-Impuls (35 V); kein dokumentierter Verpol- oder Überspannungsschutz. |
| Kein Zündungseingang | Er trennt den Pi nach dem Herunterfahren nicht vom Bordnetz. |
| Pi 4 nicht als kompatibel gelistet | – |

Später denkbar für den Pi Zero W, nicht für dieses Projekt.

---

## 2. Neu zu kaufen – Pflicht (Minimalvariante)

| # | Teil | Wozu | Auswahl / Alternativen | Richtwert laut Recherche |
|---|---|---|---|---|
| 1 | **DC/DC-Wandler 12 V → 5 V, mind. 5 A** | versorgt Pi und Display | Auswahl und Abwägung in [04](04-stromversorgung.md) §2. Kandidaten: Pololu D36V50F5 (5,5–50 V Eingang, Verpolschutz), Mean Well DDR-30G-5 (9–36 V, galvanisch getrennt), No-Name „12/24 V → 5 V 5 A USB-C“ (ohne Datenblatt) | 44,95 US$ / ca. 27 € / 4–25 € *(car-power.md §2.2)* |
| 2 | **Verstärker** | treibt die Lautsprecher | Auswahl in [05](05-audio.md) §3: TDA7850-/TDA7388-Platine (4 Kanäle, fürs Bordnetz gebaut, braucht Kühlkörper), TPA3116D2-Platine (klein, kühl, aber ohne Überspannungsschutz), fertige Kompakt-Endstufe mit Remote | 12–25 € / 8–15 € / ca. 80–120 € (No-Name ab ca. 50 €) *(audio-chain.md §3.3, dort als Annahme/Suchtreffer)* |
| 3 | **Kfz-Relais 12 V, Schließer, 20–30 A** (K1) | schaltet den Wandler mit der Zündung ein | mit Sockel und Flachsteckern | 3–6 € [A] |
| 4 | **Relaismodul 5 V, 1 Kanal, „High-Level-Trigger“, Kontakt 10 A** (K2) | Selbsthaltung, vom Pi gesteuert | **Muss bei HIGH anziehen.** Module mit Umsteck-Brücke (High/Low) sind am sichersten. Vor dem Einbau testen (04 §9). | 2–4 € [A] |
| 5 | **2× Optokoppler PC817** + Widerstände 2× 2,2 kΩ, 22 kΩ, 470 Ω, 10 kΩ, Kondensator 100 nF (≥ 50 V), Dioden 1N4148 und 1N4007 | Zündung erkennen (04 §4), Verstärker freigeben (05 §4) | ein dritter PC817 für das Lichtsignal (optional) | unter 1 € je Schaltung |
| 6 | **Sicherungshalter (Flachsicherung, fliegend) + Sicherungen** | jede Plusleitung am Abgriff absichern | S1 5 A (Pi-Zweig), S3 1 A (Zündsignal), S2 passend zum Verstärker (05 §5) | je 2–4 € [A] |
| 7 | **ISO-Zwischenstecker (Stecker + Buchse, A und B)** und Fahrzeugleitung FLRY 1,5 mm² | Abgriff ohne Schnitt im Kabelbaum | – | zusammen 5–10 € [A] |
| 8 | **USB-C-Anschlussleitung mit offenen Enden** (kurz, mind. 0,5 mm², höchstens ca. 30 cm) und Micro-USB-Leitung fürs Display | 5 V zum Pi und zum Display | – | 3–6 € [A] |
| 9 | Geschirmtes Stereo-Kabel 3,5-mm-Klinke → Verstärkereingang, so kurz wie möglich | Line-Signal | je nach Verstärker Cinch oder Schraubklemme | *kein Preis recherchiert* |
| 10 | Kleinteile: Lochrasterplatine, Aderendhülsen, Kfz-Flachstecker 2,8 mm und 4,8 mm, Schrumpfschlauch, Kabelbinder, Gewebeband, verriegelnde Steckverbinder (z. B. JST-XH/VH) | vibrationsfeste Verbindungen (07 §4) | **keine** Lüsterklemmen, keine Steckbrücken („Dupont“) *(car-hmi-legal.md §5)* | *kein Preis recherchiert* |

### Summe Minimalvariante

Gerechnet aus den Spannen oben **[R]**:

| Posten | von | bis |
|---|---|---|
| Wandler | 5 € | 45 € |
| Verstärker (Platine) | 8 € | 25 € |
| Relais K1 + Relaismodul K2 | 5 € | 10 € |
| Optokoppler-Schaltungen (2×) | 1 € | 2 € |
| Sicherungshalter + Sicherungen (3×) | 6 € | 12 € |
| ISO-Zwischenstecker + Leitung | 5 € | 10 € |
| USB-Leitungen | 3 € | 6 € |
| **Summe** | **ca. 33 €** | **ca. 110 €** |

Dazu kommen Audiokabel und Kleinteile (kein Richtpreis recherchiert) und der Halter für das
Display (Eigenbau). Mit einer fertigen Endstufe statt Platine: ca. 80–120 € mehr.

---

## 3. Sinnvoll (empfohlen, aber kein Muss für den ersten Ton)

| Teil | Wozu | Richtwert laut Recherche |
|---|---|---|
| **Eingangsschutz vor dem Wandler**: TVS-Diode 24 V bidirektional (Klasse SMBJ24CA), Drossel 22–47 µH ≥ 5 A, Elko 1000–2200 µF / 35 V Low-ESR, 100 nF | Störspitzen und Welligkeit vom Bordnetz. Laut Bericht empfohlen bei No-Name-Wandlern, sinnvoll bei allen. | ca. 5 € [A] *(car-power.md §2.5, §8)* |
| **Gute microSD-Karte („High Endurance“, A1/A2) + zweite Karte mit Abbild** | Im Auto fällt der Strom irgendwann doch hart aus. Eine fertige Ersatzkarte spart den Abend. | *kein Preis recherchiert* *(pi-shutdown-boot.md §3.5)* |
| **Dichtmaterial**: Moosgummi, steife Platte, Dämmwolle – hitzefest | Hohlraum um die Armaturenbrett-Lautsprecher abdichten (05 §7) | unter 20 € *(kangoo-speakers.md §5)* |
| **Messmikrofon** | Einmessen (09). miniDSP UMIK-1 (USB, mit Kalibrierdatei) oder Dayton iMM-6 (Klinke) | ca. 100–130 € (Preis im Bericht ungeprüft) / 30–40 € *(kangoo-speakers.md §4.5)* |
| Schutzbeschaltung Lenkrad: je Leitung 1 kΩ, 10 nF, BAT54S; 3× 10 kΩ | nur für Stufe 3 (06) | Cent-Beträge |
| USB-Strommessadapter | Stromaufnahme von Pi und Display messen | *kein Preis recherchiert* |

---

## 4. Optional

| Teil | Wann | Richtwert laut Recherche |
|---|---|---|
| **USB-DAC** (z. B. Apple USB-C-Kopfhöreradapter; nur 48 kHz – passt) | **nur** wenn der Takt-Test des WM8960 unsauber ist (05 §2). Der WM8960 bleibt dann für die Mikrofone. Die EU-Version des Apple-Adapters liefert eventuell nur ca. 0,5 Vrms (im Bericht unbelegt). | 10–15 € *(audio-chain.md §2.4, §5)* |
| **10-cm-Koaxiallautsprecher**, Einbautiefe um 41–43 mm (z. B. Kenwood KFC-S1066, Audison APX 4, Alpine SPG-10C2, Pioneer TS-1001I) | wenn die Originale defekt sind oder nach dem Einmessen nicht reichen. **Vorher** freie Tiefe und Magnetbreite messen (03 §5). | 45–100 € pro Paar *(kangoo-speakers.md §5, Gegenprüfung)* |
| **Aktiver Untersitz-Subwoofer** | für echten Bass; Platz unter den Sitzen ist **nicht** gemessen (12 §1) | 130–200 € |
| Alubutyl-Dämmung | Feinschliff nach allem anderen | 30–100 € |
| USB-GPS-Maus | Tempo-Lautstärke (12 §4) | 10–20 € |
| Massetrennfilter (Übertrager in der Audioleitung) | **letztes Mittel** gegen Lichtmaschinenpfeifen | 10–20 € *(car-power.md §7.2)* |
| Einstellbares 12-V-Zeitrelais (Abfallverzögerung) | einfachere Alternative zur Zwei-Relais-Schaltung (04 §7) | 4–15 € |
| RTL-SDR-Stick + Antennenadapter | DAB+ als Offline-Radio (12 §5) | 15–45 € + 3–10 € |

Fertige Stromversorgungs-Aufsätze, falls du nicht selbst löten willst (im Bericht nur
verglichen, nicht getestet): CarPiHAT (77,60 £), Witty Pi 4 (32,70 £). Beide belegen die
Stiftleiste – vor dem Kauf gegen den WM8960-HAT prüfen. *(car-power.md §5.2)*

---

## 5. Was du NICHT kaufen musst

- Kein neuer DAC „für besseren Klang“: Das Fahrgeräusch überdeckt den Unterschied
  *(audio-chain.md §5.2)*.
- Kein „Powercap“ (großer Pufferkondensator) gegen Störungen – laut Bericht nutzlos
  *(car-power.md §7.2 [F])*.
- Keine hinteren Lautsprecher: lohnt für den Fahrerplatz nicht *(kangoo-speakers.md §5)*.
- Keine Stromdiebe (Schneidklemm-Abzweiger) im Strompfad *(car-power.md §2.4)*.

## Ergebnis prüfen

- [ ] Kapitel 03 ist ausgefüllt, **bevor** Wandler, Verstärker und Lautsprecher bestellt werden.
- [ ] Beim Relaismodul steht „High-Level-Trigger“ in der Beschreibung oder es hat eine Brücke.
- [ ] Für jede Plusleitung ist ein Sicherungshalter eingeplant.
- [ ] Der StromPi bleibt in der Schublade.
