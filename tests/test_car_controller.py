"""Auto-Betrieb in soundpi-core: Klasse Car und die Routen, mit einem Stand-in für das Soundpi-Objekt."""

import asyncio
import json
import time
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.car import api as car_api
from soundpi.car import controller
from soundpi.car.api import car_routes
from soundpi.car.controller import Car
from soundpi.player import Player
from soundpi.sources import DemoSource, Source


class FakeMixer:
    def __init__(self):
        self.volume = 30
        self.muted = False

    async def set_volume(self, value):
        self.volume = max(0, min(100, int(value)))
        self.muted = False
        return self.volume

    async def change(self, delta):
        return await self.set_volume(self.volume + delta)

    async def set_muted(self, muted):
        self.muted = bool(muted)


class FakeKids:
    enabled = False
    voice = True

    def listening_allowed(self):
        return not self.enabled or self.voice


class FakeApp:
    """Nur das, was Car laut Spezifikation vom Soundpi-Objekt benutzen darf."""

    def __init__(self, tmp_path, demo=True, sources=None, **car_cfg):
        self.cfg = config.defaults("car")
        self.cfg["general"]["data_dir"] = str(tmp_path)
        self.cfg["car"].update(car_cfg)
        self.data_dir = Path(tmp_path)
        self.demo = demo
        self.changes = 0
        self.busy = 0
        self.ptt = 0
        self.mixer = FakeMixer()
        self.kids = FakeKids()
        self.last_station = None
        self.player = Player(sources or [DemoSource()], self.cfg["radio"], self.changed)
        self.car = None

    def changed(self):
        self.changes += 1

    def mark_busy(self):
        self.busy += 1

    async def set_volume(self, value):
        await self.mixer.set_volume(value)

    def voice_ptt(self):
        self.ptt += 1


class StubSource(Source):
    """Quelle, die nur mitschreibt, was von ihr verlangt wird."""

    def __init__(self, sid, caps=("play", "pause", "next", "prev", "stop"), connected=True,
                 status="stop", kind=None):
        super().__init__()
        self.id = sid
        self.caps = frozenset(caps)
        self.connected = connected
        self.status = status
        self.extra = {"kind": kind} if kind else {}
        self.calls = []

    async def play(self):
        self.calls.append("play")
        self.update(status="play")

    async def pause(self):
        self.calls.append("pause")
        self.update(status="pause")

    async def disconnect(self):
        self.calls.append("disconnect")
        self.update(status="stop")

    async def play_station(self, station):
        self.calls.append(("station", station["name"]))
        self.update(status="play", extra={"kind": "radio", "station": station["name"]})

    async def play_library(self, **kw):
        self.calls.append(("library", kw.get("playlist")))
        self.update(status="play", extra={"kind": "library"})
        return True

    async def play_uri(self, uri, shuffle=None):
        self.calls.append(("uri", uri))
        self.update(status="play", extra={"kind": "streaming"})


@pytest.fixture
def env(tmp_path):
    """Demo-Modus mit HTTP-Routen: (client, loop, app, car)."""
    made = []

    def make(**kw):
        fake = FakeApp(tmp_path, **kw)
        car = fake.car = Car(fake)
        app = web.Application()
        app[SOUNDPI] = fake

        async def startup(_):
            await fake.player.start()
            await car.start()

        async def cleanup(_):
            await car.stop()
        app.add_routes(car_routes)
        app.on_startup.append(startup)
        app.on_cleanup.append(cleanup)
        loop = asyncio.new_event_loop()
        client = TestClient(TestServer(app), loop=loop)
        loop.run_until_complete(client.start_server())
        made.append((client, loop))
        return client, loop, fake, fake.car
    yield make
    for client, loop in made:
        loop.run_until_complete(client.close())
        loop.close()


async def event(c, **data):
    r = await c.post("/api/car/event", json=data)
    assert r.status == 200
    body = await r.json()
    assert body["ok"] is True and set(body["outputs"]) == {"amp", "extend"}
    return body["outputs"]


async def state(c):
    return (await (await c.get("/api/car")).json())["state"]


def test_demo_snapshot_and_config(env):
    c, loop, app, car = env()

    async def go():
        data = await (await c.get("/api/car")).json()
        assert data["state"] == {
            "daemon": True, "manual": False, "active": True, "ignition": True, "driving": True,
            "locked": True, "night": car.night(),
            "theme": "auto", "shutdown_in": None, "speed_kmh": None, "amp": True, "favorites": []}
        assert data["state"] == car.snapshot() and car.driving is True and car.amp_wanted() is True
        cfg = data["config"]
        assert cfg["driving_lock"] is True and cfg["shutdown_extend"] == 600 and cfg["max_favorites"] == 6
        assert cfg["actions"]["vol_up"] == "volume_up" and cfg["ignition"] is True and cfg["light"] is False
        # keine Interna
        assert not [k for k in cfg if k.endswith("_pin") or k in ("gpio_chip", "steering_pins")]
        assert "cols" not in json.dumps(cfg)
        assert await (await c.get("/api/car/outputs")).json() == {
            "amp": True, "extend": 0, "shutdown_delay": 30}
    loop.run_until_complete(go())


