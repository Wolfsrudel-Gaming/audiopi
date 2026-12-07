"""Abgleich: Tidal-/Spotify-Playlist, Album oder Künstler gegen die eigene Bibliothek + Einkaufsliste.

Für den DJ-Weg „in Tidal entdecken, als Datei kaufen, in Mixxx auflegen“: welche Titel der Playlist
liegen schon als Datei in `/srv/soundpi/music`, welche fehlen? Die fehlenden landen auf Wunsch als
`Einkaufsliste – <Name>.txt` im Musikordner (über das Netzlaufwerk am PC lesbar).
"""
from __future__ import annotations

import logging
import re
import time
from pathlib import Path

from aiohttp import web

from .appkeys import SOUNDPI

log = logging.getLogger("soundpi.compare")

TRACK_COMMANDS = {"playlist": "music/playlists/playlist_tracks", "album": "music/albums/album_tracks",
                  "artist": "music/artists/artist_tracks"}
CACHE_SECONDS = 300
MAX_TRACKS = 500
# Demo-Listen (ohne Music Assistant): Mischung aus vorhandenen Demo-Titeln und fehlenden
DEMO_LISTS = {
    "demo://2": [("Morgenlicht", "Die Wellenreiter"), ("Bohemian Rhapsody", "Queen"),
                 ("Nachtzug (feat. Trio Grau)", "Lena Sommer"), ("Dancing Queen", "ABBA"),
                 ("Kaffee & Regen - 2024 Remaster", "Trio Grau"), ("Blinding Lights", "The Weeknd")],
    "demo://1": [("Blinding Lights", "The Weeknd"), ("Morgenlicht", "Die Wellenreiter"), ("Levitating", "Dua Lipa")],
    "demo://3": [("Nachtzug", "Lena Sommer"), ("Kaffee & Regen (Live)", "Trio Grau")],
    "demo://4": [("Bohemian Rhapsody", "Queen"), ("Don't Stop Me Now", "Queen")],
}
_PAREN = re.compile(r"\s*[\(\[][^\)\]]*(feat|ft\.|remaster|edit|version|mix|radio|explicit|mono|stereo)[^\)\]]*[\)\]]",
                    re.IGNORECASE)
_DASH = re.compile(r"\s+-\s+(.*(remaster|edit|version|mix|live|mono|stereo).*)$", re.IGNORECASE)
_FEAT = re.compile(r"\s+(feat\.?|ft\.?)\s+.*$", re.IGNORECASE)


def norm_title(s: str) -> str:
    """Zum Vergleichen: Klammern mit feat./Remaster/Edit, „ - 2011 Remaster“ und „feat. X“ weg, nur Buchstaben/Ziffern."""
    s = _PAREN.sub("", s or "")
    s = _DASH.sub("", s)
    s = _FEAT.sub("", s)
    return "".join(ch for ch in s.lower() if ch.isalnum())


def norm_artist(s: str) -> str:
    s = _FEAT.sub("", s or "")
    return "".join(ch for ch in s.lower() if ch.isalnum())


def parse_uri(uri: str) -> tuple[str, str, str]:
    """'tidal://playlist/123' → ('tidal', 'playlist', '123')."""
    m = re.match(r"^([a-z0-9_]+)://([a-z]+)/(.+)$", uri or "")
    if not m:
        raise ValueError(f"Keine Streaming-Adresse: {uri}")
    return m.group(1), m.group(2), m.group(3)


