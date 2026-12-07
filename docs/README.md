# Soundpi – Dokumentation

Der Soundpi ist eine Audio-Zentrale auf Raspberry-Pi-Basis. Ein Gerät, vier Einsatzarten
(Installer-Profile): **Zuhause** (`home`), **Auto** (`car`), **Sound-Koffer** (`case`) und
**Satellit/Multiroom-Empfänger** (`satellite`). Bedienung und Installation des Grundgeräts
stehen in der [README](../README.md) im Hauptordner.

| Ordner | Inhalt | Für wen |
|---|---|---|
| [hardware/](hardware/README.md) | Alte Lautsprecher, Verstärker, Soundkarten und Mikrofone weiterverwenden; welcher Pi wofür; DAC-Tabelle; Hochtöner-Schutz; Kangoo mit mehr als zwei Lautsprechern | vor jedem Kauf |
| [koffer/](koffer/README.md) | Sound-Koffer: drei Ausbaustufen, 11–21-V-Gleichspannungsschiene, Pi 5, USB-Interface, Frontplatte, Stückliste; Betrieb am Renkforce RF-ARA-300, auf Veranstaltungen, als Radio | tragbare Zentrale |
| [einmessen/](einmessen/README.md) | Lautsprecher mit (altem) Mikrofon einmessen: Pegel, Laufzeit, Polung, Auto-EQ, Kalibrierkurven ableiten | wer Klang optimieren will |
| [multiroom/](multiroom/README.md) + [satellite/esp32/](../satellite/esp32/README.md) | Snapcast-Multiroom: Zentrale, Pi-Satelliten, ESP32 an Aktiv-/Passivboxen (Verdrahtung, Firmware) | weitere Räume |
| [auto/](auto/README.md) | Autoradio-Umbau Renault Kangoo (2005): Weg A (am AUX des RF-ARA-300) und Weg B (eigener Verstärker, Zündung, Selbsthaltung, Lenkradtasten, actel SAT 1 hinten), 13 Kapitel | Auto |
| [dj/](dj/README.md) | DJ und Party: mobiles DJ-Setup auf dem Koffer (Mixxx, umgesetzt), Songanalyse/Stems/Karaoke am PC (Sidecar-Dateien, umgesetzt), was mit Tidal geht und was nicht (Abgleich + Einkaufsliste, umgesetzt), Beamer-Modul `/screen` (umgesetzt) | wer auflegt |
| [party.md](party.md) | Checkliste für einen Abend mit Gästen: Vorbereitung am PC, Aufbau, Party-Modus, Wunschbox, Karaoke, DJ, Fehlergriffe | vor der Party |

## Welche Oberfläche wofür

| Adresse | Zweck |
|---|---|
| `/` | Hauptoberfläche: Jetzt, Radio, Streaming, Bibliothek, Timer, System |
| `/car` | Fahr-Ansicht: große Tasten, Favoriten, Tag/Nacht; im Profil `car` Startseite, im Koffer per Schalter |
| `/sound` | Klang: Equalizer/Presets, Lautsprecher-System (Layout, Weichen, Soundkarte), Einmessen, Live-Eingang, Räume |
| `/kids` | Kindermodus |
| `/screen` | Beamer-/Party-Bild (Cover, Visualisierungen, Liedtext, Diaschau, Wunschbox-QR) |
| `/wish` | Wunschbox für Gäste (Handy, per QR-Code) |

## Was wo konfiguriert wird

- `/etc/soundpi/config.toml` – Abschnitte `[dsp]`, `[car]`, `[measure]`, `[multiroom]` (Vorgaben je Profil in `soundpi/config.py`)
- `/var/lib/soundpi/dsp.json`, `dsp-presets.json`, `dsp-systems.json` – Klangprozessor (am Display gepflegt)
- `/var/lib/soundpi/measure/` und `/var/lib/soundpi/mics/` – Messungen und eigene Mikrofon-Kurven
- `/var/lib/soundpi/car.json` – Favoriten, Tag/Nacht, letzte Quelle, Fahr-Ansicht an/aus (Koffer)

## Stand der Erprobung

Alles in diesem Ordner ist **am Schreibtisch** entstanden: Software gegen nachgebaute Dienste
getestet, Schaltungen nachgerechnet, Angaben aus Projekt-Dokumentationen übernommen und als
**[belegt]**, **[Erfahrungswert]** oder **[prüfen]** gekennzeichnet. Nichts davon ist bisher am
echten Fahrzeug, am echten Koffer oder mit echtem CamillaDSP auf dem Pi gelaufen. Die offenen
Punkte stehen jeweils am Ende der Kapitel und in der CLAUDE.md unter „Stand“.
