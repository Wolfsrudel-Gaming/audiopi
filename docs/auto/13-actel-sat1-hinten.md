# 13 – Die zwei actel SAT 1 hinten anbinden

**Was:** Die beiden ausgesonderten HiFi-Satelliten **actel SAT 1** (4 Ω, 60 W Nenn / 80 W Musik,
Federklemmen, geschlossenes Gehäuse – alles vom Typenschild) werden die hinteren Lautsprecher
im Kangoo. Vorn bleiben die 10-cm-Werksplätze im Armaturenbrett.

**Warum so:** Das vorhandene Radio (Renkforce RF-ARA-300) hat vier Endstufen, zwei davon liegen
im Kangoo ab Werk brach, weil hinten keine Lautsprecher sitzen. 4 Ω ist genau die Impedanz,
für die solche Radios ausgelegt sind. Die SAT 1 sind dafür gebaut, an einem Subwoofer zu
hängen: wenig Tiefbass, aber robust und lauter als jeder 10-cm-Werkslautsprecher. Material
neu: ca. 10–25 € (Kabel, Klemmen, Winkel).

> Nicht am Fahrzeug erprobt. Was am Auto oder an den Boxen erst zu messen ist, trägt
> ⚠. Legende zur Gewissheit siehe [README](README.md#wie-sicher-sind-die-angaben-legende).

---

## Reihenfolge

| Schritt | Dauer | Ergebnis |
|---|---|---|
| 1 Boxen auf dem Tisch prüfen | 30 min | beide spielen, Widerstand ≈ 3–3,5 Ω, Sicken heil |
| 2 Hintere Leitungen am Radio prüfen | 30 min | klar, ob ISO B1/B2 und B7/B8 bis nach hinten gehen |
| 3 Platz wählen (A/B/C unten) | Probehören | Ort steht, nichts Wichtiges verdeckt |
| 4 Kabel legen | 1–2 h | 2 × 1,5 mm² vom Schacht nach hinten, Polung gleich |
| 5 Boxen befestigen | 1 h | fest, kein Klappern, keine Kante zum Kopf |
| 6 Radio einstellen, hören | 20 min | Fader, BAS, Polung geprüft |
| 7 Später: Weg B mit eigenem Verstärker + Klangprozessor | – | Hochpass, Laufzeit, Einmessen |

---

## 1. Boxen auf dem Tisch prüfen

- [ ] **Sichtprüfung:** Frontbespannung ab (meist gesteckt). Schaumstoffsicken der Tieftöner
      sanft drücken – zerbröselt oder reißt die Sicke, muss sie erneuert werden (Sickensatz
      10–20 €, Hersteller egal, passend zum Chassisdurchmesser) **[A]**. Gummisicken halten
      meist. Durchmesser der Chassis und Außenmaße der Box notieren ⚠.
- [ ] **Widerstand:** Multimeter (Ω) an die Federklemmen. Erwartung je Box ca. 3,0–3,8 Ω
      (= 4-Ω-Box, Einordnung wie 03 §4). Unendlich = Kabelbruch, Weiche oder Chassis
      defekt; unter 2,5 Ω = Chassis verdächtig ⚠.
- [ ] **Weiche:** Auf der Rückseite der Klemmen oder hinter dem Tieftöner sitzt die
      Frequenzweiche. Bipolare Elkos aus den 80ern/90ern driften; wenn eine Box dumpf oder
      leise klingt, Kapazität nachmessen oder gleichwertig ersetzen (Folienkondensator,
      gleiche µF, ≥ 50 V) **[A]**. Vorerst nur notieren, nicht tauschen.
- [ ] **Hörprobe:** An irgendeinem Verstärker (Zimmeranlage, Koffer) beide Boxen nacheinander
      mit demselben Stück, mittlere Lautstärke. Kratzen beim leisen Wobbeln (Sinus 40–60 Hz)
      = Schwingspule schleift → Chassis aussortieren.
- [ ] **Polung merken:** Rote Klemme = Plus. 1,5-V-Probe (03 §4): Membran geht nach außen,
      wenn Plus an rot liegt. Stimmt das bei beiden, ist alles normal.
- [ ] **Gewicht:** Box auf die Waage – das entscheidet über die Befestigung (Abschnitt 5).

---

## 2. Hintere Leitungen am Radio prüfen

Das RF-ARA-300 liefert hinten rechts auf **ISO B1 (+) / B2 (−)** und hinten links auf
**B7 (+) / B8 (−)** *(ISO-Norm, 03 §4)*. Ob diese vier Kammern am Kangoo-Stecker überhaupt
bestückt sind und ob die Adern bis nach hinten reichen, ist offen: Bei einem Fahrzeug von
07/2005 war die linke hintere Leitung vorhanden, die rechte endete an einem Stecker beim
Beifahrersitz *(03 §4, [F, Einzelfall])*.

⚠ **Am Fahrzeug messen** (Radio herausgezogen, Zündung aus, Fahrzeugseite des ISO-B-Steckers):

| Paar | Kammern bestückt? | Widerstand (ohne Lautsprecher: unendlich erwartet) | Durchgang zum Ende der Ader hinten? |
|---|---|---|---|
| B1/B2 (hinten rechts) | | | |
| B7/B8 (hinten links) | | | |

Dazu hinten im Fahrzeug (Seitenverkleidung, hinter der Sitzbank, Radkasten) nach losen
Steckern oder Kabelenden suchen und mit dem Multimeter auf Durchgang zum ISO-B-Stecker prüfen
(Hilfe: ein langes Stück Draht als Rückleitung).

Ergebnis → Entscheidung:

| Befund | Weg |
|---|---|
| **Beide Paare gehen bis hinten** | Werksleitung nutzen: hinten Adern verlängern, fertig. Querschnitt der Werksader prüfen – unter 1 mm² ist für 40 W an 4 Ω knapp, aber bei 3–4 m noch unkritisch **[R: 0,75 mm² Cu, 8 m Hin+Rück ≈ 0,19 Ω ≈ 5 % der 4 Ω]**. |
| **Nur eines oder keines** (wahrscheinlich) | **Eigene Leitung legen** (Abschnitt 4). Am Radio über einen **ISO-Zwischenstecker** (07 §5) anschließen: nicht am Fahrzeugkabel schneiden; die beiden hinteren Paare kommen aus dem Zwischenstecker direkt auf das neue Kabel. |
| Durchgang eines Lautsprecherpols gegen Karosserie | **nicht anschließen** – erst den Fehler suchen (Brückenendstufen vertragen das nicht, 03 §4). |

Am Radio selbst: Handbuch nach „Fader“, „Rear“ oder „Sub-Out“-Modus durchsehen. Manche
Radios schalten die hinteren Endstufen auf einen Subwoofer-Modus mit Tiefpass um ⚠ – das
muss **aus** sein, sonst spielen die SAT 1 nur dumpf.

---

## 3. Wo die Boxen hin sollen (A / B / C)

Zwei Dinge zählen: **Klang nach vorn zu den Köpfen** und **nichts, das bei einer Vollbremsung
fliegt oder beim Einsteigen im Weg ist.** Die SAT 1 sind Regalboxen, keine Einbaulautsprecher –
sie brauchen eine feste Halterung, nicht nur Klettband.

| | **A – Laderaum-Seitenwände, hinter der Rückbank/Trennwand** | **B – hinter den Vordersitzen, kniehoch an der B-Säule/Seitenwand, Front schräg nach vorn** | **C – oben hinten (Dachholm/Hutablage, Front nach vorn geneigt)** |
|---|---|---|---|
| Klang vorn | mittel – weit weg, Bass füllt den Raum | **gut** – nah, direkt, klare Ortung | gut, aber Höhen können „von oben“ stören |
| Kangoo-Praxis | Platz ist da; Ladegut darf nicht dagegen rutschen → Schutzbügel | Fußraum der Rücksitze wird enger; Sitzverstellung prüfen | nur wenn ein Holm/Querträger trägt – Blech des Dachs allein reicht nicht |
| Befestigung | Winkel an Seitenwand/Holm (Nietmuttern oder Blindnieten) | Konsole an Seitenwand oder Sitzkonsole; **nicht** an den Sitz selbst | Querträger oder stabile Ablage, zusätzlich Fangband |
| Rückbau | gut | gut | mittel (Bohrungen oben sichtbar) |
| Sicherheit | gut (unten, hinten) | Kanten gepolstert, nicht in Knie-/Kopfhöhe der Hinterbank-Mitfahrer | Masse hoch im Fahrzeug – bei Unfall kritisch, nur mit sehr fester Halterung |

**Empfehlung: B**, wenn hinten meist niemand mitfährt – klanglich am besten und einfach.
**A**, wenn die Rückbank oft besetzt ist oder das Auto als Transporter dient. **C nur** mit
tragendem Querträger. Vorher **Probehören:** Boxen mit zwei langen Kabeln an ein Radio/Koffer,
an den Wunschplätzen hinstellen (Decke als Unterlage), Fahrerplatz einnehmen, Fader
mittig, dann vergleichen. Zehn Minuten Probe ersparen ein Wochenende Umbau.

⚠ Kangoo-Variante klären: Kombi (Rückbank, Seitenfenster) oder Kastenwagen (Trennwand,
Blechseitenwände)? Beim Kastenwagen fällt C weg und A ist der natürliche Platz.

Was immer gilt (07 §5, §6):
- Nichts in der Nähe von gelben Leitungen (Airbag/Gurtstraffer), Gurtaufrollern,
  Gurtschlössern oder dem Tankeinfüllrohr (hinten rechts bei vielen Modellen ⚠).
- Keine Bohrung in den Boden ohne Blick darunter (Tank, Leitungen, Bremsleitungen).
- Keine Kante der Box in Kopf- oder Kniehöhe eines Sitzplatzes ohne Polsterung.
- Gehäuse spannt nicht gegen Verkleidungsteile (Knarzen); Filz zwischen Box und Blech.

---

## 4. Kabel legen

- [ ] **Kabel:** Lautsprecherlitze **2 × 1,5 mm²** (Markierung einer Ader für Plus), je Seite
      ca. 3–4 m, erst am Fahrzeug abmessen ⚠. 2,5 mm² bringt hier nichts mehr
      **[R: 1,5 mm², 8 m ≈ 0,1 Ω ≈ 2,5 % der 4 Ω]**.
- [ ] **Vom Schacht:** ISO-Zwischenstecker B, hintere Kammern B1/B2 und B7/B8 → Kabel.
      Verbindung mit isolierten Kfz-Flachsteckhülsen oder gelöteten, schrumpfschlauch-
      isolierten Stößen – keine Lüsterklemmen (07 §4).
- [ ] **Weg:** Unter der Mittelkonsole nach unten, dann **im Schweller** unter der
      Einstiegsleiste (Clips lösen, nicht reißen) nach hinten, hinter die Seitenverkleidung bis
      zur Box. Links und rechts getrennt führen. Nicht unter Teppich über Trittflächen, nicht
      über scharfe Blechkanten; Durchbrüche nur mit Gummitülle.
- [ ] **Abstand** zu Zündungs-/Stromleitungen des Pi (04) halten; kreuzen nur im rechten Winkel.
      Lautsprecherleitungen sind unkritisch gegenüber Brummen, aber die Pi-Leitungen nicht.
- [ ] **Fixieren** alle 20–30 cm mit Kabelbindern am Kabelbaum oder an Clips, nichts klappert.
- [ ] **Polung:** Markierte Ader = Plus = ISO B1/B7 = rote Federklemme. Vor dem Festziehen
      beide Seiten auf dieselbe Weise verdrahten; nach dem Anschluss mit der 1,5-V-Probe am
      Kabelende gegenprüfen (beide Membranen nach außen).
- [ ] **An der Box:** Federklemmen nehmen Litze bis ca. 2,5 mm²; Enden verzinnen oder
      Aderendhülse, kein einzelnes Haar quer zur anderen Klemme. Zugentlastung 10 cm vor der
      Box (Kabelbinder an der Halterung).
- [ ] **Beschriften:** HL+, HL−, HR+, HR− an beiden Enden (07 §5).
- [ ] **Reserve:** Ein Meter Kabel hinter der Verkleidung in Schlaufe, falls die Box später
      woanders hin soll.

---

## 5. Boxen befestigen

Richtwert: Eine 2–3-kg-Box erfährt bei einer Vollbremsung ca. 1 g, bei einem Aufprall ein
Vielfaches **[A]**. Halterung so auslegen, dass sie das **20- bis 30-fache des Boxengewichts**
hält – in der Praxis: zwei Metallwinkel mit je zwei M5/M6-Schrauben in Nietmuttern oder
durchgehende Schrauben mit großen Scheiben, kein Blech dünner als die Verkleidung allein
**[A, Faustregel; keine Zulassungsangabe]**.

- [ ] **Halterung an der Box:** Rückwand prüfen – oft gibt es Einschlagmuttern oder ein
      Gewinde für Wandhalter (Außenmaße notieren ⚠). Sonst zwei Winkel seitlich mit
      Holzschrauben ins MDF (Spanplatte: Schrauben kurz, vorbohren, Holzleim auf die Schraube).
      Das Gehäuse bleibt geschlossen – jede Bohrung ins Innenvolumen abdichten.
- [ ] **Halterung am Fahrzeug:** Nietmuttern (M5/M6) in Holm oder Seitenwand, oder vorhandene
      Gewinde (Zurrösen im Laderaum, Sitzkonsolen-Schrauben nur, wenn die Schraube in gleicher
      Länge und Güte ersetzt wird ⚠ – im Zweifel nicht).
- [ ] **Ausrichtung:** Front leicht nach vorn/oben zu den Köpfen gedreht (10–20°). Beide
      Boxen gleich weit von der Mitte, gleiche Höhe – sonst wandert die Stereomitte.
- [ ] **Entkoppeln:** 3–5 mm Filz oder Moosgummi zwischen Winkel und Box und zwischen Winkel
      und Blech. Kein Dröhnen der Seitenwand: Hand drauflegen bei Bass – vibriert sie, ein
      Stück Bitumenmatte (Alubutyl) hinter die Verkleidung.
- [ ] **Fangband:** Bei Variante C zusätzlich eine Schlaufe (Zurrband) um die Box an einen
      zweiten Punkt.
- [ ] **Ladungssicherung:** Bei A ein Bügel oder Brett vor der Box, damit Ladegut nicht gegen
      die Membran rutscht; Frontabdeckung drauf lassen.
- [ ] **Rüttelprobe:** Mit der Hand kräftig an der Box ziehen und drücken; nichts bewegt sich,
      nichts knarzt.

---

## 6. Radio einstellen und hören

- [ ] **Alles aus**, Zündung an, Radio an, Lautstärke klein. Beide Boxen kurz anfassen: beide
      spielen? Sonst Fader-Stellung und Zwischenstecker prüfen.
- [ ] **Polung:** Mono-Testton (oder Sprecher, Nachrichten) bei Fader ganz hinten: klingt die
      Stimme mittig und fest? Diffus/„aus beiden Ecken“ = eine Box verpolt. Dann zwischen
      vorn und hinten prüfen: Fader mittig, Bass 60–120 Hz – wird es bei einer Box mit
      vertauschten Adern lauter, war sie vorher verpolt gegen vorn (09 §1).
- [ ] **Fader:** Mittig bis eine Stufe nach hinten. Die SAT 1 tragen den Körper, die
      10-cm-Lautsprecher vorn die Stimmen und die Ortung; **nicht** ganz nach hinten, sonst
      sitzt die Musik hinter dir.
- [ ] **Klangregler:** Bass nur mäßig (eine geschlossene Satellitenbox verträgt Pegel, aber
      unter ca. 80 Hz kommt wenig heraus; mehr Bass am Regler heizt nur die Schwingspule)
      **[A]**. Loudness aus, wenn der Pi später über AUX spielt (Klangarbeit dann im Soundpi).
- [ ] **Lautstärke:** Das Radio liefert laut Typ 4 × 40 W Spitze, dauerhaft eher 15–20 W je
      Kanal **[A, typische Radio-Endstufe]** – weit unter den 60 W der Boxen. Verzerrt es
      laut, verzerrt die Endstufe, nicht die Box: zurückdrehen.
- [ ] **Soundpi am AUX (Weg A):** In der Klang-Ansicht ein Profil „Auto“ anlegen, Hochpass
      für das Gesamtsignal 60–80 Hz (schont vorn die 10-cm-Chassis und hinten die Elkos),
      Equalizer erst nach dem Einmessen (`docs/einmessen`, Mikrofon auf Kopfhöhe Fahrer).

---

## 7. Später: Weg B mit eigenem Verstärker

Wenn der 4-Kanal-Verstärker kommt (05 §3; TPA3116D2 oder TDA7850), nimmt das Soundpi die
SAT 1 selbst in die Hand:

| Einstellung | Wert zum Start | Warum |
|---|---|---|
| Layout (`/sound` → Lautsprecher) | `front_rear` (VL VR HL HR) | vier Kanäle, hinten = SAT 1 |
| Hochpass hinten | 70–90 Hz, LR 12 dB | geschlossene Box, Fs unbekannt ⚠ – nach dem Einmessen anpassen |
| Hochpass vorn | 150–200 Hz | 10-cm-Chassis (hardware §7) |
| Pegel hinten | −3 … −6 dB gegen vorn | Bühne bleibt vorn |
| Laufzeit | nach Messung (`Ausrichten`) | hinten sitzt näher am Fahrer als die Mitte des Armaturenbretts |
| Subwoofer | `front_rear_sub`, wenn einer dazukommt | die SAT 1 waren nie für Tiefbass gedacht |

Das Radio bleibt dabei als Quelle (Weg B+ in hardware §7) oder wird stillgelegt; die
Lautsprecherleitungen aus Abschnitt 4 bleiben, nur das Ende im Schacht wechselt vom
Zwischenstecker auf die Verstärkerklemmen.

---

## Ergebnis prüfen

- [ ] Beide Boxen gemessen (Ω, Sicken, Weiche) und probegehört.
- [ ] Hintere ISO-B-Paare am Kangoo geprüft; Weg (Werksleitung oder eigenes Kabel) steht.
- [ ] Platz A/B/C per Probehören gewählt, Kangoo-Variante (Kombi/Kasten) berücksichtigt.
- [ ] Kabel 2 × 1,5 mm² im Schweller, fixiert, beschriftet, Polung geprüft.
- [ ] Halterung besteht die Rüttelprobe; keine Kante in Kopf-/Kniehöhe; nichts am Tank.
- [ ] Fader/Klang eingestellt, Polung gehört; Maße/Gewicht/Chassisgrößen in
      [Bestand](../hardware/bestand.md) nachgetragen.
