# 07 – Einbau im Fahrzeug

**Was:** Wohin mit dem Display, wie befestigen, wie Hitze, Kälte und Vibration überstehen, wie
Kabel verlegen – und wie alles rückbaubar bleibt.
**Warum:** Elektrisch funktioniert der Aufbau auf dem Tisch. Im Auto entscheiden Befestigung,
Wärme und Steckverbinder darüber, ob er nach einem Sommer noch läuft – und ob er bei einem
Unfall niemanden verletzt.

> Für den Einbauort fand die Recherche **keine Kangoo-spezifische Quelle mit Maßen**
> *(car-hmi-legal.md §4)*. Alles Fahrzeugspezifische misst du selbst (03 §7).
> Rechtliche Einordnung: [11](11-recht-und-sicherheit.md).

---

## 1. Wohin mit dem Display?

Rahmendaten [B]: Radioöffnung 180 × 50 mm, Display-Platine 165 × 133 mm. Das Display ist
83 mm höher als die Öffnung – vor dem Schacht montiert verdeckt es, was direkt darüber
und/oder darunter sitzt [R].

*(car-hmi-legal.md §4)*

| Variante | Dafür | Dagegen / vorher prüfen |
|---|---|---|
| **A – Blende vor dem Radioschacht**, Pi und Wandler im Schacht | kurze Kabel, ISO-Stecker direkt dahinter, Schachtkäfig als feste Verschraubung, rückbaubar | verdeckt ca. 40 mm ober- und unterhalb: dort dürfen **keine** Heizungsregler, Warnblinkschalter, Luftdüsen oder Anzeigen sein. Blickwinkel nach unten eventuell über 30°. Wärmestau im Schacht. Schachttiefe unbekannt. |
| **B – im/vor dem Ablagefach über dem Radio** (falls vorhanden) | höher, besserer Blickwinkel; versenkt = Sonnenschutz und Schutz beim Kopfaufprall | Gibt es das Fach in deiner Ausstattung? Tiefe und Breite messen. Belüftung nach hinten. |
| **C – oben auf dem Armaturenbrett** | bester Blickwinkel | **nicht empfohlen:** volle Sonne (Hitze, unlesbar), Spiegelung in der Scheibe bei Nacht, Sichtfeld, Kopfaufschlagbereich, eventuell Airbag |
| **D – Dachablage über der Scheibe** (falls vorhanden) | – | **nicht empfohlen:** Blick weit weg von der Straße, Bedienung über Kopf, langer Kabelweg |

Entscheidungshilfe:

- [ ] Über und unter der Radioöffnung ist je 40 mm frei von Bedienelementen → **A** möglich.
- [ ] Ablagefach vorhanden und groß genug → **B** bevorzugen.
- [ ] Weder noch → Display kleiner wählen oder tiefer in der Konsole planen; **nicht** auf C/D
      ausweichen.

Die wichtigsten Tasten der Fahr-Ansicht liegen fahrernah und oben. Prüfe mit angelegtem Gurt,
Rücken an der Lehne, ob du die untere Displaykante bequem erreichst.

### Lesbarkeit: Sonne und Nacht

*(car-hmi-legal.md §3.3, §3.4)*

- Helligkeit des Displays: vom Hersteller **nicht angegeben**; vermutlich um 300 cd/m²
  (Wert eines Schwestermodells [F]). In direkter Sonne laut Bericht **nicht zuverlässig
  ablesbar**, im Schatten einer Blende brauchbar.
- Abhilfe ohne Neukauf: versenkt einbauen, kleine Hutze darüber, matte Entspiegelungsfolie.
- Nachts blendet ein ungedimmtes Display [A]. Soundpi schaltet auf ein dunkles Nacht-Design
  (`[car] theme = "auto"`: Lichtsignal, sonst Uhrzeit `night_from`/`night_to`). Das senkt die
  Bildhelligkeit, **nicht** das Restlicht der Hintergrundbeleuchtung.
