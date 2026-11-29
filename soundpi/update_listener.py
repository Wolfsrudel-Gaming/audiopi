"""soundpi-update-listen: wartet auf Push-Meldungen über neue Versionen.

GitHub kann den Pi zu Hause nicht direkt erreichen (Router/NAT). Deshalb schickt eine
GitHub Action bei jedem Push eine kurze Nachricht an einen geheimen ntfy-Kanal
(https://ntfy.sh oder ein eigener ntfy-Server). Dieser Dienst hält eine ausgehende
Verbindung zu dem Kanal offen und startet bei einer Meldung sofort die Update-Prüfung
(soundpi-update.service). Die prüft selbst, ob gerade Ruhe ist.

Start: python -m soundpi.update_listener
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path

import aiohttp

from . import config

log = logging.getLogger("soundpi.update")

TOPIC_FILE = Path(os.environ.get("SOUNDPI_UPDATE_TOPIC_FILE", "/etc/soundpi/update-topic"))
TRIGGER = ["sudo", "-n", "/usr/bin/systemctl", "start", "--no-block", "soundpi-update.service"]


class Listener:
    def __init__(self, cfg: dict, trigger_cmd: list[str] | None = None):
        u = cfg["update"]
        self.server = u["push_server"].rstrip("/")
        self.enabled = bool(u.get("push", True))
        self.status_file = Path(cfg["general"]["data_dir"]) / "update-push.json"
        self.trigger_cmd = trigger_cmd or TRIGGER
        self.topic = TOPIC_FILE.read_text().strip() if TOPIC_FILE.is_file() else ""
        self.status: dict = {"server": self.server, "topic": self.topic, "connected": False}
        self._last_trigger = 0.0

    def save(self, **fields) -> None:
        self.status.update(fields)
        try:
            self.status_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.status_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.status, ensure_ascii=False))
            tmp.replace(self.status_file)
        except OSError as exc:
            log.warning("Status nicht gespeichert: %s", exc)

    async def trigger(self, message: str) -> None:
        if time.time() - self._last_trigger < 30:  # mehrere Pushes kurz hintereinander bündeln
            return
        self._last_trigger = time.time()
        log.info("Neue Version gemeldet (%s) – starte Update-Prüfung", message)
        self.save(last_message=message, last_message_at=time.time())
        proc = await asyncio.create_subprocess_exec(*self.trigger_cmd, stdout=asyncio.subprocess.DEVNULL,
                                                    stderr=asyncio.subprocess.PIPE)
        _, err = await proc.communicate()
        if proc.returncode:
            log.warning("Update-Prüfung konnte nicht gestartet werden: %s", err.decode().strip())

    async def run(self) -> None:
        if not self.enabled or not self.topic:
            self.save(connected=False, configured=False)
            log.info("Push-Meldungen nicht eingerichtet – Update-Prüfung nur alle 10 Minuten")
            await asyncio.Event().wait()
        self.save(configured=True)
        url = f"{self.server}/{self.topic}/json"
        delay = 5
        async with aiohttp.ClientSession() as session:
            while True:
                try:
                    timeout = aiohttp.ClientTimeout(total=None, sock_read=90)  # ntfy sendet keepalive
                    async with session.get(url, timeout=timeout) as resp:
                        resp.raise_for_status()
                        self.save(connected=True, since=time.time(), error=None)
                        log.info("Push-Kanal verbunden (%s)", self.server)
                        delay = 5
                        async for line in resp.content:
                            try:
                                ev = json.loads(line)
                            except ValueError:
                                continue
                            if ev.get("event") == "message":
                                await self.trigger(ev.get("message", ""))
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
                    self.save(connected=False, error=str(exc)[:120] or type(exc).__name__)
                    log.debug("Push-Kanal getrennt: %s", exc)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 300)


def main() -> None:
    logging.basicConfig(level=os.environ.get("SOUNDPI_LOGLEVEL", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s")
    asyncio.run(Listener(config.load()).run())


if __name__ == "__main__":
    main()
