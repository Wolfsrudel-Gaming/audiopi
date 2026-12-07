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
# Streaming-Treffer in der Demo (ohne Music Assistant)
DEMO_TRACKS = [
    {"uri": "demo://track/1", "title": "Bohemian Rhapsody", "artist": "Queen", "service": "tidal", "service_label": "Tidal"},
    {"uri": "demo://track/2", "title": "Dancing Queen", "artist": "ABBA", "service": "tidal", "service_label": "Tidal"},
    {"uri": "demo://track/3", "title": "Blinding Lights", "artist": "The Weeknd", "service": "spotify",
     "service_label": "Spotify"},
]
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
        top = max(open_items, key=lambda i: (i.get("votes", 0), i.get("at", 0)), default=None)
        return {**self.settings, "open": len(open_items), "total": len(self.items),
                "latest": [{"text": i["text"], "name": i.get("name", "")} for i in open_items[-3:]][::-1],
                "top": {"text": top["text"], "name": top.get("name", ""), "votes": top["votes"]}
                if top and top.get("votes") else None,
                "queued": {i.get("file") or i.get("uri"): i.get("name") or "Gast"
                           for i in self.items if i.get("status") == "queued" and (i.get("file") or i.get("uri"))}}

    def public_list(self, limit: int = 20) -> list[dict]:
        """Für die Gäste-Seite: ohne Absender-Kennung."""
        return [{"id": i["id"], "text": i["text"], "name": i.get("name", ""), "status": i.get("status", "open"),
                 "at": i.get("at", 0), "votes": i.get("votes", 0),
                 "match": _public_match(i)} for i in self.items[-limit:]][::-1]

    def full_list(self) -> list[dict]:
        return [host_view(i) for i in self.items][::-1]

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
                "by": key, "matches": await self._search(text), "votes": 0, "voters": []}
        self.items.append(item)
        del self.items[:-WISH_MAX]
        self._save()
        self.app.changed()
        return item

    def vote(self, wid: str, sender: str) -> tuple[dict, bool]:
        """Stimme für einen Wunsch (je Absender einmal). Liefert (Wunsch, neu gezählt?)."""
        if not self.settings["enabled"]:
            raise PermissionError("Die Wunschbox ist gerade geschlossen.")
        item = self.find(wid)
        if not item:
            raise KeyError(wid)
        key = hashlib.sha1(str(sender).encode()).hexdigest()[:12]
        voters = item.setdefault("voters", [])
        if key in voters or item.get("status") != "open":
            return item, False
        voters.append(key)
        item["votes"] = len(voters)
        self._save()
        self.app.changed()
        return item, True

    async def _search(self, text: str, limit: int = 3) -> list[dict]:
        """Erst die eigene Bibliothek, dann Streaming (Music Assistant: Tidal/Spotify/…), je bis `limit`."""
        out: list[dict] = []
        lib = self.app.player.library
        if lib and hasattr(lib, "search"):
            try:
                out += [{**m, "source": "library"} for m in (await lib.search(text, limit))[:limit]]
            except (ConnectionError, OSError) as exc:
                log.debug("Wunsch-Suche Bibliothek: %s", exc)
        if self.app.demo:
            q = text.lower()
            out += [{**t, "source": "streaming"} for t in DEMO_TRACKS
                    if q in t["title"].lower() or q in t["artist"].lower()][:limit]
            return out
        ma = getattr(self.app, "streaming", None)
        if ma is not None and getattr(ma, "connected", False):
            try:
                out += (await ma.search_tracks(text, limit))[:limit]
            except Exception as exc:   # MA antwortet nicht: nur Bibliothekstreffer
                log.debug("Wunsch-Suche Streaming: %s", exc)
        return out

    async def queue_next(self) -> dict | None:
        """Sprachbefehl „nächsten Wunsch einreihen“: ältester offener Wunsch mit Treffer, Top-Wunsch zuerst."""
        open_items = [i for i in self.items if i.get("status") == "open" and i.get("matches")]
        if not open_items:
            return None
        item = max(open_items, key=lambda i: (i.get("votes", 0), -i.get("at", 0)))
        return await self.queue(item["id"])

    # -- Gastgeber ----------------------------------------------------------------------------
    async def queue(self, wid: str, file: str | None = None, uri: str | None = None) -> dict:
        """Treffer hinter den laufenden Titel: Bibliothek über MPD (addid +0), Streaming über Music Assistant
        (play_media option=next)."""
        item = self.find(wid)
        if not item:
            raise KeyError(wid)
        matches = item.get("matches") or []
        match = next((m for m in matches if (file and m.get("file") == file) or (uri and m.get("uri") == uri)), None)
        if match is None and not file and not uri:
            match = matches[0] if matches else None
        if match is None and file:
            match = {"file": file, "source": "library"}
        if match is None:
            raise ValueError("Kein passender Titel gefunden.")
        if match.get("uri"):
            await self._queue_streaming(match["uri"], f"{match.get('title') or match['uri']}"
                                        + (f" – {match['artist']}" if match.get("artist") else ""))
            item["uri"] = match["uri"]
        else:
            if not await self.app.sidecar.play(match["file"], enqueue=True):
                raise ValueError("Einreihen hat nicht geklappt.")
            item["file"] = match["file"]
        item["status"] = "queued"
        self._save()
        self.app.changed()
        return item

    async def _queue_streaming(self, uri: str, label: str = "") -> None:
        if self.app.demo:   # Demo-Quelle kennt keine Streaming-URIs: lesbarer Eintrag in der Warteschlange
            lib = self.app.player.library
            if lib and hasattr(lib, "play_file"):
                await lib.play_file(label or uri, enqueue=True)
            return
        ma = getattr(self.app, "streaming", None)
        if ma is None or not getattr(ma, "connected", False):
            raise ValueError("Streaming (Music Assistant) ist nicht verbunden.")
        try:
            await ma.play_uri(uri, option="next")
        except (ConnectionError, OSError) as exc:
            raise ValueError(f"Einreihen über Music Assistant hat nicht geklappt: {exc}")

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


