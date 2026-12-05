# 10 – Fehlersuche

**Was:** Symptom → wahrscheinliche Ursache → Abhilfe, sortiert nach Thema.
**Warum:** Im Auto kommen mehrere Fehlerquellen zusammen (Bordnetz, Masse, Hitze, Funk). Mit
einer festen Reihenfolge findest du die Ursache, statt Teile zu tauschen.

**Immer zuerst:**

```bash
/opt/soundpi/scripts/status.sh              # Dienste, Klangprozessor, Zündung, Verstärker
vcgencmd get_throttled                      # Unterspannung / Überhitzung?
journalctl -b -p warning --no-pager | tail -40
```

Bedeutung von `get_throttled` *(pi-shutdown-boot.md §5.1 [B])*:

| Bit | Bedeutung jetzt | Bit | ist seit dem Start vorgekommen |
|---|---|---|---|
| `0x1` | Unterspannung | `0x10000` | Unterspannung |
| `0x2` | Takt begrenzt | `0x20000` | Takt begrenzt |
| `0x4` | gedrosselt | `0x40000` | gedrosselt |
| `0x8` | Temperaturgrenze (weich) | `0x80000` | Temperaturgrenze |

Die Werte addieren sich; `0x50005` heißt z. B. Unterspannung und Drosselung, jetzt und früher.

Ein Teil der Ursachen unten stammt aus den Berichten, ein Teil ist Allgemeinwissen [A].
Die Schaltungen wurden nie aufgebaut – notiere, was bei dir wirklich die Ursache war.

---

## 1. Kein Ton

| Prüfen | Ursache | Abhilfe |
|---|---|---|
| `systemctl status soundpi-camilladsp` nicht aktiv | Konfigurationsdatei fehlt oder DAC nicht gefunden | `journalctl -u soundpi-camilladsp -n 30`; `aplay -l`; `sudo systemctl restart soundpi-core soundpi-camilladsp` |
| Klangprozessor läuft, Zustand „Stalled“ | nichts spielt – das ist normal | Quelle starten |
| Kopfhörer an der Klinke bleibt stumm | Mixer steht falsch | `sudo /opt/soundpi/scripts/mixer-setup.sh wm8960soundcard line` (05 §1) |
| Kopfhörer spielt, Lautsprecher nicht | Verstärker nicht freigegeben | `status.sh` → „Verstärker: an“? Spannung am REM/SDZ-Punkt messen (05 §4.3); Sicherung S2 |
| Verstärker freigegeben, trotzdem still | Klinkenkabel, Lautsprecherleitung, Verstärker in Schutzabschaltung | Lautsprecherpol an Masse? (03 §4); Kurzschluss am Ausgang; Verstärker stromlos machen und neu starten |
| Lautstärke 0 % oder sehr leise nach dem Start | `start_volume_max` begrenzt nach dem Start | am Display lauter stellen |
| Nur eine Seite | Balance, Kanal-Absenkung, Stecker halb gesteckt | `/sound` prüfen; Klinkenstecker |
| Bluetooth verbunden, aber still | Lautstärke am Handy auf 0 | am Handy lauter |
| Tagelang gelaufen, plötzlich still | bekannter Hänger der Taktnachführung in CamillaDSP nach langer Laufzeit *(camilladsp.md §4.4)* | `sudo systemctl restart soundpi-camilladsp`; im Auto durch den täglichen Neustart selten |
| Ton leiert, zwitschert bei hohen Tönen | Taktproblem des WM8960 | Takt-Test, Plan B USB-DAC (05 §2) |

---

## 2. Brummen, Pfeifen, Rauschen

*(car-power.md §7; audio-chain.md §3.5)*

Erst eingrenzen:

| Test | Ergebnis | Schluss |
|---|---|---|
| Klinkenkabel am Verstärkereingang abziehen | Störung weg | kommt über die Audioleitung (Masseschleife oder Einstreuung) |
| | Störung bleibt | kommt über die Versorgung des Verstärkers |
| Motor aus, Zündung an | Störung bleibt | nicht die Lichtmaschine – Wandler oder Pi |
| Pfeifen ändert sich mit der Drehzahl | | Lichtmaschine → Masseschleife |
| Knistern beim Display-Aufbau, WLAN-Verkehr | | Einstreuung vom Pi in das Audiokabel |

