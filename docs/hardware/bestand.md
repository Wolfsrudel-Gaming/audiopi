# Bestand: vorhandene Altgeräte und ihre Rolle

Wird mit jedem gemeldeten Teil ergänzt. Regel: **Was sich fürs Auto eignet, geht ins Auto** –
dort ist der Bedarf am dringendsten. Rest: Koffer, Zuhause, Satelliten.

Kennzeichnung: **[Typenschild]** = abgelesen, **[prüfen]** = noch zu messen/nachzusehen.

## Lautsprecher

| Teil | Daten | Zustand/Prüfen | Rolle (Vorschlag) |
|---|---|---|---|
| **2× actel SAT 1** (HiFi-Satellitenbox, Made in W. Germany, Nr. 03798/03799 – ein Paar) | 4 Ω, 60 W Nenn / 80 W Musik **[Typenschild]**, Federklemmen hinten, geschlossenes Gehäuse (Satellit eines Sub/Sat-Systems → wenig Tiefbass, dafür robust) | Sicken auf Zerbröseln prüfen (Schaumstoff der 80er/90er), Gleichstromwiderstand ≈ 3–3,5 Ω je Box, Weiche: Elkos auf Alter prüfen; Maße und Chassisgrößen notieren **[prüfen]** | **Auto, Paar hinten** (Laderaum-Seitenwände oder hinter den Vordersitzen): 4 Ω passt genau zum RF-ARA-300 (4 × 40 W an 4 Ω) und später zu jedem Class-D-Modul. Bringt im Kangoo deutlich mehr Körper als die zwei 10-cm-Werkslautsprecher; vorn bleiben die 10-cm-Plätze. |
| **1× Logitech „logi“-Satellit** (vermutlich Z607 oder Z533, Modell auf der Unterseite/am Subwoofer ablesen **[prüfen]**) | kleiner Breitbänder ca. 6–7 cm, passiv, Anschluss meist fest/Cinch zum Sub, Belastbarkeit 8–15 W, Impedanz 4–8 Ω **[prüfen]** | funktioniert? Kabelende? Gibt es den zweiten Satelliten und den Subwoofer? | **Koffer: Abhörlautsprecher im Deckel** (an kleinem Class-D-Modul oder MAX98357A, 3–5 W reichen) – oder als Küchen-/Bad-Satellit mit ESP32 + MAX98357A. Fürs Auto zu klein. |

## Aktivgeräte mit Eingang

| Teil | Daten | Rolle (Vorschlag) |
|---|---|---|
| **Terris NRD 201** (Radio, Globaltronics/Aldi, 2020) | 9 V ⎓ 1 A Hohlstecker, **AUX IN** und **AUX OUT** 3,5 mm **[Typenschild]**, eingebauter Verstärker + Lautsprecher | **Billigster Multiroom-Raum:** ESP32-WROVER + PCM5102A → AUX IN (Verdrahtung `docs/multiroom` 3.2), 15–20 € Material, kein Verstärker nötig. Oder als Koffer-Monitor. Nicht fürs Auto. |

## Noch offen (kommt als nächste Nachrichten)

- Mikrofone (Typ, Anschluss XLR/Klinke/USB, dynamisch/Kondensator)
- Aktive Studio-Lautsprecher (Modell, Eingänge XLR/Cinch/Klinke, Leistung)
- Sonstige Hardware (Verstärker, Soundkarten, Interfaces, Netzteile, Kabel)

## Auto: was daraus folgt

- Hinten: actel SAT 1 Paar → im ersten Schritt direkt an die **hinteren Kanäle des RF-ARA-300**
  (ISO-Stecker B, Fader am Radio nach hinten), später an einen eigenen 4-Kanal-Verstärker.
  Schritt-für-Schritt-Plan: [docs/auto/13](../auto/13-actel-sat1-hinten.md).
- Vorn: die 10-cm-Werksplätze bleiben; ob die Werkslautsprecher taugen oder ein günstiges
  10-cm-Koax-Paar (20–35 €) hineinkommt, entscheidet eine Messung (`docs/einmessen`).
- Sub: später, wenn gewünscht (Platz unter dem Beifahrersitz oder im Laderaum).
