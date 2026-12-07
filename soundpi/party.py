"""Party-Modus: ein Schalter für Beamer, Auto-DJ und Wunschbox.

An: Beamer auf Party (Cover und Visualisierung im Wechsel, Visualisierungen rotieren, Intensität hoch,
„Danach: …“ an, Wunschbox-Ecke an), Auto-DJ an (wenn Sidecars da sind), Wunschbox geöffnet.
Aus: alles wie vorher (die vorherigen Einstellungen liegen in `data_dir/party.json`).
Sprachbefehl „Party-Modus an/aus“, Knopf unter Jetzt und in der Beamer-Karte, `GET/POST /api/party`.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from aiohttp import web

from .appkeys import SOUNDPI
from .util import write_json_atomic

log = logging.getLogger("soundpi.party")

SCREEN_KEYS = ("mode", "visual", "theme", "intensity", "show_next", "wishes", "party", "lyrics")
PARTY_SCREEN = {"mode": "auto", "intensity": 1.4, "show_next": True, "wishes": True, "party": True, "lyrics": True}


class Party:
    def __init__(self, app):
        self.app = app
        self.path = Path(app.cfg.get("general", {}).get("data_dir") or "/var/lib/soundpi") / "party.json"
        self.data: dict = {"on": False, "since": 0.0, "before": {}}
        try:
            saved = json.loads(self.path.read_text())
            if isinstance(saved, dict) and isinstance(saved.get("before"), dict):
                self.data.update({k: saved[k] for k in self.data if k in saved})
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        try:
            write_json_atomic(self.path, self.data)
        except OSError as exc:
            log.warning("party.json nicht gespeichert: %s", exc)

    def brief(self) -> dict:
        return {"on": bool(self.data["on"]), "since": self.data["since"]}

    async def set(self, on: bool, visual: str | None = None, theme: str | None = None) -> dict:
        screen, sidecar, wishes = self.app.screen, self.app.sidecar, self.app.wishes
        on = bool(on)
        if on:
            if not self.data["on"]:
                # Vorherigen Zustand merken, damit „aus“ alles zurückstellt
                self.data["before"] = {
                    "screen": {k: screen.settings[k] for k in SCREEN_KEYS if k in screen.settings},
                    "autodj": bool(sidecar.autodj_snapshot().get("on")),
                    "mood": sidecar.autodj_snapshot().get("mood", "auto"),
                    "wishes": bool(wishes.settings.get("enabled", True)),
                }
                self.data["since"] = time.time()
            settings = dict(PARTY_SCREEN)
            if visual:
                settings["visual"] = visual
            if theme:
                settings["theme"] = theme
            screen.update(settings)
            if sidecar.autodj_snapshot().get("available"):
                await sidecar.set_autodj(on=True, mood="high")
            wishes.update_settings({"enabled": True})
        elif self.data["on"]:
            before = self.data.get("before") or {}
            screen.update({**(before.get("screen") or {}), "party": False})
            if "autodj" in before and sidecar.autodj_snapshot().get("available"):
                await sidecar.set_autodj(on=bool(before["autodj"]), mood=before.get("mood", "auto"))
            if "wishes" in before:
                wishes.update_settings({"enabled": bool(before["wishes"])})
            self.data["before"] = {}
        self.data["on"] = on
        self._save()
        self.app.changed()
        log.info("Party-Modus %s", "an" if on else "aus")
        return self.snapshot()

    def snapshot(self) -> dict:
        return {**self.brief(), "screen": self.app.screen.brief(), "autodj": self.app.sidecar.autodj_snapshot(),
                "wishes": self.app.wishes.brief()}


routes = web.RouteTableDef()


@routes.get("/api/party")
async def party_get(request):
    return web.json_response(request.app[SOUNDPI].party.snapshot())


@routes.post("/api/party")
async def party_set(request):
    """{"on": bool, "visual"?: str, "theme"?: str}"""
    body = await request.json()
    return web.json_response(await request.app[SOUNDPI].party.set(
        body.get("on", True), body.get("visual") or None, body.get("theme") or None))
