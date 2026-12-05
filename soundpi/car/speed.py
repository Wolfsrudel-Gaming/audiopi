"""Tempoabhängige Lautstärke: Geschwindigkeit von gpsd lesen und die Lautstärke sanft anheben.

- ``SpeedSource``: Basisklasse für eine Geschwindigkeitsquelle (austauschbar: GPS, später z. B.
  ein Fahrzeugsignal). Sie ruft ``on_speed(km/h | None)``; None heißt "kein Signal".
- ``GpsdSpeed``: liest den JSON-Strom von gpsd (TCP, ``?WATCH``). Feld ``TPV.speed`` ist die
  Geschwindigkeit über Grund in m/s, ``TPV.mode`` ≥ 2 heißt "Position gültig"
  (https://gpsd.gitlab.io/gpsd/gpsd_json.html).
- ``speed_offset_db``: Kennlinie Tempo -> dB.
- ``SpeedVolume``: glättet das Tempo, führt die Anhebung langsam nach (höchstens 1 dB/s hinauf,
  0,5 dB/s hinunter) und gibt sie an ``app.mixer.set_speed_offset(db)``, wenn es die Methode gibt.

Gegen einen nachgebauten gpsd getestet, nicht mit einem echten GPS-Empfänger.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import math
import time
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from ..core import Soundpi

log = logging.getLogger(__name__)

WATCH = b'?WATCH={"enable":true,"json":true};\n'


def speed_offset_db(kmh: float | None, start_kmh: float, db_per_kmh: float, max_db: float) -> float:
    """Anhebung in dB: unter ``start_kmh`` nichts, darüber linear, gedeckelt bei ``max_db``."""
    if kmh is None or kmh <= start_kmh or db_per_kmh <= 0 or max_db <= 0:
        return 0.0
    return min(float(max_db), (kmh - start_kmh) * db_per_kmh)


class SpeedSource:
    """Liefert die Geschwindigkeit. Unterklassen füllen ``run()`` und rufen ``self.on_speed``."""

    def __init__(self) -> None:
        self.on_speed: Callable[[float | None], None] = lambda kmh: None

    async def run(self) -> None:
        raise NotImplementedError


class GpsdSpeed(SpeedSource):
    def __init__(self, host: str = "127.0.0.1", port: int = 2947, *, silence: float = 10.0,
                 retry: float = 2.0, retry_max: float = 30.0):
        super().__init__()
        self.host = host
        self.port = int(port)
        self.silence = silence        # s ohne Zeile von gpsd -> "kein Signal"
        self.retry = retry
        self.retry_max = retry_max
        self.connected = False

    async def run(self) -> None:
        delay = self.retry
        while True:
            writer = None
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(self.host, self.port, limit=1 << 20), 5)
                writer.write(WATCH)
                await writer.drain()
                self.connected = True
                delay = self.retry
                log.info("gpsd verbunden (%s:%s)", self.host, self.port)
                while True:
                    try:
                        line = await asyncio.wait_for(reader.readline(), self.silence)
                    except asyncio.TimeoutError:
                        self.on_speed(None)     # gpsd schweigt (kein Empfänger?) – verbunden bleiben
                        continue
                    if not line:
                        raise ConnectionError("gpsd hat die Verbindung beendet")
                    self.handle_line(line)
            except asyncio.CancelledError:
                raise
            except (OSError, asyncio.TimeoutError, ValueError) as exc:
                log.debug("gpsd: %s", exc)
            finally:
                if self.connected:
                    log.info("gpsd getrennt")
                self.connected = False
                if writer is not None:
                    writer.close()
            self.on_speed(None)
            await asyncio.sleep(delay)
            delay = min(delay * 2, self.retry_max)

    def handle_line(self, line: bytes | str) -> None:
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if not isinstance(msg, dict) or msg.get("class") != "TPV":
            return
        speed = msg.get("speed")
        try:
            mode = int(msg.get("mode") or 0)
        except (TypeError, ValueError):
            mode = 0
        if mode >= 2 and isinstance(speed, (int, float)) and math.isfinite(speed):
            self.on_speed(max(0.0, float(speed)) * 3.6)
        else:
            self.on_speed(None)


class SpeedVolume:
    """Regelbaustein: Tempo -> Lautstärke-Anhebung (dB) am Mixer."""

    SMOOTH = 3.0      # s Zeitkonstante der Glättung
    HOLD = 30.0       # s den letzten Wert halten, wenn das Signal fehlt (Tunnel)
    UP = 1.0          # dB/s
    DOWN = 0.5        # dB/s
    STEP = 0.5        # s zwischen zwei Regelschritten

    def __init__(self, app: "Soundpi", cfg: dict, source: SpeedSource | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.app = app
        self.start_kmh = float(cfg.get("start_kmh", 40))
        self.db_per_kmh = float(cfg.get("db_per_kmh", 0.1))
        self.max_db = float(cfg.get("max_db", 8.0))
        self.source = source or GpsdSpeed(cfg.get("gpsd_host", "127.0.0.1"),
                                          int(cfg.get("gpsd_port", 2947)))
        self.source.on_speed = self.on_speed
        self.clock = clock
        self.kmh: float | None = None       # geglättet; None = unbekannt
        self.offset_db = 0.0                # aktuelle (nachgeführte) Anhebung
        self._applied: float | None = None
        self._seen = 0.0                    # letzter gültiger Messwert
        self._tasks: list[asyncio.Task] = []
        self._warned = False

    def on_speed(self, kmh: float | None) -> None:
        now = self.clock()
        if kmh is None:
            if self.kmh is not None and now - self._seen > self.HOLD:
                self.kmh = None
            return
        if self.kmh is None:
            self.kmh = kmh
        else:
            alpha = 1.0 - math.exp(-max(0.0, now - self._seen) / self.SMOOTH)
            self.kmh += (kmh - self.kmh) * alpha
        self._seen = now

    def target_db(self) -> float:
        if self.kmh is not None and self.clock() - self._seen > self.HOLD:
            self.kmh = None                 # Signal zu lange weg -> langsam zurück auf 0
        kids = getattr(self.app, "kids", None)
        if kids is not None and getattr(kids, "enabled", False):
            return 0.0                      # im Kindermodus bleibt die Höchstlautstärke hart
        return speed_offset_db(self.kmh, self.start_kmh, self.db_per_kmh, self.max_db)

    def step(self, dt: float) -> float:
        """Die Anhebung ein Stück Richtung Ziel führen. Liefert den neuen Wert."""
        target = self.target_db()
        if target > self.offset_db:
            self.offset_db = min(target, self.offset_db + self.UP * dt)
        else:
            self.offset_db = max(target, self.offset_db - self.DOWN * dt)
        return self.offset_db

    async def apply(self) -> None:
        value = round(self.offset_db, 1)
        if value == self._applied:
            return
        setter = getattr(getattr(self.app, "mixer", None), "set_speed_offset", None)
        if setter is None:
            if not self._warned:
                log.info("Mixer kennt set_speed_offset nicht – Tempo-Lautstärke wirkt nicht")
                self._warned = True
            return
        try:
            result = setter(value)
            if inspect.isawaitable(result):
                await result
            self._applied = value
        except Exception as exc:  # noqa: BLE001 – der Regler darf den Core nie stören
            log.warning("Tempo-Lautstärke: %s", exc)

    async def _loop(self) -> None:
        last = self.clock()
        while True:
            await asyncio.sleep(self.STEP)
            now = self.clock()
            self.step(now - last)
            last = now
            await self.apply()

    async def start(self) -> None:
        self._tasks = [asyncio.create_task(self.source.run()), asyncio.create_task(self._loop())]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []
