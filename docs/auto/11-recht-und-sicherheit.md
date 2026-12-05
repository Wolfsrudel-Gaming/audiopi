# 11 – Recht und Sicherheit

**Was:** Einordnung der Regeln, die für ein selbst gebautes Autoradio mit Touch-Display gelten –
Bedienung während der Fahrt, Befestigung, Sicht, Funkstörungen, Versicherung.
**Warum:** Der Umbau ist technisch klein, berührt aber Vorschriften, die im Schadensfall wichtig
werden. Besser vorher wissen, wo die Grenzen und wo die offenen Fragen liegen.

> **Keine Rechtsberatung.** Dieses Kapitel fasst den Bericht car-hmi-legal.md zusammen
> (Gesetzestexte dort gelesen [B], Folgerungen als Annahme [A] markiert). Verbindlich
> beantworten können das nur Prüforganisation, Versicherer oder ein Anwalt. Der Bericht wurde
> nicht gegengeprüft.

---

## 1. Bedienung während der Fahrt – § 23 StVO

*(car-hmi-legal.md §2.1; Wortlaut laut Bericht von gesetze-im-internet.de [B])*

| Vorschrift | Inhalt |
|---|---|
| **§ 23 Abs. 1a** | Ein elektronisches Gerät darf nur benutzt werden, wenn es **nicht aufgenommen oder gehalten** wird **und** entweder nur Sprachsteuerung/Vorlesefunktion genutzt wird **oder** nur eine „kurze, den Straßen-, Verkehrs-, Sicht- und Wetterverhältnissen angepasste Blickzuwendung“ nötig ist. |
| Satz 2 | Nennt ausdrücklich Geräte der **Unterhaltungselektronik** und **Berührungsbildschirme**. Das Soundpi-Display fällt darunter. |
| **§ 23 Abs. 1b** | Die Einschränkung gilt nicht im **stehenden Fahrzeug bei vollständig ausgeschaltetem Motor**. Start-Stopp zählt nicht als aus. An der roten Ampel mit laufendem Motor gilt sie voll. |
| **§ 23 Abs. 1** | Sicht und **Gehör** dürfen nicht beeinträchtigt sein – das betrifft auch zu laute Musik. |

- Wie lang „kurz“ ist, sagt das Gesetz nicht; laut ADAC klären das die Gerichte.
- Bußgeld laut ADAC-Tabelle (die amtliche Anlage ließ sich für den Bericht nicht abrufen):
  100 € und 1 Punkt; mit Gefährdung 150 €, 2 Punkte, 1 Monat Fahrverbot; mit Sachbeschädigung
  200 €, 2 Punkte, 1 Monat.
- Auch ein **fest eingebauter** Touchscreen ist ein solches Gerät: OLG Karlsruhe, Beschluss vom
  27.03.2020, Az. 1 Rb 36 Ss 832/19 (im Bericht nur über eine Zusammenfassung gelesen).

Technische Orientierung ohne Rechtskraft in Deutschland: Die US-Leitlinie der NHTSA nennt
Einzelblicke von höchstens 2 s und zusammen höchstens 12 s je Aufgabe; sie und die europäische
Empfehlung ESoP sperren für die Fahrt u. a. Texteingabe, Video, Lauftext und Lesetext
*(car-hmi-legal.md §1)*.

### Was die Fahrsperre daraus macht

| | Fahr-Ansicht `/car` (Zündung an) | Volle Oberfläche (entsperrt) |
|---|---|---|
| Bedienbar | Play/Pause, vor/zurück, Lautstärke, stumm, Quelle, bis zu 6 Favoriten, Tag/Nacht, Nachlauf verlängern | zusätzlich Suche mit Tastatur, Listen, Bluetooth koppeln, WLAN, Klangseite `/sound`, Einstellungen |
| Gesperrt | Tastatur, Suchlisten, Einstellungen, Equalizer-Regler; `/sound` leitet zur Fahr-Ansicht um | – |
| Sprache | alle Befehle | alle Befehle |

- Bei „Zündung an“ zeigt Soundpi die Fahr-Ansicht (`[car] driving_lock = true`).
- **Entsperren** geht nur bewusst mit Bestätigung und gilt bis zur nächsten Zündung, längstens
  10 Minuten.
- Der Pi erkennt **nicht**, ob der Motor läuft oder das Auto rollt – er kennt nur das
  Zubehör-Plus. Maßgeblich im Gesetz ist „Motor aus“. **Die Verantwortung bleibt bei dir:**
  Entsperre nur im Stand bei ausgeschaltetem Motor.
- Sprachbefehle sind rechtlich die sauberste Bedienart. Ob das Weckwort im Fahrgeräusch
  zuverlässig funktioniert, ist ungetestet.

Praktische Regeln:

- [ ] Während der Fahrt: ein kurzer Blick, **ein** Tipp auf eine große Taste – oder Sprache,
      oder Lenkradtasten.
- [ ] Suchen, Scrollen, Koppeln, Einmessen: nur im Stand, Motor aus.
- [ ] Lautstärke so, dass du Martinshorn und Hupen hörst.
- [ ] Die Fahrsperre nicht dauerhaft abschalten.

---

## 2. Zulassung: Braucht das eine Eintragung?

*(car-hmi-legal.md §2.2)*

| Frage | Befund laut Bericht | Grundlage |
|---|---|---|
| Sind Radio oder Bildschirm bauartgenehmigungspflichtig? | Nein – sie stehen nicht in der Liste. | § 22a Abs. 1 StVZO [B] |
| Wann erlischt die Betriebserlaubnis? | Unter anderem, wenn „eine Gefährdung von Verkehrsteilnehmern zu erwarten ist“. | § 19 Abs. 2 StVZO [B] |
| Insassenschutz | Insassen müssen „insbesondere bei Unfällen vor Verletzungen möglichst geschützt“ sein. | § 30 Abs. 1 Nr. 2 StVZO [B] |
| Sichtfeld | ausreichend „unter allen Betriebs- und Witterungsverhältnissen“ | § 35b Abs. 2 StVZO [B] |
| Funkstörungen (EMV) | Fahrzeuge und Einbauteile müssen die EMV-Bestimmungen erfüllen. | § 55a StVZO [B] |

Folgerung des Berichts **[A]**: Ein Radiotausch im vorhandenen Schacht ist eintragungsfrei,
solange keine Gefährdung entsteht. Kritisch ist nicht das Gerät, sondern **Befestigung, Kanten,
Sicht und Verkabelung**.

---

## 3. Befestigung, Sichtfeld, Airbag

*(car-hmi-legal.md §2.3 – Zahlen aus UN R21 [B]; sie gilt für die Typgenehmigung, zeigt aber,
woran ein Prüfer „Gefährdung“ misst)*

| Punkt | Wert |
|---|---|
| Scharfe Kante | starres Material mit Radius unter 2,5 mm |
| Empfohlener Kantenradius | mindestens 3,2 mm |
| Kopfaufschlagbereich | was eine 165-mm-Kugel an einem 736–840 mm langen Arm vom Hüftpunkt aus erreicht |
| Teile in diesem Bereich | müssen Energie aufnehmen; keine vorstehenden Metallkanten |

Daraus:

- [ ] Display bündig oder versenkt, Blende mit runden Kanten, verschraubt (07 §2).
- [ ] Kein frei abstehender Bildschirm auf dem Armaturenbrett.
- [ ] **Nichts im Entfaltungsbereich des Beifahrer-Airbags**, nichts an der Scheibe.
- [ ] Keine Bedienelemente, Warnlampen oder Luftdüsen verdeckt.
- [ ] Nichts Loses im Innenraum – auch kein Lautsprecher in einer losen Ablage
      *(kangoo-speakers.md, Gegenprüfung)*.
- [ ] Werksdisplay mit Warnlampen bleibt in Funktion.

**Airbag und Gurtstraffer** *(kangoo-speakers.md §7 und Gegenprüfung; steering-remote.md §7)*:

- Gelbe Stecker und Leitungen nicht öffnen, nicht messen, nicht ziehen, nicht quetschen.
- Vor Arbeiten an Lenksäulenverkleidung oder unter den Sitzen: Batterie ab und warten
  (Zeit laut Renault-Handbuch).