Abhilfe in dieser Reihenfolge:

1. **Masse sternförmig:** Wandler-Minus und Verstärker-Minus an **denselben** Punkt.
2. Plus für beide am selben Abgriff.
3. Audiokabel kürzer, geschirmt, weg von Stromleitungen und vom Wandler.
4. Eingangsfilter vor dem Wandler (04 §3.3).
5. Galvanisch getrennter Wandler.
6. Massetrennfilter in die Audioleitung – letztes Mittel (Richtwert 10–20 €).

| Symptom | Ursache | Abhilfe |
|---|---|---|
| Gleichmäßiges Rauschen auch bei Lautstärke 0 | Verstärkung des Verstärkers zu hoch | TPA3116D2 auf 20 dB stellen; Pegelregler der Endstufe zurück, dafür `max_db` höher (05 §8) |
| Rauschen nur mit bestimmter Quelle | Quelle selbst (schlechter Stream, Bluetooth) | andere Quelle zum Vergleich |
| Störungen im UKW-/DAB-Empfang anderer Geräte | Class-D-Platine ohne ordentliche Ausgangsfilter | Lautsprecherleitungen kurz und verdrillt; andere Platine |

Ein „Powercap“ hilft nicht [F].

---

## 3. Knacken beim Ein- oder Ausschalten

| Symptom | Ursache | Abhilfe |
|---|---|---|
| Knack beim Einschalten der Zündung | Verstärker ist an, bevor der Pi Ton liefert: Remote hängt an Zündungsplus, oder Pull-down fehlt | Freigabe nur über GPIO 25 (05 §4); R6/R8 prüfen; Spannung am Freigabepunkt während des Starts messen (muss 0 V sein) |
| Knack kurz nach dem Start | Freigabe kommt zu früh | `[car] amp_on_delay` von 1.0 auf 2.0 erhöhen |
| Knack beim Ausschalten | Verstärker noch an, wenn der Codec abschaltet | prüfen, ob die Freigabe **vor** dem Herunterfahren fällt; Optokoppler-Schaltung, Pull-down |
| Knack trotz richtiger Reihenfolge | Verstärker ohne brauchbare Stummschaltung | Platine mit MUTE/ST-BY-Beschaltung nach Datenblatt; andere Platine |
| Knack beim Quellenwechsel | – | nicht untersucht; notieren und melden |

---

## 4. Pi startet nicht / fährt nicht herunter / geht einfach aus

| Symptom | Ursache | Abhilfe |
|---|---|---|
| Nichts passiert bei Zündung an | S3 oder S1 defekt; K1 zieht nicht an; A7 führt keine Spannung | Spannungen am Zwischenstecker messen (08 §1.2); K1 klickt? |
| K1 klickt, Pi bleibt dunkel | Wandler ohne Eingang/Ausgang; USB-C-Leitung; Verpolung | 5 V am Wandlerausgang messen |
| Pi geht beim Anlassen aus | (a) Wandler steigt bei niedriger Spannung aus; (b) K2 hielt noch nicht (04 §5.6) | (a) Wandler mit weitem Eingang; (b) 04 §5.7 |
| Pi startet neu oder zeigt Blitz-Symbol | Unterspannung an 5 V | `get_throttled`; Wandler auf 5,1–5,2 V; USB-C-Leitung kürzer/dicker; Display direkt vom Wandler speisen |
| Pi fährt nach „Zündung aus“ nicht herunter | Zündsignal kommt nicht an; `ignition_pin = -1`; soundpi-car läuft nicht | `pinctrl get 27` bei Zündung an (`lo`) und aus (`hi`); `systemctl status soundpi-car`; `python3-lgpio` installiert? |
| Pi fährt herunter, obwohl die Zündung an ist | Optokoppler verpolt/defekt, Kabel lose – Pi sieht dauernd „aus“ und schaltet nach 5 min ab | 04 §9 Test 1 |
| Pi fährt herunter, bleibt aber unter Strom (Display dunkel, Wandler warm) | (a) K2 ist ein Low-Trigger-Modul; (b) Zeile `gpio-poweroff` fehlt in `config.txt`; (c) Zündung war beim Herunterfahren wieder an | (a) Modul tauschen/Brücke umstecken; (b) `grep gpio-poweroff /boot/firmware/config.txt`; (c) Zündung aus, 5 s, an |
| Pi geht sofort wieder aus, sobald die Zündung aus ist | K2 zieht nicht an: Modul schaltet mit 3,3 V nicht; GPIO 24 falsch verdrahtet | 04 §9 Test 2; `pinctrl get 24` (im Betrieb `hi`) |
| Herunterfahren dauert sehr lange | Docker/Music Assistant beenden sich langsam | Zeit messen; ist sie länger als gewünscht, Music Assistant abschalten oder Geduld – die Selbsthaltung wartet beliebig lange |
| Pi hängt, Display eingefroren | Software-Hänger; K2 hält weiter | **Sicherung S1 ziehen**, 10 s warten, wieder einsetzen; danach `journalctl -b -1` ansehen |
| Startet, aber Dateisystemfehler / bleibt beim Start stehen | SD-Karte nach hartem Stromausfall beschädigt | Ersatzkarte einsetzen; Ursache des Stromausfalls suchen |
| Nach `sudo reboot` bleibt er aus | Neustart bei Zündung aus trennt die Versorgung (04 §5.6) | Zündung einschalten |

