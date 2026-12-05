# 03 – Fahrzeug prüfen (vor Kauf und Einbau)

**Was:** Messlisten zum Ausfüllen – am eigenen Kangoo, mit Multimeter, Maßband und einer
1,5-V-Batterie.
**Warum:** Die Recherche stützt sich auf Foren, Händlerseiten und einzelne Fahrzeuge. Aderfarben
und Belegungen weichen zwischen Baujahren ab. **Nie nach Farbe anschließen, immer messen.**
*(kangoo-radio.md §2.1: Die Fahrzeugfarben sind genau umgekehrt zur Zubehör-Konvention –
im Kangoo laut Bericht Rot = Dauerplus, Gelb = geschaltet; bei Nachrüstadaptern meist andersherum.)*

Drucke dieses Kapitel aus und trage die Werte ein.

---

## 0. Vorbereitung und Sicherheit

- [ ] Radio-Code des Werksradios bereitlegen, falls du es je wieder einbauen willst [A].
- [ ] Zum **Ausbauen und Abstecken**: Zündung aus, Schlüssel ab.
- [ ] Zum **Messen von Spannungen** muss die Batterie angeschlossen sein. Dann: keine blanken
      Messspitzen zwischen zwei Kontakte rutschen lassen; Messspitzen bis auf 2 mm mit
      Schrumpfschlauch isolieren.
- [ ] Minus-Messspitze immer an einen **blanken Karosseriepunkt** (Schraube), nicht an A8 –
      A8 wird selbst geprüft.
- [ ] **Gelbe Stecker und Leitungen (Airbag, Gurtstraffer) nicht messen, nicht abziehen.**
      *(steering-remote.md §7; kangoo-speakers.md Gegenprüfung)*

Radio ausbauen *(kangoo-radio.md §4 [F])*: vier Löcher in der Radiofront, zwei U-förmige
Ausziehbügel einstecken (oder vier Nägel 3 mm × 6–8 cm), Radio herausziehen. Der ISO-Block
sitzt laut Bericht hinten links und liegt quer; das Fahrzeugkabel ist kurz.

---

## 1. Welche Radio-/Display-Variante?

| Frage | Befund |
|---|---|
| Erstzulassung / Produktionsmonat (Typschild, Fahrzeugschein) | ________ |
| Aufdruck auf dem Werksradio („Tuner List“ / „Update List“ / anderes) | ________ |
| Separates Display oben auf dem Armaturenbrett vorhanden? | ja / nein |
| Was zeigt das Display? (Uhr / Außentemperatur / Radiotext) | ________ |
| **Sitzen im Display Warnlampen (Gurt, Airbag)?** | ja / nein |
| Gelber kleiner Stecker (Mini-ISO C1) am Radio gesteckt? | ja / nein |
| Stecker am Display: zwei 15-polige (grau + rot) oder ein 24-poliger? (nur ansehen, wenn die Haube ohnehin ab ist – Torx T20) | ________ |
| Lenkstock-Fernbedienung (Bedien-„Satellit“ an der Lenksäule) vorhanden? | ja / nein |
| Radio mit AUX-Eingang? | ja / nein |

Einordnung *(kangoo-radio.md §1; steering-remote.md §4)*:

- **Tuner List** (bis ca. 09/2005, Grenze unsicher [F]): Display hängt über einen langsamen
  Datenbus mit 5-V-Pegeln am gelben Stecker C1. Die Lenkradtasten gehen an den **roten**
  Displaystecker.
- **Update List** (ab ca. 09/2005): CAN zwischen Radio und Display. Für die
  Lenkradfernbedienung nach dieser Anleitung **nicht** geeignet.
- Enthält das Display Warnlampen: **niemals** abstecken oder stilllegen.
- Das Display bleibt in jedem Fall angeschlossen. Ohne Werksradio zeigt es laut Bericht
  weiter die Uhr (und die Außentemperatur, falls ein Fühler da ist) [F].

---

## 2. ISO-Stecker A (Strom) – in allen Schlüsselstellungen

Erwartung laut Recherche *(kangoo-radio.md §2.1 [F] – an einem Fahrzeug gemessen, Farben
„können abweichen“)*:

| Kammer | Erwartete Funktion | Erwartete Farbe [F] |
|---|---|---|
| A1 | Geschwindigkeitssignal – meist leer | – |
| A2 | leer | – |
| A3 | Stummschaltung – leer | – |
| A4 | **+12 V Dauerplus** | rot |
| A5 | Antenne/Remote-Ausgang – leer | – |
| A6 | Beleuchtung (Standlicht) | orange |
| A7 | **+12 V geschaltet (Zubehör-Plus)** | gelb |
| A8 | **Masse** | schwarz |

