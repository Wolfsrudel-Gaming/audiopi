"""Multiroom: soundpi/multiroom.py gegen einen nachgebauten Snapserver (JSON-RPC über HTTP)."""

import asyncio
import copy
import functools
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from soundpi.appkeys import SOUNDPI
from soundpi.multiroom import Multiroom, kind_of, multiroom_routes, parse_status, rpc_url_for

STATUS = {"server": {
    "groups": [
        {"id": "g1", "muted": False, "stream_id": "Soundpi", "clients": [
            {"id": "soundpi-wohnzimmer", "connected": True,
             "config": {"name": "", "latency": 0, "volume": {"percent": 100, "muted": False}},
             "host": {"name": "wohnzimmer", "os": "Debian GNU/Linux 13 (trixie)", "arch": "aarch64"}},
        ]},
        {"id": "g2", "muted": False, "stream_id": "Soundpi", "clients": [
            {"id": "aa:bb:cc:dd:ee:ff", "connected": True,
             "config": {"name": "Küche", "latency": 20, "volume": {"percent": 60, "muted": False}},
             "host": {"name": "esp32-kueche", "os": "esp32", "arch": "xtensa"}},
            {"id": "alt", "connected": False,
             "config": {"name": "Werkstatt", "latency": 0, "volume": {"percent": 45, "muted": True}},
             "host": {"name": "werkstatt", "os": "Raspbian", "arch": "armv7l"}},
        ]},
    ],
    "streams": [{"id": "Soundpi", "status": "playing"}],
}}


class FakeSnapserver:
    def __init__(self):
        self.status = copy.deepcopy(STATUS)
        self.calls: list[tuple[str, dict | None]] = []
        self.fail = False

    def _client(self, cid):
        for group in self.status["server"]["groups"]:
            for client in group["clients"]:
                if client["id"] == cid:
                    return group, client
        return None, None

    async def handle(self, request):
        body = await request.json()
        method, params = body["method"], body.get("params")
        self.calls.append((method, params))
        if self.fail:
            return web.Response(status=500, text="kaputt")
        result: dict = {}
        if method == "Server.GetStatus":
            result = self.status
        elif method == "Client.SetVolume":
            _, client = self._client(params["id"])
            client["config"]["volume"] = params["volume"]
        elif method == "Client.SetName":
            _, client = self._client(params["id"])
            client["config"]["name"] = params["name"]
        elif method == "Client.SetLatency":
            _, client = self._client(params["id"])
            client["config"]["latency"] = params["latency"]
        elif method == "Server.DeleteClient":
            group, client = self._client(params["id"])
            if client is None:
                return web.json_response({"id": body["id"], "jsonrpc": "2.0",
                                          "error": {"code": -32603, "message": "Client not found"}})
            group["clients"].remove(client)
        return web.json_response({"id": body["id"], "jsonrpc": "2.0", "result": result})


class App:
    def __init__(self, cfg, demo=False):
        self.cfg = cfg
        self.demo = demo
        self.changes = 0

    def changed(self):
        self.changes += 1


def sync(fn):
    """Async-Test ohne Zusatzpaket laufen lassen (wie die übrigen Tests: asyncio.run)."""
    @functools.wraps(fn)
    def wrapper():
        asyncio.run(fn())
    return wrapper


@asynccontextmanager
async def snapserver():
    fake = FakeSnapserver()
    app = web.Application()
    app.router.add_post("/jsonrpc", fake.handle)
    server = TestServer(app)
    await server.start_server()
    fake.url = str(server.make_url("/jsonrpc"))
    try:
        yield fake
    finally:
        await server.close()


async def make(snap, **extra):
    app = App({"multiroom": {"role": "server", "rpc_url": snap.url, "client_id": "soundpi-wohnzimmer", **extra}})
    mr = Multiroom(app)
    mr._poll_loop = _never      # Tests rufen refresh() selbst auf
    await mr.start()
    return app, mr


async def _never():
    return None


def test_rpc_url():
    assert rpc_url_for({"role": "off"}) == ""
    assert rpc_url_for({"role": "server"}) == "http://127.0.0.1:1780/jsonrpc"
    assert rpc_url_for({"role": "client", "server": "soundpi.local"}) == "http://soundpi.local:1780/jsonrpc"
    assert rpc_url_for({"role": "client", "server": "fd00::1"}) == "http://[fd00::1]:1780/jsonrpc"
    assert rpc_url_for({"role": "client", "server": ""}) == ""


