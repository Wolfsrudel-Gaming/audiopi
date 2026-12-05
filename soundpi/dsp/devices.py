"""ALSA-Soundkarten aus /proc/asound – für die Hardware-Zuordnung am Display (GET /api/dsp/devices).

Gelesen wird nur das Prozess-Dateisystem, kein Gerät wird geöffnet (das würde laufende
Wiedergabe stören):

    /proc/asound/cards              Nummer, Kennung [id], Treiber und Beschreibung je Karte
    /proc/asound/cardN/pcmXp/info   Wiedergabe-PCM X (…c = Aufnahme): id, name, subdevices
    /proc/asound/cardN/stream0      nur USB-Audio: Formate, Kanäle und Raten je Altsetting
    /proc/asound/cardN/usbid        nur USB-Audio

Für Karten ohne stream0 (I2S-Codec wie der WM8960, HDMI) kennt /proc die Fähigkeiten nicht;
dann bleiben channels/formats/rates leer („unbekannt“) und die Oberfläche bietet die üblichen
Werte an. Der Loopback wird ausgeblendet – er ist der interne Weg Soundpi -> CamillaDSP.

Die Umgebungsvariable SOUNDPI_PROC_ASOUND zeigt in den Tests auf einen nachgebauten Baum.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

PROC_ASOUND = "/proc/asound"
_CARD_LINE = re.compile(r"^\s*(\d+)\s+\[(\S+)\s*\]:\s*(\S+)\s*-\s*(.*)$")
_PCM_DIR = re.compile(r"^pcm(\d+)([pc])$")
HIDDEN_DRIVERS = ("Loopback", "Dummy")


def _root() -> Path:
    return Path(os.environ.get("SOUNDPI_PROC_ASOUND") or PROC_ASOUND)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _info(text: str) -> dict[str, str]:
    """`key: value`-Zeilen (pcmXp/info) als Wörterbuch."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            out[key.strip()] = value.strip()
    return out


def parse_cards(text: str) -> list[dict]:
    """Zeilen aus /proc/asound/cards -> [{index, id, driver, description}]."""
    cards: list[dict] = []
    for line in text.splitlines():
        m = _CARD_LINE.match(line)
        if m:
            cards.append({"index": int(m.group(1)), "id": m.group(2), "driver": m.group(3),
                          "description": m.group(4).strip()})
        elif cards and line[:1].isspace() and line.strip():      # eingerückte Folgezeile: Beschreibung
            cards[-1]["description"] = (cards[-1]["description"] + " – " + line.strip()).strip(" –")
    return cards


def parse_stream(text: str) -> dict[str, dict]:
    """USB-stream0 -> {"Playback": {channels, formats, rates}, "Capture": {…}} (nur vorhandene)."""
    out: dict[str, dict] = {}
    current: dict | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if line in ("Playback:", "Capture:"):
            current = out.setdefault(line[:-1], {"channels": set(), "formats": set(), "rates": set()})
        elif current is None or ":" not in line:
            continue
        else:
            key, value = (x.strip() for x in line.split(":", 1))
            if key == "Format":
                current["formats"].update(v for v in value.replace(",", " ").split() if v)
            elif key == "Channels":
                if value.isdigit():
                    current["channels"].add(int(value))
            elif key == "Rates":
                current["rates"].update(int(v) for v in value.replace(",", " ").split() if v.isdigit())
    return {k: {"channels": sorted(v["channels"]), "formats": sorted(v["formats"]),
                "rates": sorted(v["rates"])} for k, v in out.items()}


def scan(root: str | Path | None = None) -> dict:
    """{"outputs": [...], "inputs": [...]} – je Gerät:
    device "hw:CARD=<id>,DEV=<n>", card, name, channels, formats, rates, usb."""
    base = Path(root) if root is not None else _root()
    outputs: list[dict] = []
    inputs: list[dict] = []
    for card in parse_cards(_read(base / "cards")):
        if card["driver"] in HIDDEN_DRIVERS or card["id"] in HIDDEN_DRIVERS:
            continue
        card_dir = base / f"card{card['index']}"
        usb = (card_dir / "usbid").exists() or (card_dir / "stream0").exists()
        streams = parse_stream(_read(card_dir / "stream0")) if usb else {}
        try:
            entries = sorted(p.name for p in card_dir.iterdir())
        except OSError:
            continue
        for name in entries:
            m = _PCM_DIR.match(name)
            if not m:
                continue
            dev, kind = int(m.group(1)), m.group(2)
            info = _info(_read(card_dir / name / "info"))
            caps = streams.get("Playback" if kind == "p" else "Capture", {})
            # Bei mehreren PCMs liefert stream0 nur Werte für das erste (USB hat in der Regel genau eins)
            if dev > 0 and len([e for e in entries if _PCM_DIR.match(e) and e.endswith(kind)]) > 1:
                caps = {}
            entry = {
                "device": f"hw:CARD={card['id']},DEV={dev}",
                "card": card["id"],
                "name": info.get("name") or card["description"] or card["id"],
                "channels": list(caps.get("channels", [])),
                "formats": list(caps.get("formats", [])),
                "rates": list(caps.get("rates", [])),
                "usb": usb,
            }
            (outputs if kind == "p" else inputs).append(entry)
    return {"outputs": outputs, "inputs": inputs}