Die Kammernummern sind am Steckergehäuse eingeprägt. ⚠ **Am Fahrzeug messen** – Spannung
gegen Karosserie, Radio abgesteckt:

| Kammer | Aderfarbe (tatsächlich) | Schlüssel ab | Zubehör-Stellung | Zündung an | Motor läuft | Licht an |
|---|---|---|---|---|---|---|
| A1 | | V | V | V | V | V |
| A2 | | V | V | V | V | V |
| A3 | | V | V | V | V | V |
| A4 | | V | V | V | V | V |
| A5 | | V | V | V | V | V |
| A6 | | V | V | V | V | V |
| A7 | | V | V | V | V | V |
| A8 | | V | V | V | V | V |

- [ ] A8 gegen Karosserie: Widerstand ________ Ω (erwartet nahe 0 Ω; bei abgezogenem Schlüssel
      messen).
- [ ] A4 hat **immer** Spannung, auch 10 Minuten nach dem Abschließen: ja / nein
- [ ] A7 ist bei abgezogenem Schlüssel **spannungslos** (0 V): ja / nein
- [ ] A6 führt nur bei eingeschaltetem Licht Spannung: ja / nein
      (Im Forum gab es einen Fall mit vertauschten Kammern A5/A6 auf dem Standlicht –
      *kangoo-radio.md §2.1*.)
- [ ] Ladespannung bei laufendem Motor an A4: ________ V (erwartet 13,8–14,7 V [A],
      *car-power.md §9*)

### 2.1 Verhalten beim Anlassen – das Wichtigste in diesem Kapitel

A7 ist Zubehör-Plus und wird **beim Anlassen unterbrochen**, beim Abschalten eventuell
mehrfach *(kangoo-radio.md §2.2 [F])*. Davon hängen Wandler-Wahl und Entprellzeit ab.

Zu zweit messen. Multimeter mit Min/Max-Speicher hilft; ohne: Handy-Video von der Anzeige.

| Messung | Wert |
|---|---|
| A7: Wie lange ist die Spannung beim Anlassen weg? | ca. ________ s |
| A7: Fällt sie beim Zurückdrehen des Schlüssels mehrfach ab? | ja / nein |
| A4: kleinste Spannung beim Anlassen (Min-Speicher) | ________ V |
| A4: dasselbe bei kaltem Motor am Morgen | ________ V |

Hinweis: Ein Multimeter erfasst sehr kurze Einbrüche (Millisekunden) nicht zuverlässig [A].
Die Norm rechnet mit Einbrüchen bis 3 V für 15 ms, danach 5–9,5 V *(car-power.md §1.1,
dort aus einer Zusammenfassung der ISO 16750-2 [B])*; ein Forenbeitrag nennt für den Kangoo
„teils bis auf etwa 3 V“ ohne Messprotokoll *(kangoo-radio.md §2.2 [F])*. Zeigt dein Messgerät
schon unter 9 V, scheidet ein Wandler mit Abschaltung bei 8,5 V aus (04 §2).

---

## 3. Sicherungen

Sicherungskasten: Innenraum links unter dem Armaturenbrett *(kangoo-radio.md §5)*.
Erwartung laut Recherche [B/F]:

| Sicherung | Erwartet | Laut Legende in deinem Deckel | Gesteckter Wert | Was hängt noch daran? |
|---|---|---|---|---|
| F2 | 10 A – Dauerplus Radio (**geteilt** mit anderen Verbrauchern) | | A | |
| F25 | 15 A – Zubehör-Plus (**geteilt**) | | A | |
| F31 | Beleuchtung (A6) | | A | |
| F4 | 30 A – vorgelagert | | A | |

- [ ] Probe: F2 ziehen → A4 spannungslos? ja / nein. F25 ziehen → A7 spannungslos? ja / nein.
- [ ] Welche Verbraucher fallen mit F2 noch aus? ________________
- [ ] **Nie** eine Werkssicherung gegen eine größere tauschen.

Leitungsquerschnitt am Radiostecker: Die Recherche fand **keine Quelle**. Grobe Schätzung über
den Kupferdurchmesser (ohne Isolierung) **[R]**, d = 2·√(A/π):

| Querschnitt | Kupferdurchmesser rechnerisch |
|---|---|
| 0,75 mm² | ca. 1,0 mm |
| 1,0 mm² | ca. 1,1 mm |
| 1,5 mm² | ca. 1,4 mm |
| 2,5 mm² | ca. 1,8 mm |