def test_without_car_everything_is_404(env):
    c, loop, app, car = env()
    app.car = None

    async def go():
        for path in ("/car", "/api/car", "/api/car/outputs"):
            assert (await c.get(path)).status == 404
        for path in ("event", "unlock", "lock", "theme", "extend", "favorites", "favorites/play", "source"):
            assert (await c.post(f"/api/car/{path}", json={})).status == 404
    loop.run_until_complete(go())


def test_car_page(env, tmp_path, monkeypatch):
    c, loop, app, car = env()
    ui = tmp_path / "ui"
    ui.mkdir()
    monkeypatch.setattr(car_api, "UI_DIR", ui)

    async def go():
        assert (await c.get("/car")).status == 404            # Seite gibt es noch nicht
        (ui / "car.html").write_text("<html>Fahr-Ansicht</html>")
        r = await c.get("/car")
        assert r.status == 200 and "Fahr-Ansicht" in await r.text()
    loop.run_until_complete(go())


def test_daemon_endpoints_only_from_localhost(env):
    c, loop, app, car = env()

    async def go():
        # dieselbe Maschine, aber eine andere Absenderadresse als 127.0.0.1
        try:
            conn = aiohttp.TCPConnector(local_addr=("127.0.0.2", 0))
            async with aiohttp.ClientSession(connector=conn) as other:
                r = await other.get(c.make_url("/api/car/outputs"))
                assert r.status == 403
                r = await other.post(c.make_url("/api/car/event"), json={"type": "ignition", "on": False})
                assert r.status == 403
                assert (await other.get(c.make_url("/api/car"))).status == 200   # Lesen bleibt erlaubt
        except OSError:
            pytest.skip("127.0.0.2 hier nicht nutzbar")
        assert car.ignition is True
    loop.run_until_complete(go())


def test_events_ignition_shutdown_and_daemon_alive(env):
    c, loop, app, car = env(demo=False)
    now = [1000.0]
    car.clock = lambda: now[0]

    async def go():
        st = await state(c)
        assert st["daemon"] is False and st["ignition"] is True and st["driving"] is True
        await event(c, type="hello", backend="fake", pins={"ignition": 27})
        assert car.daemon_info == {"backend": "fake", "pins": {"ignition": 27}}
        assert (await state(c))["daemon"] is True
        await event(c, type="ignition", on=False)
        st = await state(c)
        assert st["ignition"] is False and st["driving"] is False and st["shutdown_in"] is None
        await event(c, type="shutdown", **{"in": 30})
        assert (await state(c))["shutdown_in"] == 30
        now[0] += 7.5                                         # zählt lokal weiter
        assert (await state(c))["shutdown_in"] == 23
        now[0] += 60
        assert (await state(c))["shutdown_in"] == 0
        await event(c, type="shutdown_cancel")
        await event(c, type="ignition", on=True)
        st = await state(c)
        assert st["shutdown_in"] is None and st["ignition"] is True and st["driving"] is True
        # Dienst schweigt länger als 10 s -> gilt als weg; eine Abfrage genügt als Lebenszeichen
        now[0] += 11
        assert (await state(c))["daemon"] is False
        await c.get("/api/car/outputs")
        assert (await state(c))["daemon"] is True
        # Unbekanntes und Kaputtes stört nicht
        await event(c, type="gibtsnicht")
        r = await c.post("/api/car/event", data=b"kein json")
        assert r.status == 200
        assert app.changes > 5
    loop.run_until_complete(go())


def test_driving_lock(env):
    c, loop, app, car = env(demo=False)
    now = [0.0]
    car.clock = lambda: now[0]

    async def go():
        assert (await c.post("/api/car/unlock", json={})).status == 400         # ohne Bestätigung
        assert (await c.post("/api/car/unlock", json={"confirm": "ja"})).status == 400
        assert car.driving is True
        r = await c.post("/api/car/unlock", json={"confirm": True})
        body = await r.json()
        assert body["ok"] and body["state"]["driving"] is False and body["state"]["locked"] is True
        r = await c.post("/api/car/lock")
        assert (await r.json())["state"]["driving"] is True
        # Entsperrung gilt höchstens 10 Minuten
        await c.post("/api/car/unlock", json={"confirm": True})
        now[0] += 599
        assert car.driving is False
        now[0] += 2
        assert car.driving is True
        # ... und endet mit Zündung aus/an
        await c.post("/api/car/unlock", json={"confirm": True})
        await event(c, type="ignition", on=False)
        assert car.driving is False                           # Zündung aus = Stand
        await event(c, type="ignition", on=True)
        assert car.driving is True                            # Fahrsperre wieder aktiv
        # erneutes "an" vom Dienst (z. B. nach dessen Neustart) hebt eine Entsperrung nicht auf
        await c.post("/api/car/unlock", json={"confirm": True})
        await event(c, type="ignition", on=True)
        assert car.driving is False
    loop.run_until_complete(go())