def test_kind_of():
    assert kind_of({"os": "esp32", "arch": "xtensa"}) == "ESP32"
    assert kind_of({"os": "Debian GNU/Linux 13", "arch": "aarch64"}) == "Raspberry Pi"
    assert kind_of({"os": "Windows"}) == "Gerät"


def test_parse_status_orders_and_flags():
    rooms, stream = parse_status(STATUS, ("soundpi-wohnzimmer",))
    assert stream == "playing"
    assert [r["name"] for r in rooms] == ["wohnzimmer", "Küche", "Werkstatt"]
    assert rooms[0]["self"] and not rooms[1]["self"]
    assert rooms[1]["kind"] == "ESP32" and rooms[1]["latency_ms"] == 20
    assert rooms[2]["muted"] and not rooms[2]["connected"]


def test_group_mute_counts():
    status = copy.deepcopy(STATUS)
    status["server"]["groups"][0]["muted"] = True
    rooms, _ = parse_status(status, ())
    assert next(r for r in rooms if r["id"] == "soundpi-wohnzimmer")["muted"]


@sync
async def test_off_has_no_snapshot():
    mr = Multiroom(App({"multiroom": {"role": "off"}}))
    await mr.start()
    assert mr.snapshot() is None and not mr.enabled
    await mr.stop()


@sync
async def test_unknown_role_is_off():
    assert Multiroom(App({"multiroom": {"role": "quatsch"}})).role == "off"


@sync
async def test_refresh_and_change():
    async with snapserver() as snap:
        app, mr = await make(snap)
        await mr.refresh()
        assert mr.online and app.changes == 1
        shot = mr.snapshot()
        assert shot["role"] == "server" and shot["stream"] == "playing" and len(shot["rooms"]) == 3
        await mr.refresh()                      # nichts Neues -> keine Meldung
        assert app.changes == 1
        await mr.stop()


@sync
async def test_set_room():
    async with snapserver() as snap:
        app, mr = await make(snap)
        await mr.refresh()
        room = await mr.set_room("aa:bb:cc:dd:ee:ff", volume=35.4, muted=True)
        assert room["volume"] == 35 and room["muted"]
        assert ("Client.SetVolume", {"id": "aa:bb:cc:dd:ee:ff", "volume": {"percent": 35, "muted": True}}) in snap.calls
        await mr.set_room("aa:bb:cc:dd:ee:ff", name="  Neue   Küche  ", latency_ms=5000)
        await mr.refresh()
        room = next(r for r in mr.rooms if r["id"] == "aa:bb:cc:dd:ee:ff")
        assert room["name"] == "Neue Küche" and room["latency_ms"] == 2000
        with pytest.raises(Exception, match="gibt es nicht"):
            await mr.set_room("fehlt", volume=10)
        with pytest.raises(Exception, match="Lautstärke"):
            await mr.set_room("alt", volume="laut")
        await mr.stop()


@sync
async def test_forget_only_disconnected():
    async with snapserver() as snap:
        app, mr = await make(snap)
        await mr.refresh()
        with pytest.raises(Exception, match="verbunden"):
            await mr.forget("aa:bb:cc:dd:ee:ff")
        await mr.forget("alt")
        assert [r["id"] for r in mr.rooms] == ["soundpi-wohnzimmer", "aa:bb:cc:dd:ee:ff"]
        assert snap.calls[-1] == ("Server.DeleteClient", {"id": "alt"})
        await mr.stop()


@sync
async def test_server_down_goes_offline():
    async with snapserver() as snap:
        app, mr = await make(snap)
        await mr.refresh()
        snap.fail = True
        await mr.refresh()
        assert not mr.online and app.changes == 2
        assert len(mr.rooms) == 3              # letzte bekannte Räume bleiben stehen
        snap.fail = False
        await mr.refresh()
        assert mr.online
        await mr.stop()


@sync
async def test_demo_rooms():
    app = App({"multiroom": {"role": "server"}}, demo=True)
    mr = Multiroom(app)
    await mr.start()
    assert mr.online and len(mr.snapshot()["rooms"]) == 3
    room = await mr.set_room("esp32-kueche", volume=20)
    assert room["volume"] == 20
    await mr.stop()


