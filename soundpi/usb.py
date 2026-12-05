"""USB-Stick mit Musik.

Das Einhängen (nur lesend) macht `scripts/usb-music.sh`, angestoßen von udev
(`config/99-soundpi-usb.rules`). Dieses Modul führt nur Buch: Welche Sticks stecken gerade?
- Beim Start werden die Ordner unter `usb.mount_root` eingelesen (nur echte Einhängepunkte –
  ein leer zurückgebliebener Ordner zählt nicht).
- Danach meldet das Skript jedes Einstecken/Abziehen über `POST /api/usb/event`
  (nur vom Gerät selbst erlaubt).
Die Liste steht als `state.usb` für die Oberflächen bereit.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING

from aiohttp import web

from .appkeys import SOUNDPI

if TYPE_CHECKING:
    from .core import Soundpi

log = logging.getLogger(__name__)

MAX_LABEL = 32
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"})


def clean_label(text: str) -> str:
    """Datenträgernamen zu einem harmlosen Ordnernamen machen (wie clean_label in usb-music.sh).

    Erlaubt sind nur A–Z, a–z, 0–9 und . _ - ; Umlaute werden umschrieben, alles andere wird
    zu "_". Keine führenden/abschließenden Sonderzeichen (also nie ".." oder "-rf"),
    höchstens 32 Zeichen. Leer heißt: unbrauchbar, der Aufrufer nimmt UUID oder "USB".
    """
    s = str(text).translate(_UMLAUTS)
    s = re.sub(r"[^A-Za-z0-9._-]", "_", s)
    s = re.sub(r"_+", "_", s)
    return s.strip("._-")[:MAX_LABEL].rstrip("._-")


def is_mount(path: Path) -> bool:
    return os.path.ismount(path)


class Usb:
    def __init__(self, app: "Soundpi"):
        self.app = app
        self.root = Path(app.cfg.get("usb", {}).get("mount_root", "/srv/soundpi/music/usb"))
        self.sticks: dict[str, dict] = {}      # Label -> {"label", "path"}

    async def start(self) -> None:
        self.rescan()

    async def stop(self) -> None:
        pass

    def rescan(self) -> None:
        """Schon eingehängte Sticks finden (z. B. steckte der Stick beim Einschalten schon)."""
        found: dict[str, dict] = {}
        try:
            entries = sorted(self.root.iterdir())
        except OSError:
            entries = []
        for entry in entries:
            if entry.name == clean_label(entry.name) and entry.is_dir() and is_mount(entry):
                found[entry.name] = {"label": entry.name, "path": str(entry)}
        if found != self.sticks:
            self.sticks = found
            self.app.changed()

    def snapshot(self) -> list[dict]:
        """Für state.usb: [{"label": "MUSIK", "path": "/srv/soundpi/music/usb/MUSIK"}]."""
        return [dict(self.sticks[k]) for k in sorted(self.sticks)]

    def _check(self, label, path) -> tuple[str, str]:
        """Meldung des Skripts prüfen: Der Ordner muss direkt unter mount_root liegen."""
        if not isinstance(label, str) or not label or label != clean_label(label):
            raise ValueError("Ungültiger Name")
        expected = self.root / label
        if path is not None and (not isinstance(path, str) or Path(path) != expected):
            raise ValueError("Ungültiger Pfad")
        return label, str(expected)

    async def handle_event(self, action: str, label, path=None) -> dict:
        """Einstecken/Abziehen verbuchen. Wirft ValueError bei unbrauchbaren Angaben."""
        if action not in ("add", "remove"):
            raise ValueError("Unbekannte Aktion")
        label, path = self._check(label, path)
        if action == "add":
            self.sticks[label] = {"label": label, "path": path}
            log.info("USB-Stick eingesteckt: %s", label)
        else:
            was_known = self.sticks.pop(label, None) is not None
            log.info("USB-Stick entfernt: %s%s", label, "" if was_known else " (war nicht bekannt)")
            await self._stop_if_playing(label)
        self.app.changed()
        return {"label": label, "path": path}

    async def _stop_if_playing(self, label: str) -> None:
        """Lief gerade ein Titel vom abgezogenen Stick, die Wiedergabe anhalten –
        sonst hangelt sich MPD mit Lesefehlern durch die ganze Liste."""
        player = getattr(self.app, "player", None)
        mpd = player.sources.get("mpd") if player else None
        uri = getattr(mpd, "_song_uri", "") or ""
        # ANNAHME: mount_root liegt direkt im Musikordner von MPD (Vorgabe .../music/usb),
        # die Titel heißen dort also "usb/<LABEL>/…".
        if mpd is None or not uri.startswith(f"{self.root.name}/{label}/"):
            return
        if getattr(mpd, "status", "stop") == "stop":
            return
        try:
            await mpd.stop()
            log.info("Wiedergabe angehalten – der Stick %s ist weg", label)
        except Exception as exc:  # noqa: BLE001
            log.debug("Anhalten nach Abziehen: %s", exc)


# ---------------------------------------------------------------------------------
# HTTP-Routen
# ---------------------------------------------------------------------------------

usb_routes = web.RouteTableDef()


@usb_routes.post("/api/usb/event")
async def usb_event(request):
    # Nur das udev-Skript auf dem Gerät selbst darf Sticks an- und abmelden
    if request.remote not in ("127.0.0.1", "::1"):
        raise web.HTTPForbidden(text="Nur vom Gerät selbst erlaubt")
    try:
        data = await request.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return web.json_response({"ok": False, "message": "Ungültige Meldung"}, status=400)
    usb: Usb = request.app[SOUNDPI].usb
    try:
        stick = await usb.handle_event(str(data.get("action", "")), data.get("label"), data.get("path"))
    except ValueError as exc:
        return web.json_response({"ok": False, "message": str(exc)}, status=400)
    return web.json_response({"ok": True, **stick, "usb": usb.snapshot()})