class Compare:
    def __init__(self, app):
        self.app = app
        self.music_dir = Path(app.cfg.get("mpd", {}).get("music_dir") or "/srv/soundpi/music")
        self._cache: dict[str, tuple[float, dict]] = {}

    # -- Titel der Liste holen ----------------------------------------------------------------
    async def tracks(self, uri: str) -> list[dict]:
        if self.app.demo:
            if uri not in DEMO_LISTS:
                raise ValueError("Diese Liste kennt die Demo nicht.")
            return [{"title": t, "artist": a, "uri": f"demo://track/{n}", "duration": 200 + n}
                    for n, (t, a) in enumerate(DEMO_LISTS[uri])]
        provider, kind, item_id = parse_uri(uri)
        cmd = TRACK_COMMANDS.get(kind)
        if not cmd:
            raise ValueError("Abgleich geht nur für Playlists, Alben und Künstler.")
        ma = getattr(self.app, "streaming", None)
        if ma is None or not getattr(ma, "connected", False) or not ma.client:
            raise ConnectionError("Music Assistant ist nicht verbunden.")
        items = await ma.client.call(cmd, item_id=item_id, provider_instance_id_or_domain=provider)
        out = []
        for it in items or []:
            if not isinstance(it, dict) or not it.get("name"):
                continue
            artists = [a.get("name", "") for a in (it.get("artists") or []) if a.get("name")]
            out.append({"title": it["name"], "artist": ", ".join(artists[:2]), "uri": it.get("uri", ""),
                        "duration": it.get("duration") or 0})
            if len(out) >= MAX_TRACKS:
                break
        return out

    # -- Abgleich --------------------------------------------------------------------------------
    async def _owned(self, title: str, artist: str) -> str | None:
        lib = self.app.player.library
        if not lib or not hasattr(lib, "search"):
            return None
        want_t, want_a = norm_title(title), norm_artist(artist)
        if not want_t:
            return None
        try:
            hits = await lib.search(_PAREN.sub("", title).split(" - ")[0].strip() or title, 8)
        except (ConnectionError, OSError):
            return None
        for h in hits:
            if norm_title(h.get("title", "")) != want_t:
                continue
            have_a = norm_artist(h.get("artist", ""))
            if not want_a or not have_a or want_a in have_a or have_a in want_a:
                return h.get("file")
        return None

    async def compare(self, uri: str, name: str = "", force: bool = False) -> dict:
        hit = self._cache.get(uri)
        if hit and not force and time.time() - hit[0] < CACHE_SECONDS:
            return {**hit[1], "name": name or hit[1]["name"]}
        tracks = await self.tracks(uri)
        rows = []
        for t in tracks:
            rows.append({**t, "owned": await self._owned(t["title"], t["artist"])})
        owned = sum(1 for r in rows if r["owned"])
        result = {"uri": uri, "name": name or uri, "total": len(rows), "owned": owned, "missing": len(rows) - owned,
                  "tracks": rows, "at": time.time()}
        self._cache[uri] = (time.time(), result)
        return result

    # -- Einkaufsliste -----------------------------------------------------------------------------
    def export(self, result: dict) -> Path:
        safe = re.sub(r"[^\w\s\-äöüÄÖÜß&.,]", "", result.get("name") or "Liste").strip() or "Liste"
        path = self.music_dir / f"Einkaufsliste – {safe[:60]}.txt"
        missing = [r for r in result["tracks"] if not r["owned"]]
        lines = [f"Einkaufsliste: {result.get('name') or result['uri']}",
                 f"{len(missing)} von {result['total']} Titeln fehlen als Datei "
                 f"(Stand {time.strftime('%d.%m.%Y %H:%M')})", ""]
        lines += [f"{r['artist']} – {r['title']}" if r["artist"] else r["title"] for r in missing]
        if not missing:
            lines.append("Alles da – nichts zu kaufen.")
        self.music_dir.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path


# -- HTTP ----------------------------------------------------------------------------------------
routes = web.RouteTableDef()


def _c(request) -> Compare:
    return request.app[SOUNDPI].compare


@routes.get("/api/compare")
async def compare_get(request):
    """?uri=tidal://playlist/123&name=…&force=1 → Titel mit owned (Datei) oder null"""
    uri = request.query.get("uri", "")
    try:
        return web.json_response(await _c(request).compare(uri, request.query.get("name", ""),
                                                           force=request.query.get("force") == "1"))
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc))
    except ConnectionError as exc:
        raise web.HTTPServiceUnavailable(text=str(exc))


@routes.post("/api/compare/export")
async def compare_export(request):
    """{"uri", "name"} → Einkaufsliste als Textdatei im Musikordner"""
    try:
        data = await request.json()
    except ValueError:
        data = {}
    c = _c(request)
    try:
        result = await c.compare(data.get("uri", ""), data.get("name", ""))
        path = c.export(result)
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc))
    except ConnectionError as exc:
        raise web.HTTPServiceUnavailable(text=str(exc))
    except OSError as exc:
        raise web.HTTPInternalServerError(text=f"Datei nicht geschrieben: {exc}")
    return web.json_response({"ok": True, "path": str(path), "missing": result["missing"], "total": result["total"]})
