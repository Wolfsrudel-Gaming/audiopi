"""Multiroom: mehrere Räume synchron über Snapcast.

Rollen (`[multiroom] role`):

    off     kein Multiroom (Standard)
    server  dieser Soundpi verteilt seine Musik: snapserver nimmt am Loopback auf, die eigene
            Wiedergabe läuft über einen lokalen snapclient (sonst wären die Räume nicht synchron)
    client  dieser Soundpi ist Empfänger (Satellit): snapclient spielt den Strom des Servers,
            die eigenen Quellen bleiben nutzbar

Empfänger können auch ESP32-Platinen mit Snapclient-Firmware sein (siehe satellite/esp32/).

Dieses Modul spricht nur mit der Steuer-Schnittstelle des Snapservers (JSON-RPC über HTTP,
Port 1780): Räume auflisten, Lautstärke, Stumm, Name, Laufzeit-Ausgleich. Ton fasst es nicht an –
das erledigen snapserver/snapclient als eigene Dienste.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import socket
from typing import TYPE_CHECKING

import aiohttp
from aiohttp import web

from .appkeys import SOUNDPI

if TYPE_CHECKING:
    from .core import Soundpi

log = logging.getLogger(__name__)

ROLES = ("off", "server", "client")
RPC_PORT = 1780
POLL = 3.0
NAME_LENGTH = 32
LATENCY_RANGE = (-500, 2000)     # ms; negativ = dieser Raum spielt früher

DEMO_ROOMS = [
    {"id": "soundpi-wohnzimmer", "name": "Wohnzimmer", "connected": True, "volume": 100, "muted": False,
     "latency_ms": 0, "self": True, "host": "soundpi", "kind": "Raspberry Pi"},
    {"id": "esp32-kueche", "name": "Küche", "connected": True, "volume": 60, "muted": False,
     "latency_ms": 20, "self": False, "host": "esp32-kueche", "kind": "ESP32"},
    {"id": "soundpi-werkstatt", "name": "Werkstatt", "connected": False, "volume": 45, "muted": False,
     "latency_ms": 0, "self": False, "host": "werkstatt", "kind": "Raspberry Pi"},
]


class MultiroomError(Exception):
    """Fehler mit kurzem deutschem Text fürs Display."""


def rpc_url_for(cfg: dict) -> str:
    """Adresse der Steuer-Schnittstelle: lokal beim Server, beim Empfänger die des Servers."""
    role = cfg.get("role", "off")
    if role == "server":
        return str(cfg.get("rpc_url") or f"http://127.0.0.1:{RPC_PORT}/jsonrpc")
    if role == "client":
        server = str(cfg.get("server") or "").strip()
        if not server:
            return ""        # Server wird per mDNS gefunden – dann kennen wir seine Adresse nicht
        host = f"[{server}]" if ":" in server and not server.startswith("[") else server
        return f"http://{host}:{RPC_PORT}/jsonrpc"
    return ""


def kind_of(host: dict) -> str:
    """Geräteart aus den Angaben, die der Client dem Server meldet."""
    text = f"{host.get('os', '')} {host.get('arch', '')}".lower()
    if "esp" in text or "freertos" in text:
        return "ESP32"
    if "raspbian" in text or "raspberry" in text or "debian" in text or "aarch64" in text or "arm" in text:
        return "Raspberry Pi"
    if "android" in text:
        return "Android"
    return "Gerät"


def parse_status(status: dict, own_ids: tuple[str, ...]) -> tuple[list[dict], str]:
    """Antwort von Server.GetStatus -> (Räume, Zustand des Stroms)."""
    server = status.get("server", status)
    rooms: list[dict] = []
    for group in server.get("groups", []):
        for client in group.get("clients", []):
            conf, host = client.get("config", {}), client.get("host", {})
            vol = conf.get("volume", {})
            cid = str(client.get("id", ""))
            host_name = str(host.get("name", ""))
            rooms.append({
                "id": cid,
                "name": str(conf.get("name") or host_name or cid),
                "connected": bool(client.get("connected")),
                "volume": int(vol.get("percent", 100)),
                # Stumm zählt für die Oberfläche auch, wenn die ganze Gruppe stumm ist
                "muted": bool(vol.get("muted")) or bool(group.get("muted")),
                "latency_ms": int(conf.get("latency", 0)),
                "self": cid in own_ids or (bool(host_name) and host_name in own_ids),
                "host": host_name,
                "kind": kind_of(host),
                "group": str(group.get("id", "")),
            })
    rooms.sort(key=lambda r: (not r["self"], not r["connected"], r["name"].lower()))
    streams = server.get("streams", [])
    stream = "playing" if any(s.get("status") == "playing" for s in streams) else "idle"
    return rooms, stream


class Multiroom:
    def __init__(self, app: "Soundpi"):
        self.app = app
        cfg = app.cfg.get("multiroom", {})
        role = str(cfg.get("role", "off"))
        self.role = role if role in ROLES else "off"
        self.demo = bool(app.demo)
        self.url = rpc_url_for({**cfg, "role": self.role})
        self.server = str(cfg.get("server") or "")
        host = socket.gethostname()
        # So nennt die Vorlage snapclient.env den eigenen Empfänger (--hostID)
        self.own_ids = tuple(x for x in (str(cfg.get("client_id") or ""), f"soundpi-{host}", host) if x)
        self.online = False
        self.stream = "idle"
        self.rooms: list[dict] = copy.deepcopy(DEMO_ROOMS) if self.demo and self.role != "off" else []
        self._task: asyncio.Task | None = None
        self._session: aiohttp.ClientSession | None = None
        self._rpc_id = 0
        self._warned = False

    @property
    def enabled(self) -> bool:
        return self.role != "off"

    # -- Lebenszyklus --------------------------------------------------------------

    async def start(self) -> None:
        if not self.enabled:
            return
        if self.demo:
            self.online = True
            return
        if not self.url:
            return
        self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4))
        self._task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None
        if self._session:
            await self._session.close()
            self._session = None

    async def _poll_loop(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception as exc:  # noqa: BLE001 - die Schleife darf nie sterben
                log.warning("Multiroom-Abfrage fehlgeschlagen: %s", exc)
            await asyncio.sleep(POLL)

    # -- Zustand ---------------------------------------------------------------------

    def snapshot(self) -> dict | None:
        """Für state.multiroom; None, wenn Multiroom aus ist."""
        if not self.enabled:
            return None
        return {"role": self.role, "online": self.online, "server": self.server,
                "stream": self.stream, "rooms": [dict(r) for r in self.rooms]}

    async def _rpc(self, method: str, params: dict | None = None) -> dict:
        if not self._session or not self.url:
            raise MultiroomError("Kein Multiroom-Server eingestellt")
        self._rpc_id += 1
        body: dict = {"id": self._rpc_id, "jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        try:
            async with self._session.post(self.url, json=body) as resp:
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
            raise MultiroomError("Multiroom-Server antwortet nicht") from exc
        if not isinstance(data, dict):
            raise MultiroomError("Unerwartete Antwort vom Multiroom-Server")
        if data.get("error"):
            message = data["error"].get("message", "Fehler") if isinstance(data["error"], dict) else "Fehler"
            raise MultiroomError(f"Multiroom-Server: {message}")
        result = data.get("result")
        return result if isinstance(result, dict) else {}

    async def refresh(self) -> None:
        """Räume neu lesen; meldet Änderungen an die Oberflächen."""
        before = (self.online, self.stream, self.rooms)
        try:
            status = await self._rpc("Server.GetStatus")
        except MultiroomError as exc:
            if not self._warned:
                log.warning("Multiroom: %s (%s)", exc, self.url)
                self._warned = True
            self.online = False
        else:
            self._warned = False
            self.online = True
            self.rooms, self.stream = parse_status(status, self.own_ids)
        if before != (self.online, self.stream, self.rooms):
            self.app.changed()

    def _room(self, room_id: str) -> dict:
        for room in self.rooms:
            if room["id"] == room_id:
                return room
        raise MultiroomError("Diesen Raum gibt es nicht")

    # -- Aktionen --------------------------------------------------------------------

    async def set_room(self, room_id: str, volume=None, muted=None, name=None, latency_ms=None) -> dict:
        """Lautstärke/Stumm/Name/Laufzeit eines Raums setzen. Gibt den Raum zurück."""
        room = self._room(room_id)
        if volume is not None or muted is not None:
            if volume is not None:
                if isinstance(volume, bool) or not isinstance(volume, (int, float)):
                    raise MultiroomError("Ungültige Lautstärke")
                room["volume"] = max(0, min(100, int(round(volume))))
            if muted is not None:
                room["muted"] = bool(muted)
            if not self.demo:
                await self._rpc("Client.SetVolume", {
                    "id": room_id, "volume": {"percent": room["volume"], "muted": room["muted"]}})
        if name is not None:
            clean = " ".join(str(name).split())[:NAME_LENGTH]
            if not clean:
                raise MultiroomError("Der Name darf nicht leer sein")
            room["name"] = clean
            if not self.demo:
                await self._rpc("Client.SetName", {"id": room_id, "name": clean})
        if latency_ms is not None:
            if isinstance(latency_ms, bool) or not isinstance(latency_ms, (int, float)):
                raise MultiroomError("Ungültige Laufzeit")
            room["latency_ms"] = max(LATENCY_RANGE[0], min(LATENCY_RANGE[1], int(round(latency_ms))))
            if not self.demo:
                await self._rpc("Client.SetLatency", {"id": room_id, "latency": room["latency_ms"]})
        self.app.changed()
        return dict(room)

    async def forget(self, room_id: str) -> None:
        """Einen (abgemeldeten) Raum aus der Liste des Servers löschen."""
        room = self._room(room_id)
        if room["connected"]:
            raise MultiroomError("Der Raum ist noch verbunden")
        if not self.demo:
            await self._rpc("Server.DeleteClient", {"id": room_id})
        self.rooms = [r for r in self.rooms if r["id"] != room_id]
        self.app.changed()


# ---------------------------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------------------------

multiroom_routes = web.RouteTableDef()


def _mr(request: web.Request) -> Multiroom:
    return request.app[SOUNDPI].multiroom


async def _json(request: web.Request) -> dict:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _error(message: str, status: int = 400) -> web.Response:
    return web.json_response({"ok": False, "message": message}, status=status)


@multiroom_routes.get("/api/multiroom")
async def multiroom_get(request):
    mr = _mr(request)
    return web.json_response(mr.snapshot() or {"role": "off", "online": False, "rooms": []})


@multiroom_routes.post("/api/multiroom/room")
async def multiroom_room(request):
    mr = _mr(request)
    if not mr.enabled:
        return _error("Multiroom ist ausgeschaltet", 404)
    data = await _json(request)
    room_id = data.get("id")
    if not isinstance(room_id, str) or not room_id:
        return _error("Raum fehlt")
    try:
        room = await mr.set_room(room_id, volume=data.get("volume"), muted=data.get("muted"),
                                 name=data.get("name"), latency_ms=data.get("latency_ms"))
    except MultiroomError as exc:
        return _error(str(exc))
    return web.json_response({"ok": True, "room": room})


@multiroom_routes.post("/api/multiroom/forget")
async def multiroom_forget(request):
    mr = _mr(request)
    if not mr.enabled:
        return _error("Multiroom ist ausgeschaltet", 404)
    room_id = (await _json(request)).get("id")
    try:
        await mr.forget(room_id if isinstance(room_id, str) else "")
    except MultiroomError as exc:
        return _error(str(exc))
    return web.json_response({"ok": True})
