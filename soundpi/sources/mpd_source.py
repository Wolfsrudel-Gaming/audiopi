"""Lokale Musik und Webradio über MPD."""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import quote

from .base import Source

log = logging.getLogger(__name__)

try:
    from mpd.asyncio import MPDClient
    from mpd.base import CommandError
except ImportError:  # pragma: no cover - nur ohne python-mpd2
    MPDClient = None
    CommandError = Exception


def _values(rows, key: str) -> list[str]:
    """python-mpd2 liefert je nach Version Strings oder Dicts – beides normalisieren."""
    out = []
    for row in rows or []:
        value = row.get(key) if isinstance(row, dict) else row
        if isinstance(value, list):
            out.extend(value)
        elif value:
            out.append(value)
    return sorted(set(out), key=str.casefold)


class MpdSource(Source):
    id = "mpd"
    label = "Musik"
    caps = frozenset({"play", "pause", "next", "prev", "stop"})

    def __init__(self, cfg: dict):
        super().__init__()
        self.host = cfg["mpd"]["host"]
        self.port = int(cfg["mpd"]["port"])
        self.client = MPDClient() if MPDClient else None
        self.station: dict | None = None  # gesetzt, wenn ein Radiosender läuft
        self._song_uri = ""

    # -- Verbindung ---------------------------------------------------------

    async def start(self) -> None:
        if not self.client:
            log.warning("python-mpd2 fehlt – MPD deaktiviert")
            return
        asyncio.create_task(self._run())

    async def _run(self) -> None:
        delay = 1
        while True:
            try:
                await self.client.connect(self.host, self.port)
                self.update(connected=True)
                delay = 1
                log.info("MPD verbunden")
                await self._refresh()
                async for _ in self.client.idle(["player", "mixer", "playlist", "options"]):
                    await self._refresh()
            except (OSError, ConnectionError, CommandError) as exc:
                log.debug("MPD nicht erreichbar: %s", exc)
            except Exception:  # noqa: BLE001 - Verbindung nie dauerhaft verlieren
                log.exception("MPD-Fehler")
            try:
                self.client.disconnect()
            except Exception:  # noqa: BLE001
                pass
            if self.connected:
                self.update(connected=False, status="stop")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)

    async def _refresh(self) -> None:
        status = await self.client.status()
        song = await self.client.currentsong()
        state = status.get("state", "stop")
        uri = song.get("file", "")
        self._song_uri = uri
        is_stream = "://" in uri
        if is_stream:
            stream_title = song.get("title", "")
            artist, _, title = stream_title.partition(" - ")
            if not title:
                artist, title = "", stream_title
            station = self.station["name"] if self.station else song.get("name", "Webradio")
            fields = dict(title=title or station, artist=artist, album=station, cover=None,
                          duration=0.0, extra={"kind": "radio", "station": station})
        else:
            self.station = None
            fields = dict(
                title=song.get("title") or uri.rsplit("/", 1)[-1],
                artist=song.get("artist", ""),
                album=song.get("album", ""),
                cover=f"/api/cover/mpd?uri={quote(uri)}" if uri else None,
                duration=float(status.get("duration", song.get("time", 0)) or 0),
                extra={"kind": "library", "file": uri},
            )
            fields["extra"].update(await self._next_info(status))
        self.update(status=state, elapsed=float(status.get("elapsed", 0) or 0), **fields)

    async def _next_info(self, status: dict) -> dict:
        """Nächster Titel der Warteschlange (für Beamer „Danach: …“ und Auto-DJ) + Crossfade."""
        out = {"next_file": None, "next_title": None, "next_artist": None,
               "crossfade": int(status.get("xfade", 0) or 0)}
        nxt = status.get("nextsong")
        if nxt is None:
            return out
        try:
            rows = await self.client.playlistinfo(nxt)
        except (CommandError, ConnectionError, OSError):
            return out
        if rows:
            s = rows[0]
            uri = s.get("file", "")
            out.update(next_file=uri, next_title=s.get("title") or uri.rsplit("/", 1)[-1],
                       next_artist=s.get("artist", ""))
        return out

    async def set_crossfade(self, seconds: int) -> None:
        await self._cmd("crossfade", max(0, min(30, int(seconds))))

    # -- Steuerung ----------------------------------------------------------

    async def _cmd(self, name: str, *args):
        if not self.connected:
            raise ConnectionError("MPD nicht verbunden")
        return await getattr(self.client, name)(*args)

    async def play(self) -> None:
        await self._cmd("play")

    async def pause(self) -> None:
        await self._cmd("pause", 1)

    async def next(self) -> None:
        await self._cmd("next")

    async def prev(self) -> None:
        await self._cmd("previous")

    async def stop(self) -> None:
        await self._cmd("stop")

    async def play_file(self, uri: str, enqueue: bool = False) -> bool:
        """Eine Datei (relativer Pfad) sofort spielen oder direkt hinter den laufenden Titel einreihen."""
        self.station = None
        if enqueue and self.status != "stop":
            try:
                await self._cmd("addid", uri, "+0")   # MPD ≥ 0.23: relativ zum laufenden Titel
                return True
            except CommandError:
                pass
            await self._cmd("add", uri)
            return True
        await self._cmd("clear")
        await self._cmd("add", uri)
        await self._cmd("random", 0)
        await self._cmd("play")
        return True

    async def swap_file(self, uri: str) -> bool:
        """Laufenden Titel an gleicher Stelle gegen eine andere Datei tauschen (Karaoke rein/raus)."""
        status = await self._cmd("status")
        if status.get("state") == "stop":
            return await self.play_file(uri)
        elapsed = float(status.get("elapsed", 0) or 0)
        await self._cmd("addid", uri, "+0")
        await self._cmd("next")
        if elapsed > 0:
            await self._cmd("seekcur", elapsed)
        if status.get("state") == "pause":
            await self._cmd("pause", 1)
        return True

    async def play_station(self, station: dict) -> None:
        self.station = station
        await self._cmd("clear")
        await self._cmd("add", station["url"])
        await self._cmd("random", 0)
        await self._cmd("play")

    async def play_library(self, *, artist: str | None = None, album: str | None = None,
                           playlist: str | None = None, shuffle: bool = False) -> bool:
        self.station = None
        await self._cmd("clear")
        if playlist:
            await self._cmd("load", playlist)
        elif artist or album:
            query = []
            if artist:
                query += ["albumartist", artist]
            if album:
                query += ["album", album]
            await self._cmd("findadd", *query)
            if artist and not album:
                # Manche Dateien haben kein albumartist-Tag
                pl = await self._cmd("playlistinfo")
                if not pl:
                    await self._cmd("findadd", "artist", artist)
        else:
            try:
                await self._cmd("findadd", '(genre != "Karaoke")')   # Karaoke-Fassungen nicht mitmischen
            except CommandError:
                await self._cmd("add", "/")
            shuffle = True
        await self._cmd("random", 1 if shuffle else 0)
        if not await self._cmd("playlistinfo"):
            return False
        await self._cmd("play")
        return True

    async def search(self, text: str, limit: int = 3) -> list[dict]:
        """Titel-/Interpreten-/Dateinamensuche ohne Abspielen: [{file, title, artist}] (für die Wunschbox)."""
        if not self.connected:
            return []
        out, seen = [], set()
        for tag in ("title", "artist", "any", "file"):
            try:
                rows = await self._cmd("search", tag, text)
            except CommandError:
                continue
            for s in rows or []:
                uri = s.get("file")
                if not uri or uri in seen or ".karaoke." in uri:
                    continue
                seen.add(uri)
                out.append({"file": uri, "title": s.get("title") or uri.rsplit("/", 1)[-1], "artist": s.get("artist", "")})
                if len(out) >= limit:
                    return out
        return out

    async def search_and_play(self, text: str) -> str | None:
        """Freitextsuche (Interpret, Album, Titel). Gibt eine Beschreibung zurück oder None."""
        if not self.connected:
            return None
        for tag in ("albumartist", "artist", "album"):
            hits = _values(await self._cmd("search", tag, text), tag)
            if hits:
                best = hits[0]
                if tag == "album":
                    await self.play_library(album=best)
                else:
                    await self.play_library(artist=best, shuffle=True)
                return best
        songs = await self._cmd("search", "title", text)
        if songs:
            self.station = None
            await self._cmd("clear")
            await self._cmd("add", songs[0]["file"])
            await self._cmd("play")
            return songs[0].get("title", text)
        return None

    async def artists(self) -> list[str]:
        return _values(await self._cmd("list", "albumartist"), "albumartist")

    async def albums(self, artist: str | None = None) -> list[str]:
        rows = await (self._cmd("list", "album", "albumartist", artist) if artist
                      else self._cmd("list", "album"))
        return _values(rows, "album")

    async def playlists(self) -> list[str]:
        return _values(await self._cmd("listplaylists"), "playlist")

    async def cover_bytes(self, uri: str) -> tuple[bytes, str] | None:
        for cmd in ("readpicture", "albumart"):
            try:
                res = await self._cmd(cmd, uri)
            except (CommandError, ConnectionError):
                continue
            if res and res.get("binary"):
                return res["binary"], res.get("type", "image/jpeg")
        return None
