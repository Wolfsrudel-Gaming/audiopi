"""HTTP-Routen des Klangprozessors (/api/dsp...). Einbinden mit app.add_routes(dsp_routes).

Das Dsp-Objekt liegt in request.app[SOUNDPI].dsp; ist der Klangprozessor ausgeschaltet
(dsp.enabled = false -> Attribut None), antworten alle Routen mit 404.
"""

from __future__ import annotations

from aiohttp import web

from ..appkeys import SOUNDPI
from . import devices, model
from .manager import Dsp

dsp_routes = web.RouteTableDef()


def _dsp(request: web.Request) -> Dsp:
    dsp = getattr(request.app[SOUNDPI], "dsp", None)
    if dsp is None:
        raise web.HTTPNotFound(text='{"error": "DSP ist nicht eingeschaltet"}',
                               content_type="application/json")
    return dsp


async def _json(request: web.Request) -> dict:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _bad(message: str, status: int = 400, **extra) -> web.Response:
    return web.json_response({"ok": False, "error": message, **extra}, status=status)


def _result(dsp: Dsp, **extra) -> web.Response:
    return web.json_response({"ok": True, "settings": dsp.settings, "response": dsp.response(), **extra})


def _full(dsp: Dsp) -> dict:
    """Antwort von GET /api/dsp (auch nach POST /api/dsp/hw und System laden)."""
    return {
        "settings": dsp.settings,
        "presets": dsp.presets.list(),
        "systems": dsp.systems.list(),
        "status": dsp.status(),
        "bands": model.BANDS,
        "limits": model.LIMITS,
        "layout": dsp.layout,
        "layouts": dsp.layouts(),
        "hw": dsp.hw,
        "outputs": dsp.outputs(),
        "response": dsp.response(),
    }


@dsp_routes.get("/api/dsp")
async def dsp_get(request):
    return web.json_response(_full(_dsp(request)))


@dsp_routes.post("/api/dsp")
async def dsp_update(request):
    dsp = _dsp(request)
    try:
        data = await request.json()
    except ValueError:
        return _bad("Kein gültiges JSON")
    if not isinstance(data, dict):
        return _bad("Einstellungen müssen ein Objekt sein")
    try:
        await dsp.update(data)
    except ValueError as exc:
        return _bad(str(exc))
    return _result(dsp)


@dsp_routes.get("/api/dsp/devices")
async def dsp_devices(request):
    dsp = _dsp(request)
    return web.json_response({**devices.scan(), "current": dsp.hw})


@dsp_routes.post("/api/dsp/hw")
async def dsp_hw(request):
    dsp = _dsp(request)
    try:
        data = await request.json()
    except ValueError:
        return _bad("Kein gültiges JSON")
    if not isinstance(data, dict):
        return _bad("hw muss ein Objekt sein")
    try:
        await dsp.set_hw(data)
    except ValueError as exc:
        return _bad(str(exc))
    return web.json_response({"ok": True, **_full(dsp)})


@dsp_routes.get("/api/dsp/systems")
async def dsp_systems(request):
    return web.json_response({"systems": _dsp(request).systems.list()})


@dsp_routes.post("/api/dsp/system/save")
async def dsp_system_save(request):
    dsp = _dsp(request)
    try:
        name = dsp.save_system((await _json(request)).get("name"))
    except ValueError as exc:
        return _bad(str(exc))
    return web.json_response({"ok": True, "name": name, "systems": dsp.systems.list()})


@dsp_routes.post("/api/dsp/system/load")
async def dsp_system_load(request):
    dsp = _dsp(request)
    try:
        await dsp.load_system((await _json(request)).get("name"))
    except KeyError:
        return _bad("Dieses System gibt es nicht", 404)
    except ValueError as exc:
        return _bad(str(exc))
    return web.json_response({"ok": True, **_full(dsp)})


@dsp_routes.post("/api/dsp/system/delete")
async def dsp_system_delete(request):
    dsp = _dsp(request)
    try:
        dsp.delete_system((await _json(request)).get("name"))
    except KeyError:
        return _bad("Dieses System gibt es nicht", 404)
    return web.json_response({"ok": True, "systems": dsp.systems.list()})


@dsp_routes.post("/api/dsp/preset")
async def dsp_preset_load(request):
    dsp = _dsp(request)
    name = (await _json(request)).get("name")
    try:
        await dsp.load_preset(name if isinstance(name, str) else "")
    except KeyError:
        return _bad("Dieses Preset gibt es nicht", 404)
    return _result(dsp)


@dsp_routes.post("/api/dsp/presets")
async def dsp_preset_save(request):
    dsp = _dsp(request)
    try:
        name = await dsp.save_preset((await _json(request)).get("name"))
    except ValueError as exc:
        return _bad(str(exc))
    return _result(dsp, name=name, presets=dsp.presets.list())


@dsp_routes.delete("/api/dsp/presets/{name}")
async def dsp_preset_delete(request):
    dsp = _dsp(request)
    try:
        await dsp.delete_preset(request.match_info["name"])
    except KeyError:
        return _bad("Dieses Preset gibt es nicht", 404)
    except ValueError as exc:
        return _bad(str(exc))
    return _result(dsp, presets=dsp.presets.list())


@dsp_routes.post("/api/dsp/reset")
async def dsp_reset(request):
    dsp = _dsp(request)
    try:
        await dsp.reset(str((await _json(request)).get("what", "")))
    except ValueError as exc:
        return _bad(str(exc))
    return _result(dsp)


@dsp_routes.get("/api/dsp/response")
async def dsp_response(request):
    return web.json_response(_dsp(request).response())


@dsp_routes.post("/api/dsp/import")
async def dsp_import(request):
    dsp = _dsp(request)
    data = await _json(request)
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        return _bad("Kein Text übergeben")
    try:
        count, notes = await dsp.import_rew(text, str(data.get("channel", "both")))
    except ValueError as exc:
        return _bad(str(exc))
    if not count:
        return _bad("Keine verwertbaren Filter gefunden", skipped=notes)
    return _result(dsp, imported=count, skipped=notes)


@dsp_routes.post("/api/dsp/test")
async def dsp_test(request):
    dsp = _dsp(request)
    data = await _json(request)
    try:
        test = await dsp.test_signal(str(data.get("signal", "")), data.get("freq", 1000),
                                     data.get("level_db", -20.0))
    except ValueError as exc:
        return _bad(str(exc))
    except RuntimeError as exc:
        return _bad(str(exc), 503)
    return web.json_response({"ok": True, "test": test})


@dsp_routes.post("/api/dsp/clip/reset")
async def dsp_clip_reset(request):
    dsp = _dsp(request)
    await dsp.reset_clipped()
    return web.json_response({"ok": True, "status": dsp.status()})