- Echte Dimmung: ⚠ am Gerät prüfen. Reihenfolge laut Bericht: `sudo ddcutil detect`
  (antwortet das Display überhaupt?), dann Lötpunkt „PWM“/„BL“ auf der Platine suchen
  (für das Display-C nicht dokumentiert). GPIO 18 ist dafür tabu (I2S-Takt des HAT).

---

## 2. Befestigung

*(car-hmi-legal.md §2.3 – Werte aus UN R21 [B]; die praktischen Regeln sind Folgerungen [A])*

- [ ] Display **bündig oder versenkt** in einer Blende mit runden Kanten (Radius mindestens
      3,2 mm; z. B. 3D-Druck aus ABS). Kein frei stehendes Blech, keine überstehenden
      Schraubenköpfe.
- [ ] **Verschraubt**, nicht geklebt oder gesaugt.
- [ ] Nichts im Schwenkbereich des Kopfes frei abstehend, nichts im Entfaltungsbereich des
      Beifahrer-Airbags, nichts an oder vor der Windschutzscheibe.
- [ ] Pi, HAT, Wandler, Relais und Verstärker fest verschraubt – Gehäuse an mindestens drei
      Punkten. Nichts liegt lose im Schacht.
- [ ] HAT und Pi mit **Abstandsbolzen** verschraubt, nicht nur auf der Stiftleiste gesteckt.
- [ ] Material der Blende hitzefest: PLA verformt sich im Sommerauto [A] – ABS/ASA/PETG oder
      Aluminium mit entgrateten Kanten.

---

## 3. Hitze und Kälte

*(pi-shutdown-boot.md §5; car-hmi-legal.md §5)*

| Belegt | Wert |
|---|---|
| Pi 4, empfohlene Umgebung | 0 bis 50 °C [B] |
| Pi 4, Drosselung | ab 80 °C schrittweise, harte Grenze 85 °C [B] |
| Innenraum im geparkten Auto (ADAC laut pi-shutdown-boot.md §5.2) | ca. 50 °C nach 30 min, fast 60 °C nach 90 min, Oberflächen über 70 °C |
| Display | keine Herstellerangabe |

Ein im Sommer geparktes Auto liegt **außerhalb** dessen, wofür der Pi spezifiziert ist; im
Winter startet er unter 0 °C. Er geht davon erfahrungsgemäß nicht sofort kaputt [A], ist dafür
aber nicht gebaut.

- [ ] Einbauort ohne direkte Sonne – nicht oben auf dem Armaturenbrett.
- [ ] Kühlkörper auf dem Pi, Luftspalt zum HAT (Abstandshalter).
- [ ] Luft kann am Pi vorbeiströmen; Schacht nicht mit Dämmmaterial zustopfen. Möglichst
      senkrecht montieren (Kamineffekt) [A].
- [ ] Verstärker mit Kühlkörper (TDA78xx) frei und **nicht** direkt über dem Pi.
- [ ] Kein Lithium-Akku im heißen Innenraum.
- [ ] Im Betrieb prüfen: `vcgencmd measure_temp` und `vcgencmd get_throttled`.
- [ ] Optionaler Lüfter am Pi nur über einen Transistor schalten (Overlay `gpio-fan`) –
      nicht Teil dieser Anleitung.

LCDs werden bei Frost träge und bei Hitze fleckig [A] – lästig, aber ungefährlich.

---

## 4. Vibration und Steckverbinder

*(car-hmi-legal.md §5 [A – Praxisregeln])*

- [ ] **Keine Steckbrücken („Dupont“), keine Lüsterklemmen** im Fahrzeug.
- [ ] Verriegelnde Stecker (JST-XH/VH, Kfz-Flachstecker), Litze mit **Aderendhülsen** in
      Schraubklemmen, Lötstellen mit Schrumpfschlauch.
- [ ] **Micro-HDMI am Pi ist die schwächste Stelle:** kurzes, flexibles Kabel oder
      Winkeladapter; Kabel wenige Zentimeter hinter dem Stecker abfangen.