def test_driving_lock_switched_off(env):
    c, loop, app, car = env(driving_lock=False)

    async def go():
        st = await state(c)
        assert st["driving"] is False and st["locked"] is False
    loop.run_until_complete(go())


def test_unlock_only_when_standing_with_gps(env):
    c, loop, app, car = env()

    class Speed:
        kmh = 30.0

        async def stop(self):
            pass
    car.speed = Speed()

    async def go():
        r = await c.post("/api/car/unlock", json={"confirm": True})
        assert r.status == 409 and "Stand" in (await r.json())["error"]
        assert (await state(c))["speed_kmh"] == 30.0
        car.speed.kmh = 0.4
        assert (await c.post("/api/car/unlock", json={"confirm": True})).status == 200
        assert car.driving is False
        car._tick()
        assert car.driving is False
        car.speed.kmh = 25.0                                  # losgefahren
        car._tick()
        assert car.driving is True
    loop.run_until_complete(go())


def test_theme_day_night(env, tmp_path):
    c, loop, app, car = env(demo=False, light_pin=12, night_from="18:30", night_to="07:00")
    hour = [12, 0]
    car.localtime = lambda: time.struct_time((2026, 12, 4, hour[0], hour[1], 0, 4, 338, 0))

    async def go():
        # auto ohne Lichtsignal -> Uhrzeit
        assert car.night() is False
        for h, m, night in ((18, 29, False), (18, 30, True), (23, 59, True), (0, 0, True),
                            (6, 59, True), (7, 0, False)):
            hour[:] = [h, m]
            assert car.night() is night, (h, m)
        # Lichtsignal hat Vorrang, solange der Dienst lebt
        hour[:] = [12, 0]
        await event(c, type="light", on=True)
        assert (await state(c))["night"] is True
        await event(c, type="light", on=False)
        hour[:] = [23, 0]
        assert (await state(c))["night"] is False
        # fest einstellen
        r = await c.post("/api/car/theme", json={"theme": "night"})
        assert (await r.json())["state"]["theme"] == "night" and car.night() is True
        await c.post("/api/car/theme", json={"theme": "day"})
        assert car.night() is False
        assert json.loads((tmp_path / "car.json").read_text())["theme"] == "day"
        assert (await c.post("/api/car/theme", json={"theme": "bunt"})).status == 400
        assert (await c.post("/api/car/theme", json={})).status == 400
        assert car.theme == "day"
    loop.run_until_complete(go())
    # überlebt den Neustart
    again = Car(app)
    again.load()
    assert again.theme == "day"
    # Zeitfenster am selben Tag (ohne Mitternacht)
    again.theme = "auto"
    again.cfg["light_pin"] = -1
    again.cfg.update(night_from="01:00", night_to="05:00")
    again.localtime = lambda: time.struct_time((2026, 12, 4, 3, 0, 0, 4, 338, 0))
    assert again.night() is True
    again.cfg.update(night_from="kaputt", night_to=None)      # Unsinn -> 18:30 bis 07:00
    assert again.night() is True


def test_extend(env):
    c, loop, app, car = env(demo=False)
    now = [50.0]
    car.clock = lambda: now[0]

    async def go():
        await event(c, type="ignition", on=False)
        await event(c, type="shutdown", **{"in": 30})
        r = await c.post("/api/car/extend")
        body = await r.json()
        assert body["ok"] and body["extend"] == 600 and body["state"]["shutdown_in"] == 600
        out = await (await c.get("/api/car/outputs")).json()
        assert out["extend"] == 600
        assert (await (await c.get("/api/car/outputs")).json())["extend"] == 0    # nur einmal
        # auch die Antwort auf ein Ereignis liefert die Verlängerung aus
        await c.post("/api/car/extend")
        assert (await event(c, type="light", on=False))["extend"] == 600
        assert (await (await c.get("/api/car/outputs")).json())["extend"] == 0
        # holt der Dienst sie nicht ab, verfällt sie
        await c.post("/api/car/extend")
        now[0] += 11
        assert (await (await c.get("/api/car/outputs")).json())["extend"] == 0
        assert app.busy >= 3
    loop.run_until_complete(go())