- Sitz ausbauen ist Werkstattarbeit.
- Eine „Plastikstrebe“ auf der Beifahrerseite, die in Foren beim Lautsprechertausch erwähnt
  wird, ist ungeklärt – nicht entfernen, solange nicht sicher ist, dass sie nichts mit dem
  Airbag zu tun hat.

---

## 4. Elektrische Sicherheit

Das realistische Schadensszenario ist ein **Kabelbrand** durch eine ungesicherte Leitung.

- [ ] Jede Plusleitung am Abgriff abgesichert; Sicherung passt zum Querschnitt (04 §3).
- [ ] Keine Werkssicherung vergrößert.
- [ ] Batterieleitung: Sicherung höchstens ca. 30 cm vom Pluspol.
- [ ] Blechdurchführungen mit Tülle; nichts scheuert.
- [ ] Kein Anschluss an Airbag, ABS, Wegfahrsperre, Fahrzeugbus.
- [ ] Brückenverstärker: kein Lautsprecherpol an Masse.

---

## 5. Funkstörungen (EMV)

*(car-hmi-legal.md §2.2 – aus einem Leitfaden der EU-Kommission und einem Dokument der
britischen Behörde VCA; beide nicht rechtsverbindlich. Der Text der UN R10 selbst war für den
Bericht nicht abrufbar.)*

- Nachrüstgeräte ohne Bezug zu sicherheitsrelevanten Fahrzeugfunktionen brauchen laut diesen
  Leitfäden **kein E-Prüfzeichen**, sondern eine EMV-Konformitätserklärung des Herstellers.
- Pi, Display und Wandler haben einzeln üblicherweise CE. Die **Kombination im Auto ist
  ungeprüft**; eine Erklärung für das Gesamtgerät gibt es nicht. Für ein privat gebautes,
  nicht verkauftes Einzelstück fand der Bericht **keine Quelle**, die die Pflichten klar
  regelt – eine **Grauzone [A]**.
- Solange der Pi nur an Dauerplus, Zubehör-Plus, Masse und Lautsprechern hängt, bleibt er
  außerhalb der sicherheitsrelevanten Funktionen. Ein späterer CAN-/OBD-Anschluss würde das
  ändern.
- Praktisches Risiko: Schaltregler, Class-D-Verstärker und HDMI-Kabel können den Radioempfang
  und eventuell die Funkfernbedienung stören [A].

- [ ] Nach dem Einbau: Funkschlüssel funktioniert wie vorher.
- [ ] Ein mitgeführtes UKW-Radio rauscht in Fahrzeugnähe nicht stärker als vorher.

---

## 6. Offene Punkte – bitte selbst klären

| Punkt | Stand | Wer klärt |
|---|---|---|
| **Versicherung** | Im Bericht **ohne Quelle** [A, unbelegt]. Nach allgemeinem Verständnis zahlt die Haftpflicht Dritten, kann aber bei Pflichtverletzung Regress nehmen; die Kasko kann bei grober Fahrlässigkeit kürzen. | Umbau dem Versicherer kurz schriftlich mitteilen, Antwort aufheben |
| **Hauptuntersuchung** | Keine Prüfer-Quelle gefunden. Nach Einschätzung des Berichts werden lose Geräte, scharfe Kanten, Sichtbehinderung und offene Kabel beanstandet, nicht das fehlende E-Zeichen [A]. | bei der nächsten HU oder vorab beim Prüfer fragen |
| **EMV-Pflichten für Selbstbau** | Grauzone, siehe §5 | – |
| **„Kurze Blickzuwendung“** | keine feste Sekundenzahl | – |
| **Produktionsmonat** | Phase 2 lief bis 10/2005, danach Phase 3 – „Baujahr 2005“ kann beides sein *(car-hmi-legal.md §4 [B])* | Typschild |

## Ergebnis prüfen

- [ ] Du weißt: Bedienen während der Fahrt nur mit kurzem Blick oder per Sprache; Entsperren nur
      im Stand bei ausgeschaltetem Motor.
- [ ] Display und alle Baugruppen sind verschraubt, Kanten rund, Airbag-Bereich frei.
- [ ] Alle Leitungen abgesichert.
- [ ] Versicherer informiert (oder bewusst entschieden, es zu tun).
- [ ] Dir ist klar, dass dieses Kapitel eine Einordnung ist und keine Rechtsauskunft.
