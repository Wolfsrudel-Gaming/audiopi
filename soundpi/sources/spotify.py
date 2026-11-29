"""Spotify Connect über raspotify (librespot).

librespot meldet Ereignisse über das onevent-Skript (scripts/spotify-event.sh) an
POST /api/hooks/spotify. Eine lokale Steuerung (Pause/Skip) bietet librespot nicht –
gesteuert wird in der Spotify-App. "Trennen" startet den Dienst neu und beendet so
die Sitzung.
"""

from __future__ import annotations

import logging

from ..audio import run
from .base import Source

log = logging.getLogger(__name__)


class SpotifySource(Source):
    id = "spotify"
    label = "Spotify"
    caps = frozenset({"disconnect"})

    def __init__(self, cfg: dict):
        super().__init__()
        self.service = cfg["spotify"]["service"]
        self.connected = True

    def handle_event(self, ev: dict) -> None:
        event = ev.get("event", "")
        fields: dict = {}
        if ev.get("name"):
            fields["title"] = ev["name"]
        if ev.get("artists"):
            fields["artist"] = ", ".join(a for a in ev["artists"].splitlines() if a)
        if ev.get("album"):
            fields["album"] = ev["album"]
        if ev.get("covers"):
            fields["cover"] = ev["covers"].splitlines()[0]
        if ev.get("duration_ms"):
            fields["duration"] = int(ev["duration_ms"]) / 1000
        if ev.get("position_ms"):
            fields["elapsed"] = int(ev["position_ms"]) / 1000

        if event in ("playing", "started"):
            fields["status"] = "play"
        elif event == "paused":
            fields["status"] = "pause"
        elif event == "stopped":
            fields["status"] = "stop"
        elif event in ("session_disconnected", "unavailable"):
            fields.update(status="stop", title="", artist="", album="", cover=None)
        if event == "session_connected" and ev.get("user_name"):
            self.extra = {"client": ev["user_name"]}
        if fields:
            self.update(**fields)

    async def _not_local(self) -> None:
        raise NotImplementedError("Spotify wird über die Spotify-App gesteuert")

    play = pause = next = prev = _not_local

    async def stop(self) -> None:
        await self.disconnect()

    async def disconnect(self) -> None:
        code, out = await run("sudo", "-n", "/usr/bin/systemctl", "restart", self.service)
        if code != 0:
            log.warning("Spotify trennen fehlgeschlagen: %s", out.strip())
        self.update(status="stop", title="", artist="", album="", cover=None)