def host_view(item: dict) -> dict:
    """Wunsch für das Display: ohne Absender-Kennungen."""
    return {k: v for k, v in item.items() if k not in ("voters", "by")}


def _public_match(item: dict) -> dict | None:
    """Erster Treffer für die Gäste-Seite: Titel, Interpret, Quelle (ohne Dateinamen/URIs)."""
    m = (item.get("matches") or [None])[0]
    if not m:
        return None
    return {"title": m.get("title", ""), "artist": m.get("artist", ""),
            "where": m.get("service_label") or ("Bibliothek" if m.get("source") == "library" else "")}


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
    return web.json_response({"ok": True, "id": item["id"], "matches": len(item["matches"]),
                              "match": _public_match(item)})


@routes.post("/api/wish/{wid}/vote")
async def wish_vote(request):
    try:
        item, counted = _w(request).vote(request.match_info["wid"], _sender(request))
    except PermissionError as exc:
        raise web.HTTPForbidden(text=str(exc))
    except KeyError:
        raise web.HTTPNotFound(text="Wunsch nicht gefunden")
    return web.json_response({"ok": True, "counted": counted, "votes": item.get("votes", 0)})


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
        item = await _w(request).queue(request.match_info["wid"], data.get("file"), data.get("uri"))
    except KeyError:
        raise web.HTTPNotFound(text="Wunsch nicht gefunden")
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc))
    return web.json_response(host_view(item))


@routes.post("/api/wishes/{wid}/status")
async def wishes_status(request):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    try:
        return web.json_response(host_view(_w(request).set_status(request.match_info["wid"], str(data.get("status", "done")))))
    except KeyError:
        raise web.HTTPNotFound(text="Wunsch nicht gefunden")
    except ValueError:
        raise web.HTTPBadRequest(text="ungültiger Status")


@routes.delete("/api/wishes/{wid}")
async def wishes_delete(request):
    _w(request).remove(request.match_info["wid"])
    return web.json_response({"ok": True})
