"""soundpi-core: Web-Oberfläche, API, Player, Assistent.

Start: python -m soundpi.core   (Demo am PC: SOUNDPI_DEMO=1 python -m soundpi.core)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import time
from collections import OrderedDict
from pathlib import Path

from aiohttp import ClientSession, WSMsgType, web

from . import __version__, config
from .assistant import Assistant, Timers
from .audio import Mixer, Speaker, run
from .player import Player
from .sources import AirplaySource, DemoSource, MpdSource, SpotifySource

log = logging.getLogger("soundpi")

UI_DIR = Path(os.environ.get("SOUNDPI_UI", Path(__file__).resolve().parent.parent / "ui"))
SERVICES = ["soundpi-core", "soundpi-voice", "mpd", "raspotify", "shairport-sync"]
SYSTEM_ACTIONS = {
    "restart-audio": ["restart", "mpd", "raspotify", "shairport-sync"],
    "restart-voice": ["restart", "soundpi-voice"],
    "reboot": ["reboot"],
    "poweroff": ["poweroff"],
}


class Soundpi:
    def __init__(self, cfg: dict, demo: bool = False):
        self.cfg = cfg
        self.demo = demo
        self.data_dir = Path(cfg["general"]["data_dir"])
        self.mixer = Mixer(cfg)
        self.speaker = Speaker(cfg)
        if demo:
            self.sources = [DemoSource()]
        else:
            self.sources = [MpdSource(cfg), AirplaySource(cfg), SpotifySource(cfg)]
        self.player = Player(self.sources, cfg["radio"], self.changed)
        self.timers = Timers(self)
        self.assistant = Assistant(self)
        self.last_station: dict | None = None
        self.mic_muted = False
        self.voice = {"state": "idle", "partial": "", "text": "", "reply": "", "at": 0.0,
                      "online": False}
        self.clients: set[web.WebSocketResponse] = set()
        self.http: ClientSession | None = None
        self._dirty: asyncio.Handle | None = None
        self._covers: OrderedDict[str, tuple[bytes, str]] = OrderedDict()
        self._voice_lock = asyncio.Lock()

    # -- Lebenszyklus ------------------------------------------------------------

    async def startup(self, app: web.Application) -> None:
        self.http = ClientSession()
        self._load_state()
        self.speaker.prepare_sounds()
        if not self.demo:
            # Einmal kurz über 'music' spielen, damit ALSA den Softvol-Regler anlegt
            await self.speaker.play_sound("silence.wav", self.cfg["audio"]["music_device"])
            await self.mixer.init()
            if self._saved.get("volume") is not None:
                await self.mixer.set_volume(self._saved["volume"])
        else:
            self.voice["online"] = True
        await self.player.start()
        log.info("Soundpi %s bereit auf http://%s:%s", __version__,
                 self.cfg["general"]["http_host"], self.cfg["general"]["http_port"])

    async def cleanup(self, app: web.Application) -> None:
        self._save_state()
        for t in self.timers.items.values():
            t["task"].cancel()
        self.speaker.stop_alarm()
        for ws in list(self.clients):
            await ws.close()
        if self.http:
            await self.http.close()

    def _load_state(self) -> None:
        self._saved = {}
        try:
            self._saved = json.loads((self.data_dir / "state.json").read_text())
        except (OSError, ValueError):
            pass
        self.mic_muted = bool(self._saved.get("mic_muted", False))
        name = self._saved.get("last_station")
        self.last_station = next((s for s in self.cfg["radio"] if s["name"] == name), None)

    def _save_state(self) -> None:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            (self.data_dir / "state.json").write_text(json.dumps({
                "volume": self.mixer.volume, "mic_muted": self.mic_muted,
                "last_station": self.last_station["name"] if self.last_station else None,
            }))
        except OSError as exc:
            log.debug("Zustand nicht gespeichert: %s", exc)

    # -- Zustand an die Oberfläche --------------------------------------------------

    def state(self) -> dict:
        return {
            "type": "state",
            "name": self.cfg["general"]["name"],
            "now": self.player.snapshot(),
            "volume": self.mixer.volume,
            "muted": self.mixer.muted,
            "mic_muted": self.mic_muted,
            "voice": self.voice,
            "timers": self.timers.snapshot(),
            "alarm": self.speaker.alarm_active,
            "station": self.last_station["name"] if self.last_station else None,
            "server_time": time.time(),
            "demo": self.demo,
            "ui": self.cfg["ui"],
        }

    def changed(self) -> None:
        """Änderung melden – mehrere Änderungen werden kurz gesammelt."""
        if self._dirty is None:
            loop = asyncio.get_event_loop()
            self._dirty = loop.call_later(0.05, lambda: asyncio.create_task(self._broadcast()))

    async def _broadcast(self, msg: dict | None = None) -> None:
        if msg is None:
            self._dirty = None
            msg = self.state()
        data = json.dumps(msg)
        for ws in list(self.clients):
            try:
                await ws.send_str(data)
            except (ConnectionError, RuntimeError):
                self.clients.discard(ws)

    # -- Aktionen ------------------------------------------------------------------

    async def set_volume(self, value: int) -> None:
        await self.mixer.set_volume(value)
        self._save_state()
        self.changed()

    async def set_voice(self, **fields) -> None:
        self.voice.update(fields, at=time.time())
        active = self.voice["state"] in ("listening", "thinking", "speaking")
        await self.mixer.duck(active)
        self.changed()

    async def voice_command(self, text: str, alt: str = "") -> dict:
        async with self._voice_lock:
            text = (text or "").strip()
            alt = (alt or "").strip()
            if not text and not alt:
                await self.set_voice(state="idle", partial="")
                return {"intent": "none", "reply": ""}
            await self.set_voice(state="thinking", text=text or alt, partial="", reply="")
            intent, reply = await self.assistant.handle(text, alt)
            await self.set_voice(state="speaking" if reply else "idle", reply=reply)
            if reply and self.speaker.tts_available:
                await self.speaker.say(reply)
            elif reply:
                # Ohne Sprachausgabe die Antwort wenigstens lesbar anzeigen
                await asyncio.sleep(min(5.0, 1.5 + len(reply) / 25))
            elif intent.name not in ("pause", "none", "timer_cancel"):
                await self.speaker.play_sound("done.wav")
            await self.set_voice(state="idle")
            self._save_state()
            return {"intent": intent.name, "slots": intent.slots, "reply": reply}

    async def ring(self, text: str) -> None:
        self.speaker.start_alarm()
        self.changed()
        await self.set_voice(state="speaking", text="", reply=text)
        await asyncio.sleep(2.5)
        await self.speaker.say(text)
        await self.set_voice(state="idle")

    async def system_info(self) -> dict:
        info: dict = {"version": __version__, "hostname": socket.gethostname(), "demo": self.demo}
        try:
            info["temp"] = int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000
        except (OSError, ValueError):
            info["temp"] = None
        code, out = await run("vcgencmd", "get_throttled")
        info["throttled"] = out.strip().split("=")[-1] if code == 0 else None
        code, out = await run("hostname", "-I")
        info["ip"] = out.split()[0] if code == 0 and out.split() else None
        try:
            info["uptime"] = float(Path("/proc/uptime").read_text().split()[0])
        except (OSError, ValueError):
            info["uptime"] = None
        services = {}
        for svc in SERVICES:
            code, out = await run("systemctl", "is-active", svc, timeout=3)
            word = (out.strip().splitlines() or [""])[0]
            services[svc] = word if word in ("active", "inactive", "failed", "activating",
                                             "deactivating") else "unbekannt"
        info["services"] = services
        info["tts"] = self.speaker.tts_available
        info["voice_online"] = self.voice["online"]
        port = self.cfg["general"]["http_port"]
        info["url"] = f"http://{info['ip']}:{port}" if info["ip"] and \
            self.cfg["general"]["http_host"] == "0.0.0.0" else None
        return info


# ---------------------------------------------------------------------------------
# HTTP-Routen
# ---------------------------------------------------------------------------------

routes = web.RouteTableDef()
SOUNDPI = web.AppKey("soundpi", Soundpi)


def sp(request: web.Request) -> Soundpi:
    return request.app[SOUNDPI]


async def body(request: web.Request) -> dict:
    if request.content_type == "application/json":
        try:
            return await request.json()
        except ValueError:
            return {}
    return dict(await request.post())


@routes.get("/")
async def index(request):
    return web.FileResponse(UI_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@routes.get("/api/state")
async def get_state(request):
    return web.json_response(sp(request).state())


@routes.get("/ws")
async def websocket(request):
    app = sp(request)
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    role = request.query.get("role", "ui")
    app.clients.add(ws)
    if role == "voice":
        app.voice["online"] = True
        app.changed()
    await ws.send_str(json.dumps(app.state()))
    try:
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
    finally:
        app.clients.discard(ws)
        if role == "voice":
            app.voice["online"] = False
            await app.set_voice(state="idle")
    return ws


@routes.post("/api/player/{action}")
async def player_action(request):
    app = sp(request)
    action = request.match_info["action"]
    if action not in ("play", "pause", "toggle", "next", "prev", "stop", "disconnect"):
        raise web.HTTPNotFound()
    if action in ("pause", "toggle", "stop") and app.speaker.stop_alarm():
        app.changed()
        return web.json_response({"ok": True})
    ok = await app.player.command(action)
    return web.json_response({"ok": ok})


@routes.post("/api/volume")
async def volume(request):
    app = sp(request)
    data = await body(request)
    if "value" in data:
        await app.set_volume(int(float(data["value"])))
    elif "delta" in data:
        await app.set_volume(app.mixer.volume + int(float(data["delta"])))
    elif "muted" in data:
        await app.mixer.set_muted(bool(data["muted"]))
        app.changed()
    return web.json_response({"volume": app.mixer.volume, "muted": app.mixer.muted})


@routes.get("/api/radio")
async def radio_list(request):
    return web.json_response([{"index": i, "name": s["name"]}
                              for i, s in enumerate(sp(request).cfg["radio"])])


@routes.post("/api/radio/play")
async def radio_play(request):
    app = sp(request)
    data = await body(request)
    stations = app.cfg["radio"]
    try:
        station = stations[int(data["index"])]
    except (KeyError, ValueError, IndexError):
        raise web.HTTPBadRequest(text="index fehlt")
    ok = await app.player.play_station(station)
    if ok:
        app.last_station = station
        app._save_state()
    return web.json_response({"ok": ok})


async def _library(request):
    lib = sp(request).player.library
    if not lib or not lib.connected:
        raise web.HTTPServiceUnavailable(text="Musikbibliothek nicht erreichbar")
    return lib


@routes.get("/api/library/artists")
async def lib_artists(request):
    return web.json_response(await (await _library(request)).artists())


@routes.get("/api/library/albums")
async def lib_albums(request):
    return web.json_response(await (await _library(request)).albums(request.query.get("artist")))


@routes.get("/api/library/playlists")
async def lib_playlists(request):
    return web.json_response(await (await _library(request)).playlists())


@routes.post("/api/library/play")
async def lib_play(request):
    lib = await _library(request)
    data = await body(request)
    ok = await lib.play_library(artist=data.get("artist"), album=data.get("album"),
                                playlist=data.get("playlist"), shuffle=bool(data.get("shuffle")))
    return web.json_response({"ok": ok})


@routes.get("/api/cover/{source}")
async def cover(request):
    app = sp(request)
    src = app.player.sources.get(request.match_info["source"])
    result = None
    if isinstance(src, AirplaySource):
        result = src.cover_data
    elif isinstance(src, MpdSource) and request.query.get("uri"):
        uri = request.query["uri"]
        result = app._covers.get(uri)
        if result is None:
            result = await src.cover_bytes(uri)
            if result:
                app._covers[uri] = result
                while len(app._covers) > 30:
                    app._covers.popitem(last=False)
    if not result:
        raise web.HTTPNotFound()
    return web.Response(body=result[0], content_type=result[1],
                        headers={"Cache-Control": "max-age=3600"})


@routes.post("/api/hooks/spotify")
async def spotify_hook(request):
    app = sp(request)
    src = app.player.sources.get("spotify")
    if isinstance(src, SpotifySource):
        src.handle_event(await body(request))
    return web.json_response({"ok": True})


@routes.post("/api/voice/event")
async def voice_event(request):
    app = sp(request)
    data = await body(request)
    state = data.get("state", "idle")
    if state == "listening" and app.voice["state"] != "listening":
        app.speaker.stop_alarm()
        await app.set_voice(state="listening", partial="", text="", reply="")
        await app.speaker.play_sound("wake.wav")
    elif state == "listening":
        await app.set_voice(partial=data.get("partial", ""))
    else:
        await app.set_voice(state=state, partial="")
    return web.json_response({"ok": True})


@routes.post("/api/voice/command")
async def voice_command(request):
    data = await body(request)
    return web.json_response(await sp(request).voice_command(data.get("text", ""),
                                                             data.get("alt", "")))


@routes.post("/api/voice/ptt")
async def voice_ptt(request):
    app = sp(request)
    if app.mic_muted:
        return web.json_response({"ok": False, "reason": "Mikrofon stumm"})
    if not app.voice["online"]:
        return web.json_response({"ok": False, "reason": "Sprachdienst nicht aktiv"})
    await app._broadcast({"type": "ptt"})
    return web.json_response({"ok": True})


@routes.post("/api/voice/mute")
async def voice_mute(request):
    app = sp(request)
    data = await body(request)
    app.mic_muted = bool(data.get("muted", not app.mic_muted))
    app._save_state()
    app.changed()
    return web.json_response({"mic_muted": app.mic_muted})


@routes.post("/api/timer")
async def timer_add(request):
    app = sp(request)
    data = await body(request)
    seconds = int(float(data.get("seconds", 0)))
    if not 0 < seconds <= 86400:
        raise web.HTTPBadRequest(text="seconds 1..86400")
    t = app.timers.add(seconds)
    return web.json_response({"id": t["id"]})


@routes.delete("/api/timer/{tid}")
async def timer_delete(request):
    app = sp(request)
    tid = request.match_info["tid"]
    n = app.timers.cancel(None if tid == "all" else int(tid))
    return web.json_response({"cancelled": n})


@routes.post("/api/alarm/stop")
async def alarm_stop(request):
    app = sp(request)
    app.speaker.stop_alarm()
    app.changed()
    return web.json_response({"ok": True})


@routes.post("/api/say")
async def say(request):
    data = await body(request)
    asyncio.create_task(sp(request).speaker.say(data.get("text", "")))
    return web.json_response({"ok": True})


@routes.get("/api/weather")
async def weather(request):
    app = sp(request)
    if not app.cfg["weather"].get("enabled"):
        return web.json_response(None)
    data = await app.assistant.weather()
    if not data:
        return web.json_response(None)
    from .assistant import WMO
    cur = data.get("current", {})
    daily = data.get("daily", {})
    return web.json_response({
        "place": app.cfg["weather"].get("place", ""),
        "temp": cur.get("temperature_2m"), "code": cur.get("weather_code"),
        "text": WMO.get(cur.get("weather_code"), ""),
        "max": (daily.get("temperature_2m_max") or [None])[0],
        "min": (daily.get("temperature_2m_min") or [None])[0],
    })


@routes.get("/api/system")
async def system(request):
    return web.json_response(await sp(request).system_info())


@routes.post("/api/system/{action}")
async def system_action(request):
    app = sp(request)
    args = SYSTEM_ACTIONS.get(request.match_info["action"])
    if not args:
        raise web.HTTPNotFound()
    if app.demo:
        return web.json_response({"ok": True, "demo": True})
    code, out = await run("sudo", "-n", "/usr/bin/systemctl", *args, timeout=30)
    return web.json_response({"ok": code == 0, "output": out.strip()})


def make_app(cfg: dict, demo: bool = False) -> web.Application:
    app = web.Application()
    soundpi = Soundpi(cfg, demo=demo)
    app[SOUNDPI] = soundpi
    app.add_routes(routes)
    app.router.add_static("/ui/", UI_DIR, append_version=False)
    app.on_startup.append(soundpi.startup)
    app.on_cleanup.append(soundpi.cleanup)
    return app


def main() -> None:
    logging.basicConfig(level=os.environ.get("SOUNDPI_LOGLEVEL", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    cfg = config.load()
    demo = os.environ.get("SOUNDPI_DEMO") == "1"
    if demo:
        cfg["general"]["data_dir"] = os.environ.get("SOUNDPI_DATA", "/tmp/soundpi-demo")
    web.run_app(make_app(cfg, demo), host=cfg["general"]["http_host"],
                port=int(cfg["general"]["http_port"]), print=None)


if __name__ == "__main__":
    main()
