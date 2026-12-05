# ESP32-Satellit: Firmware bauen und einrichten

Der ESP32 bekommt die fertige Open-Source-Firmware
[CarlosDerSeher/snapclient](https://github.com/CarlosDerSeher/snapclient) (GPL-3.0). Soundpi bringt
keine eigene Firmware mit – nur diese Anleitung und die Einstellungen, die zur Verdrahtung in
[docs/multiroom](../../docs/multiroom/README.md) passen.

Stand der Angaben: Dezember 2026, aus dem README des Projekts. Menünamen können sich ändern –
im Zweifel gilt das README dort.

## Was du brauchst

- ESP32-**WROVER**-DevKit (mit PSRAM) + PCM5102A-Modul, verdrahtet wie in docs/multiroom, Abschnitt 3.2
- einen Rechner mit Linux/macOS/Windows und USB-Kabel (der Soundpi selbst geht auch, dauert aber länger)
- ESP-IDF in der Version, die das Snapclient-README nennt (zuletzt 5.5.x)

## Bauen (einmalig, ca. 30 Minuten)

```bash
# 1. ESP-IDF nach Anleitung von Espressif installieren, dann in einer ESP-IDF-Shell:
git clone --recursive https://github.com/CarlosDerSeher/snapclient.git
cd snapclient
idf.py set-target esp32
idf.py menuconfig
```

Einstellungen in `menuconfig` (Werte siehe `sdkconfig.soundpi` in diesem Ordner):

| Menü | Einstellung | Wert |
|---|---|---|
| Audio Board | Board | generisch / „ESP32 mit I2S-DAC“ (PCM5102A) |
| Audio Board → I2S-Pins | BCLK / LRCK (WS) / DATA | 26 / 25 / 22 |
| Audio Board | Mute-Pin (optional, für Verstärker-Platine) | 13 |
| ESP32-spezifisch | Support for external SPI RAM | an (nur WROVER) |
| Snapclient | Hostname / Name | z. B. `kueche` |
| Snapclient | Server | leer lassen = automatisch finden (mDNS) oder IP der Zentrale |
| WLAN | SSID / Passwort | dein WLAN (2,4 GHz) – oder später per „Improv“ über USB/Bluetooth setzen |

```bash
idf.py build
idf.py -p /dev/ttyUSB0 flash monitor      # Port anpassen; Ende mit Strg+]
```

Im Monitor sollte nach dem Start die WLAN-Verbindung und „connected to snapserver“ erscheinen.

## Einrichten

- [ ] Zentrale läuft mit `--multiroom server`, Musik spielt.
- [ ] Display der Zentrale → **Klang → Räume**: der ESP32 erscheint mit seinem Hostnamen.
      Antippen → umbenennen („Küche“), Lautstärke einstellen.
- [ ] Zusammen mit dem Hauptraum hören. Klingt es hallig, den **Ausgleich** des ESP32-Raums in
      10-ms-Schritten ändern, bis es deckungsgleich ist.

## Weitere ESP32 flashen

Nach dem ersten Bau liegt die Firmware unter `build/`. Für jeden weiteren ESP32 genügt
`idf.py -p <port> flash`. Den Namen stellst du danach am Display der Zentrale ein.
Spätere Updates gehen laut README auch ohne Kabel (OTA) – siehe dort.

## Fehlersuche

| Symptom | Abhilfe |
|---|---|
| kein Ton, im Monitor „connected“ | Lötbrücken am PCM5102A: SCK an GND, XSMT an 3,3 V; DATA/BCLK/LRCK vertauscht? |
| Ton verzerrt/zu schnell | falsche Abtastrate – die Zentrale sendet 48 kHz/16 Bit, nichts umstellen |
| Aussetzer | WLAN-Empfang; WROOM statt WROVER (zu kleiner Puffer); Netzteil zu schwach |
| findet den Server nicht | IP der Zentrale fest eintragen; Router: „Geräte dürfen untereinander kommunizieren“ einschalten |
