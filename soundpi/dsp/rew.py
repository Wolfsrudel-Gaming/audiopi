"""Import der Filterliste aus Room EQ Wizard (Textexport „Filter Settings“).

Beispielzeilen:

    Filter  1: ON  PK       Fc    63.0 Hz  Gain  -5.0 dB  Q  4.00
    Filter  2: ON  LS       Fc     120 Hz  Gain   3.0 dB
    Filter  3: ON  HSQ      Fc   8.000,0 Hz  Gain  -2,5 dB  Q  0,71
    Filter  4: ON  PK       Fc    1,250 Hz  Gain  -3.0 dB  Q  2.000     (Tausendertrennzeichen)
    Filter  5: ON  None

Übernommen wird nur, was sich eindeutig auf die Fahrzeugkorrektur (peq) abbilden lässt:

    PK        -> Peaking   (Fc, Gain, Q)
    LSQ / HSQ -> Lowshelf / Highshelf mit dem angegebenen Q
    LS / HS, „LS 12dB“ / „HS 12dB“ -> Shelf mit Q 0,707
              # ANNAHME: REW rechnet diese Shelves als Filter 2. Ordnung mit Steilheit S = 1,
              # das entspricht Q = 0,707. Nicht gegen REW nachgemessen.
    NO        -> Notch, wenn ein Q dabeisteht

Alles andere (LP, HP, Allpass, Modal, Shelves 1. Ordnung „6dB“, ausgeschaltete Filter, Notch
ohne Q) wird übersprungen und im Ergebnis gemeldet – lieber ein Filter weniger als ein falsches.
"""

from __future__ import annotations

import re

from . import model

_LINE = re.compile(r"^\s*Filter\s+(\d+)\s*:\s*(ON|OFF)\s+(.*?)\s*$", re.IGNORECASE)
_NUMBER = r"([-+]?[0-9][0-9.,]*)"
_FC = re.compile(r"\bFc\s+" + _NUMBER + r"\s*(k?Hz)", re.IGNORECASE)
_GAIN = re.compile(r"\bGain\s+" + _NUMBER + r"\s*dB", re.IGNORECASE)
_Q = re.compile(r"\bQ\s+" + _NUMBER, re.IGNORECASE)

DEFAULT_SHELF_Q = 0.707


def _number(text: str) -> float:
    """Zahl mit Punkt oder Komma als Dezimaltrennzeichen (auch mit Tausendertrennzeichen)."""
    text = text.rstrip(".,")
    if "," in text and "." in text:
        # Das letzte Zeichen von beiden ist das Dezimaltrennzeichen
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    else:
        text = text.replace(",", ".")
    return float(text)


_GROUPED = re.compile(r"[1-9][0-9]{0,2}[.,][0-9]{3}")


def _frequency(text: str, unit: str) -> float:
    """Frequenz in Hz. Ein einzelnes Trennzeichen mit genau drei Ziffern dahinter gilt als
    Tausendertrennzeichen: „1,250 Hz“ (englisch) und „2.500 Hz“ (deutsch) sind 1250 und 2500 Hz.
    Als Dezimalzahl gelesen lägen sie unter 20 Hz und alle Filter über 1 kHz gingen verloren –
    oder, schlimmer, „25,000 Hz“ landete als Filter bei 25 Hz.

    # ANNAHME: REW schreibt Frequenzen mit vier gültigen Stellen (27.60 / 105.0 / 1250), also
    # nie mit drei Nachkommastellen, je nach Sprache des Rechners aber mit Tausendertrennzeichen.
    # Nicht gegen eine echte Exportdatei geprüft. Eine von Hand getippte „63.125 Hz“ wird damit
    # zu 63125 Hz und als „außerhalb“ gemeldet – lieber ein Filter weniger als ein falsches.
    """
    text = text.rstrip(".,")
    if unit.lower() == "khz":
        return _number(text) * 1000.0
    if _GROUPED.fullmatch(text.lstrip("+")):
        return float(text.replace(".", "").replace(",", ""))
    return _number(text)


def _find(pattern: re.Pattern, text: str) -> float | None:
    m = pattern.search(text)
    if not m:
        return None
    try:
        if pattern is _FC:
            return _frequency(m.group(1), m.group(2))
        return _number(m.group(1))
    except ValueError:
        return None


def parse(text: str, channel: str = "both") -> tuple[list[dict], list[str]]:
    """REW-Text lesen -> (peq-Einträge, Meldungen zu übersprungenen/angepassten Zeilen)."""
    if channel not in model.PEQ_CHANNELS:
        channel = "both"
    entries: list[dict] = []
    notes: list[str] = []
    lim = model.LIMITS["peq"]
    for line in str(text).splitlines():
        m = _LINE.match(line)
        if not m:
            continue
        number, state, rest = m.group(1), m.group(2).upper(), m.group(3)
        label = f"Filter {number}"
        parts = rest.split()
        kind = parts[0].upper() if parts else "NONE"
        if kind == "NONE":
            continue
        if state == "OFF":
            notes.append(f"{label}: in REW ausgeschaltet – übersprungen")
            continue
        fc, gain, q = _find(_FC, rest), _find(_GAIN, rest), _find(_Q, rest)
        variant = parts[1].lower() if len(parts) > 1 and parts[1].lower().endswith("db") else ""

        if kind == "PK":
            if fc is None or gain is None or q is None:
                notes.append(f"{label}: PK ohne Fc/Gain/Q – übersprungen")
                continue
            entry = {"type": "Peaking", "freq": fc, "gain": gain, "q": q}
        elif kind in ("LS", "HS", "LSQ", "HSQ"):
            if fc is None or gain is None:
                notes.append(f"{label}: {kind} ohne Fc/Gain – übersprungen")
                continue
            if variant and variant != "12db":
                notes.append(f"{label}: Shelf „{kind} {parts[1]}“ lässt sich nicht eindeutig abbilden – übersprungen")
                continue
            if kind.endswith("Q") and q is None:
                notes.append(f"{label}: {kind} ohne Q – übersprungen")
                continue
            entry = {"type": "Lowshelf" if kind.startswith("L") else "Highshelf", "freq": fc,
                     "gain": gain, "q": q if kind.endswith("Q") else DEFAULT_SHELF_Q}
        elif kind in ("NO", "NOTCH"):
            if fc is None or q is None:
                notes.append(f"{label}: Notch ohne Fc/Q – übersprungen")
                continue
            entry = {"type": "Notch", "freq": fc, "gain": 0.0, "q": q}
        else:
            notes.append(f"{label}: Filtertyp „{kind}“ wird nicht unterstützt – übersprungen")
            continue

        if not lim["freq"]["min"] <= entry["freq"] <= lim["freq"]["max"]:
            notes.append(f"{label}: Frequenz {entry['freq']:g} Hz außerhalb von 20 Hz – 20 kHz – übersprungen")
            continue
        if entry["q"] <= 0:
            notes.append(f"{label}: Q muss größer als 0 sein – übersprungen")
            continue
        if len(entries) >= model.MAX_PEQ:
            notes.append(f"{label}: mehr als {model.MAX_PEQ} Filter – übersprungen")
            continue
        clean = model.validate({"peq": [{**entry, "enabled": True, "channel": channel}]})["peq"][0]
        for key, unit in (("gain", "dB"), ("q", "")):
            if abs(clean[key] - entry[key]) > 0.051:
                notes.append(f"{label}: {key.capitalize() if key == 'gain' else 'Q'} {entry[key]:g} {unit}".rstrip()
                             + f" auf {clean[key]:g} begrenzt")
        entries.append(clean)
    return entries, notes
