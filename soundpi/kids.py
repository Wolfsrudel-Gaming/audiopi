"""Kindermodus: eine zweite, stark vereinfachte Oberfläche für kleine Kinder.

Eltern legen bis zu sechs Bildkacheln fest (Radiosender, Album/Playlist aus der eigenen
Musik oder aus Spotify/Tidal/YouTube Music). Im Kindermodus gelten zusätzlich:
- Höchstlautstärke (auch für Sprachbefehle und das Handy-Streaming über den Pi),
- optionaler Schlaf-Timer: die Musik hört nach X Minuten von selbst auf,
- Sprachsteuerung standardmäßig aus.
Die Einstellungen liegen in <data_dir>/kids.json (von der Oberfläche aus änderbar).
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

from aiohttp import web

from .appkeys import SOUNDPI, UI_DIR

if TYPE_CHECKING:
    from .core import Soundpi

log = logging.getLogger(__name__)

MAX_TILES = 6
SYMBOLS = ["🐻", "🦁", "🐘", "🐶", "🐱", "🐰", "🦊", "🐸", "🐟", "🦖", "🚗", "🚂",
           "🚀", "🌙", "⭐", "🌈", "🎵", "🥁", "🎸", "🧸"]
COLORS = ["#f9a8d4", "#fcd34d", "#86efac", "#93c5fd", "#c4b5fd", "#fdba74"]
DEFAULTS = {
    "enabled": False,
    "tiles": [],
    "max_volume": 50,       # Prozent
    "sleep_minutes": 0,     # 0 = aus; sonst Musik stoppt nach X Minuten
    "calm_after": 15,       # Sekunden ohne Berührung -> ruhiges, dunkles Bild
    "voice": False,         # Sprachsteuerung im Kindermodus
}
KINDS = {"radio", "library", "streaming"}


class Kids:
    def __init__(self, app: "Soundpi"):
        self.app = app
        self.path = Path(app.cfg["general"]["data_dir"]) / "kids.json"
        self.data: dict = json.loads(json.dumps(DEFAULTS))
        self.current: str | None = None       # ID der zuletzt gestarteten Kachel
        self.sleep_until = 0.0
        self._sleep_task: asyncio.Task | None = None

    # -- Speichern -------------------------------------------------------------

    def load(self) -> None:
        try:
            stored = json.loads(self.path.read_text())
            self.data.update({k: v for k, v in stored.items() if k in DEFAULTS})
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1))
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Kindermodus nicht gespeichert: %s", exc)
        self.app.changed()

    @property
    def enabled(self) -> bool:
        return bool(self.data["enabled"])

    @property
    def max_volume(self) -> int:
        return int(self.data["max_volume"])

    def listening_allowed(self) -> bool:
        return not self.enabled or bool(self.data["voice"])

    # -- Zustand für die Oberflächen ---------------------------------------------

    def _current_playing(self) -> str | None:
        tile = self.tile(self.current) if self.current else None
        active = self.app.player.active
        if not tile or not active or active.status == "stop":
            return None
        expected = {"radio": ("mpd", "demo"), "library": ("mpd", "demo"),
                    "streaming": ("ma", "demo")}[tile["kind"]]
        return tile["id"] if active.id in expected else None

    def snapshot(self) -> dict:
        return {
            **{k: self.data[k] for k in ("enabled", "max_volume", "sleep_minutes", "calm_after", "voice")},
            "tiles": self.data["tiles"],
            "current": self._current_playing(),
            "sleep_left": max(0, int(self.sleep_until - time.time())) if self.sleep_until else 0,
            "symbols": SYMBOLS,
            "max_tiles": MAX_TILES,
        }

    def tile(self, tid: str) -> dict | None:
        return next((t for t in self.data["tiles"] if t["id"] == tid), None)

    # -- Ändern -------------------------------------------------------------------

    async def set_enabled(self, on: bool) -> None:
        self.data["enabled"] = bool(on)
        if on and self.app.mixer.volume > self.max_volume:
            await self.app.mixer.set_volume(self.max_volume)
        if not on:
            self._cancel_sleep()
        log.info("Kindermodus %s", "an" if on else "aus")
        self.save()

    async def update_settings(self, values: dict) -> None:
        if "max_volume" in values:
            self.data["max_volume"] = max(10, min(100, int(values["max_volume"])))
            if self.enabled and self.app.mixer.volume > self.max_volume:
                await self.app.mixer.set_volume(self.max_volume)
        if "sleep_minutes" in values:
            self.data["sleep_minutes"] = max(0, min(180, int(values["sleep_minutes"])))
        if "calm_after" in values:
            self.data["calm_after"] = max(5, min(600, int(values["calm_after"])))
        if "voice" in values:
            self.data["voice"] = bool(values["voice"])
        self.save()

    async def add_tile(self, kind: str, name: str, ref: dict, image: str | None = None) -> dict:
        if kind not in KINDS:
            raise ValueError("Unbekannte Kachelart")
        tiles = self.data["tiles"]
        for t in tiles:
            if t["kind"] == kind and t["ref"] == ref:
                return t  # schon vorhanden
        if len(tiles) >= MAX_TILES:
            raise ValueError(f"Höchstens {MAX_TILES} Kacheln – bitte erst eine entfernen")
        if kind == "library" and not image:
            image = await self._library_cover(ref)
        n = len(tiles)
        tile = {"id": secrets.token_hex(4), "kind": kind, "name": name[:40], "ref": ref,
                "image": image, "symbol": None if image else SYMBOLS[n % len(SYMBOLS)],
                "color": COLORS[n % len(COLORS)]}
        tiles.append(tile)
        self.save()
        return tile

    async def _library_cover(self, ref: dict) -> str | None:
        """Cover für ein Album/einen Künstler aus der eigenen Musik (erste Datei)."""
        lib = self.app.player.sources.get("mpd")
        if not lib or not getattr(lib, "connected", False):
            return None
        try:
            if ref.get("album"):
                songs = await lib._cmd("find", "album", ref["album"])
            elif ref.get("artist"):
                songs = await lib._cmd("find", "albumartist", ref["artist"])
            else:
                return None
        except Exception:  # noqa: BLE001
            return None
        return f"/api/cover/mpd?uri={quote(songs[0]['file'])}" if songs else None

    def update_tile(self, tid: str, values: dict) -> dict:
        tile = self.tile(tid)
        if not tile:
            raise KeyError(tid)
        if "symbol" in values:
            sym = values["symbol"]
            tile["symbol"] = sym if sym in SYMBOLS else None
        if "use_image" in values and not values["use_image"]:
            tile["image"] = None
            tile["symbol"] = tile["symbol"] or SYMBOLS[0]
        if "color" in values and values["color"] in COLORS:
            tile["color"] = values["color"]
        if "name" in values and str(values["name"]).strip():
            tile["name"] = str(values["name"]).strip()[:40]
        self.save()
        return tile

    def remove_tile(self, tid: str) -> None:
        self.data["tiles"] = [t for t in self.data["tiles"] if t["id"] != tid]
        if self.current == tid:
            self.current = None
        self.save()

    def move_tile(self, tid: str, delta: int) -> None:
        tiles = self.data["tiles"]
        i = next((n for n, t in enumerate(tiles) if t["id"] == tid), None)
        if i is None:
            raise KeyError(tid)
        j = max(0, min(len(tiles) - 1, i + delta))
        tiles.insert(j, tiles.pop(i))
        self.save()

    # -- Abspielen -------------------------------------------------------------------

    async def play(self, tid: str) -> bool:
        tile = self.tile(tid)
        if not tile:
            raise KeyError(tid)
        player = self.app.player
        # Schon laufende Kachel erneut angetippt: nicht neu starten (Kinder tippen gern mehrfach)
        if self._current_playing() == tid:
            if player.active and player.active.status == "pause":
                await player.command("play")
            return True
        ok = False
        ref = tile["ref"]
        if tile["kind"] == "radio":
            station = next((s for s in player.stations if s["name"] == ref.get("station")), None)
            ok = bool(station) and await player.play_station(station)
        elif tile["kind"] == "library":
            lib = player.library
            if lib and lib.connected:
                ok = await lib.play_library(album=ref.get("album"), artist=ref.get("artist"),
                                            playlist=ref.get("playlist"), shuffle=bool(ref.get("artist")))
        elif tile["kind"] == "streaming":
            ma = self.app.streaming
            if self.app.demo:
                ok = await player.sources["demo"].play_library()
            elif ma and ma.connected:
                await ma.play_uri(ref["uri"], shuffle=ref.get("type") in ("artist", "playlist") or None)
                ok = True
        if ok:
            self.current = tid
            self._start_sleep()
        self.app.changed()
        return ok

    def _cancel_sleep(self) -> None:
        if self._sleep_task:
            self._sleep_task.cancel()
            self._sleep_task = None
        self.sleep_until = 0.0

    def _start_sleep(self) -> None:
        minutes = int(self.data["sleep_minutes"])
        if not minutes or (self._sleep_task and not self._sleep_task.done()):
            return  # Timer läuft schon – neue Kachel verlängert ihn nicht
        self.sleep_until = time.time() + minutes * 60
        self._sleep_task = asyncio.create_task(self._sleep(minutes * 60))

    async def _sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        self.sleep_until = 0.0
        if self.enabled and self.app.player.is_playing():
            log.info("Kindermodus: Schlaf-Timer – Musik aus")
            start = self.app.mixer.volume
            for step in range(1, 11):  # sanft ausblenden
                await self.app.mixer.set_volume(int(start * (10 - step) / 10))
                await asyncio.sleep(1)
            await self.app.player.command("pause")
            await self.app.mixer.set_volume(start)
        self.app.changed()


# ---------------------------------------------------------------------------------
# HTTP-Routen
# ---------------------------------------------------------------------------------

routes = web.RouteTableDef()


def kids(request) -> Kids:
    return request.app[SOUNDPI].kids


async def _json(request) -> dict:
    try:
        return await request.json()
    except ValueError:
        return {}


def _bad(exc: Exception):
    return web.json_response({"ok": False, "error": str(exc)}, status=400)


@routes.get("/kids")
async def kids_page(request):
    return web.FileResponse(UI_DIR / "kids.html", headers={"Cache-Control": "no-cache"})


@routes.get("/api/kids")
async def kids_get(request):
    return web.json_response(kids(request).snapshot())


@routes.post("/api/kids/mode")
async def kids_mode(request):
    k = kids(request)
    await k.set_enabled(bool((await _json(request)).get("enabled", True)))
    return web.json_response({"enabled": k.enabled})


@routes.post("/api/kids/settings")
async def kids_settings(request):
    k = kids(request)
    try:
        await k.update_settings(await _json(request))
    except (TypeError, ValueError) as exc:
        return _bad(exc)
    return web.json_response(k.snapshot())


@routes.post("/api/kids/tiles")
async def kids_add(request):
    data = await _json(request)
    try:
        tile = await kids(request).add_tile(data.get("kind", ""), str(data.get("name", "")),
                                            dict(data.get("ref") or {}), data.get("image"))
    except (TypeError, ValueError) as exc:
        return _bad(exc)
    return web.json_response(tile)


@routes.post("/api/kids/tiles/{tid}")
async def kids_update(request):
    data = await _json(request)
    k = kids(request)
    tid = request.match_info["tid"]
    try:
        if "move" in data:
            k.move_tile(tid, int(data["move"]))
            return web.json_response({"ok": True})
        return web.json_response(k.update_tile(tid, data))
    except KeyError:
        raise web.HTTPNotFound()


@routes.delete("/api/kids/tiles/{tid}")
async def kids_delete(request):
    kids(request).remove_tile(request.match_info["tid"])
    return web.json_response({"ok": True})


@routes.post("/api/kids/play/{tid}")
async def kids_play(request):
    try:
        ok = await kids(request).play(request.match_info["tid"])
    except KeyError:
        raise web.HTTPNotFound()
    return web.json_response({"ok": ok})