FAVS = [{"kind": "radio", "label": "SWR3", "ref": "SWR3"},
        {"kind": "library", "label": "Sonntag", "ref": "Sonntagmorgen"},
        {"kind": "streaming", "label": "Mix", "ref": "demo://2"},
        {"kind": "radio", "label": "Gibt es nicht", "ref": "Radio Nirgendwo"}]


def test_favorites(env, tmp_path):
    c, loop, app, car = env()

    async def go():
        r = await c.post("/api/car/favorites", json={"favorites": FAVS})
        assert (await r.json()) == {"ok": True, "favorites": FAVS}
        assert (await state(c))["favorites"] == FAVS
        assert json.loads((tmp_path / "car.json").read_text())["favorites"] == FAVS
        # Prüfungen
        for bad in ([FAVS[0]] * 7, [{"kind": "video", "label": "x", "ref": "y"}],
                    [{"kind": "radio", "label": "x"}], [{"kind": "radio", "ref": "  "}], "kein", None):
            assert (await c.post("/api/car/favorites", json={"favorites": bad})).status == 400
        assert car.favorites == FAVS
        # ohne label gilt ref, zu lange Namen werden gekürzt
        r = await c.post("/api/car/favorites", json={"favorites": [
            {"kind": "radio", "ref": "SWR3"}, {"kind": "radio", "label": "x" * 80, "ref": "1LIVE"}]})
        favs = (await r.json())["favorites"]
        assert favs[0]["label"] == "SWR3" and len(favs[1]["label"]) == 40
        await c.post("/api/car/favorites", json={"favorites": FAVS})

        # Abspielen
        r = await c.post("/api/car/favorites/play", json={"index": 0})
        assert (await r.json()) == {"ok": True}
        snap = app.player.snapshot()
        assert snap["kind"] == "radio" and snap["station"] == "SWR3" and snap["status"] == "play"
        assert app.last_station["name"] == "SWR3"
        assert (await (await c.post("/api/car/favorites/play", json={"index": 1})).json())["ok"]
        assert app.player.snapshot()["kind"] == "library"
        assert (await (await c.post("/api/car/favorites/play", json={"index": 2})).json())["ok"]
        r = await c.post("/api/car/favorites/play", json={"index": 3})       # Sender unbekannt
        assert (await r.json()) == {"ok": False}
        assert (await c.post("/api/car/favorites/play", json={"index": 9})).status == 404
        assert (await c.post("/api/car/favorites/play", json={"index": -1})).status == 404
        assert (await c.post("/api/car/favorites/play", json={})).status == 400

        # weiterschalten: der nicht startbare vierte wird übersprungen
        assert car._fav_index == 2
        assert await car.step_favorite(1) and car._fav_index == 0
        assert await car.step_favorite(-1) and car._fav_index == 2
        assert await car.step_favorite(-1) and car._fav_index == 1
    loop.run_until_complete(go())
    again = Car(app)
    again.load()
    assert again.favorites == FAVS


def test_buttons(env):
    c, loop, app, car = env()

    async def press(name, kind="press"):
        await event(c, type="button", name=name, event=kind)
        await car.idle()

    async def go():
        step = app.cfg["audio"]["volume_step"]
        await press("vol_up")
        assert app.mixer.volume == 30 + step
        await press("vol_down")
        await press("vol_down")
        assert app.mixer.volume == 30 - step
        # Halten: "long" ohne eigene Aktion wirkt wie kurz, "repeat" wiederholt nur die Lautstärke
        await press("vol_up", "long")
        await press("vol_up", "repeat")
        await press("vol_up", "repeat")
        assert app.mixer.volume == 30 + 2 * step
        await press("mute")
        assert app.mixer.muted is True
        await press("mute")
        assert app.mixer.muted is False
        # Wiedergabe
        assert app.player.snapshot()["status"] == "play"
        await press("ok")
        assert app.player.snapshot()["status"] == "pause"
        await press("ok", "repeat")                           # wiederholt sich nicht
        assert app.player.snapshot()["status"] == "pause"
        await press("ok")
        assert app.player.snapshot()["status"] == "play"
        title = app.player.snapshot()["title"]
        await press("wheel_up")
        assert app.player.snapshot()["title"] != title
        await press("wheel_down")
        assert app.player.snapshot()["title"] == title
        await press("mute", "long")                           # mute_long = pause
        assert app.player.snapshot()["status"] == "pause" and app.mixer.muted is False
        # Sprache
        await press("ok", "long")
        assert app.ptt == 1
        app.kids.enabled, app.kids.voice = True, False        # Kindermodus ohne Sprache
        await press("ok", "long")
        assert app.ptt == 1
        app.kids.enabled = False
        # Quelle und Favoriten
        await press("source_right")
        assert app.player.snapshot()["kind"] == "radio"
        await press("source_right")
        assert app.player.snapshot()["kind"] == "library"
        await press("source_left")
        assert app.player.snapshot()["kind"] == "radio"
        car.set_favorites(FAVS[:2])
        await press("source_right", "long")                   # next_favorite
        assert app.player.snapshot()["station"] == "SWR3" and car._fav_index == 0
        await press("source_left", "long")                    # prev_favorite
        assert car._fav_index == 1 and app.player.snapshot()["kind"] == "library"
        # Unbekannte Taste / unbekannte Aktion / "none": nichts passiert, kein Absturz
        before = (app.mixer.volume, app.player.snapshot()["status"])
        app.cfg["car"]["actions"].update(mute="gibtsnicht", ok="none")
        for name in ("nirgends", "mute", "ok", ""):
            await press(name)
        assert (app.mixer.volume, app.player.snapshot()["status"]) == before
        assert app.busy >= 20                                 # jede Taste zählt als Benutzung
    loop.run_until_complete(go())


