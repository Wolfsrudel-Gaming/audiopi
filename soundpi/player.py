"""Verwaltet alle Quellen: aktive Quelle bestimmen, Konflikte auflösen, Befehle weiterleiten."""

from __future__ import annotations

import asyncio
import difflib
import logging
from typing import Callable

from .intents import normalize
from .sources import Source

log = logging.getLogger(__name__)


class Player:
    def __init__(self, sources: list[Source], stations: list[dict], on_change: Callable[[], None]):
        self.sources = {s.id: s for s in sources}
        self.stations = stations
        self._on_change = on_change
        self.active: Source | None = None
        self._prev_status: dict[str, str] = {}
        for s in sources:
            s.on_change = self._source_changed

    @property
    def library(self):
        """Quelle für Bibliothek/Radio (MPD, im Demo-Modus die Demo-Quelle)."""
        return self.sources.get("mpd") or self.sources.get("demo")

    async def start(self) -> None:
        for s in self.sources.values():
            await s.start()
        playing = [s for s in self.sources.values() if s.status == "play"]
        if playing:
            self.active = playing[0]

    def _source_changed(self, src: Source) -> None:
        prev = self._prev_status.get(src.id)
        self._prev_status[src.id] = src.status
        if src.status == "play" and prev != "play":
            if self.active is not src:
                log.info("Aktive Quelle: %s", src.id)
            self.active = src
            # Ein Lautsprecher spielt eine Sache: andere Quellen pausieren
            for other in self.sources.values():
                if other is src or other.status != "play":
                    continue
                if "pause" in other.caps:
                    asyncio.create_task(self._safe(other.pause()))
                elif "disconnect" in other.caps:
                    # Spotify lässt sich lokal nicht pausieren -> Sitzung beenden
                    asyncio.create_task(self._safe(other.disconnect()))
        elif self.active is None and src.status != "stop":
            self.active = src
        if self.active is src and src.status == "stop":
            # Auf eine andere noch laufende/pausierte Quelle zurückfallen
            alt = [s for s in self.sources.values() if s is not src and s.status != "stop"]
            if alt:
                self.active = max(alt, key=lambda s: s.last_active)
        self._on_change()

    @staticmethod
    async def _safe(coro) -> None:
        try:
            await coro
        except Exception as exc:  # noqa: BLE001
            log.warning("Quellen-Befehl fehlgeschlagen: %s", exc)

    def snapshot(self) -> dict:
        src = self.active
        if src is None:
            return {"source": None, "status": "stop", "caps": []}
        return src.snapshot()

    def is_playing(self) -> bool:
        return bool(self.active and self.active.status == "play")

    async def command(self, action: str) -> bool:
        """play | pause | toggle | next | prev | stop | disconnect. False = nicht möglich."""
        src = self.active
        if src is None:
            if action in ("play", "toggle") and self.library:
                src = self.library
            else:
                return False
        needed = {"toggle": "pause"}.get(action, action)
        if needed not in src.caps:
            return False
        try:
            await getattr(src, action)()
            return True
        except (NotImplementedError, ConnectionError, OSError) as exc:
            log.warning("%s auf %s: %s", action, src.id, exc)
            return False

    # -- Radio ---------------------------------------------------------------

    def find_station(self, query: str, cutoff: float = 0.6) -> dict | None:
        q = normalize(query)
        if not q:
            return None
        names: dict[str, dict] = {}
        for st in self.stations:
            for name in [st["name"], *st.get("aliases", [])]:
                names[normalize(name)] = st
        if q in names:
            return names[q]
        for key, st in names.items():
            if q.replace(" ", "") == key.replace(" ", ""):
                return st
        match = difflib.get_close_matches(q, names.keys(), n=1, cutoff=cutoff)
        return names[match[0]] if match else None

    async def play_station(self, station: dict) -> bool:
        lib = self.library
        if not lib:
            return False
        try:
            await lib.play_station(station)
            return True
        except (ConnectionError, OSError) as exc:
            log.warning("Radio: %s", exc)
            return False
