"""HTTP-Routen des Einmessens (/api/measure...). Einbinden mit app.add_routes(measure_routes).

Das Measure-Objekt liegt in request.app[SOUNDPI].measure; ist es None, antworten alle Routen
mit 404. Fehler kommen als `{"error": "…"}`: 400 (Eingabe), 403 (Fahrsperre), 404 (unbekannt).
"""

from __future__ import annotations

from urllib.parse import unquote

from aiohttp import web

from ..appkeys import SOUNDPI
from .session import Measure, MeasureError

measure_routes = web.RouteTableDef()


def _measure(request: web.Request) -> Measure:
    measure = getattr(request.app[SOUNDPI], "measure", None)
    if measure is None:
        raise web.HTTPNotFound(text='{"error": "Einmessen nicht verfügbar"}',
                               content_type="application/json")
    return measure


def _error(exc: Exception) -> web.Response:
    status = getattr(exc, "status", 400)
    if isinstance(exc, KeyError):
        status = 404
    return web.json_response({"ok": False, "error": str(exc) or exc.__class__.__name__}, status=status)


async def _json(request: web.Request) -> dict:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _ids(data: dict) -> list:
    ids = data.get("ids")
    if ids is None and data.get("id") is not None:
        ids = [data["id"]]
    return ids if isinstance(ids, list) else ([] if ids is None else [ids])


@measure_routes.get("/api/measure")
async def measure_get(request):
    return web.json_response(_measure(request).info())


@measure_routes.post("/api/measure/config")
async def measure_config(request):
    m = _measure(request)
    data = await _json(request)
    try:
        cfg = m.set_config(**{k: v for k, v in data.items() if k in
                              ("mic_device", "mic_channel", "mic_channels", "mic_format",
                               "calibration", "level_db", "play_device")})
    except (MeasureError, ValueError) as exc:
        return _error(exc)
    return web.json_response({"ok": True, "config": cfg})


@measure_routes.post("/api/measure/check")
async def measure_check(request):
    m = _measure(request)
    data = await _json(request)
    try:
        result = await m.check(str(data.get("output") or m.outputs()[0]["key"]))
    except (MeasureError, ValueError) as exc:
        return _error(exc)
    return web.json_response({"ok": True, **result})


@measure_routes.post("/api/measure/run")
async def measure_run(request):
    m = _measure(request)
    data = await _json(request)
    try:
        result = await m.run(str(data.get("output") or m.outputs()[0]["key"]),
                             reference=data.get("reference") or None,
                             position=data.get("position", 1),
                             name=str(data.get("name") or ""),
                             corrected=bool(data.get("corrected", False)),
                             sweep=data.get("sweep"))
    except (MeasureError, ValueError) as exc:
        return _error(exc)
    return web.json_response({"ok": True, "measurement": result})


@measure_routes.post("/api/measure/clear")
async def measure_clear(request):
    m = _measure(request)
    try:
        if m.busy:
            raise MeasureError("Messung läuft")
        removed = m.clear()
    except MeasureError as exc:
        return _error(exc)
    return web.json_response({"ok": True, "removed": removed})


@measure_routes.post("/api/measure/average")
async def measure_average(request):
    m = _measure(request)
    data = await _json(request)
    try:
        result = m.average(_ids(data), str(data.get("name") or ""))
    except (MeasureError, ValueError) as exc:
        return _error(exc)
    return web.json_response({"ok": True, "measurement": result})


@measure_routes.post("/api/measure/fit")
async def measure_fit(request):
    m = _measure(request)
    data = await _json(request)
    try:
        result = m.fit(_ids(data), str(data.get("target") or "flat"),
                       f_lo=data.get("f_lo"), f_hi=data.get("f_hi"),
                       max_filters=data.get("max_filters", 8),
                       smoothing=data.get("smoothing") or None)
    except (MeasureError, ValueError) as exc:
        return _error(exc)
    return web.json_response({"ok": True, **result})


@measure_routes.post("/api/measure/apply")
async def measure_apply(request):
    m = _measure(request)
    data = await _json(request)
    try:
        result = await m.apply(data.get("filters"), data.get("channel", "both"),
                               replace=bool(data.get("replace", True)))
    except (MeasureError, ValueError) as exc:
        return _error(exc)
    return web.json_response(result)


@measure_routes.post("/api/measure/align")
async def measure_align(request):
    m = _measure(request)
    data = await _json(request)
    try:
        result = await m.align(_ids(data), apply=bool(data.get("apply", False)))
    except (MeasureError, ValueError) as exc:
        return _error(exc)
    return web.json_response({"ok": True, **result})


@measure_routes.post("/api/measure/calibration")
async def measure_calibration_upload(request):
    """Kalibrierdatei hochladen: JSON `{name, text, label?}` oder multipart mit Feld `file` (+ `name`, `label`)."""
    m = _measure(request)
    name = label = text = ""
    try:
        if request.content_type.startswith("multipart/") or request.content_type == "application/x-www-form-urlencoded":
            post = await request.post()
            field = post.get("file")
            if field is None or not hasattr(field, "file"):
                raise MeasureError("Keine Datei im Feld „file“")
            raw = field.file.read()
            if len(raw) > 1024 * 1024:
                raise MeasureError("Datei ist zu groß")
            text = raw.decode("utf-8", errors="replace")
            name = str(post.get("name") or unquote(field.filename or ""))
            label = str(post.get("label") or "")
        else:
            data = await _json(request)
            name = str(data.get("name") or "")
            text = str(data.get("text") or "")
            label = str(data.get("label") or "")
        if not text.strip():
            raise MeasureError("Datei ist leer")
        head = m.add_calibration(name, text, label)
    except (MeasureError, ValueError) as exc:
        return _error(exc)
    return web.json_response({"ok": True, "calibration": head, "calibrations": m.library.list()})


@measure_routes.delete("/api/measure/calibration/{name}")
async def measure_calibration_delete(request):
    m = _measure(request)
    try:
        m.delete_calibration(request.match_info["name"])
    except (MeasureError, ValueError) as exc:
        return _error(exc)
    return web.json_response({"ok": True, "calibrations": m.library.list()})


@measure_routes.post("/api/measure/calibrate")
async def measure_calibrate(request):
    m = _measure(request)
    data = await _json(request)
    try:
        head = m.calibrate(data.get("reference_id"), data.get("own_id"),
                           reference_cal=data.get("reference_cal") or None,
                           name=str(data.get("name") or ""), label=str(data.get("label") or ""))
    except (MeasureError, ValueError) as exc:
        return _error(exc)
    return web.json_response({"ok": True, "calibration": head, "calibrations": m.library.list()})


@measure_routes.get("/api/measure/{id}")
async def measure_one(request):
    m = _measure(request)
    item = m.store.get(request.match_info["id"])
    if item is None:
        return web.json_response({"ok": False, "error": "Messung gibt es nicht"}, status=404)
    return web.json_response(item)


@measure_routes.delete("/api/measure/{id}")
async def measure_delete(request):
    m = _measure(request)
    try:
        m.delete(request.match_info["id"])
    except MeasureError as exc:
        return _error(exc)
    return web.json_response({"ok": True, "measurements": m.store.list()})