def test_buttons_keep_their_order(env):
    c, loop, app, car = env()

    async def go():
        # viele Tasten schnell hintereinander, ohne auf die Aktionen zu warten
        for name in ("vol_up", "vol_up", "vol_down", "vol_up", "mute"):
            await event(c, type="button", name=name, event="press")
        await car.idle()
        assert app.mixer.volume == 30 + 2 * app.cfg["audio"]["volume_step"] and app.mixer.muted
    loop.run_until_complete(go())


def test_poweroff_event_pauses_mutes_and_saves(env, tmp_path):
    c, loop, app, car = env()

    async def go():
        await c.post("/api/car/favorites/play", json={"index": 0})   # (keine Favoriten -> 404, egal)
        car.set_favorites(FAVS[:1])
        await c.post("/api/car/favorites/play", json={"index": 0})
        assert app.player.snapshot()["status"] == "play"
        await event(c, type="ignition", on=False)
        await event(c, type="shutdown", **{"in": 1})
        assert (await state(c))["amp"] is True                # im Nachlauf spielt es weiter
        out = await event(c, type="poweroff")
        assert out["amp"] is False
        assert app.player.snapshot()["status"] == "pause" and app.mixer.muted is True
        saved = json.loads((tmp_path / "car.json").read_text())
        assert saved["last"] == {"kind": "radio", "ref": "SWR3", "playing": True}
        assert (await (await c.get("/api/car/outputs")).json())["amp"] is False
        car._tick()                                           # schreibt jetzt nichts mehr um
        assert json.loads((tmp_path / "car.json").read_text())["last"]["playing"] is True
        # Herunterfahren fand nicht statt, Zündung wieder an -> normaler Betrieb
        await event(c, type="ignition", on=True)
        await car.idle()
        assert app.mixer.muted is False and car.amp_wanted() is True
    loop.run_until_complete(go())


def test_amp_wanted_follows_dsp(env):
    c, loop, app, car = env()

    class Dsp:
        available = False
    app.dsp = Dsp()
    assert app.cfg["dsp"]["enabled"] is True                  # Auto-Profil
    assert car.amp_wanted() is False                          # CamillaDSP noch nicht da
    app.dsp.available = True
    assert car.amp_wanted() is True

    class Dsp2:
        def snapshot(self):
            return {"available": False, "state": "offline"}
    app.dsp = Dsp2()
    assert car.amp_wanted() is False
    app.dsp = None
    assert car.amp_wanted() is True
    fresh = Car(app)
    assert fresh.amp_wanted() is False                        # vor start(): Ton noch nicht bereit


def test_start_limits_volume(tmp_path):
    app = FakeApp(tmp_path, start_volume_max=40)
    app.mixer.volume = 85
    car = Car(app)
    loop = asyncio.new_event_loop()

    async def go():
        await car.start()
        assert app.mixer.volume == 40
        await car.stop()
        app.mixer.volume = 20                                 # leiser bleibt leiser
        car2 = Car(app)
        await car2.start()
        assert app.mixer.volume == 20
        await car2.stop()
    loop.run_until_complete(go())
    loop.close()


def real_sources(**status):
    mpd = StubSource("mpd", status=status.get("mpd", "stop"), kind=status.get("mpd_kind"))
    ma = StubSource("ma", status=status.get("ma", "stop"), kind="streaming")
    bt = StubSource("bluetooth", status=status.get("bluetooth", "stop"), kind="bluetooth")
    spotify = StubSource("spotify", caps=("stop", "disconnect"), status=status.get("spotify", "stop"))
    return [mpd, ma, bt, spotify]


