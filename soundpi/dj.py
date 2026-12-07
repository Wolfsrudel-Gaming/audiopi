"""DJ-Modus: Mixxx mit USB-Controller (Numark Mixtrack Platinum/FX u. a.) vom Display aus starten.

Das eigentliche Starten übernimmt scripts/dj.sh (root über sudoers): Controller erkennen, Mixxx-
Einstellungen beim ersten Mal anlegen (Audio über den Controller oder über das Soundpi-Gerät "music",
Controller-Mapping), Mixxx im Vollbild in der Desktop-Sitzung starten. Hier: Zustand lesen, Aktionen
auslösen, Demo. Während Mixxx läuft, pausiert Soundpi seine eigene Wiedergabe.
"""
from __future__ import annotations

import logging
import os
import time

from aiohttp import web

from .appkeys import SOUNDPI
from .audio import run

log = logging.getLogger("soundpi.dj")

DJ_SCRIPT = "/opt/soundpi/scripts/dj.sh"
ACTIONS = ("start", "stop", "setup")
DEMO = {"installed": True, "version": "2.5.0", "running": False, "session": True,
        "controller": "Mixtrack Platinum FX", "card": "PlatinumFX",
        "midi": "Mixtrack Platinum FX: Mixtrack Platinum FX MIDI 1",
        "mapping": "Numark Mixtrack Platinum FX.midi.xml", "music": "/srv/soundpi/music", "user": "pi",
        "configured": True, "broadcast": True}


class Dj:
    def __init__(self, app):
        self.app = app
        self.cfg = app.cfg.get("dj", {})
        self.demo = app.demo
        self.demo_state = dict(DEMO)
        self._cache: tuple[float, dict] | None = None
        self.started_at: float | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled")) or self.demo

    async def status(self) -> dict:
        """{"available", "enabled", "installed", "running", "session", "controller", "card", "midi", "mapping", …}"""
        info = {"available": False, "enabled": self.enabled, "installed": False, "version": "", "running": False,
                "session": None, "controller": None, "card": None, "midi": None, "mapping": None,
                "music": self.cfg.get("music_dir") or "/srv/soundpi/music", "user": None, "configured": False,
                "broadcast": False, "since": self.started_at}
        if self.demo:
            d = dict(self.demo_state)
            return {**info, **d, "available": True, "since": self.started_at}
        if not os.access(DJ_SCRIPT, os.X_OK):
            return info
        if self._cache and time.time() - self._cache[0] < 2:
            return self._cache[1]
        code, out = await run("sudo", "-n", DJ_SCRIPT, "status", timeout=10)
        if code != 0:
            info["problem"] = out.strip()[:200]
            return info
        for line in out.splitlines():
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip()
            if key in ("installed", "running", "session", "configured", "broadcast"):
                info[key] = value == "1"
            elif key in ("controller", "card", "midi", "mapping"):
                info[key] = None if value in ("", "-") else value
            elif key in ("version", "music", "user"):
                info[key] = value
        info["available"] = True
        if not info["running"]:
            self.started_at = None
        self._cache = (time.time(), info)
        return info

    def snapshot(self) -> dict:
        """Für /api/state: nur das Nötige, ohne Skriptaufruf (Zustand aus dem letzten status())."""
        st = self.demo_state if self.demo else (self._cache[1] if self._cache else {})
        return {"enabled": self.enabled, "running": bool(st.get("running")), "controller": st.get("controller"),
                "since": self.started_at}

    async def action(self, action: str) -> dict:
        if action not in ACTIONS:
            raise web.HTTPBadRequest(text=f"Unbekannte Aktion: {action}")
        if self.demo:
            if action == "start":
                self.demo_state["running"] = True
                self.started_at = time.time()
            elif action == "stop":
                self.demo_state["running"] = False
                self.started_at = None
            self.demo_state["configured"] = True
            self.app.changed()
            return {"ok": True, "demo": True, "output": f"Demo: {action}", "dj": await self.status()}
        if not os.access(DJ_SCRIPT, os.X_OK):
            raise web.HTTPServiceUnavailable(text="DJ-Modus nicht eingerichtet (scripts/dj.sh fehlt)")
        if action == "start" and self.app.is_playing():
            try:
                await self.app.player.command("pause")   # Mixxx bekommt die Anlage
            except Exception as exc:   # pragma: no cover - Player ohne Quelle
                log.debug("pause vor Mixxx: %s", exc)
        stdin = None
        if action in ("start", "setup"):
            # Zugangsdaten für die Live-Übertragung an den Beamer-Empfänger (soundpi/djstream.py) – über stdin
            stream = getattr(self.app, "djstream", None)
            if stream and stream.server:
                stdin = f"broadcast {stream.port} {stream.password}\n".encode()
        code, out = await run("sudo", "-n", DJ_SCRIPT, action, stdin=stdin, timeout=30)
        self._cache = None
        if action == "start" and code == 0:
            self.started_at = time.time()
        elif action == "stop":
            self.started_at = None
        self.app.changed()
        return {"ok": code == 0, "output": out.strip(), "dj": await self.status()}


routes = web.RouteTableDef()


@routes.get("/api/dj")
async def dj_status(request):
    """DJ-Modus: Mixxx installiert/läuft, erkannter USB-Controller, ALSA-Karte, Mapping."""
    return web.json_response(await request.app[SOUNDPI].dj.status())


@routes.post("/api/dj")
async def dj_action(request):
    """{"action": "start|stop|setup"} – Mixxx im Vollbild starten/beenden, Einstellungen anlegen."""
    app = request.app[SOUNDPI]
    try:
        data = await request.json()
    except Exception:
        data = {}
    return web.json_response(await app.dj.action(str((data or {}).get("action") or "")))
