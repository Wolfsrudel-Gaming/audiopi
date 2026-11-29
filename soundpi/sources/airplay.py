"""AirPlay über shairport-sync: Metadaten aus der Pipe, Steuerung per D-Bus."""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import re
import stat
import threading
import time

from ..audio import run
from .base import Source

log = logging.getLogger(__name__)

_ITEM_RE = re.compile(
    r"<item><type>([0-9a-f]{8})</type><code>([0-9a-f]{8})</code><length>(\d+)</length>"
    r"(?:\s*<data encoding=\"base64\">\s*([^<]*)</data>)?\s*</item>",
    re.S,
)


def _ascii(hexstr: str) -> str:
    return bytes.fromhex(hexstr).decode("ascii", errors="replace")


def parse_items(buffer: str) -> tuple[list[tuple[str, str, bytes]], str]:
    """Metadaten-Items aus dem Puffer lesen. Gibt (items, Rest) zurück."""
    items, end = [], 0
    for m in _ITEM_RE.finditer(buffer):
        data = base64.b64decode(m.group(4)) if m.group(4) else b""
        items.append((_ascii(m.group(1)), _ascii(m.group(2)), data))
        end = m.end()
    rest = buffer[end:]
    if len(rest) > 4_000_000:  # Schutz vor kaputtem Strom
        rest = ""
    return items, rest


class AirplaySource(Source):
    id = "airplay"
    label = "AirPlay"
    caps = frozenset({"play", "pause", "next", "prev", "stop"})

    def __init__(self, cfg: dict):
        super().__init__()
        self.pipe = cfg["airplay"]["metadata_pipe"]
        self.dest = cfg["airplay"]["dbus_dest"]
        self.cover_data: tuple[bytes, str] | None = None
        self._cover_rev = 0
        self._loop: asyncio.AbstractEventLoop | None = None

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.connected = True
        threading.Thread(target=self._reader, name="airplay-meta", daemon=True).start()

    def _reader(self) -> None:
        while True:
            try:
                if not os.path.exists(self.pipe) or not stat.S_ISFIFO(os.stat(self.pipe).st_mode):
                    time.sleep(5)
                    continue
                buf = ""
                with open(self.pipe, "r", encoding="ascii", errors="replace") as fh:
                    while chunk := fh.read(4096):
                        buf += chunk
                        items, buf = parse_items(buf)
                        for item in items:
                            self._loop.call_soon_threadsafe(self._handle, *item)
            except OSError as exc:
                log.debug("AirPlay-Pipe: %s", exc)
                time.sleep(5)

    def _handle(self, typ: str, code: str, data: bytes) -> None:
        text = data.decode("utf-8", errors="replace")
        if typ == "core":
            field = {"minm": "title", "asar": "artist", "asal": "album"}.get(code)
            if field:
                self.update(**{field: text})
        elif typ == "ssnc":
            if code in ("pbeg", "prsm"):
                self.update(status="play", elapsed=self.elapsed)
            elif code == "pfls":
                self.update(status="pause")
            elif code == "pend":
                self.update(status="stop", title="", artist="", album="", cover=None)
                self.cover_data = None
            elif code == "PICT" and data:
                mime = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
                self.cover_data = (data, mime)
                self._cover_rev += 1
                self.update(cover=f"/api/cover/airplay?v={self._cover_rev}")
            elif code == "prgr":
                # "start/current/end" in RTP-Frames (44100 Hz)
                try:
                    start, cur, end = (int(x) for x in text.split("/"))
                    self.update(duration=max(0.0, (end - start) / 44100),
                                elapsed=max(0.0, (cur - start) / 44100))
                except ValueError:
                    pass
            elif code == "snam":
                self.extra = {"client": text}

    async def _dbus(self, method: str) -> None:
        code, out = await run(
            "dbus-send", "--system", "--print-reply", f"--dest={self.dest}",
            "/org/gnome/ShairportSync", f"org.gnome.ShairportSync.RemoteControl.{method}",
        )
        if code != 0:
            log.warning("AirPlay %s fehlgeschlagen: %s", method, out.strip())

    async def play(self) -> None:
        await self._dbus("Play")

    async def pause(self) -> None:
        await self._dbus("Pause")

    async def next(self) -> None:
        await self._dbus("Next")

    async def prev(self) -> None:
        await self._dbus("Previous")

    async def stop(self) -> None:
        await self._dbus("Stop")
