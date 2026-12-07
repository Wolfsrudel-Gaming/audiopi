"""Demo-Quelle für die Entwicklung am PC (SOUNDPI_DEMO=1) – ohne Audio-Hardware."""

from __future__ import annotations

from urllib.parse import quote

from .base import Source

TRACKS = [
    ("Morgenlicht", "Die Wellenreiter", "Küstenstraße", "#f97316", "#7c3aed", 214),
    ("Nachtzug", "Lena Sommer", "Fernweh", "#0ea5e9", "#1e293b", 187),
    ("Kaffee & Regen", "Trio Grau", "Stille Tage", "#a3a3a3", "#365314", 243),
]


def _cover(c1: str, c2: str, letter: str) -> str:
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 300 300'>"
        f"<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='{c1}'/>"
        f"<stop offset='1' stop-color='{c2}'/></linearGradient></defs>"
        "<rect width='300' height='300' fill='url(#g)'/>"
        "<circle cx='210' cy='90' r='60' fill='white' fill-opacity='.18'/>"
        f"<text x='30' y='260' font-family='sans-serif' font-size='120' font-weight='700' "
        f"fill='white' fill-opacity='.85'>{letter}</text></svg>"
    )
    return "data:image/svg+xml;utf8," + quote(svg)


class DemoSource(Source):
    id = "demo"
    label = "Demo"
    caps = frozenset({"play", "pause", "next", "prev", "stop"})

    def __init__(self) -> None:
        super().__init__()
        self.connected = True
        self.index = 0
        self.queued: list[str] = []
        self.crossfade = 0
        self._load(status="play", elapsed=62.0)

    def _load(self, **extra) -> None:
        t, a, al, c1, c2, dur = TRACKS[self.index % len(TRACKS)]
        self.update(title=t, artist=a, album=al, cover=_cover(c1, c2, t[0]),
                    duration=float(dur),
                    **{"elapsed": 0.0, "extra": {"kind": "library", "file": f"{a}/{al}/{t}.flac"}, **extra})

    def snapshot(self) -> dict:
        s = super().snapshot()
        if s.get("kind") == "library":
            nxt = self.queued[0] if self.queued else None
            s["next_file"] = nxt
            s["next_title"] = nxt.rsplit("/", 1)[-1].rsplit(".", 1)[0] if nxt else None
            s["next_artist"] = nxt.split("/", 1)[0] if nxt else None
            s["crossfade"] = self.crossfade
        return s

    async def set_crossfade(self, seconds: int) -> None:
        self.crossfade = int(seconds)

    async def play(self) -> None:
        self.update(status="play", elapsed=self.elapsed)

    async def pause(self) -> None:
        import time
        self.update(status="pause", elapsed=self.elapsed + (time.time() - self.elapsed_at))

    async def next(self) -> None:
        if self.queued:
            await self.play_file(self.queued.pop(0))
            return
        self.index += 1
        self._load(status="play")

    async def prev(self) -> None:
        self.index -= 1
        self._load(status="play")

    async def stop(self) -> None:
        self.update(status="stop")

    # Bibliothek-Platzhalter, damit die Oberfläche im Demo-Modus etwas zeigt
    async def artists(self) -> list[str]:
        return sorted({t[1] for t in TRACKS})

    async def albums(self, artist: str | None = None) -> list[str]:
        return sorted({t[2] for t in TRACKS if not artist or t[1] == artist})

    async def playlists(self) -> list[str]:
        return ["Lieblingssongs", "Sonntagmorgen"]

    async def play_library(self, **_) -> bool:
        await self.next()
        return True

    async def play_file(self, uri: str, enqueue: bool = False) -> bool:
        """Demo: Titel aus dem Dateinamen; einreihen = merken, sofort = anzeigen."""
        name = uri.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        artist = uri.split("/", 1)[0]
        if enqueue:
            self.queued.append(uri)
            self.on_change(self)
            return True
        for i, tr in enumerate(TRACKS):
            if tr[0] == name:
                self.index = i
                self._load(status="play")
                return True
        self.update(title=name, artist=artist, album="", cover=_cover("#334155", "#0f172a", name[:1] or "?"),
                    duration=200.0, status="play", elapsed=0.0,
                    extra={"kind": "library", "file": uri})
        return True

    async def swap_file(self, uri: str) -> bool:
        import time
        pos = self.elapsed + (time.time() - self.elapsed_at if self.status == "play" else 0.0)
        name = uri.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        karaoke = name.endswith(".karaoke")
        base = name[:-8] if karaoke else name
        title = f"{base} (Karaoke)" if karaoke else base
        self.update(title=title, elapsed=pos, extra={**self.extra, "file": uri})
        return True

    async def play_station(self, station: dict) -> None:
        self.update(title="Live", artist="", album=station["name"], cover=None, duration=0.0,
                    status="play", elapsed=0.0, extra={"kind": "radio", "station": station["name"]})

    async def search_and_play(self, text: str) -> str | None:
        await self.next()
        return text

    async def search(self, text: str, limit: int = 3) -> list[dict]:
        q = text.casefold()
        out = [{"file": f"{a}/{al}/{t}.flac", "title": t, "artist": a} for t, a, al, *_ in TRACKS
               if q in t.casefold() or q in a.casefold() or q in al.casefold()]
        return out[:limit]
