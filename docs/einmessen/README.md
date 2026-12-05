# Einmessen: Lautsprecher mit dem eigenen Mikrofon abgleichen

Der Soundpi spielt einen Messton über jeden Lautsprecher, nimmt ihn mit einem Mikrofon auf und
berechnet daraus Frequenzgang, Pegel, Laufzeit und Polung. Daraus schlägt er Filter vor, die du
ansiehst und mit einem Tipp übernimmst. Ort: **Klang → Einmessen** (im Auto nur im Stand).

Du brauchst kein Messmikrofon, um anzufangen. Was mit welchem Mikrofon geht:

| Aufgabe | altes Mikrofon ohne Kalibrierung | mit Korrekturkurve / Messmikro |
|---|---|---|
| Pegel aller Lautsprecher angleichen | ja | ja |
| Laufzeit (Abstand) ausgleichen | ja | ja |
| Polung prüfen (verpolt angeschlossen?) | ja | ja |
| links/rechts gleich machen | ja | ja |
| Dröhnfrequenzen im Bass finden und senken | ja (unter ca. 300 Hz) | ja |
| Vorher/Nachher vergleichen | ja | ja |
| „richtiger“ Klang über den ganzen Bereich (Zielkurve) | nur grob | ja |

Der Grund: Die ersten sechs Aufgaben vergleichen Lautsprecher **miteinander** – der Eigenklang
des Mikrofons kürzt sich heraus. Nur für die letzte muss man wissen, wie das Mikrofon selbst klingt.

## 1 Welches alte Mikrofon?

| Mikrofon | Eignung | Anschluss |
|---|---|---|
| **Elektret-Kugelkapsel** (kleine runde Kapsel, Ansteck-/Konferenzmikro, alte Kapsel aus Telefon/Rekorder) | **bestes Altteil**: etwa 50 Hz–10 kHz brauchbar gerade | USB-Soundkarte mit Mikrofon-Eingang (5–15 €), „AGC/Auto-Gain“ aus |
| Mikrofone des WM8960-HAT | gut für Bass, Pegel, Laufzeit; sitzen aber fest am Pi | nichts nötig (`mic`) |
| Dynamisches Gesangsmikro (SM58-Klasse, XLR) | nur relative Aufgaben; mit Kurve „dynamisch-gesang“ grob nutzbar. Richtmikro: im Bass zu leise, Höhen betont | USB-Interface mit Mikrofon-Vorverstärker (z. B. UMC204HD/404HD im Koffer) |
| Reporter-/Kassettenrekorder-Mikro | Pegel, Laufzeit, Polung | je nach Stecker: USB-Soundkarte oder Interface |
| PC-Headset, Webcam | ungeeignet (Rauschunterdrückung, automatische Verstärkung) | – |
| Smartphone | nur zur Plausibilität | – |

Wenn du später doch eines kaufst: Messmikrofon mit **eigener Kalibrierdatei** (z. B. Dayton iMM-6C
ca. 40 €, miniDSP UMIK-1 gebraucht ca. 100 €) oder einfaches Messmikro ohne Datei (Behringer
ECM8000 / t.bone MM-1, gebraucht 15–30 €, braucht 48 V Phantomspeisung vom Interface).

Einstellen: **Einmessen → Mikrofon**: Aufnahmegerät, Kanal und Korrekturkurve wählen.
In der Konfiguration entspricht das `[measure] mic_device`, `mic_channel`, `calibration`.

## 2 Korrekturkurven (Kalibrierung)

| Kurve | Bedeutung | Vertrauen |
|---|---|---|
| `flat` | keine Korrektur | – |
| `elektret-kugel`, `wm8960-mems`, `dynamisch-gesang` | typischer Verlauf dieser Bauart, ±3 dB und mehr | grob |
| eigene Datei | Kalibrierdatei eines Messmikros (Text: Frequenz, dB) – unter **Mikrofon → Datei laden** | genau |
| selbst abgeleitet | siehe unten | gut bis ca. 10 kHz |

Der automatische Vorschlag korrigiert nur dort, wo die Kurve gültig ist. Mit einer groben Kurve
bleibt er vorsichtig (Bass und Mitten), mit einer genauen nutzt er den ganzen Bereich.

### Eigenes Mikrofon einmalig gegen ein geliehenes Messmikro kalibrieren

Die beste Methode ohne Labor – einmal 15 Minuten, gilt danach für immer:

- [ ] Eine Box, etwa 40 cm Abstand, auf Höhe des Hochtöners. Stativ oder Bücherstapel.
- [ ] Geliehenes Messmikro samt seiner Kalibrierdatei: messen (**Einmessen → Messen**).
- [ ] Eigenes Mikrofon **an exakt dieselbe Stelle** (auf wenige Millimeter): messen.
- [ ] **Mikrofon → Kalibrieren**: beide Messungen wählen, Namen vergeben („Mein Elektret“).

Der Soundpi speichert den Unterschied als Korrekturkurve für dein Mikrofon.