Litzen sind etwas dicker als der Rechenwert. Befund A4: ca. ______ mm², A8: ca. ______ mm².

---

## 4. ISO-Stecker B (Lautsprecher)

Belegung nach ISO-Norm *(kangoo-radio.md §2.3 [B]; Aderfarben am Fahrzeug **nicht** belegt)*:

| Kammern | Lautsprecher |
|---|---|
| B1 (+) / B2 (−) | hinten rechts |
| B3 (+) / B4 (−) | vorn rechts |
| B5 (+) / B6 (−) | vorn links |
| B7 (+) / B8 (−) | hinten links |

⚠ **Am Fahrzeug messen** – Radio abgesteckt, Zündung aus:

| Paar | Kammern bestückt? | Aderfarben | Widerstand zwischen den beiden | Durchgang gegen Karosserie? (muss „nein“ sein) | Welcher Lautsprecher knackt bei der 1,5-V-Probe? |
|---|---|---|---|---|---|
| B1/B2 | | | Ω | | |
| B3/B4 | | | Ω | | |
| B5/B6 | | | Ω | | |
| B7/B8 | | | Ω | | |

**1,5-V-Probe:** Batterie ganz kurz (antippen) an ein Paar halten. Der zugehörige Lautsprecher
knackt. Bewegt sich die Membran dabei **nach außen**, liegt der Pluspol der Batterie an der
Plus-Ader. Ohne Sicht auf die Membran: Polarität später mit dem Testsignal prüfen (09 §1).

Einordnung des Widerstands *(kangoo-speakers.md, Gegenprüfung – korrigierte Bereiche)*:

| Gemessen (Gleichstrom) | Typ |
|---|---|
| ca. 1,6–2 Ω | 2-Ω-Lautsprecher |
| ca. 3,0–3,8 Ω | 4-Ω-Lautsprecher |
| ca. 6–7 Ω | 8-Ω-Lautsprecher |
| unendlich | Leitung offen oder Lautsprecher defekt/nicht vorhanden |

Dass die Originale 4 Ω haben, ist eine **Annahme**. Durchgang gegen Karosserie an einem
Lautsprecherpol wäre ein Ausschlusskriterium für Brückenverstärker – dann erst den Fehler suchen.

Hintere Leitungen: drei verschiedene Farbberichte und zwei Verlegevarianten; bei einem
Fahrzeug von 07/2005 (ein einzelnes Auto) gab es nur vorn Lautsprecher, die linke hintere
Leitung war vorhanden, die rechte endete an einem Stecker beim Beifahrersitz
*(kangoo-speakers.md §2.2, Gegenprüfung [F, Einzelfall])*. Für diese Anleitung genügen die
vorderen.

---

## 5. Lautsprecher vorn (10 cm, oben im Armaturenbrett)

Abdeckung ist geclipst, darunter vier Kreuzschlitzschrauben *(kangoo-speakers.md §1 [F])*.

| Messung | links | rechts | Richtwert laut Recherche |
|---|---|---|---|
| Lautsprecher vorhanden, Membran/Sicke heil? | | | – |
| Widerstand direkt am Lautsprecher | Ω | Ω | siehe Tabelle oben |
| Durchmesser der Öffnung | mm | mm | ca. 92–94 mm |
| **Freie Tiefe** ab Auflagefläche bis zum ersten Hindernis | mm | mm | Richtwert ≈ 45 mm, keine harte Grenze (46/47 mm wurden als passend berichtet) |
| Platz für den Magneten seitlich (Durchmesser) | mm | mm | – |
| Stecker: Breite der Flachstecker Plus / Minus | mm | mm | 4,8 mm berichtet / 2,8 mm |
| Aderfarben Plus / Minus | | | nicht belegt |
| Ist der Raum hinter dem Lautsprecher offen zum Armaturenbrett? | | | meist ja – siehe 05 §7 |
| Separate Hochtöner vorhanden? | | | ab Werk nicht belegt |

---

## 6. Lenkstock-Fernbedienung (nur wenn vorhanden und gewünscht)

Nur Sichtprüfung in diesem Schritt; die eigentliche Messung steht in [06](06-lenkradfernbedienung.md) §3.

| Frage | Befund |
|---|---|
| Wie viele Adern führt das Kabel des Satelliten? (erwartet 6) | |
| Aderfarben (erwartet laut Bericht grün/blau/gelb und schwarz/braun/rot [F]) | |
| Wo endet das Kabel: gelber Stecker am Radio / roter Stecker am Display / anderes | |

---

## 7. Einbaumaße