---

## 5. Batterie leer

| Prüfen | Ursache | Abhilfe |
|---|---|---|
| Ruhestrom messen (03 §8), dann S1 ziehen | Strom sinkt deutlich → Pi-Zweig zieht in Ruhe | K2 fällt nicht ab (Low-Trigger, klebender Kontakt); Pi hing fest; Grenzfall „Zündung beim Herunterfahren“ |
| S2 ziehen | Strom sinkt → Verstärker zieht in Ruhe | Freigabe bleibt an; Platine mit hohem Standby-Strom → Relais K3 (05 §5) |
| S3 ziehen | Strom sinkt → A7 ist an deinem Auto **kein** geschaltetes Plus | Tabelle 03 §2 neu messen |
| Nichts davon | nicht der Umbau | alte/kleine Batterie; andere Verbraucher; Werkstatt |

Maßstab: 5–40 mA Fahrzeug-Ruhestrom sind üblich; der Umbau soll unter 1 mA dazutun.
Nach längerem Fehler die Batterie mit einem Ladegerät voll laden – Kurzstrecke reicht nicht [A].

---

## 6. Touch reagiert nicht / falsch

| Symptom | Ursache | Abhilfe |
|---|---|---|
| Kein Touch, Bild da | USB-Kabel „Touch“ steckt nicht am Pi oder nur in „Power“ | umstecken; `lsusb` zeigt das Touch-Gerät? |
| Kein Touch bei Fremdspeisung über „Power“ | bei einem Schwestermodell laut Handbuch so – beim Display-C ungeprüft *(car-hmi-legal.md §3.3)* | Display nur über „Touch“ vom Pi speisen (USB-Strom des Pi: insgesamt ca. 1,1 A) – dann `get_throttled` beobachten |
| Touch versetzt oder gespiegelt | Kalibrierung/Ausrichtung | wie beim Heim-Soundpi einrichten (Projekt-Aufgabe Phase 1) |
| Touch setzt bei Vibration aus | USB-Stecker wandert | Stecker sichern (07 §4) |
| Geisterberührungen bei laufendem Motor | Störungen auf der 5-V-Schiene oder Masse | Eingangsfilter (04 §3.3); Display-Speisung direkt am Wandler |
| Kein Bild | Micro-HDMI locker | Stecker abfangen (07 §4) |
| Eingaben gesperrt | **Fahrsperre** – so gewollt | im Stand über die Entsperr-Taste der Fahr-Ansicht (11 §1) |

---

## 7. Bluetooth verbindet nicht

*(car-sources.md §1)*

| Symptom | Ursache | Abhilfe |
|---|---|---|
| Nach dem Start keine Verbindung | BlueZ verbindet nach einem Neustart nicht von selbst; Soundpi ruft deshalb das Handy an (`autoconnect = true`) | Bluetooth am Handy an? `journalctl -u soundpi-core -n 50 \| grep -i blue` |
| Handy findet den Pi nicht | Kopplungsmodus nicht aktiv | am Display „Koppeln“ – nur im Stand |
| Verbunden, aber Handy spielt nicht los | `autoplay = false` (Standard) | am Handy Play drücken oder `autoplay = true` |
| Verbindet sich, bricht ab | WLAN und Bluetooth teilen sich 2,4 GHz | Hotspot am Handy auf 5 GHz stellen |
| Anrufe laufen nicht über das Auto | so gewollt – kein Freisprechen (01 §4) | – |
| Klang über Bluetooth matter als über WLAN | Codec: bluez-alsa aus Debian kann kein AAC und kein LDAC *(audio-chain.md §6.1)* | Spotify Connect/AirPlay über den Hotspot nutzen |

