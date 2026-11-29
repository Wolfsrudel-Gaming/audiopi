"""Gemeinsame Schnittstelle aller Audioquellen."""

from __future__ import annotations

import time
from typing import Callable


class Source:
    """Eine Quelle (MPD, AirPlay, Spotify …) mit einheitlichem Zustand.

    Unterklassen setzen `caps` auf die Aktionen, die sie lokal steuern können,
    und rufen `self.update(...)` auf, wenn sich etwas ändert.
    """

    id = "base"
    label = "Quelle"
    caps: frozenset[str] = frozenset()

    def __init__(self) -> None:
        self.on_change: Callable[["Source"], None] = lambda s: None
        self.connected = False
        self.status = "stop"          # play | pause | stop
        self.title = ""
        self.artist = ""
        self.album = ""
        self.cover: str | None = None
        self.duration = 0.0
        self.elapsed = 0.0
        self.elapsed_at = time.time()
        self.extra: dict = {}
        self.last_active = 0.0

    def update(self, **fields) -> None:
        changed = False
        for key, value in fields.items():
            if getattr(self, key) != value:
                setattr(self, key, value)
                changed = True
        if "elapsed" in fields:
            self.elapsed_at = time.time()
        if fields.get("status") == "play":
            self.last_active = time.time()
        if changed or "elapsed" in fields:
            self.on_change(self)

    def snapshot(self) -> dict:
        return {
            "source": self.id,
            "label": self.label,
            "connected": self.connected,
            "status": self.status,
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "cover": self.cover,
            "duration": self.duration,
            "elapsed": self.elapsed,
            "elapsed_at": self.elapsed_at,
            "caps": sorted(self.caps),
            **self.extra,
        }

    async def start(self) -> None:  # Hintergrund-Tasks starten
        pass

    async def play(self) -> None:
        raise NotImplementedError

    async def pause(self) -> None:
        raise NotImplementedError

    async def toggle(self) -> None:
        await (self.pause() if self.status == "play" else self.play())

    async def next(self) -> None:
        raise NotImplementedError

    async def prev(self) -> None:
        raise NotImplementedError

    async def stop(self) -> None:
        await self.pause()