def test_source_switching_skips_what_cannot_start_locally(tmp_path):
    sources = real_sources(ma="pause")
    mpd, ma, bt, spotify = sources
    app = FakeApp(tmp_path, demo=False, sources=sources)
    app.streaming = ma
    car = Car(app)
    loop = asyncio.new_event_loop()

    async def step(direction):
        key = await car.step_source(direction)
        await asyncio.sleep(0.01)       # der Player pausiert die anderen Quellen im Hintergrund
        return key

    async def go():
        await app.player.start()
        # nichts läuft: vorwärts beginnt beim Radio (erster Sender), Bluetooth/Spotify fehlen
        assert await step(1) == "radio"
        assert mpd.calls[-1] == ("station", app.cfg["radio"][0]["name"])
        assert await step(1) == "library"
        assert mpd.calls[-1] == ("library", None)
        assert await step(1) == "streaming"                   # Music Assistant war pausiert
        assert ma.calls == ["play"] and mpd.status == "pause"
        assert await step(1) == "radio"                       # Bluetooth (kein Handy) übersprungen
        assert await step(-1) == "streaming"
        assert await step(-1) == "library"
        # Handy verbunden und pausiert -> Bluetooth gehört dazu
        bt.update(status="pause")
        await mpd.pause()
        ma.update(status="pause")
        app.player.active = ma
        assert await step(1) == "bluetooth" and bt.calls == ["play"]
        assert await step(1) == "radio"
        # Spotify Connect spielt gerade (vom Handy gestartet): von dort aus weiter zum Radio
        spotify.update(status="play")
        app.player.active = spotify
        mpd.update(status="stop")
        assert await step(1) == "radio" and spotify.calls == ["disconnect"]
        # Bibliothek nicht erreichbar -> es bleibt nur Streaming
        mpd.connected = False
        ma.update(status="pause")
        app.player.active = None
        assert await car.step_source(1) == "streaming"
        ma.connected = False
        bt.update(status="stop")                              # Handy weg
        app.player.active = None
        assert await car.step_source(1) is None
    loop.run_until_complete(go())
    loop.close()


def test_source_route(env):
    c, loop, app, car = env()

    async def go():
        r = await c.post("/api/car/source", json={"dir": 1})
        assert (await r.json()) == {"ok": True, "source": "radio"}
        r = await c.post("/api/car/source", json={"dir": -1})
        assert (await r.json()) == {"ok": True, "source": "library"}
        assert (await c.post("/api/car/source", json={"dir": "links"})).status == 400
    loop.run_until_complete(go())


def run_resume(tmp_path, last, sources, **cfg):
    """Car mit gespeicherter letzter Quelle starten und den Fortsetz-Versuch schnell durchlaufen."""
    (tmp_path / "car.json").write_text(json.dumps({"favorites": [], "theme": "auto", "last": last}))
    app = FakeApp(tmp_path, demo=False, sources=sources, **cfg)
    app.streaming = next((s for s in sources if s.id == "ma"), None)
    car = Car(app)
    loop = asyncio.new_event_loop()
    orig_sleep = asyncio.sleep

    async def fast_sleep(_t, *a, **k):
        await orig_sleep(0)

    async def go():
        await app.player.start()
        controller.asyncio.sleep = fast_sleep
        try:
            await car.start()
            if car._resume_task:
                await car._resume_task
        finally:
            controller.asyncio.sleep = orig_sleep
        await car.stop()
    loop.run_until_complete(go())
    loop.close()
    return app, car


def test_resume_radio(tmp_path):
    sources = real_sources()
    app, car = run_resume(tmp_path, {"kind": "radio", "ref": "SWR3", "playing": True}, sources)
    assert sources[0].calls == [("station", "SWR3")]
    assert app.last_station["name"] == "SWR3"


def test_resume_library_continues_restored_queue(tmp_path):
    sources = real_sources(mpd="pause", mpd_kind="library")   # MPD kam pausiert mit Warteschlange hoch
    run_resume(tmp_path, {"kind": "library", "ref": "", "playing": True}, sources)
    assert sources[0].calls == ["play"]
    # leere Warteschlange -> gemerkte Playlist laden
    sources = real_sources()
    run_resume(tmp_path, {"kind": "library", "ref": "Sonntagmorgen", "playing": True}, sources)
    assert sources[0].calls == [("library", "Sonntagmorgen")]


def test_resume_streaming(tmp_path):
    sources = real_sources(ma="pause")
    run_resume(tmp_path, {"kind": "streaming", "ref": "", "playing": True}, sources)
    assert sources[1].calls == ["play"]
    sources = real_sources()
    run_resume(tmp_path, {"kind": "streaming", "ref": "spotify://playlist/1", "playing": True}, sources)
    assert sources[1].calls == [("uri", "spotify://playlist/1")]