| Messung | Wert | Wozu |
|---|---|---|
| Radioöffnung Breite × Höhe | mm × mm | Norm: 180 × 50 mm *(car-hmi-legal.md §4)* |
| **Tiefe des Schachts** bis zum ersten Hindernis | mm | Recherche: keine Angabe gefunden. Passt der Pi mit HAT hinein? |
| Was liegt **direkt über** der Öffnung (40 mm)? | | Das Display ist 133 mm hoch, die Öffnung 50 mm – es verdeckt je ca. 40 mm darüber und darunter. |
| Was liegt **direkt unter** der Öffnung (40 mm)? | | Schalter, Lüftungsdüsen, Heizungsregler dürfen nicht verdeckt werden. |
| Ablagefach über dem Radio vorhanden? Innenmaße | mm | Einbauvariante B (07 §1) |
| Beifahrer-Airbag vorhanden? Wo ist seine Klappe? | | Dort nichts montieren. |
| Abstand Augen → geplanter Displayort | cm | Lesbarkeit |
| Blickwinkel nach unten/seitlich aus der Fahrposition | ° | Ziel: unter ca. 30° *(car-hmi-legal.md §4)* |
| Mit angelegtem Gurt bequem erreichbar? | ja / nein | |
| Spiegelt die Stelle in der Sonne? (Handy als Attrappe hinhalten) | ja / nein | |
| Platz für Verstärker und Wandler (hinter/unter dem Radio, belüftet) | | |
| Freie Höhe unter Fahrer-/Beifahrersitz, gelbe Stecker dort? | mm, ja / nein | nur für einen späteren Subwoofer; gelbe Stecker nicht anfassen |
| Antennenstecker-Typ am Radio | | nur für späteres DAB+ |

Maße des Displays *(car-hmi-legal.md §3.1 [B])*: Platine 165 × 133 mm, sichtbare Fläche ca.
154 × 86 mm.

---

## 8. Ruhestrom – vorher

Damit du später beweisen kannst, dass der Umbau die Batterie nicht leert.

1. Alles aus, Schlüssel ab, Türen zu (Türkontakt ggf. von Hand drücken), Motorhaube offen.
2. Multimeter im **10-A-Bereich** zwischen Batterie-Minuspol und abgenommene Masseklemme.
3. Ca. 25 Minuten warten, bis die Steuergeräte schlafen. Erst dann ablesen.
4. **Währenddessen keine Tür öffnen, keine Zündung einschalten** – die Stromspitze kann die
   Sicherung des Multimeters auslösen.

| Messung | Wert |
|---|---|
| Ruhestrom nach ca. 25 min, **vor** dem Umbau | mA |
| Batterie: Kapazität laut Aufdruck | Ah |
| Batterie: Alter | Jahre |

Einordnung *(car-power.md §6, ADAC [B])*: üblich sind 5–40 mA. Bei 0,45 A startet ein Auto
nach etwa fünf Tagen nicht mehr. Der Kangoo hat ab Werk eine kleine Batterie (Beispiel 36 Ah,
*kangoo-radio.md §5 [F]*).

---

## 9. Am Gerät prüfen (auf dem Tisch, vor dem Kauf der Kleinteile)

| Prüfung | Befund |
|---|---|
| Schleift der WM8960-HAT alle 40 Stifte nach oben durch (Stiftleiste oben auf dem HAT)? Sonst wird eine Stapelleiste gebraucht. *(steering-remote.md §9 – unbelegt)* | ja / nein |
| Aufdruck auf dem Quarzoszillator des HAT (24.000 oder 12.288) | |
| Stromaufnahme des Displays an 5 V bei voller Helligkeit | A |
| Funktioniert Touch, wenn das Display über „Power“ fremdgespeist wird und „Touch“ am Pi steckt? | ja / nein |
| Stromaufnahme des Pi unter Last (Musik + Oberfläche) | A |

## Ergebnis prüfen

- [ ] Tabelle 2 (ISO A) ist vollständig – du weißt, welche Kammer Dauerplus, Zubehör-Plus,
      Masse und Licht ist.
- [ ] Du kennst die kleinste Spannung beim Anlassen und die Dauer der A7-Unterbrechung.
- [ ] Du weißt, welche Lautsprecherpaare belegt sind, welchen Widerstand sie haben und dass
      kein Pol an Masse liegt.
- [ ] Du weißt, ob dein Fahrzeug Tuner List oder Update List hat.
- [ ] Der Ruhestrom vor dem Umbau ist notiert.
- [ ] Die freie Einbautiefe für Lautsprecher und Schacht ist gemessen.
