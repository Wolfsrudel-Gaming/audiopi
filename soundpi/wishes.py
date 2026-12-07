"""Wunschbox: Gäste scannen den QR-Code auf dem Beamer, tippen auf dem Handy einen Musikwunsch (`/wish`),
der Gastgeber sieht ihn am Display (Musik → Wünsche) und reiht einen Treffer aus der Bibliothek ein.

Daten in `data_dir/wishes.json`, höchstens WISH_MAX Einträge, je Handy ein Wunsch alle RATE_SECONDS.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from pathlib import Path

from aiohttp import web

from .appkeys import SOUNDPI

log = logging.getLogger(__name__)

WISH_MAX = 200
RATE_SECONDS = 15
TEXT_MAX = 120
NAME_MAX = 30
STATUSES = ("open", "queued", "done")
UI_DIR = Path(__file__).resolve().parent.parent / "ui"
DEFAULTS = {"enabled": True, "show_on_screen": True}


def _clean(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text[:limit].strip()


class Wishes:
    def __init__(self, app) -> None:
        self.app = app
        self.path = Path(app.cfg.get("general", {}).get("data_dir") or "/var/lib/soundpi") / "wishes.json"
        self.settings = dict(DEFAULTS)
        self.items: list[dict] = []
        self._last_by: dict[str, float] = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.settings.update({k: bool(data["settings"][k]) for k in DEFAULTS if k in data.get("settings", {})})
            self.items = [i for i in data.get("items", []) if isinstance(i, dict) and i.get("id")][-WISH_MAX:]
        except (OSError, ValueError, TypeError):
            pass

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"settings": self.settings, "items": self.items}, ensure_ascii=False),
                                 encoding="utf-8")
        except OSError as exc:
            log.warning("Wunschbox speichern: %s", exc)

    # -- Zustand ----------------------------------------------------------------------------
    def brief(self) -> dict:
        """Für jede Zustandsmeldung: Zähler + die letzten offenen Wünsche (für Beamer und Display)."""
        open_items = [i for i in self.items if i.get("status") == "open"]
        return {**self.settings, "open": len(open_items), "total": len(self.items),
                "latest": [{"text": i["text"], "name": i.get("name", "")} for i in open_items[-3:]][::-1]}

    def public_list(self, limit: int = 20) -> list[dict]:
        """Für die Gäste-Seite: ohne Absender-Kennung."""
        return [{"id": i["id"], "text": i["text"], "name": i.get("name", ""), "status": i.get("status", "open"),
                 "at": i.get("at", 0)} for i in self.items[-limit:]][::-1]

    def full_list(self) -> list[dict]:
        return [dict(i) for i in self.items][::-1]

    def find(self, wid: str) -> dict | None:
        return next((i for i in self.items if i["id"] == wid), None)

    def url(self, info: dict) -> str | None:
        base = info.get("url")
        hotspot = (self.app.network.snapshot().get("hotspot") or {}) if hasattr(self.app, "network") else {}
        if hotspot.get("active") and hotspot.get("url"):
            base = hotspot["url"]
        if not base and info.get("hostname"):
            # keine IP bekannt (z. B. Demo, Netz noch nicht da): mDNS-Name, der im Heimnetz meist funktioniert
            port = int(self.app.cfg.get("general", {}).get("http_port", 8080))
            base = f"http://{info['hostname']}.local:{port}"
        return f"{base}/wish" if base else None

    # -- Gäste --------------------------------------------------------------------------------
    async def add(self, text: str, name: str, sender: str) -> dict:
        if not self.settings["enabled"]:
            raise PermissionError("Die Wunschbox ist gerade geschlossen.")
        text, name = _clean(text, TEXT_MAX), _clean(name, NAME_MAX)
        if len(text) < 2:
            raise ValueError("Bitte einen Titel oder Interpreten eingeben.")
        key = hashlib.sha1(str(sender).encode()).hexdigest()[:12]
        now = time.time()
        if now - self._last_by.get(key, 0) < RATE_SECONDS:
            raise TimeoutError(f"Bitte kurz warten – ein Wunsch alle {RATE_SECONDS} Sekunden.")
        self._last_by[key] = now
        item = {"id": uuid.uuid4().hex[:10], "text": text, "name": name, "at": now, "status": "open",
                "by": key, "matches": await self._search(text)}
        self.items.append(item)
        del self.items[:-WISH_MAX]
        self._save()
        self.app.changed()
        return item

    async def _search(self, text: str, limit: int = 3) -> list[dict]:
        lib = self.app.player.library
        if not lib or not hasattr(lib, "search"):
            return []
        try:
            return (await lib.search(text, limit))[:limit]
        except (ConnectionError, OSError) as exc:
            log.debug("Wunsch-Suche: %s", exc)
            return []

    # -- Gastgeber ----------------------------------------------------------------------------
    async def queue(self, wid: str, file: str | None = None) -> dict:
        item = self.find(wid)
        if not item:
            raise KeyError(wid)
        file = file or (item["matches"][0]["file"] if item.get("matches") else None)
        if not file:
            raise ValueError("Kein passender Titel in der Bibliothek.")
        if not await self.app.sidecar.play(file, enqueue=True):
            raise ValueError("Einreihen hat nicht geklappt.")
        item["status"] = "queued"
        item["file"] = file
        self._save()
        self.app.changed()
        return item

    def set_status(self, wid: str, status: str) -> dict:
        item = self.find(wid)
        if not item:
            raise KeyError(wid)
        if status not in STATUSES:
            raise ValueError(status)
        item["status"] = status
        self._save()
        self.app.changed()
        return item

    def remove(self, wid: str) -> None:
        self.items = [i for i in self.items if i["id"] != wid]
        self._save()
        self.app.changed()

    def clear(self, done_only: bool = True) -> int:
        before = len(self.items)
        self.items = [i for i in self.items if done_only and i.get("status") == "open"]
        self._save()
        self.app.changed()
        return before - len(self.items)

    def update_settings(self, data: dict) -> dict:
        for k in DEFAULTS:
            if k in data:
                self.settings[k] = bool(data[k])
        self._save()
        self.app.changed()
        return dict(self.settings)


# -- HTTP ----------------------------------------------------------------------------------------
routes = web.RouteTableDef()


def _w(request) -> Wishes:
    return request.app[SOUNDPI].wishes


def _sender(request) -> str:
    fwd = request.headers.get("X-Forwarded-For", "")
    return (fwd.split(",")[0].strip() if fwd else "") or request.remote or "?"


@routes.get("/wish")
async def wish_page(request):
    return web.FileResponse(UI_DIR / "wish.html", headers={"Cache-Control": "no-store"})


@routes.get("/api/wish")
async def wish_list_public(request):
    w = _w(request)
    return web.json_response({"name": w.app.cfg["general"]["name"], "enabled": w.settings["enabled"],
                              "items": w.public_list(), "now": {k: w.app.now().get(k) for k in ("title", "artist")}})


@routes.post("/api/wish")
async def wish_add(request):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    try:
        item = await _w(request).add(data.get("text", ""), data.get("name", ""), _sender(request))
    except PermissionError as exc:
        raise web.HTTPForbidden(text=str(exc))
    except TimeoutError as exc:
        raise web.HTTPTooManyRequests(text=str(exc))
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc))
    return web.json_response({"ok": True, "id": item["id"], "matches": len(item["matches"])})


@routes.get("/api/wish/qr.svg")
async def wish_qr(request):
    w = _w(request)
    try:
        import segno
    except ImportError:
        return web.Response(status=404, text="QR-Code nicht verfügbar")
    url = w.url(await w.app.system_info())
    if not url:
        return web.Response(status=404, text="Keine Netzadresse")
    import io
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=6, border=1, dark="#fff", light=None, xmldecl=True)
    return web.Response(body=buf.getvalue(), content_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@routes.get("/api/wishes")
async def wishes_full(request):
    w = _w(request)
    return web.json_response({**w.brief(), "items": w.full_list(), "url": w.url(await w.app.system_info())})


@routes.post("/api/wishes/settings")
async def wishes_settings(request):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    return web.json_response(_w(request).update_settings(data))


@routes.post("/api/wishes/clear")
async def wishes_clear(request):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    return web.json_response({"removed": _w(request).clear(done_only=bool(data.get("done_only", True)))})


@routes.post("/api/wishes/{wid}/queue")
async def wishes_queue(request):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    try:
        item = await _w(request).queue(request.match_info["wid"], data.get("file"))
    except KeyError:
        raise web.HTTPNotFound(text="Wunsch nicht gefunden")
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc))
    return web.json_response(item)


@routes.post("/api/wishes/{wid}/status")
async def wishes_status(request):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    try:
        return web.json_response(_w(request).set_status(request.match_info["wid"], str(data.get("status", "done"))))
    except KeyError:
        raise web.HTTPNotFound(text="Wunsch nicht gefunden")
    except ValueError:
        raise web.HTTPBadRequest(text="ungültiger Status")


@routes.delete("/api/wishes/{wid}")
async def wishes_delete(request):
    _w(request).remove(request.match_info["wid"])
    return web.json_response({"ok": True})
