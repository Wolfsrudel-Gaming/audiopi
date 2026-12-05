# Multiroom: alte Boxen in weiteren Räumen

Ein Soundpi ist die **Zentrale**. Alles, was dort läuft (Spotify, AirPlay, Bluetooth, Radio,
Streaming, USB), spielt synchron auch in anderen Räumen – auf **Satelliten**: einem zweiten
Raspberry Pi oder einer ESP32-Platine für wenige Euro, jeweils an einer alten Aktiv- oder Passivbox.

Technik: [Snapcast](https://github.com/snapcast/snapcast). Die Zentrale schickt den Ton
verlustfrei (FLAC) ins WLAN/LAN, alle Empfänger spielen ihn zeitgleich ab.

Kennzeichnung: **[belegt]** = in Projekt-Doku gelesen, **[Erfahrungswert]**, **[prüfen]**.

## 1 So hängt es zusammen

```
                 Zentrale (Soundpi, Rolle "server")
 Quellen ─► ALSA "music" ─► Loopback ─► snapserver ──┬─► lokaler snapclient ─► Klangprozessor ─► DAC ─► Boxen
                                                     │        (eigener Raum, synchron mit den anderen)
                                    WLAN / LAN       ├─► Satellit Pi   (snapclient ─► Klangprozessor ─► DAC)
                                                     └─► Satellit ESP32 (Snapclient-Firmware ─► I2S-DAC)
```

Wichtig zu wissen:

- Auch die Zentrale spielt über einen Empfänger – sonst wäre sie den anderen Räumen um die
  Pufferzeit voraus. Folge: **etwa 0,6 s Verzögerung** zwischen Tippen und Ton, auch im Hauptraum.
  Für Musik egal, für Fernsehton ungeeignet. Sprachantworten des Assistenten bleiben unverzögert.
- Ohne Multiroom (`role = "off"`) spielt der Soundpi wie bisher direkt, ohne Verzögerung.
- Jeder Raum hat seine eigene Lautstärke: am Display der Zentrale unter **Klang → Räume**,
  an jedem Satelliten-Pi mit Display ebenso.
- Raumkorrektur (Einmessen, Weiche) gibt es nur auf Pi-Satelliten. ESP32-Räume bekommen den Ton
  unverändert.

## 2 Einrichten

Zentrale:

```
sudo ./install.sh --multiroom server
```

Satellit mit Raspberry Pi (gleiche Software, gleiche Oberfläche):

```
sudo ./install.sh --profile satellite --multiroom-server soundpi.local
```

(`soundpi.local` durch den Namen oder die IP der Zentrale ersetzen; ohne Angabe sucht der
Empfänger die Zentrale selbst im Netz.)

Der Installer richtet `snapserver`/`snapclient` aus den Paketen von Raspberry Pi OS ein, schreibt
`/etc/snapserver.conf` bzw. `/etc/default/snapclient` (mit `.bak`) und stellt `/etc/asound.conf`
auf den Multiroom-Weg um. Zurück: `sudo ./install.sh --multiroom off`.

Prüfen:

- [ ] `systemctl status snapserver snapclient` → beide „active“
- [ ] Musik starten: Ton kommt nach kurzer Verzögerung; `http://<zentrale>:1780` zeigt die Räume
- [ ] Display → **Klang → Räume**: Satelliten erscheinen, Lautstärke regelbar
- [ ] Hall/Echo zwischen zwei Räumen? Unter **Räume** den „Ausgleich“ des späteren Raums anpassen
      (ESP32 brauchen oft 10–40 ms **[prüfen]**)

## 3 Satellit bauen – drei Wege

### 3.1 Alter Raspberry Pi als Satellit (0–20 €)

Am besten für: Räume mit guten Boxen, Raumkorrektur, schlechtes WLAN (LAN-Kabel möglich).

| Teil | Hinweis |
|---|---|
| Pi 4 / Pi 3 / Zero 2 W | Zero 2 W und Pi 3 können nur 2,4-GHz-WLAN |
| DAC | WM8960-HAT, beliebiger USB-DAC (5–12 €) oder altes USB-Interface |
| Netzteil, SD-Karte | vorhanden |
| Display | optional – ohne Display Bedienung im Browser: `http://<satellit>:8080` |

Mit Klangprozessor installieren (`--dsp`), dann lässt sich der Raum einmessen.

### 3.2 ESP32 an alter **Aktivbox** oder altem Verstärker (12–25 €)

```
                ESP32-WROVER-DevKit                PCM5102A-Modul
              ┌──────────────────┐              ┌────────────────┐
   USB 5 V ──►│ 5V  ─────────────┼──────────────┤ VIN (5 V)      │
              │ GND ─────────────┼──────────────┤ GND            │      Cinch/Klinke
              │ GPIO 26  (BCLK)  ├──────────────┤ BCK            ├──L──► Aktivbox /
              │ GPIO 25  (LRCK)  ├──────────────┤ LCK (LRCK)     ├──R──► Verstärker AUX
              │ GPIO 22  (DATA)  ├──────────────┤ DIN            ├──G──►
              │ 3V3 ─────────────┼──────────────┤ XSMT           │
              └──────────────────┘              │ SCK ─► GND     │
                                                └────────────────┘
```

Die üblichen PCM5102A-Module haben einen eigenen Spannungsregler: VIN an 5 V. Steht auf deinem
Modul ausdrücklich „3.3V“, dann VIN an 3V3 **[am Modul prüfen]**.

- **ESP32-WROVER** nehmen (mit PSRAM, 7–12 €). Der einfache WROOM puffert höchstens ca. 750 ms
  **[belegt, Snapclient-README]** – das ist knapp; Soundpi stellt den Server deshalb auf 600 ms.
- PCM5102A-Modul (3–6 €): gibt 2,1 Vrms Line-Pegel aus – passt an jeden AUX-Eingang.
  Auf dem Modul **SCK mit GND brücken** (Lötbrücke) und XSMT auf 3,3 V (bei vielen Modulen
  schon per Lötbrücke „H“) **[Erfahrungswert, am Modul prüfen]**.
- I2S-Leitungen kurz halten (< 10 cm), verdrillt oder dicht beieinander.
- Versorgung: eigenes USB-Steckernetzteil (5 V/1 A reicht). Ein eigenes Netzteil ist
  potentialfrei – so brummt es an geerdeten Aktivboxen meist nicht. Brummt es doch:
  Massetrennfilter (8–12 €) in die Tonleitung.
- Zirpen im Takt des WLAN: Elko 470–1000 µF direkt an VIN/GND des DAC-Moduls.

Firmware: [CarlosDerSeher/snapclient](https://github.com/CarlosDerSeher/snapclient). Es gibt
**keine fertigen Downloads** **[belegt]** – einmal selbst bauen (ESP-IDF, ca. 30 Minuten):
Anleitung und Einstellungen in [`satellite/esp32/`](../../satellite/esp32/README.md).

### 3.3 ESP32 an alter **Passivbox** (20–50 €)

| Variante | Teile | Leistung | Kosten |
|---|---|---|---|
| Fertigplatine | Louder-ESP32 (ESP32 + DAC + Verstärker TAS5805M) + altes 19-V-Laptop-Netzteil | 2×22 W/8 Ω **[belegt, Hersteller]** | 30–50 € |
| Eigenbau mittel | wie 3.2 + TPA3116-Platine + 12–19-V-Netzteil + Abwärtswandler auf 5 V für den ESP32 | 2×15–35 W | 20–45 € |
| Eigenbau klein | ESP32 + 2× MAX98357A (I2S-Verstärker, je 3 W) an 5 V/2 A | Küchenradio | 12–20 € |

Eigenbau mittel – Verdrahtung:

```
 Netzteil 12–19 V ──┬─► TPA3116-Platine (Versorgung) ──► Lautsprecher L / R
                    └─► Abwärtswandler 5 V ──► ESP32 5V/GND
 ESP32 ─ I2S ─► PCM5102A ─ L/R/GND ─► Eingang TPA3116
 ESP32 GPIO 13 ─► Mute/Shutdown der TPA3116-Platine (über 10 kΩ; Pegel/Polung der Platine prüfen)
```

- Lautsprecher-Minus nie mit Masse verbinden (Brückenendstufe).
- Abwärtswandler vor dem Anschließen des ESP32 auf 5,0 V einstellen.
- Gemeinsames Netzteil für Verstärker und ESP32 kann Störgeräusche bringen: Elkos am Wandler,
  kurze Masseführung zum Verstärker-Eingang; notfalls getrenntes USB-Netzteil für den ESP32.
- Alte Boxen vorher prüfen: [Hardware, Abschnitt 5](../hardware/README.md).

## 4 Alte Aktivboxen und Verstärker automatisch ein- und ausschalten

| Lösung | Wie | Kosten |
|---|---|---|
| Box hat „Auto-Standby“ | nichts tun | 0 € |
| WLAN-Schaltsteckdose (Shelly/Tasmota) | schaltet der Soundpi per HTTP, sobald Musik läuft (Ausbaustufe, noch nicht eingebaut) | 10–20 € |
| Relaismodul am Satelliten | GPIO → Relais (mit Optokoppler) schaltet die Niederspannungs-Seite des Verstärkers oder dessen Trigger-Eingang | 2–4 € |
| Class-D-Modul | Mute-/Shutdown-Pin direkt am ESP32 (GPIO 13 in der Vorlage) | 0 € |

Netzspannung (230 V) nur über fertige, geprüfte Schaltsteckdosen schalten – kein offenes Relais
an 230 V.

## 5 Wenn es hakt

| Symptom | Ursache / Abhilfe |
|---|---|
| Satellit setzt aus | WLAN zu schwach (Ziel: besser als −70 dBm); Puffer erhöhen (`[multiroom] buffer_ms = 1000`, nur mit WROVER/Pi); Pi per LAN |
| Raum hängt hörbar nach | „Ausgleich“ dieses Raums unter **Klang → Räume** verringern/erhöhen |
| Knacken beim Start am ESP32 | bekannt **[belegt]**; Verstärker erst 1–2 s nach Start freigeben (Mute-Pin) |
| Kein Ton im Hauptraum | `systemctl status snapclient`; `journalctl -u snapserver -n 30` |
| Music Assistant bietet eigenes Snapcast an | dort **nicht** einschalten – Portkonflikt mit dem Soundpi-Server |
| Bedienung fühlt sich träge an | das ist die Pufferzeit; für einen einzelnen Raum Multiroom ausschalten |

## 6 Was (noch) nicht geht

- Verschiedene Musik in verschiedenen Räumen von einer Zentrale: jeder Soundpi kann aber
  jederzeit selbst Quelle sein (Satellit-Pi spielt dann sein eigenes Programm).
- Raumkorrektur auf ESP32-Satelliten.
- Umschalten Multiroom an/aus am Display (derzeit über den Installer).
