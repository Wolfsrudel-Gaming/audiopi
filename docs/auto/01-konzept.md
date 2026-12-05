# 01 – Konzept

**Was:** Zielbild, Blockschaltbild und Stufenplan für „Soundpi Auto“.
**Warum:** Damit du vor dem ersten Kauf weißt, was am Ende im Auto sitzt, in welcher
Reihenfolge es entsteht und was bewusst weggelassen wird.

> **Einordnung (Dezember 2026):** Dieses Kapitel beschreibt den Vollausbau (**Weg B**: eigener
> Verstärker, Zündungslogik, Lenkradtasten). Der schnelle Einstieg ist **Weg A** – Soundpi oder
> Sound-Koffer am AUX-Eingang des vorhandenen Renkforce RF-ARA-300, siehe
> [README dieser Anleitung](README.md#zuerst-lesen-das-radio-bleibt--zwei-wege) und
> [Koffer, Abschnitt 3](../koffer/README.md#3-im-auto-am-renkforce-rf-ara-300).
> Für Weg A sind Zündung/Selbsthaltung (Kapitel 04 ab Abschnitt 4) und Kapitel 06 nicht nötig.

---

## 1. Zielbild

- Zündung an → nach kurzer Startzeit läuft die zuletzt gehörte Quelle weiter.
- Bedienung über das 7"-Touch-Display in der **Fahr-Ansicht** (`/car`): wenige große Tasten.
- Klang über den Klangprozessor CamillaDSP: 10-Band-Equalizer, Presets, Loudness, Balance,
  Hochpass, Laufzeitkorrektur, Fahrzeugkorrektur (bis zu 12 parametrische Filter), Begrenzer.
- Zündung aus → Nachlauf (Standard 30 s), dann fährt der Pi sauber herunter und **trennt sich
  selbst vom Bordnetz**. Ruhestrom des Umbaus: Ziel 0 mA.
- Das Fahrzeug bleibt rückrüstbar: Zwischenstecker statt Schnitte im Kabelbaum.

Quellen: Spotify Connect, AirPlay, Bluetooth (A2DP), Music Assistant (Spotify/Tidal/YouTube
Music), Tidal Connect, Internetradio, USB-Stick (nur lesend), lokale Musik.
Internet kommt vom Handy-Hotspot; ohne Netz bleiben Bluetooth, USB und lokale Musik.

---

## 2. Blockschaltbild

```
                         12-V-BORDNETZ
  Batterie + ──[S2]─────────────────────────────────────────────┐ (eigene Leitung)
  ISO A4 Dauerplus ──[S1 5 A]──┬─ K1 ─┬──[Schutz]── Wandler ──┐ │
                               └─ K2 ─┘            12 V→5 V   │ │
  ISO A7 Zubehör-Plus ──[S3 1 A]──┬── Spule K1                │ │
                                  └── Optokoppler ──► GPIO 27 │ │
                                                              │ │
            ┌──────────────── 5 V ────────────────────────────┘ │
            │                                                   │
   ┌────────┴─────────┐   HDMI + USB (Touch)   ┌──────────────┐ │
   │ Raspberry Pi 4   ├───────────────────────►│ 7"-Display   │ │
   │ ┌──────────────┐ │                        └──────────────┘ │
   │ │ WM8960-HAT   │ │  3,5-mm-Klinke (Line, 1 Vrms)           │
   │ │ (DAC + Mikro)├─┼──────────────────────────┐              │
   │ └──────────────┘ │                          ▼              │
   │ GPIO 24 ─► K2 (Selbsthaltung)        ┌─────────────┐       │
   │ GPIO 25 ─► Freigabe ────────────────►│ Verstärker  │◄──────┘
   │ GPIO 5/6/26, 22/23/16 ◄─ Lenkstock   └──────┬──────┘
   └──────────────────┘     (optional)           │ ISO B (Zwischenstecker)
                                                 ▼
                                   Lautsprecher vorn L/R (10 cm, Armaturenbrett)
```

Signalweg in der Software:

```
Quellen (MPD, Spotify, AirPlay, Bluetooth, Squeezelite, Tidal)
   │
   ▼
ALSA „music“ (Software-Regler nur zum Leiserstellen bei Sprache)   Sprache ─► ALSA „voice“
   │                                                                  │
   └──────────────► dmix 48 kHz auf der Loopback-Karte ◄──────────────┘
                                   │
                                   ▼
            CamillaDSP 4.1.3 (Dienst soundpi-camilladsp)
            Equalizer · Loudness · Hochpass · Laufzeit · Begrenzer · Lautstärke (Main-Fader)
                                   │
                                   ▼
            WM8960, Kopfhörer-/Line-Ausgang ─► Verstärker ─► Lautsprecher
```

Drei Dienste arbeiten zusammen:

| Dienst | Aufgabe |
|---|---|
| `soundpi-core` | Oberfläche, Quellen, steuert CamillaDSP über eine lokale Verbindung |
| `soundpi-camilladsp` | der Klangprozessor; spielt auch dann, wenn soundpi-core hängt |
| `soundpi-car` | Zündung, Herunterfahren, Verstärker-Freigabe, Lenkstock-Tasten; fährt den Pi auch dann herunter, wenn soundpi-core hängt |

---

## 3. Stufenplan

| Stufe | Inhalt | Neu zu kaufen | Fertig, wenn … |
|---|---|---|---|
| **0 – Tischaufbau** | Software mit `--profile car` installieren, Takt-Test des WM8960, Klangseite ausprobieren; Stromversorgung und Verstärker am Labornetzteil aufbauen und testen | Wandler, Relais, Optokoppler, Verstärker, Kleinteile | Ein-/Ausschalten am Labornetzteil klappt zehnmal hintereinander, Ton kommt knackfrei |
| **1 – Minimal-Einbau** | Zwischenstecker, Wandler mit Selbsthaltung, Verstärker an den vorhandenen Frontlautsprechern, Display befestigt, Hochpass und Presets | Halter/Blende, Kabel | Erste Fahrt mit Musik; Ruhestrom nachgemessen |
| **2 – Klang** | Lautsprecher-Hohlraum abdichten, einmessen (Polarität, Pegel, Hochpass, Laufzeit, Fahrzeugkorrektur), bei Bedarf neue 10-cm-Koaxe | Dichtmaterial, evtl. Messmikrofon, evtl. Lautsprecher | Mono-Stimme steht mittig, Klang ausgewogen, nichts klirrt |
| **3 – Komfort** | Lenkradfernbedienung, Lichtsignal für den Nachtmodus, Hotspot-Automatik am Handy, GPS-Tempo-Lautstärke | je nach Wunsch | – |

Größter Klanggewinn pro Euro in diesem Auto *(kangoo-speakers.md §5, eigene Bewertung des
Berichts auf Basis der Belege)*:

1. Klangprozessor mit Messung – kostet mit dem vorhandenen Pi fast nichts.
2. Hohlraum um die Armaturenbrett-Lautsprecher abdichten – Cent-Beträge.
3. Ein ausreichender Verstärker – der einzige zwingende Zukauf im Audio-Teil.
4. Ordentliche 10-cm-Koaxe – erst nach dem Einmessen der Originale entscheiden.
5. Untersitz-Subwoofer – der einzige Weg zu echtem Bass ohne Umbau (Kapitel 12).

---

## 4. Was bewusst NICHT gemacht wird – und warum

| Thema | Warum nicht (jetzt) | Quelle |
|---|---|---|
| **Freisprechen (HFP)** | Ohne Echo-Unterdrückung hört sich der Gesprächspartner selbst; die HAT-Mikrofone sitzen akustisch am schlechtesten Platz. Aufwand hoch, Ergebnis oft schlechter als eine billige Freisprecheinrichtung. Soundpi meldet sich deshalb **nicht** als Freisprecheinrichtung – Anrufe bleiben am Handy. | car-sources.md §2 [B für die Technik, A für die Aufwandsschätzung] |
| **DAB+/UKW per SDR-Stick** | Kein Klanggewinn gegenüber Webradio (DAB+ meist 72–112 kbit/s), spürbare CPU-Last, UKW nur mono. Lohnt nur als Offline-Radio. | car-sources.md §5 |
| **CAN-Bus, OBD** | Am Radio des Kangoo I liegt kein Fahrzeug-CAN. Solange der Pi nur an Dauerplus, Zubehör-Plus, Masse und Lautsprechern hängt, bleibt er außerhalb der sicherheitsrelevanten Fahrzeugfunktionen. | kangoo-radio.md §6 [F]; car-hmi-legal.md §2.2 |
| **Overlay-Dateisystem** (schreibgeschütztes System) | Bricht Auto-Update, Bluetooth-Kopplungen, Music-Assistant-Daten und Docker. Stattdessen: sauberes Herunterfahren und Dateien, die „temporär schreiben, dann umbenennen“. Später mit eigener Datenpartition möglich. | pi-shutdown-boot.md §3 [B/A] |
| **Aufwecken über GPIO 3** | GPIO 3 ist die Taktleitung des Codecs (I2C). | pi-shutdown-boot.md §1.4 [B/F] |
| **Bootloader umstellen** (`POWER_OFF_ON_HALT`) | Nicht nötig, weil die 12 V nach dem Herunterfahren ganz getrennt werden. | pi-shutdown-boot.md §1.5 |
| **Joy-it StromPi V1.1** | Für das Auto ungeeignet – Begründung in Kapitel 02 und 04. | car-power.md §3 [B] |
| **Lautsprecherausgang des HAT an Autolautsprecher** | 1 W an 8 Ω, für 4 Ω nicht spezifiziert. | audio-chain.md §2.1 [B] |
| **Werksdisplay ansteuern / ausbauen** | Display arbeitet mit 5-V-Pegeln, Pi-GPIOs vertragen nur 3,3 V. Das Werksdisplay bleibt eingebaut und angeschlossen (Uhr, evtl. Außentemperatur, evtl. Warnlampen). | kangoo-radio.md §1.4, §1.5 |
| **Türlautsprecher, Blech ausschneiden, Lautsprecher in lose Ablagen** | Kein vorbereiteter Platz, kaum Tiefe; lose Lautsprecher werden beim Unfall zum Geschoss. | kangoo-speakers.md §3.3, Gegenprüfung Nr. 8/9 |
| **Geschwindigkeitssignal vom Tacho** | Am Radiostecker nicht verdrahtet, Quellen widersprechen sich, Abgriff nahe ABS verboten. Für Tempo-Lautstärke gibt es GPS. | kangoo-radio.md §2.5; car-sources.md §6.2 |
| **Lithium-Akku als Puffer (USV)** | Hitze und Kälte im geparkten Auto. | car-power.md §5.2 [A] |
| **Video, Lauftext, Animationen** | In allen Richtlinien für die Fahrt gesperrt. | car-hmi-legal.md §1.2 [B] |
| **44,1 kHz** | Der WM8960 kann mit dem Kernel-Treiber nur 48 kHz; die ganze Kette läuft deshalb mit 48 kHz. Im Auto nicht hörbar. | audio-chain.md §2.3 [B] |

---

## Ergebnis prüfen

- [ ] Du kannst das Blockschaltbild erklären: Woher kommt der Strom, wer schaltet was?
- [ ] Du weißt, welche Stufe du zuerst baust (Stufe 0 auf dem Tisch).
- [ ] Du weißt, dass Freisprechen, DAB+ und CAN bewusst fehlen.