- [ ] USB-Stecker gegen Herauswandern sichern (Kabelbinder-Brücke).
- [ ] Jede Leitung nach spätestens 10–15 cm fixieren.
- [ ] Kein Heißkleber auf Bauteile, die warm werden.
- [ ] Schaltungen auf Lochraster gelötet, in einem Kunststoffgehäuse; Platinenunterseite kann
      nichts Metallisches berühren.
- [ ] microSD: sitzt fest; Ersatzkarte liegt im Handschuhfach.

---

## 5. Kabelführung

*(car-power.md §2.4, §7; kangoo-radio.md §7)*

```
        ┌──────────── Schacht / hinter der Konsole ────────────────┐
        │                                                          │
 ISO A ─┤─ Zwischenstecker ─ S1, S3 ─ K1/K2 ─ Schutz ─ Wandler ─ 5 V ─► Pi, Display
 ISO B ─┤─ Zwischenstecker ◄────────────── Verstärker ◄── Klinke ◄── HAT
        │                                                          │
        └──────────────────────────────────────────────────────────┘
   Stromleitungen links führen ········ Audio- und Signalleitungen rechts führen
```

- [ ] **ISO-Zwischenstecker** verwenden. Das Fahrzeugkabel ist kurz – nichts abschneiden.
- [ ] Sicherungen direkt am Abgriff, **S1 ohne Werkzeug erreichbar** (Not-Aus, 04 §5.6).
- [ ] Audiokabel kurz, geschirmt, **getrennt** von Stromleitungen; kreuzen nur im rechten
      Winkel.
- [ ] Masse sternförmig an **einem** Punkt (04 §8).
- [ ] Durch Blech nur mit Gummitülle; nicht über scharfe Kanten.
- [ ] Nichts nahe Airbag, Lenksäule, Pedalen; gelbe Leitungen in Ruhe lassen.
- [ ] Leitungen beschriften (A4, A7, A8, L+, L−, R+, R−) – hilft bei der Fehlersuche.
- [ ] Nicht benutzte Kammern der Zwischenstecker isolieren.
- [ ] Antennenkabel des Werksradios isoliert zurückbinden (für späteres DAB+/UKW).
- [ ] Werksdisplay bleibt angeschlossen; sein Zubehör-Plus **nicht** auf Dauerplus umlegen
      *(kangoo-radio.md §1.4)*.

Mikrofone: Die zwei Mikrofone sitzen auf dem HAT. Hinter einer geschlossenen Blende hören sie
schlecht. Für Sprachbefehle eine kleine Öffnung in der Blende vorsehen – wie gut das im
Fahrgeräusch klappt, ist **ungetestet** (`wake_threshold` im Auto-Profil: 0,6).

---

## 6. Rückbaubarkeit

- [ ] Kein Schnitt im Fahrzeugkabelbaum, kein Loch im sichtbaren Armaturenbrett.
- [ ] Werksradio, Ausziehbügel und Radio-Code aufbewahren.
- [ ] Originallautsprecher aufbewahren, falls getauscht.
- [ ] Fotos vom Originalzustand jedes Steckers **vor** dem Abziehen.
- [ ] Eigene Verstärkerleitung (falls gelegt): Sicherung ziehen genügt zum Stilllegen.

## Ergebnis prüfen

- [ ] Einbauort gewählt (A oder B), nichts Wichtiges verdeckt, Blickwinkel gemessen.
- [ ] Blende mit runden Kanten, verschraubt; nichts im Airbag- oder Kopfbereich.
- [ ] Alle Baugruppen fest, alle Stecker verriegelt, Micro-HDMI abgefangen.
- [ ] Strom- und Audiokabel getrennt geführt; S1 erreichbar.
- [ ] Nach 30 Minuten Betrieb in der Sonne: `vcgencmd get_throttled` zeigt `0x0`.