def test_resume_does_nothing_when_it_should_not(tmp_path):
    for last, cfg in (
        ({"kind": "bluetooth", "ref": "", "playing": True}, {}),      # nur das Handy kann starten
        ({"kind": "spotify", "ref": "", "playing": True}, {}),
        ({"kind": "radio", "ref": "SWR3", "playing": False}, {}),     # war beim Ausschalten pausiert
        ({"kind": "radio", "ref": "SWR3", "playing": True}, {"resume": False}),
        ({"kind": "radio", "ref": "Radio Nirgendwo", "playing": True}, {}),
        (None, {}),
    ):
        sources = real_sources()
        app, car = run_resume(tmp_path, last, sources, **cfg)
        assert [s.calls for s in sources] == [[], [], [], []], last
    # es läuft schon etwas (z. B. das Handy war schneller) -> nicht dazwischenfunken
    sources = real_sources(bluetooth="play")
    run_resume(tmp_path, {"kind": "radio", "ref": "SWR3", "playing": True}, sources)
    assert sources[0].calls == []


def test_resume_retries_until_network_is_there(tmp_path):
    sources = real_sources()
    mpd = sources[0]
    attempts = []

    async def flaky(station):
        attempts.append(station["name"])
        if len(attempts) < 3:
            raise ConnectionError("kein Netz")
        mpd.update(status="play", extra={"kind": "radio", "station": station["name"]})
    mpd.play_station = flaky
    run_resume(tmp_path, {"kind": "radio", "ref": "SWR3", "playing": True}, sources)
    assert attempts == ["SWR3"] * 3


def test_tracking_remembers_last_source(env, tmp_path):
    c, loop, app, car = env()

    def saved():
        return json.loads((tmp_path / "car.json").read_text())["last"]

    async def go():
        car._tick()
        assert saved() == {"kind": "library", "ref": "", "playing": True}
        car.set_favorites(FAVS[:2])
        await c.post("/api/car/favorites/play", json={"index": 0})
        car._tick()
        assert saved() == {"kind": "radio", "ref": "SWR3", "playing": True}
        await app.player.command("pause")
        car._tick()
        assert saved()["playing"] is False
        await c.post("/api/car/favorites/play", json={"index": 1})
        car._tick()
        assert saved() == {"kind": "library", "ref": "Sonntagmorgen", "playing": True}
        mtime = (tmp_path / "car.json").stat().st_mtime_ns
        car._tick()                                           # unverändert -> kein Schreibzugriff
        assert (tmp_path / "car.json").stat().st_mtime_ns == mtime
    loop.run_until_complete(go())


def test_broken_state_file_is_ignored(tmp_path):
    (tmp_path / "car.json").write_text('{"favorites": [{"kind": "video"}], "theme": 7, "last": "x"')
    car = Car(FakeApp(tmp_path))
    car.load()
    assert car.favorites == [] and car.theme == "auto" and car.last is None
    (tmp_path / "car.json").write_text('{"favorites": [{"kind": "video"}], "theme": "night"}')
    car.load()
    assert car.favorites == [] and car.theme == "night"


# -- Grenzfälle (Prüfer) -----------------------------------------------------------------------

def test_buttons_queued_behind_a_hanging_action_are_dropped(env):
    """Hängt eine Aktion (Senderwechsel ohne Netz), dürfen die inzwischen gedrückten Tasten nicht
    nachgeholt werden – sonst spränge die Lautstärke nachträglich um viele Stufen."""
    c, loop, app, car = env()
    step = app.cfg["audio"]["volume_step"]

    async def go():
        now = [1000.0]
        car.clock = lambda: now[0]
        release = asyncio.Event()

        async def hanging(direction):
            await release.wait()
            return None

        car.step_source = hanging
        await event(c, type="button", name="source_right", event="press")      # hängt
        await asyncio.sleep(0)
        await event(c, type="button", name="vol_up", event="long")
        for _ in range(20):                                                    # Taste gehalten
            await event(c, type="button", name="vol_up", event="repeat")
        assert app.mixer.volume == 30                                          # alles wartet
        now[0] += controller.BUTTON_MAX_WAIT + 0.5
        release.set()
        await car.idle()
        assert app.mixer.volume == 30                                          # nichts nachgeholt
        # danach gehen die Tasten wieder ganz normal
        await event(c, type="button", name="vol_up", event="press")
        await car.idle()
        assert app.mixer.volume == 30 + step
        # kurze Wartezeit (unter der Grenze) verwirft nichts
        release.clear()
        await event(c, type="button", name="source_right", event="press")
        await asyncio.sleep(0)
        await event(c, type="button", name="vol_down", event="press")
        now[0] += 0.5
        release.set()
        await car.idle()
        assert app.mixer.volume == 30
    loop.run_until_complete(go())


