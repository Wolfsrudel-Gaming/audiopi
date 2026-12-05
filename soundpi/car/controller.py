"""Auto-Betrieb in soundpi-core: Zustand, Fahrsperre, Tag/Nacht, Favoriten, Lenkstock-Aktionen.

Der Dienst soundpi-car (``daemon.py``) meldet Zündung, Licht, Nachlauf und Tasten per HTTP;
diese Klasse macht daraus den Zustand für die Oberfläche (``state.car``) und führt die Aktionen aus.
Sie sagt dem Dienst umgekehrt, ob der Verstärker an sein darf (``amp_wanted``) und ob der Nachlauf
verlängert werden soll.

Gespeichert wird in ``<data_dir>/car.json`` (atomar): Favoriten, Tag/Nacht-Wahl, letzte Quelle.

Von ``app`` (dem ``Soundpi``-Objekt) wird nur benutzt: ``cfg``, ``data_dir``, ``demo``, ``changed()``,
``mark_busy()``, ``player``, ``set_volume()``, ``mixer``, ``voice_ptt()``, ``last_station``, ``kids``
und – falls vorhanden – ``dsp`` (für "Ton bereit") sowie ``streaming`` (Music Assistant).
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import math
import time
from pathlib import Path
from typing import TYPE_CHECKING

from ..util import read_json, write_json_atomic
from .speed import SpeedVolume

if TYPE_CHECKING:
    from ..core import Soundpi

log = logging.getLogger(__name__)

MAX_FAVORITES = 6
FAVORITE_KINDS = ("radio", "library", "streaming")
THEMES = ("auto", "day", "night")
UNLOCK_SECONDS = 600          # Fahrsperre bleibt höchstens so lange aufgehoben
DAEMON_TIMEOUT = 10.0         # s ohne Lebenszeichen -> soundpi-car gilt als weg
UNLOCK_MAX_KMH = 5.0          # mit GPS: Entsperren nur im Stand
RELOCK_KMH = 10.0             # mit GPS: beim Losfahren wieder sperren
EXTEND_MAX_AGE = 10.0         # s; holt der Dienst die Verlängerung nicht ab, verfällt sie
BUTTON_MAX_WAIT = 2.0         # s; so lange darf ein Tastendruck auf eine hängende Aktion warten
PLAYER_ACTIONS = ("play", "pause", "toggle", "next", "prev", "stop")
# Reihenfolge beim Durchschalten der Quellen
SOURCE_ORDER = ("radio", "library", "streaming", "bluetooth", "airplay")


class CarError(ValueError):
    """Eingabe abgelehnt (Text ist für die Oberfläche gedacht)."""


class Car:
    def __init__(self, app: "Soundpi"):
        self.app = app
        self.cfg: dict = app.cfg["car"]
        self.path = Path(app.data_dir) / "car.json"
        self.clock = time.monotonic          # in Tests austauschbar
        self.localtime = time.localtime
        # gespeichert
        self.favorites: list[dict] = []
        self.theme: str = self.cfg.get("theme", "auto") if self.cfg.get("theme") in THEMES else "auto"
        self.last: dict | None = None        # {"kind", "ref", "playing"}
        # Handbetrieb (Koffer, [car] manual = true): Fahr-Ansicht nur, wenn am Display eingeschaltet
        self.manual = bool(self.cfg.get("manual"))
        self._active = not self.manual
        # vom Dienst gemeldet
        self.ignition = True                 # ohne Meldung gilt: an (wie ignition_pin = -1)
        self.light: bool | None = None
        self.daemon_info: dict = {}
        self._daemon_seen: float | None = None
        self._shutdown_deadline: float | None = None
        self._poweroff = False
        self._muted_for_poweroff = False
        # eigene Zustände
        self._unlock_until = 0.0
        self._extend = 0
        self._extend_at = 0.0
        self._ready = False
        self._fav_index: int | None = None
        self._library_ref = ""               # zuletzt von hier gestartete Playlist
        self._streaming_ref = ""             # zuletzt von hier gestartete Streaming-URI
        self._user_acted = False
        self._resuming = False
        self._last_view: tuple | None = None
        self._warned_actions: set[str] = set()
        self.speed: SpeedVolume | None = None
        self._ticker: asyncio.Task | None = None
        self._resume_task: asyncio.Task | None = None
        self._tasks: set[asyncio.Task] = set()
        self._action_lock = asyncio.Lock()

    # -- Speichern -------------------------------------------------------------------------

    def load(self) -> None:
        data = read_json(self.path, {})
        if not isinstance(data, dict):
            return
        try:
            self.favorites = self._clean_favorites(data.get("favorites") or [])
        except CarError as exc:
            log.warning("Favoriten in %s unbrauchbar: %s", self.path, exc)
        if data.get("theme") in THEMES:
            self.theme = data["theme"]
        if self.manual and isinstance(data.get("active"), bool):
            self._active = data["active"]
        last = data.get("last")
        if isinstance(last, dict) and isinstance(last.get("kind"), str):
            self.last = {"kind": last["kind"], "ref": str(last.get("ref") or ""),
                         "playing": bool(last.get("playing"))}

    def save(self) -> None:
        try:
            write_json_atomic(self.path, {"favorites": self.favorites, "theme": self.theme,
                                          "last": self.last, "active": self._active})
        except OSError as exc:
            log.warning("Auto-Zustand nicht gespeichert: %s", exc)

    # -- Lebenszyklus ----------------------------------------------------------------------

    async def start(self) -> None:
        """Nach dem Start von Mixer und Player aufrufen."""
        self.load()
        limit = int(self.cfg.get("start_volume_max", 0) or 0)
        if 0 < limit < int(self.app.mixer.volume):
            log.info("Startlautstärke auf %s %% begrenzt", limit)
            await self.app.set_volume(limit)
        sv = self.cfg.get("speed_volume") or {}
        if sv.get("enabled") and not self.app.demo:
            self.speed = SpeedVolume(self.app, sv)
            await self.speed.start()
        self._ready = True
        self._ticker = asyncio.create_task(self._tick_loop())
        if self.cfg.get("resume") and not self.app.demo and self.last and self.last.get("playing"):
            self._resuming = True       # erst wieder mitschreiben, wenn der Versuch vorbei ist
            self._resume_task = asyncio.create_task(self._resume(dict(self.last)))

    async def stop(self) -> None:
        tasks = [t for t in (self._ticker, self._resume_task, *self._tasks) if t]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.speed:
            await self.speed.stop()
        self._ready = False

    async def idle(self) -> None:
        """Warten, bis alle angestoßenen Tasten-Aktionen fertig sind (für Tests)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    # -- Zustand ---------------------------------------------------------------------------

    @property
    def daemon_alive(self) -> bool:
        if self.app.demo:
            return True
        return self._daemon_seen is not None and self.clock() - self._daemon_seen < DAEMON_TIMEOUT

    @property
    def unlocked(self) -> bool:
        return self.clock() < self._unlock_until

    @property
    def active(self) -> bool:
        """Gilt der Fahrbetrieb? Im Auto immer; im Koffer nur, wenn am Display eingeschaltet."""
        return self._active or not self.manual

    @property
    def driving(self) -> bool:
        """Fahrsperre aktiv: die Oberfläche zeigt nur die Fahr-Ansicht."""
        return self.active and bool(self.cfg.get("driving_lock")) and self.ignition and not self.unlocked

    def set_active(self, active: bool) -> None:
        """Handbetrieb: Fahr-Ansicht ein- oder ausschalten (nur mit [car] manual = true)."""
        if not self.manual:
            raise CarError("Fahrbetrieb ist in diesem Profil fest eingeschaltet")
        self._active = bool(active)
        if not self._active:
            self._unlock_until = 0.0
        self.save()
        self.app.changed()

    @property
    def shutdown_in(self) -> int | None:
        if self._shutdown_deadline is None:
            return None
        return max(0, math.ceil(self._shutdown_deadline - self.clock() - 1e-6))

    @property
    def speed_kmh(self) -> float | None:
        if self.speed is None or self.speed.kmh is None:
            return None
        return float(round(self.speed.kmh))

    def night(self) -> bool:
        if self.theme == "night":
            return True
        if self.theme == "day":
            return False
        if int(self.cfg.get("light_pin", -1)) >= 0 and self.light is not None and self.daemon_alive:
            return self.light
        return self._night_by_clock()

    def _night_by_clock(self) -> bool:
        def minutes(text, fallback: int) -> int:
            try:
                hour, minute = str(text).split(":")
                value = int(hour) * 60 + int(minute)
                return value if 0 <= value < 1440 else fallback
            except ValueError:
                return fallback
        start = minutes(self.cfg.get("night_from"), 18 * 60 + 30)
        end = minutes(self.cfg.get("night_to"), 7 * 60)
        now = self.localtime()
        cur = now.tm_hour * 60 + now.tm_min
        if start <= end:
            return start <= cur < end
        return cur >= start or cur < end

    def amp_wanted(self) -> bool:
        """Darf der Verstärker an sein? Ja, wenn der Ton bereit ist und kein Ausschalten ansteht."""
        if self._poweroff or not self._ready:
            return False
        return self._dsp_ready()

    def _dsp_ready(self) -> bool:
        dsp = getattr(self.app, "dsp", None)
        if dsp is None or not self.app.cfg.get("dsp", {}).get("enabled"):
            return True                       # ohne DSP spielt ALSA direkt auf den DAC
        available = getattr(dsp, "available", None)
        if callable(available):
            available = available()
        if available is None:
            # ANNAHME: Das DSP-Objekt liefert wie im API-Vertrag ein Wörterbuch mit "available"
            snap = getattr(dsp, "snapshot", None)
            data = snap() if callable(snap) else None
            available = data.get("available", True) if isinstance(data, dict) else True
        return bool(available)

    def snapshot(self) -> dict:
        return {
            "daemon": self.daemon_alive,
            "manual": self.manual,
            "active": self.active,
            "ignition": self.ignition,
            "driving": self.driving,
            "locked": bool(self.cfg.get("driving_lock")),
            "night": self.night(),
            "theme": self.theme,
            "shutdown_in": self.shutdown_in,
            "speed_kmh": self.speed_kmh,
            "amp": self.amp_wanted(),
            "favorites": self.favorites,
        }

    def public_config(self) -> dict:
        """Der Teil von [car], den die Oberfläche braucht – ohne Pins und andere Interna."""
        c = self.cfg
        sv = c.get("speed_volume") or {}
        return {
            "driving_lock": bool(c.get("driving_lock")),
            "manual": self.manual,
            "resume": bool(c.get("resume")),
            "start_volume_max": int(c.get("start_volume_max", 0) or 0),
            "shutdown_delay": c.get("shutdown_delay"),
            "shutdown_extend": c.get("shutdown_extend"),
            "theme": c.get("theme"),
            "night_from": c.get("night_from"),
            "night_to": c.get("night_to"),
            "ignition": int(c.get("ignition_pin", -1)) >= 0,
            "amp": int(c.get("amp_pin", -1)) >= 0,
            "light": int(c.get("light_pin", -1)) >= 0,
            "steering": bool((c.get("steering") or {}).get("enabled")),
            "actions": dict(c.get("actions") or {}),
            "speed_volume": {k: sv.get(k) for k in ("enabled", "start_kmh", "db_per_kmh", "max_db")},
            "max_favorites": MAX_FAVORITES,
            "unlock_seconds": UNLOCK_SECONDS,
        }

    # -- Dienst soundpi-car ------------------------------------------------------------------

    def outputs(self) -> dict:
        """Antwort auf ``GET /api/car/outputs``. Die Verlängerung wird dabei abgeholt."""
        self._daemon_seen = self.clock()
        extend, self._extend = self._extend, 0
        if extend and self.clock() - self._extend_at > EXTEND_MAX_AGE:
            extend = 0
        return {"amp": self.amp_wanted(), "extend": extend,
                "shutdown_delay": self.cfg.get("shutdown_delay", 30)}

    async def handle_event(self, data: dict) -> dict:
        """Ein Ereignis vom Dienst verarbeiten. Liefert ``{"amp", "extend"}`` für die Antwort."""
        kind = data.get("type")
        if kind == "hello":
            pins = data.get("pins")
            self.daemon_info = {"backend": str(data.get("backend", "")),
                                "pins": pins if isinstance(pins, dict) else {}}
            log.info("soundpi-car meldet sich (Backend %s)", self.daemon_info["backend"])
        elif kind == "ignition":
            self._set_ignition(bool(data.get("on")))
        elif kind == "light":
            self.light = bool(data.get("on"))
        elif kind == "shutdown":
            try:
                # gedeckelt: "Infinity" ließe sonst jede Zustandsabfrage scheitern (ceil(inf))
                seconds = min(max(0.0, float(data.get("in", 0))), 7 * 86400.0)
            except (TypeError, ValueError):
                seconds = 0.0
            self._shutdown_deadline = self.clock() + seconds
        elif kind == "shutdown_cancel":
            self._shutdown_deadline = None
        elif kind == "poweroff":
            await self._prepare_poweroff()
        elif kind == "button":
            self.app.mark_busy()
            self._spawn(self._button(str(data.get("name", "")), str(data.get("event", "press"))))
        else:
            log.warning("Unbekanntes Ereignis von soundpi-car: %r", kind)
        out = self.outputs()
        self.app.changed()
        return {"amp": out["amp"], "extend": out["extend"]}

    def _set_ignition(self, on: bool) -> None:
        was = self.ignition
        self.ignition = on
        if on != was:
            self._unlock_until = 0.0        # an: Fahrsperre wieder aktiv; aus: Entsperrung endet
        if on:
            self._shutdown_deadline = None
            if self._poweroff:
                # Das Herunterfahren hat nicht stattgefunden – zurück in den normalen Betrieb
                self._poweroff = False
                if self._muted_for_poweroff:
                    self._muted_for_poweroff = False
                    self._spawn(self.app.mixer.set_muted(False))
        if on != was:
            log.info("Zündung %s", "an" if on else "aus")

    async def _prepare_poweroff(self) -> None:
        """Unmittelbar vor dem Ausschalten: merken, was lief, Musik anhalten, stumm, sichern."""
        log.warning("soundpi-car fährt herunter – Wiedergabe anhalten und Zustand sichern")
        self._track()                       # letzter Stand, bevor wir selbst anhalten
        self._poweroff = True               # ab jetzt amp_wanted() = False, nichts mehr mitschreiben
        try:
            if self.app.player.snapshot().get("status") == "play":
                await self.app.player.command("pause")
            if not self.app.mixer.muted:
                await self.app.mixer.set_muted(True)
                self._muted_for_poweroff = True
        except Exception as exc:  # noqa: BLE001 – das Sichern darf daran nicht scheitern
            log.warning("Anhalten vor dem Ausschalten: %s", exc)
        self.save()

    # -- Fahrsperre, Tag/Nacht, Nachlauf -----------------------------------------------------

    def unlock(self) -> None:
        speed = self.speed.kmh if self.speed else None
        if speed is not None and speed > UNLOCK_MAX_KMH:
            raise CarError("Entsperren geht nur im Stand")
        self._unlock_until = self.clock() + UNLOCK_SECONDS
        self.app.changed()

    def lock(self) -> None:
        self._unlock_until = 0.0
        self.app.changed()

    def set_theme(self, theme: str) -> None:
        if theme not in THEMES:
            raise CarError("theme muss auto, day oder night sein")
        self.theme = theme
        self.save()
        self.app.changed()

    def extend(self) -> int:
        """Nachlauf verlängern ("noch 10 Minuten an lassen"). Liefert die Sekunden."""
        seconds = max(0, int(self.cfg.get("shutdown_extend", 600) or 0))
        self._extend, self._extend_at = seconds, self.clock()
        if self._shutdown_deadline is not None:
            # Gleich anzeigen; der Dienst bestätigt mit einem neuen "shutdown"-Ereignis
            self._shutdown_deadline = max(self._shutdown_deadline, self.clock() + seconds)
        self.app.mark_busy()
        self.app.changed()
        return seconds

    # -- Favoriten ---------------------------------------------------------------------------

    @staticmethod
    def _clean_favorites(items) -> list[dict]:
        if not isinstance(items, list):
            raise CarError("favorites muss eine Liste sein")
        if len(items) > MAX_FAVORITES:
            raise CarError(f"Höchstens {MAX_FAVORITES} Favoriten")
        clean = []
        for item in items:
            if not isinstance(item, dict) or item.get("kind") not in FAVORITE_KINDS:
                raise CarError("Favorit braucht kind = radio, library oder streaming")
            ref = item.get("ref")
            if not isinstance(ref, str) or not ref.strip() or len(ref) > 500:
                raise CarError("Favorit braucht ref (Sendername, Playlist oder URI)")
            label = item.get("label")
            label = label.strip() if isinstance(label, str) and label.strip() else ref.strip()
            clean.append({"kind": item["kind"], "label": label[:40], "ref": ref.strip()})
        return clean

    def set_favorites(self, items) -> list[dict]:
        self.favorites = self._clean_favorites(items)
        self._fav_index = None
        self.save()
        self.app.changed()
        return self.favorites

    async def play_favorite(self, index: int) -> bool:
        if not 0 <= index < len(self.favorites):
            raise IndexError(index)
        fav = self.favorites[index]
        self._user_acted = True
        self.app.mark_busy()
        if fav["kind"] == "radio":
            ok = await self._play_radio(fav["ref"])
        elif fav["kind"] == "library":
            ok = await self._play_library(fav["ref"])
        else:
            ok = await self._play_streaming(fav["ref"])
        if ok:
            self._fav_index = index
        self.app.changed()
        return ok

    async def step_favorite(self, direction: int) -> bool:
        """Zum nächsten/vorigen Favoriten, der sich starten lässt."""
        count = len(self.favorites)
        if not count:
            return False
        direction = 1 if direction >= 0 else -1
        start = self._fav_index if self._fav_index is not None and self._fav_index < count \
            else (-1 if direction > 0 else 0)
        for step in range(1, count + 1):
            if await self.play_favorite((start + direction * step) % count):
                return True
        return False

    # -- Quellen starten ---------------------------------------------------------------------

    async def _try(self, what: str, coro) -> bool:
        try:
            result = await coro
            return True if result is None else bool(result)
        except Exception as exc:  # noqa: BLE001 – MPD/Music Assistant/BlueZ werfen Verschiedenes
            log.warning("%s: %s", what, exc)
            return False

    async def _play_radio(self, name: str | None = None) -> bool:
        player = self.app.player
        stations = getattr(player, "stations", None) or self.app.cfg.get("radio", [])
        station = None
        if name:
            station = next((s for s in stations if s["name"] == name), None)
            if station is None and hasattr(player, "find_station"):
                station = player.find_station(name)
        else:
            station = self.app.last_station or (stations[0] if stations else None)
        if not station:
            return False
        ok = await self._try(f"Radio {station['name']}", player.play_station(station))
        if ok:
            self.app.last_station = station
        return ok

    async def _play_library(self, playlist: str | None = None, resume: bool = False) -> bool:
        lib = self.app.player.library
        if not lib or not getattr(lib, "connected", False):
            return False
        if resume and lib.status == "pause" and lib.extra.get("kind") == "library":
            # MPD hat seine Warteschlange samt Stelle selbst wiederhergestellt
            return await self._try("Musik fortsetzen", lib.play())
        target = playlist or (self._library_ref if resume else "")
        ok = await self._try("Musik", lib.play_library(playlist=target or None))
        if ok:
            self._library_ref = target
        return ok

    async def _play_streaming(self, uri: str | None = None, resume: bool = False) -> bool:
        if self.app.demo:
            return await self._try("Streaming (Demo)", self.app.player.library.play_library())
        ma = getattr(self.app, "streaming", None) or self.app.player.sources.get("ma")
        if not ma or not getattr(ma, "connected", False):
            return False
        if resume and ma.status == "pause":
            return await self._try("Streaming fortsetzen", ma.play())
        target = uri or (self._streaming_ref if resume else "")
        if not target:
            return False
        ok = await self._try("Streaming", ma.play_uri(target))
        if ok:
            self._streaming_ref = target
        return ok

    def _current(self) -> dict | None:
        """Was gerade läuft oder pausiert ist, als {"kind", "ref"}."""
        snap = self.app.player.snapshot()
        source = snap.get("source")
        if not source or snap.get("status") == "stop":
            return None
        if source in ("mpd", "demo"):
            if snap.get("kind") == "radio":
                return {"kind": "radio", "ref": str(snap.get("station") or "")}
            return {"kind": "library", "ref": self._library_ref}
        if source == "ma":
            return {"kind": "streaming", "ref": self._streaming_ref}
        return {"kind": str(source), "ref": ""}

    def _startable(self, key: str) -> bool:
        player = self.app.player
        lib = player.library
        if key == "radio":
            return bool(lib and getattr(lib, "connected", False) and getattr(player, "stations", None))
        if key == "library":
            return bool(lib and getattr(lib, "connected", False))
        if key == "streaming":
            ma = player.sources.get("ma")
            return bool(ma and getattr(ma, "connected", False) and not self.app.demo
                        and (ma.status == "pause" or self._streaming_ref))
        # Handy-Quellen (Bluetooth, AirPlay, Spotify Connect) lassen sich von hier nicht starten,
        # höchstens fortsetzen, wenn das Handy verbunden ist und pausiert.
        src = player.sources.get(key)
        return bool(src and src.status == "pause" and "play" in src.caps)

    async def _start(self, key: str) -> bool:
        if key == "radio":
            return await self._play_radio()
        if key == "library":
            return await self._play_library(resume=True)
        if key == "streaming":
            return await self._play_streaming(resume=True)
        src = self.app.player.sources.get(key)
        return bool(src) and await self._try(key, src.play())

    async def step_source(self, direction: int) -> str | None:
        """Nächste/vorige Quelle. Quellen ohne lokale Startmöglichkeit werden übersprungen."""
        direction = 1 if direction >= 0 else -1
        self._user_acted = True
        self.app.mark_busy()
        cur = (self._current() or {}).get("kind")
        order = list(SOURCE_ORDER) + [k for k in self.app.player.sources
                                      if k not in SOURCE_ORDER and k not in ("mpd", "demo", "ma")]
        keys = [k for k in order if k == cur or self._startable(k)]
        if not keys:
            return None
        pos = keys.index(cur) if cur in keys else (-1 if direction > 0 else 0)
        for step in range(1, len(keys) + 1):
            key = keys[(pos + direction * step) % len(keys)]
            if key == cur:
                break
            if await self._start(key):
                self.app.changed()
                return key
        return None

    # -- Lenkstock-Tasten ----------------------------------------------------------------------

    def _spawn(self, coro) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _button(self, name: str, event: str) -> None:
        actions = self.cfg.get("actions") or {}
        short, long_ = actions.get(name), actions.get(f"{name}_long")
        if event == "press":
            action = short
        elif event == "long":
            action = long_ or short         # ohne eigene Lang-Aktion wirkt lang wie kurz
        elif event == "repeat":
            # Beim Halten wiederholt sich nur die Lautstärke
            action = short if not long_ and short in ("volume_up", "volume_down") else None
        else:
            action = None
        if not action or action == "none":
            return
        pressed_at = self.clock()
        async with self._action_lock:       # Tasten in der Reihenfolge des Drückens abarbeiten
            if self.clock() - pressed_at > BUTTON_MAX_WAIT:
                # Eine frühere Aktion hing (z. B. Senderwechsel ohne Netz). Aufgestaute Tasten
                # nicht nachholen – sonst spränge etwa die Lautstärke nachträglich in einem Satz
                # um viele Stufen hoch.
                log.info("Taste %s (%s) verworfen: zu lange gewartet", name, event)
                return
            try:
                await self.run_action(action)
            except Exception as exc:  # noqa: BLE001
                log.warning("Taste %s (%s -> %s): %s", name, event, action, exc)
        self.app.changed()

    async def run_action(self, action: str) -> None:
        app = self.app
        if action in ("volume_up", "volume_down"):
            step = int(app.cfg["audio"].get("volume_step", 8))
            await app.set_volume(int(app.mixer.volume) + (step if action == "volume_up" else -step))
        elif action == "mute":
            await app.mixer.set_muted(not app.mixer.muted)
        elif action in PLAYER_ACTIONS:
            self._user_acted = True
            await app.player.command(action)
        elif action in ("next_source", "prev_source"):
            await self.step_source(1 if action == "next_source" else -1)
        elif action in ("next_favorite", "prev_favorite"):
            await self.step_favorite(1 if action == "next_favorite" else -1)
        elif action == "voice":
            kids = getattr(app, "kids", None)
            if kids is not None and not kids.listening_allowed():
                return
            ptt = getattr(app, "voice_ptt", None)
            if ptt is None:
                log.warning("Sprachtaste: soundpi-core kennt voice_ptt() nicht")
                return
            result = ptt()
            if inspect.isawaitable(result):
                await result
        elif action not in self._warned_actions:
            self._warned_actions.add(action)
            log.warning("Unbekannte Aktion '%s' in [car.actions]", action)

    # -- Hintergrund: Countdown, Entsperr-Ablauf, letzte Quelle merken ------------------------------

    def _track(self) -> None:
        """Merken, was läuft, damit es nach dem nächsten Start weitergeht."""
        if self._poweroff or self._resuming:
            return
        snap = self.app.player.snapshot()
        cur = self._current()
        if cur is None:
            if self.last and self.last.get("playing"):
                self.last = {**self.last, "playing": False}
                self.save()
            return
        new = {**cur, "playing": snap.get("status") == "play"}
        if new != self.last:
            self.last = new
            self.save()

    def _tick(self) -> None:
        if self.unlocked and self.speed and self.speed.kmh is not None and self.speed.kmh > RELOCK_KMH:
            self._unlock_until = 0.0        # losgefahren: Fahrsperre wieder an
        self._track()
        view = (self.daemon_alive, self.driving, self.night(), self.shutdown_in, self.speed_kmh)
        if view != self._last_view:
            self._last_view = view
            self.app.changed()

    async def _tick_loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            try:
                self._tick()
            except Exception:  # noqa: BLE001 – die Schleife muss weiterlaufen
                log.exception("Auto-Zustand")

    async def _resume(self, target: dict) -> None:
        """Nach dem Start die zuletzt gehörte Quelle fortsetzen, soweit das von hier aus geht.

        Webradio und Streaming brauchen Netz (Handy-Hotspot), das oft erst nach einer Weile steht –
        deshalb mehrere Versuche. Bluetooth/Spotify Connect/AirPlay startet nur das Handy.
        """
        kind, ref = target.get("kind"), target.get("ref") or ""
        try:
            if kind not in FAVORITE_KINDS:
                return
            for wait in (1, 10, 20, 30, 60):
                await asyncio.sleep(wait)
                playing = self.app.player.snapshot().get("status") == "play"
                if playing or self._user_acted or self._poweroff or not self.ignition:
                    return
                if kind == "radio":
                    await self._play_radio(ref or None)
                elif kind == "library":
                    self._library_ref = ref
                    await self._play_library(resume=True)
                else:
                    self._streaming_ref = ref
                    await self._play_streaming(resume=True)
                for _ in range(8):
                    await asyncio.sleep(1)
                    if self.app.player.snapshot().get("status") == "play":
                        log.info("Letzte Quelle fortgesetzt (%s %s)", kind, ref)
                        return
            log.info("Letzte Quelle (%s %s) ließ sich nicht fortsetzen", kind, ref)
        finally:
            self._resuming = False