## 3 Messen – Schritt für Schritt

1. **Ruhe herstellen.** Fenster zu, Lüfter/Motor aus. Musik pausiert der Soundpi selbst.
2. **Pegel prüfen** (Taste „Pegel prüfen“): spielt Rauschen, zeigt Störabstand. Grün ab ca. 40 dB.
   Zu leise → Messpegel erhöhen oder Mikrofon-Verstärkung am Interface aufdrehen. „Übersteuert“ →
   Verstärkung zurück. Der Messton beginnt leise; nie mit voller Lautstärke starten.
3. **Lautsprecher wählen und messen.** Ein Durchlauf dauert etwa 5 Sekunden (kurzer Zwitscherton
   als Zeitmarke, dann ein Ton, der von tief nach hoch gleitet).
4. **Mehrere Positionen.** Für Klangkorrektur 5–9 Messungen rund um den Hörplatz (±30 cm), der
   Soundpi mittelt sie. Für Laufzeit und Pegel genügt eine Messung am Hörplatz je Lautsprecher.
5. **Angleichen** (Taste „Laufzeit und Pegel“): zeigt je Lautsprecher Verzögerung, Pegel und ob
   einer verpolt ist; „Übernehmen“ trägt die Werte ein. Der am weitesten entfernte Lautsprecher
   bleibt bei 0 ms, die näheren werden verzögert.
6. **Zielkurve wählen und Vorschlag ansehen.** Du siehst Messung, Ziel und das erwartete Ergebnis.
7. **Übernehmen** und **Kontrollmessung** („mit Korrektur messen“). Erst wenn die Kontrolle passt
   und es dir beim Hören gefällt, als Profil speichern.

| Zielkurve | Für |
|---|---|
| Flach | Nahfeld, Abhören, Beschallung im Freien |
| Warm | Wohnraum: etwas mehr Bass, sanft fallende Höhen |
| Auto | mehr Bass gegen Fahrgeräusch, fallende Höhen |
| PA | flach, Bereich unter dem Hochpass ausgespart |

## 4 Wo das Mikrofon hin gehört

| Ort | Aufbau |
|---|---|
| Wohnraum | Hörplatz, Ohrhöhe, Mikrofon zeigt nach oben; 5–9 Punkte im Umkreis von 30 cm |
| Auto | Kopfposition des Fahrers, 6 Punkte rund um die Kopfstütze; Türen und Fenster zu, Motor und Lüftung aus, Sitz in Fahrstellung; links und rechts getrennt messen |
| Veranstaltung/PA | Mikrofon **auf den Boden legen** (vermeidet die Bodenreflexion), 2–4 m vor der Box, auf Achse; nur breite Korrekturen übernehmen |
| Einzelne Box prüfen | 40–50 cm vor dem Hochtöner – zeigt die Box, nicht den Raum |
| Aktive Weiche | jedes Chassis einzeln im Nahbereich; der Hochtöner-Kanal behält dabei immer seinen Hochpass |

## 5 Was der Vorschlag tut – und was nicht

- Er **senkt Überhöhungen** (bis −12 dB) und hebt nur wenig an (höchstens +3 dB).
- Schmale Einbrüche füllt er **nicht** auf: Das sind Auslöschungen im Raum, mehr Leistung ändert
  daran nichts und kostet nur Verstärkerreserve.
- Im Bass arbeitet er schmal (Raummoden), darüber nur breit.
- Unterhalb der Grenze, ab der die Box von selbst abfällt, hebt er nicht an – das würde den
  Tieftöner überlasten.
- Er ändert nur die Korrekturfilter (PEQ). Dein Geschmacks-Equalizer und die Presets bleiben
  unberührt und wirken zusätzlich.

Faustregeln fürs Nachbessern von Hand:

- Erst Hochpass und Pegel/Laufzeit, dann Bass-Dröhnen, dann der Rest.
- Lieber drei breite Filter als zehn schmale.
- Stimmt die Kontrollmessung, klingt es aber dünn: Zielkurve „Warm“ statt „Flach“.
- Übersteuerungs-Anzeige beachten; der Soundpi nimmt bei Anhebungen automatisch Pegel zurück.

## 6 Grenzen

- Ein unkalibriertes Mikrofon kann den Klang verschlechtern, wenn man ihm über den ganzen Bereich
  glaubt. Deshalb die Stufen oben einhalten.
- Mikrofon und Ausgabe hängen oft an verschiedenen Geräten (USB-Mikro, DAC am Pi) mit leicht
  unterschiedlichem Takt. Die Zeitmarke im Messsignal gleicht das aus; Laufzeiten sind deshalb
  **relativ** zwischen den Lautsprechern richtig, nicht als absolute Zahl.
- Auf echter Hardware noch offen: Eigenrauschen der HAT-Mikrofone, Verhalten billiger
  USB-Soundkarten (automatische Verstärkung), Messung durch die Loopback-Kette.