---

## 8. Kein Internet

*(car-sources.md §3)*

| Symptom | Ursache | Abhilfe |
|---|---|---|
| Kein WLAN im Auto | Hotspot am Handy ist aus – der Pi kann ihn nicht einschalten | Hotspot einschalten; am Handy eine Automatik einrichten (z. B. „Hotspot an, wenn mit Soundpi-Bluetooth verbunden“) [A] |
| Hotspot an, Pi verbindet nicht | Profil nicht gespeichert / falsches Passwort | `sudo /opt/soundpi/scripts/wifi.sh status`; `wifi.sh saved`; am Display neu verbinden |
| Verbunden, aber Streaming-Fehler „Zertifikat“/TLS | **Uhr falsch** – der Pi hat keine Echtzeituhr und stellt die Zeit erst mit Internet | kurz warten; `timedatectl` |
| Updates laufen über Mobilfunk | Hotspot nicht als getaktet markiert | `sudo /opt/soundpi/scripts/wifi.sh metered "<Profilname>" yes` |
| Hoher Datenverbrauch | Streaming in hoher Qualität | Qualität im Dienst senken; Musik auf USB-Stick |
| Zu Hause in der Einfahrt verbindet er sich nicht mit dem Heim-WLAN | Reichweite; Priorität | Heim-WLAN als normales (nicht getaktetes) Netz speichern |

---

## 9. Überhitzung

| Symptom | Ursache | Abhilfe |
|---|---|---|
| `get_throttled` zeigt `0x4`/`0x8` bzw. `0x40000`/`0x80000`; `measure_temp` über 80 °C | Wärmestau im Schacht; Sonne | Kühlkörper, Luftweg schaffen, senkrecht montieren; Einbauort (07 §3) |
| Ruckeln der Oberfläche nach Parken in der Sonne | Innenraum heiß (ADAC: fast 60 °C nach 90 min) | lüften, ein paar Minuten warten; Music Assistant kostet zusätzliche Last |
| Verstärker schaltet bei lauter Musik ab | Übertemperaturschutz (TDA78xx ohne ausreichenden Kühlkörper) | größerer Kühlkörper, freier montieren |
| Display fleckig/dunkel bei Hitze, träge bei Frost | LCD-Eigenschaft [A] | abwarten |
| Wandler sehr heiß | überlastet oder schlechter No-Name-Typ | Strom messen; Markenwandler |

---

## 10. Lenkradtasten

| Symptom | Ursache | Abhilfe |
|---|---|---|
| Keine Reaktion | `enabled = false`; falsche Pins | 06 §5; `journalctl -u soundpi-car -f` |
| Meldung „Kontakt … ist Taste und Rad zugleich“ | Rad-Kontakt liegt auf einer Platzhalter-Tastenposition | Aufteilung aus 06 §5 einhalten |
| Falsche Aktion | Zuordnung `keys` stimmt nicht mit der Messung | Tabelle 06 §3 |
| Rad zählt falsch herum | – | `wheel_invert = true` |
| Zufällige Auslösungen | Display hängt noch parallel an der Matrix; Störungen | Satellit vom Display trennen; Schutzbeschaltung prüfen |

---

## Wenn nichts hilft

1. Zurück auf den Tisch: Heimnetzteil, Kopfhörer. Läuft es dort, liegt es am Einbau.
2. Ersatz-SD-Karte einsetzen. Läuft es damit, liegt es an der Software/Karte.
3. Log sichern: `journalctl -b -1 --no-pager > ~/letzter-start.log`

## Ergebnis prüfen

- [ ] `status.sh`, `get_throttled` und `journalctl` sind die ersten drei Handgriffe.
- [ ] Du weißt, wo Sicherung S1 sitzt (Not-Aus).
- [ ] Gefundene Ursachen sind notiert (für dich und für die nächste Version dieser Anleitung).
