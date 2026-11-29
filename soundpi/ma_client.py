"""Schlanker Music-Assistant-Client (WebSocket-API, Python >= 3.11).

Der offizielle `music-assistant-client` braucht Python 3.13 und ist an eine exakte
Modell-Version gebunden. Soundpi braucht nur wenige Befehle, deshalb sprechen wir das
Protokoll direkt:

  -> {"message_id": ID, "command": "players/all", "args": {...}}
  <- {"message_id": ID, "result": ..., "partial": true|false}   bzw. {"message_id", "error_code", "details"}
  <- {"event": "player_updated", "object_id": ..., "data": {...}}
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import urllib.parse
from typing import Any, Callable

import aiohttp

log = logging.getLogger(__name__)


class MaError(Exception):
    pass


class MaClient:
    def __init__(self, url: str, token: str, session: aiohttp.ClientSession):
        self.url = url.rstrip("/")
        self.token = token
        self.session = session
        self.server_info: dict = {}
        self.players: dict[str, dict] = {}
        self.queues: dict[str, dict] = {}
        self.on_event: Callable[[str, str | None, Any], None] = lambda *_: None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._ids = itertools.count(1)
        self._pending: dict[str, asyncio.Future] = {}
        self._partial: dict[str, list] = {}

    @property
    def connected(self) -> bool:
        return self._ws is not None and not self._ws.closed

    async def connect(self) -> None:
        """Verbinden + anmelden. Danach run() im Hintergrund laufen lassen."""
        self._ws = await self.session.ws_connect(f"{self.url}/ws", heartbeat=55, max_msg_size=0)
        self.server_info = await self._ws.receive_json(timeout=15)
        if self.server_info.get("schema_version", 0) >= 28:
            # Antwort direkt lesen (run() läuft noch nicht)
            await self._ws.send_json({"message_id": "auth", "command": "auth", "args": {"token": self.token}})
            while True:
                msg = await self._ws.receive_json(timeout=15)
                if msg.get("message_id") == "auth":
                    break
            if "error_code" in msg or not (msg.get("result") or {}).get("authenticated", True):
                await self._ws.close()
                raise MaError(f"Anmeldung fehlgeschlagen: {msg.get('details', msg)}")

    async def run(self) -> None:
        """Nachrichten lesen, bis die Verbindung endet."""
        assert self._ws
        try:
            async for raw in self._ws:
                if raw.type != aiohttp.WSMsgType.TEXT:
                    if raw.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSED):
                        break
                    continue
                self._handle(raw.json())
        finally:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(MaError("Verbindung getrennt"))
            self._pending.clear()

    def _handle(self, msg: dict) -> None:
        if "event" in msg:
            event, oid, data = msg["event"], msg.get("object_id"), msg.get("data")
            if event == "player_updated" and isinstance(data, dict):
                self.players[data["player_id"]] = data
            elif event == "player_removed" and oid:
                self.players.pop(oid, None)
            elif event == "queue_updated" and isinstance(data, dict):
                self.queues[data["queue_id"]] = data
            elif event == "queue_time_updated" and oid in self.queues:
                self.queues[oid]["elapsed_time"] = data
            self.on_event(event, oid, data)
            return
        mid = msg.get("message_id")
        fut = self._pending.get(mid)
        if fut is None:
            return
        if "error_code" in msg:
            self._partial.pop(mid, None)
            fut.set_exception(MaError(msg.get("details") or msg["error_code"]))
        elif msg.get("partial"):
            self._partial.setdefault(mid, []).extend(msg.get("result") or [])
        else:
            result = msg.get("result")
            if mid in self._partial:
                result = self._partial.pop(mid) + (result or [])
            fut.set_result(result)

    async def call(self, command: str, timeout: float = 30, **args) -> Any:
        if not self.connected:
            raise MaError("nicht verbunden")
        mid = f"sp{next(self._ids)}"
        fut = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        try:
            await self._ws.send_json({"message_id": mid, "command": command, "args": args})
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(mid, None)

    async def load_state(self) -> None:
        self.players = {p["player_id"]: p for p in await self.call("players/all")}
        self.queues = {q["queue_id"]: q for q in await self.call("player_queues/all")}

    async def close(self) -> None:
        if self._ws is not None:
            await self._ws.close()

    # -- Bilder -----------------------------------------------------------------

    def image_url(self, image: dict | None, size: int = 0) -> str | None:
        if not image or not image.get("path"):
            return None
        if image.get("remotely_accessible"):
            return image["path"]
        base = self.server_info.get("base_url") or self.url
        if image.get("proxy_id"):
            return f"{base}/imageproxy/{image['proxy_id']}?size={size}"
        path = urllib.parse.quote(urllib.parse.quote(image["path"]))
        return f"{base}/imageproxy?path={path}&provider={image.get('provider', '')}&size={size}"

    def item_image(self, item: dict | None, size: int = 0, _depth: int = 0) -> str | None:
        """Bild eines Medien-Elements: eigenes Bild, sonst Album, sonst Künstler."""
        if not item or _depth > 2:
            return None
        img = item.get("image")
        if isinstance(img, dict) and img.get("type", "thumb") == "thumb":
            return self.image_url(img, size)
        if (album := item.get("album")) and (url := self.item_image(album, size, _depth + 1)):
            return url
        for img in (item.get("metadata") or {}).get("images") or []:
            if img.get("type") == "thumb":
                return self.image_url(img, size)
        for artist in item.get("artists") or []:
            if url := self.item_image(artist, size, _depth + 1):
                return url
        return None