@sync
async def test_http_api():
    async with snapserver() as snap:
        app, mr = await make(snap)
        await mr.refresh()
        web_app = web.Application()
        web_app[SOUNDPI] = SimpleNamespace(multiroom=mr)
        web_app.add_routes(multiroom_routes)
        async with TestClient(TestServer(web_app)) as client:
            data = await (await client.get("/api/multiroom")).json()
            assert data["online"] and len(data["rooms"]) == 3
            resp = await client.post("/api/multiroom/room", json={"id": "alt", "volume": 12})
            assert (await resp.json())["room"]["volume"] == 12
            resp = await client.post("/api/multiroom/room", json={"id": "nix", "volume": 12})
            assert resp.status == 400 and "gibt es nicht" in (await resp.json())["message"]
            resp = await client.post("/api/multiroom/room", json={})
            assert resp.status == 400
            resp = await client.post("/api/multiroom/forget", json={"id": "alt"})
            assert (await resp.json())["ok"]
        await mr.stop()


@sync
async def test_http_api_off():
    mr = Multiroom(App({"multiroom": {"role": "off"}}))
    web_app = web.Application()
    web_app[SOUNDPI] = SimpleNamespace(multiroom=mr)
    web_app.add_routes(multiroom_routes)
    async with TestClient(TestServer(web_app)) as client:
        assert (await (await client.get("/api/multiroom")).json())["role"] == "off"
        assert (await client.post("/api/multiroom/room", json={"id": "x"})).status == 404


# --- Vorlagen: ALSA-Varianten, Snapserver, Profile -------------------------------------------

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent


def _pcms(text):
    return set(__import__("re").findall(r"(?m)^pcm\.(!?\w+) \{", text))


@pytest.mark.parametrize("name,send,room_slave", [
    # ohne DSP spielt der Raum-Mischer auf pcm.soundpi_sink (Include-Datei: HAT oder Bluetooth-Ausgang)
    ("asound-multiroom.conf", "hw:Loopback,0,0", "soundpi_sink"),
    ("asound-multiroom-dsp.conf", "hw:Loopback,0,1", "hw:Loopback,0,0"),
])
def test_asound_multiroom_variants(name, send, room_slave):
    text = (ROOT / "config" / name).read_text(encoding="utf-8")
    assert text.count("{") == text.count("}")
    assert {"music", "room", "voice", "mic", "soundpi_send", "soundpi_dmix", "soundpi_music_vol"} <= _pcms(text)
    body = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
    # Sendeweg: eigener dmix mit eigenem Schlüssel, 16 Bit wie der Snapserver
    send_block = body.split("pcm.soundpi_send {")[1].split("\n}\n")[0]
    assert f'pcm "{send}"' in send_block and "format S16_LE" in send_block and "ipc_key 4715" in send_block
    # "music" geht zum Server, "room" über den Ducking-Regler auf die Ausgabe dieses Raums
    assert 'slave.pcm "soundpi_send"' in body.split("pcm.music {")[1].split("\n}\n")[0]
    assert 'slave.pcm "soundpi_music_vol"' in body.split("pcm.room {")[1].split("\n}\n")[0]
    assert f'pcm "{room_slave}"' in body.split("pcm.soundpi_dmix {")[1].split("\n}\n")[0]
    if room_slave == "soundpi_sink":
        assert "</etc/soundpi/asound-sink.conf>" in body
    keys = __import__("re").findall(r"ipc_key (\d+)", body)
    assert len(keys) == len(set(keys))          # kein Schlüssel doppelt


def test_snapserver_template():
    text = (ROOT / "config" / "snapserver.conf").read_text(encoding="utf-8")
    assert "device=@DEVICE@" in text and "buffer = @BUFFER@" in text
    assert "sampleformat=48000:16:2" in text and "codec = flac" in text


def test_profiles():
    from soundpi import config
    case = config.defaults("case")
    assert case["dsp"]["enabled"] and case["car"]["enabled"] and case["car"]["manual"]
    assert case["car"]["ignition_pin"] == -1 and case["car"]["hold_pin"] == -1
    sat = config.defaults("satellite")
    assert sat["multiroom"]["role"] == "client" and not sat["car"]["enabled"]
    assert config.defaults("home")["multiroom"]["role"] == "off"
    assert config.defaults("car")["car"]["manual"] is False
