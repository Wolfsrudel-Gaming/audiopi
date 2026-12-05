"""HTTP-Routen für den Auto-Betrieb (``car_routes``), siehe API-Vertrag in der Spezifikation.

Einbinden in soundpi-core: ``app.add_routes(car_routes)``; das ``Soundpi``-Objekt braucht ein
Attribut ``car`` (``Car`` oder ``None``, wenn ``car.enabled = false`` – dann antworten alle
Routen mit 404).
"""

from __future__ import annotations

from aiohttp import web

from ..appkeys import SOUNDPI, UI_DIR
from .controller import Car, CarError

car_routes = web.RouteTableDef()

# Nur der Dienst soundpi-car auf demselben Rechner darf Ereignisse melden und Ausgänge abfragen.
LOCAL = ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def car(request: web.Request) -> Car:
    obj = getattr(request.app[SOUNDPI], "car", None)
    if obj is None:
        raise web.HTTPNotFound(text="Auto-Betrieb ist nicht eingeschaltet (car.enabled)")
    return obj


def _local_only(request: web.Request) -> None:
    if request.remote not in LOCAL:
        raise web.HTTPForbidden(text="nur vom Gerät selbst")


async def _json(request: web.Request) -> dict:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _bad(exc: Exception) -> web.Response:
    return web.json_response({"ok": False, "error": str(exc)}, status=400)


@car_routes.get("/car")
async def car_page(request):
    car(request)
    page = UI_DIR / "car.html"
    if not page.is_file():
        raise web.HTTPNotFound(text="ui/car.html fehlt")
    return web.FileResponse(page, headers={"Cache-Control": "no-cache"})


@car_routes.get("/api/car")
async def car_get(request):
    c = car(request)
    return web.json_response({"state": c.snapshot(), "config": c.public_config()})


@car_routes.post("/api/car/event")
async def car_event(request):
    c = car(request)
    _local_only(request)
    outputs = await c.handle_event(await _json(request))
    return web.json_response({"ok": True, "outputs": outputs})


@car_routes.get("/api/car/outputs")
async def car_outputs(request):
    c = car(request)
    _local_only(request)
    return web.json_response(c.outputs())


@car_routes.post("/api/car/unlock")
async def car_unlock(request):
    c = car(request)
    if (await _json(request)).get("confirm") is not True:
        return _bad(CarError("Bitte bestätigen: Fahrzeug steht (confirm)"))
    try:
        c.unlock()
    except CarError as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=409)
    return web.json_response({"ok": True, "state": c.snapshot()})


@car_routes.post("/api/car/lock")
async def car_lock(request):
    c = car(request)
    c.lock()
    return web.json_response({"ok": True, "state": c.snapshot()})


@car_routes.post("/api/car/theme")
async def car_theme(request):
    c = car(request)
    try:
        c.set_theme((await _json(request)).get("theme"))
    except CarError as exc:
        return _bad(exc)
    return web.json_response({"ok": True, "state": c.snapshot()})


@car_routes.post("/api/car/mode")
async def car_mode(request):
    """Handbetrieb (Koffer): {"active": true|false} schaltet die Fahr-Ansicht ein oder aus."""
    c = car(request)
    data = await _json(request)
    if not isinstance(data.get("active"), bool):
        return _bad(CarError("active muss true oder false sein"))
    try:
        c.set_active(data["active"])
    except CarError as exc:
        return _bad(exc)
    return web.json_response({"ok": True, "state": c.snapshot()})


@car_routes.post("/api/car/extend")
async def car_extend(request):
    c = car(request)
    seconds = c.extend()
    return web.json_response({"ok": True, "extend": seconds, "state": c.snapshot()})


@car_routes.post("/api/car/favorites")
async def car_favorites(request):
    c = car(request)
    try:
        favorites = c.set_favorites((await _json(request)).get("favorites"))
    except CarError as exc:
        return _bad(exc)
    return web.json_response({"ok": True, "favorites": favorites})


@car_routes.post("/api/car/favorites/play")
async def car_favorite_play(request):
    c = car(request)
    try:
        ok = await c.play_favorite(int((await _json(request)).get("index")))
    except (TypeError, ValueError, OverflowError):
        return _bad(CarError("index fehlt"))
    except IndexError:
        raise web.HTTPNotFound(text="Diesen Favoriten gibt es nicht")
    return web.json_response({"ok": ok})


@car_routes.post("/api/car/source")
async def car_source(request):
    c = car(request)
    try:
        direction = int((await _json(request)).get("dir", 1))
    except (TypeError, ValueError, OverflowError):
        return _bad(CarError("dir muss 1 oder -1 sein"))
    key = await c.step_source(direction)
    return web.json_response({"ok": key is not None, "source": key})
