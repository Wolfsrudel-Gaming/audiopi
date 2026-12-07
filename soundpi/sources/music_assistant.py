"""Spotify, Tidal, YouTube Music (und mehr) über Music Assistant.

Music Assistant (Docker) hält die Konten und die Bibliothek; abgespielt wird auf dem
Squeezelite-Player "Soundpi", der in das ALSA-Gerät "music" ausgibt. Diese Quelle zeigt
an, was dort läuft, steuert ihn und sucht/spielt Musik.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from pathlib import Path

import aiohttp

from ..ma_client import MaClient, MaError
from .base import Source

log = logging.getLogger(__name__)

SERVICE_LABELS = {
    "spotify": "Spotify",
    "tidal": "Tidal",
    "ytmusic": "YouTube Music",
    "filesystem_local": "Musik",
    "radiobrowser": "Radio",
    "tunein": "Radio",
    "library": "Bibliothek",
}
SEARCH_TYPES = ["artist", "album", "playlist", "track"]
TOKEN_RENEW_DAYS = 45


def _norm(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def token_expiry(token: str) -> float | None:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return float(json.loads(base64.urlsafe_b64decode(payload))["exp"])
    except (IndexError, KeyError, ValueError):
        return None


def item_services(item: dict) -> list[str]:
    """Provider-Domains, aus denen ein Medien-Element stammt (spotify, tidal, ytmusic …)."""
    domains: list[str] = []
    for m in item.get("provider_mappings") or []:
        d = m.get("provider_domain")
        if d and d not in domains:
            domains.append(d)
    scheme = (item.get("uri") or "").split("://", 1)[0]
    if scheme and scheme != "library" and scheme not in domains:
        domains.append(scheme)
    return domains


class MusicAssistantSource(Source):
    id = "ma"
    label = "Streaming"
    caps = frozenset({"play", "pause", "next", "prev", "stop"})

    def __init__(self, cfg: dict):
        super().__init__()
        c = cfg["music_assistant"]
        self.url = c["url"].rstrip("/")
        self.token_file = Path(c["token_file"])
        self.player_name = c["player_name"]
        self.player_provider = c["player_provider"]
        self.services: list[str] = list(c["services"])
        self.client: MaClient | None = None
        self.player_id: str | None = None
        self.status_text = "nicht verbunden"
        self._session: aiohttp.ClientSession | None = None

    # -- Verbindung ---------------------------------------------------------------

    async def start(self) -> None:
        self._session = aiohttp.ClientSession()
        asyncio.create_task(self._run())

    async def _run(self) -> None:
        delay = 2
        while True:
            token = self.token_file.read_text().strip() if self.token_file.is_file() else ""
            if not token:
                self.status_text = "nicht eingerichtet (Token fehlt)"
                await asyncio.sleep(30)
                continue
            client = MaClient(self.url, token, self._session)
            try:
                await client.connect()
                reader = asyncio.create_task(client.run())
                await client.load_state()
                client.on_event = lambda *_: self._refresh()
                self.client = client
                await self._renew_token(token)
                self.update(connected=True)
                log.info("Music Assistant %s verbunden", client.server_info.get("server_version"))
                delay = 2
                self._refresh()
                await reader
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError, MaError) as exc:
                self.status_text = f"nicht erreichbar ({exc or type(exc).__name__})"
                log.debug("Music Assistant: %s", exc)
            except Exception:  # noqa: BLE001 - nie dauerhaft aufgeben
                log.exception("Music Assistant")
            self.client = None
            self.player_id = None
            await client.close()
            if self.connected:
                self.update(connected=False, status="stop")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    async def _renew_token(self, token: str) -> None:
        exp = token_expiry(token)
        if exp is None or exp - time.time() > TOKEN_RENEW_DAYS * 86400:
            return
        try:
            new = await self.client.call("auth/token/create", name="Soundpi (soundpi-core)")
            self.token_file.write_text(new + "\n")
            log.info("Music-Assistant-Token erneuert")
        except (MaError, OSError) as exc:
            log.warning("Token-Erneuerung fehlgeschlagen: %s", exc)

    def _player(self) -> dict | None:
        if not self.client:
            return None
        players = self.client.players
        if self.player_id in players:
            return players[self.player_id]
        own = [p for p in players.values() if p.get("provider") == self.player_provider]
        match = next((p for p in own if p.get("name") == self.player_name), own[0] if own else None)
        if match:
            self.player_id = match["player_id"]
        return match

    def _refresh(self) -> None:
        p = self._player()
        if p is None:
            self.status_text = "verbunden, Player „Soundpi“ fehlt (läuft soundpi-squeezelite?)"
            return
        self.status_text = "verbunden"
        status = {"playing": "play", "paused": "pause"}.get(p.get("playback_state"), "stop")
        m = p.get("current_media") or {}
        queue = self.client.queues.get(p["player_id"]) or {}
        current = queue.get("current_item") or {}
        item = current.get("media_item") or {}
        services = item_services(item) if item else []
        service = next((s for s in services if s in SERVICE_LABELS), services[0] if services else None)
        if not service and m.get("uri"):
            service = m["uri"].split("://", 1)[0]
        cover = m.get("image_url") or self.client.image_url(current.get("image")) \
            or self.client.item_image(item)
        elapsed = float(p.get("elapsed_time") or 0)
        if status == "play" and p.get("elapsed_time_last_updated"):
            elapsed += max(0.0, time.time() - float(p["elapsed_time_last_updated"]))
        label = SERVICE_LABELS.get(service or "", "Music Assistant")
        self.update(
            status=status, title=m.get("title") or current.get("name") or "",
            artist=m.get("artist") or "", album=m.get("album") or "", cover=cover,
            duration=float(m.get("duration") or current.get("duration") or 0), elapsed=elapsed,
            extra={"kind": "streaming", "service": service, "service_label": label},
        )

    def snapshot(self) -> dict:
        snap = super().snapshot()
        snap["label"] = self.extra.get("service_label", self.label)
        return snap

    # -- Steuerung --------------------------------------------------------------------

    async def _cmd(self, command: str, **args):
        if not self.client or not self._player():
            raise ConnectionError("Music Assistant nicht verbunden")
        try:
            return await self.client.call(command, **args)
        except MaError as exc:
            raise ConnectionError(str(exc)) from exc

    async def play(self) -> None:
        await self._cmd("players/cmd/play", player_id=self.player_id)

    async def pause(self) -> None:
        await self._cmd("players/cmd/pause", player_id=self.player_id)

    async def next(self) -> None:
        await self._cmd("players/cmd/next", player_id=self.player_id)

    async def prev(self) -> None:
        await self._cmd("players/cmd/previous", player_id=self.player_id)

    async def stop(self) -> None:
        await self._cmd("players/cmd/stop", player_id=self.player_id)

    async def play_uri(self, uri: str, shuffle: bool | None = None, option: str = "replace") -> None:
        """option: replace (sofort), next (hinter den laufenden Titel), add (ans Ende der Warteschlange)."""
        if not self._player():
            raise ConnectionError("Music Assistant nicht verbunden")
        args = {"queue_id": self.player_id, "media": uri, "option": option}
        if shuffle is not None:
            args["shuffle"] = shuffle
        await self._cmd("player_queues/play_media", **args)

    # -- Suche und Bibliothek ------------------------------------------------------------

    def _as_dict(self, item: dict) -> dict:
        mtype = item.get("media_type", "")
        services = item_services(item)
        service = next((s for s in services if s in self.services), services[0] if services else "")
        subtitle = ""
        if mtype in ("album", "track"):
            subtitle = ", ".join(a.get("name", "") for a in (item.get("artists") or [])[:2])
        elif mtype == "playlist":
            subtitle = item.get("owner") or ""
        return {"uri": item.get("uri"), "name": item.get("name", ""), "type": mtype,
                "subtitle": subtitle, "image": self.client.item_image(item, 300),
                "service": service, "service_label": SERVICE_LABELS.get(service, service)}

    @staticmethod
    def _wanted(item: dict, service: str | None) -> bool:
        """Mit Dienst-Angabe ("auf Tidal") nur Treffer aus diesem Dienst."""
        return not service or service in item_services(item)

    async def _search(self, query: str, limit: int) -> dict:
        if not self.client:
            raise ConnectionError("Music Assistant nicht verbunden")
        return await self.client.call("music/search", search_query=query,
                                      media_types=SEARCH_TYPES, limit=limit)

    async def search(self, query: str, service: str | None = None, limit: int = 12) -> list[dict]:
        res = await self._search(query, limit)
        out = []
        for key in ("artists", "playlists", "albums", "tracks"):
            out += [self._as_dict(i) for i in res.get(key) or [] if self._wanted(i, service)]
        return out

    async def search_tracks(self, text: str, limit: int = 3) -> list[dict]:
        """Nur Titel, für die Wunschbox: [{uri, title, artist, service, service_label, image, source}]."""
        res = await self._search(text, max(limit, 5))
        rank = {s: n for n, s in enumerate(self.services)}
        tracks = sorted(res.get("tracks") or [],
                        key=lambda i: min([rank.get(s, 99) for s in item_services(i)] or [99]))
        out = []
        for t in tracks[:limit]:
            d = self._as_dict(t)
            out.append({"uri": d["uri"], "title": d["name"], "artist": d["subtitle"], "service": d["service"],
                        "service_label": d["service_label"], "image": d["image"], "source": "streaming"})
        return out

    async def library(self, kind: str, limit: int = 120) -> list[dict]:
        if not self.client:
            raise ConnectionError("Music Assistant nicht verbunden")
        items = await self.client.call(f"music/{kind}/library_items", limit=limit, order_by="name")
        return [self._as_dict(i) for i in items or []]

    async def search_and_play(self, query: str, service: str | None = None) -> str | None:
        """Bestes Ergebnis abspielen. Gibt eine Beschreibung zurück oder None."""
        if not self.client:
            return None
        res = await self._search(query, 8)
        q = _norm(query)
        rank = {s: n for n, s in enumerate(self.services)}

        def order(items):
            items = [i for i in items or [] if self._wanted(i, service)]
            items.sort(key=lambda i: min([rank.get(s, 99) for s in item_services(i)] or [99]))
            return items

        artists, albums = order(res.get("artists")), order(res.get("albums"))
        playlists, tracks = order(res.get("playlists")), order(res.get("tracks"))

        def track_text(t):
            names = [a.get("name") for a in t.get("artists") or [] if a.get("name")]
            return f"{t['name']} von {names[0]}" if names else t["name"]

        candidates = (
            [(a, True, a["name"]) for a in artists if _norm(a["name"]) == q]
            + [(p, True, f"die Playlist {p['name']}") for p in playlists if _norm(p["name"]) == q]
            + [(a, False, f"das Album {a['name']}") for a in albums if _norm(a["name"]) == q]
            + [(t, None, track_text(t)) for t in tracks if q and q in _norm(t["name"])]
            + [(a, True, a["name"]) for a in artists[:1]]
            + [(t, None, track_text(t)) for t in tracks[:1]]
        )
        if not candidates:
            return None
        item, shuffle, text = candidates[0]
        await self.play_uri(item["uri"], shuffle=shuffle)
        return text