def test_ignition_back_after_poweroff_event_restores_sound(env):
    """Der Dienst hat "poweroff" gemeldet, das Ausschalten aber abgebrochen (Schlüssel wieder
    gedreht): Verstärker-Freigabe und Stummschaltung müssen zurückkommen."""
    c, loop, app, car = env()

    async def go():
        await event(c, type="ignition", on=False)
        await event(c, type="shutdown", **{"in": 30})
        out = await event(c, type="poweroff")
        assert out["amp"] is False and app.mixer.muted
        assert (await (await c.get("/api/car/outputs")).json())["amp"] is False
        out = await event(c, type="ignition", on=True)
        await car.idle()
        assert out["amp"] is True and not app.mixer.muted
        st = await state(c)
        assert st["ignition"] is True and st["shutdown_in"] is None and st["driving"] is True
    loop.run_until_complete(go())


def test_user_mute_survives_an_aborted_poweroff(env):
    c, loop, app, car = env()

    async def go():
        await app.mixer.set_muted(True)                    # der Fahrer hatte selbst stummgeschaltet
        await event(c, type="ignition", on=False)
        await event(c, type="poweroff")
        await event(c, type="ignition", on=True)
        await car.idle()
        assert app.mixer.muted                             # bleibt so, wie er es wollte
    loop.run_until_complete(go())


def test_unlock_ends_with_ignition_cycle_and_needs_real_confirm(env):
    c, loop, app, car = env()

    async def go():
        for body in ({}, {"confirm": "true"}, {"confirm": 1}, {"confirm": False}, [True]):
            r = await c.post("/api/car/unlock", json=body)
            assert r.status == 400, body
            assert (await state(c))["driving"] is True
        r = await c.post("/api/car/unlock", data=b"kein json")
        assert r.status == 400
        assert (await c.post("/api/car/unlock", json={"confirm": True})).status == 200
        assert (await state(c))["driving"] is False
        # dieselbe Meldung noch einmal (Dienst meldet sich nach Core-Neustart neu): bleibt entsperrt
        await event(c, type="ignition", on=True)
        assert (await state(c))["driving"] is False
        await event(c, type="ignition", on=False)
        await event(c, type="ignition", on=True)
        assert (await state(c))["driving"] is True         # nach aus/an wieder gesperrt
    loop.run_until_complete(go())


def test_event_endpoint_tolerates_garbage(env):
    c, loop, app, car = env()

    async def go():
        for payload in (b"", b"[]", b"null", b'{"type": 5}', b'{"type": "button"}',
                        b'{"type": "shutdown", "in": "bald"}', b'{"type": "ignition"}',
                        b'{"type": "button", "name": "vol_up", "event": "gibtsnicht"}'):
            r = await c.post("/api/car/event", data=payload)
            assert r.status == 200, payload
            assert (await r.json())["ok"] is True
        await car.idle()
        assert app.mixer.volume == 30
        # Zahlen jenseits von float: kein 500er, und der Zustand bleibt abfragbar
        for value in (b"1e999", b"-1e999", b"NaN"):
            r = await c.post("/api/car/event", data=b'{"type": "shutdown", "in": ' + value + b"}")
            assert r.status == 200
            state = (await (await c.get("/api/car")).json())["state"]
            assert state["shutdown_in"] is not None and state["shutdown_in"] <= 7 * 86400
        for path, key in (("/api/car/favorites/play", "index"), ("/api/car/source", "dir")):
            r = await c.post(path, data=b'{"%s": 1e999}' % key.encode())
            assert r.status == 400, path
    loop.run_until_complete(go())


def test_manual_mode_case_profile(env, tmp_path):
    """Koffer: Fahr-Ansicht nur, wenn am Display eingeschaltet; die Wahl bleibt gespeichert."""
    c, loop, app, car = env(manual=True)

    async def go():
        st = await state(c)
        assert st["manual"] is True and st["active"] is False and st["driving"] is False
        assert (await (await c.get("/api/car")).json())["config"]["manual"] is True
        assert (await c.post("/api/car/mode", json={"active": "ja"})).status == 400
        r = await c.post("/api/car/mode", json={"active": True})
        body = await r.json()
        assert body["ok"] and body["state"]["active"] is True and body["state"]["driving"] is True
        await c.post("/api/car/unlock", json={"confirm": True})
        assert car.driving is False
        r = await c.post("/api/car/mode", json={"active": False})
        assert (await r.json())["state"]["driving"] is False
        assert car.unlocked is False                       # Entsperrung mit ausgeschaltet
    loop.run_until_complete(go())
    saved = json.loads((tmp_path / "car.json").read_text())
    assert saved["active"] is False
    # neu laden: gespeicherte Wahl gilt
    car2 = Car(app)
    car._active = True
    car.save()
    car2.load()
    assert car2.active is True


def test_mode_fixed_in_car_profile(env):
    c, loop, app, car = env()

    async def go():
        assert car.active is True and (await state(c))["manual"] is False
        assert (await c.post("/api/car/mode", json={"active": False})).status == 400
        assert car.active is True
    loop.run_until_complete(go())
