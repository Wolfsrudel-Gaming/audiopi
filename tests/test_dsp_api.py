"""HTTP-Endpunkte /api/dsp... über einen kleinen aiohttp-Testserver (core.py bindet sie später ein)."""

import asyncio
import json

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from fake_camilladsp import FakeCamilla, StandInApp, make_cfg

from soundpi.appkeys import SOUNDPI
from soundpi.dsp import manager, model, schema
from soundpi.dsp.api import dsp_routes
from soundpi.dsp.manager import Dsp

REW = """Filter Settings file

Room EQ V5.20.13
Dated: 01.12.2026 10:00:00

Notes:Kangoo vorn links

Equaliser: Generic
Average 1
Filter  1: ON  PK       Fc    63.0 Hz  Gain  -5.0 dB  Q  4.00
Filter  2: ON  PK       Fc    2500 Hz  Gain  -3,5 dB  Q  2,50
Filter  3: ON  None
Filter  4: ON  LS       Fc     120 Hz  Gain   3.0 dB
Filter  5: ON  LP       Fc    8000 Hz
"""


def make_env(tmp_path, monkeypatch, demo=True, with_dsp=True, layout="stereo"):
    async def fake_run(*cmd, **kwargs):
        return 0, ""
    monkeypatch.setattr(manager, "run", fake_run)
    monkeypatch.setattr(manager, "POLL_SECONDS", 0.03)
    monkeypatch.setattr(manager, "MIN_SEND_INTERVAL", 0.02)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    fake = FakeCamilla()
    url = loop.run_until_complete(fake.start())
    sp = StandInApp(make_cfg(tmp_path, layout=layout, url=url), tmp_path, demo=demo)
    if with_dsp:
        sp.dsp = Dsp(sp)
        loop.run_until_complete(sp.dsp.start())
    app = web.Application()
    app[SOUNDPI] = sp
    app.add_routes(dsp_routes)
    client = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(client.start_server())
    return client, loop, sp, fake


def close_env(client, loop, sp, fake):
    if sp.dsp:
        loop.run_until_complete(sp.dsp.stop())
    loop.run_until_complete(client.close())
    loop.run_until_complete(fake.stop())
    loop.close()
    asyncio.set_event_loop(None)


@pytest.fixture
def env(tmp_path, monkeypatch):
    e = make_env(tmp_path, monkeypatch)
    yield (*e, tmp_path)
    close_env(*e)


def test_get_and_update(env):
    c, loop, sp, fake, tmp = env

    async def go():
        d = await (await c.get("/api/dsp")).json()
        assert set(d) >= {"settings", "presets", "status", "bands", "limits", "response"}
        assert d["settings"] == model.defaults(model.hw_from_config(sp.cfg["dsp"])) and d["bands"] == model.BANDS
        assert d["limits"] == model.LIMITS and d["hw"]["layout"] == "stereo" and d["hw"]["source"] == "player"
        assert [o["key"] for o in d["outputs"]] == ["fl", "fr"] and {l["name"] for l in d["layouts"]} == {
            "stereo", "stereo_sub", "front_rear", "front_rear_sub", "two_way", "two_way_sub", "three_way"}
        assert d["systems"] == []
        assert [p["name"] for p in d["presets"]] == ["neutral", "fahrt", "leise", "bass", "stimme"]
        assert all(set(p) == {"name", "label", "builtin"} for p in d["presets"])
        assert d["status"]["available"] is True and d["status"]["state"] == "Running"
        assert d["status"]["preset"] == "neutral" and d["layout"] == "stereo"
        r = d["response"]
        assert set(r) == {"freqs", "left", "right", "headroom_db"} and len(r["freqs"]) == 96
        assert r["freqs"][0] == 20 and r["freqs"][-1] == 20000 and r["headroom_db"] == -1.1
        assert await (await c.get("/api/dsp/response")).json() == r

        resp = await c.post("/api/dsp", json={"eq": [0, 0, 0, 0, 0, 6, 0, 0, 0, 0], "loudness": {"enabled": False},
                                              "bass": 40, "gibt_es_nicht": 1})
        d = await resp.json()
        assert resp.status == 200 and d["ok"] is True
        assert d["settings"]["eq"][5] == 6 and d["settings"]["bass"] == 12           # geklemmt
        assert d["settings"]["loudness"] == {"enabled": False, "reference_db": -15, "low_boost": 6, "high_boost": 4}
        assert d["settings"]["preset"] == "" and "gibt_es_nicht" not in d["settings"]
        assert max(d["response"]["left"]) > 10 and d["response"]["headroom_db"] < -12
        # Fahrzeugwerte ändern das Preset nicht
        await c.post("/api/dsp/preset", json={"name": "neutral"})
        d = await (await c.post("/api/dsp", json={"balance": -2, "delay_ms": [1, 0, 0, 0]})).json()
        assert d["settings"]["preset"] == "neutral" and d["settings"]["balance"] == -2
        # kaputte Anfragen
        assert (await c.post("/api/dsp", data="kein json")).status == 400
        assert (await c.post("/api/dsp", json=[1, 2])).status == 400
        await sp.dsp.flush()
        assert json.loads((tmp / "dsp.json").read_text()) == d["settings"]
    loop.run_until_complete(go())


def test_presets(env):
    c, loop, sp, fake, tmp = env

    async def go():
        await c.post("/api/dsp", json={"highpass": {"enabled": True, "freq": 120}, "peq": [{"freq": 900, "gain": -3}]})
        d = await (await c.post("/api/dsp/preset", json={"name": "stimme"})).json()
        assert d["ok"] and d["settings"]["preset"] == "stimme" and d["settings"]["bass"] == -4
        assert d["settings"]["highpass"]["freq"] == 120 and len(d["settings"]["peq"]) == 1   # bleibt stehen
        assert d["response"]["left"][0] < -6
        r = await c.post("/api/dsp/preset", json={"name": "nix"})
        assert r.status == 404 and (await r.json())["ok"] is False
        assert (await c.post("/api/dsp/preset", json={})).status == 404

        await c.post("/api/dsp", json={"treble": 3})
        d = await (await c.post("/api/dsp/presets", json={"name": "Mein Klang"})).json()
        assert d["ok"] and d["name"] == "Mein Klang" and d["settings"]["preset"] == "Mein Klang"
        assert d["presets"][-1] == {"name": "Mein Klang", "label": "Mein Klang", "builtin": False}
        r = await c.post("/api/dsp/presets", json={"name": "Neutral"})
        assert r.status == 400 and "eingebaut" in (await r.json())["error"]
        assert (await c.post("/api/dsp/presets", json={})).status == 400
        await c.post("/api/dsp/preset", json={"name": "neutral"})
        d = await (await c.post("/api/dsp/preset", json={"name": "Mein Klang"})).json()
        assert d["settings"]["treble"] == 3 and d["settings"]["bass"] == -4

        r = await c.delete("/api/dsp/presets/Mein%20Klang")
        d = await r.json()
        assert r.status == 200 and len(d["presets"]) == 5 and d["settings"]["preset"] == ""
        assert (await c.delete("/api/dsp/presets/Mein%20Klang")).status == 404
        assert (await c.delete("/api/dsp/presets/neutral")).status == 400
    loop.run_until_complete(go())


def test_reset_import_and_clip(env):
    c, loop, sp, fake, tmp = env

    async def go():
        r = await c.post("/api/dsp/import", json={"text": REW, "channel": "left"})
        d = await r.json()
        assert r.status == 200 and d["imported"] == 3 and len(d["skipped"]) == 1 and "LP" in d["skipped"][0]
        assert d["settings"]["peq"] == [
            {"enabled": True, "type": "Peaking", "freq": 63.0, "gain": -5.0, "q": 4.0, "channel": "left"},
            {"enabled": True, "type": "Peaking", "freq": 2500.0, "gain": -3.5, "q": 2.5, "channel": "left"},
            {"enabled": True, "type": "Lowshelf", "freq": 120.0, "gain": 3.0, "q": 0.71, "channel": "left"}]
        assert min(d["response"]["left"]) < -3 and min(d["response"]["right"]) > -0.1   # nur links
        # zweiter Import für rechts lässt links stehen; erneuter Import links ersetzt links
        d = await (await c.post("/api/dsp/import", json={"text": REW, "channel": "right"})).json()
        assert [e["channel"] for e in d["settings"]["peq"]] == ["left"] * 3 + ["right"] * 3
        one = "Filter 1: ON PK Fc 100 Hz Gain -2 dB Q 1"
        d = await (await c.post("/api/dsp/import", json={"text": one, "channel": "left"})).json()
        assert [e["channel"] for e in d["settings"]["peq"]] == ["right"] * 3 + ["left"]
        r = await c.post("/api/dsp/import", json={"text": "Filter 1: ON LP Fc 80 Hz", "channel": "both"})
        assert r.status == 400 and (await r.json())["skipped"]
        assert (await c.post("/api/dsp/import", json={"text": ""})).status == 400
        assert (await c.post("/api/dsp/import", json={"text": one, "channel": "oben"})).status == 400

        await c.post("/api/dsp", json={"bass": 4})
        d = await (await c.post("/api/dsp/reset", json={"what": "car"})).json()
        assert d["ok"] and d["settings"]["peq"] == [] and d["settings"]["bass"] == 4
        d = await (await c.post("/api/dsp/reset", json={"what": "eq"})).json()
        assert d["settings"]["bass"] == 0 and d["settings"]["preset"] == "neutral"
        await c.post("/api/dsp", json={"bass": 4, "balance": 3})
        d = await (await c.post("/api/dsp/reset", json={"what": "all"})).json()
        assert d["settings"] == model.defaults()
        assert (await c.post("/api/dsp/reset", json={"what": "kaputt"})).status == 400
        assert (await c.post("/api/dsp/reset", json={})).status == 400

        sp.dsp.clipped, sp.dsp.limited = 12, 3
        d = await (await c.post("/api/dsp/clip/reset")).json()
        assert d["ok"] and d["status"]["clipped"] == 0 and d["status"]["limited"] == 0
    loop.run_until_complete(go())


def test_test_signals_in_demo_mode(env):
    c, loop, sp, fake, tmp = env

    async def go():
        d = await (await c.post("/api/dsp/test", json={"signal": "sine", "freq": 440, "level_db": -30})).json()
        assert d == {"ok": True, "test": {"signal": "sine", "freq": 440, "level_db": -30.0, "remaining": d["test"]["remaining"]}}
        assert 295 <= d["test"]["remaining"] <= 300                 # schaltet nach 5 Minuten ab
        assert (tmp / "testsignals" / "sine_440hz_-30.0db.wav").is_file()
        assert sp.dsp.snapshot()["test"] == "sine"
        assert (await (await c.get("/api/dsp")).json())["status"]["test_signal"]["signal"] == "sine"
        d = await (await c.post("/api/dsp/test", json={"signal": "sine", "freq": 1000, "level_db": 12})).json()
        assert d["test"]["level_db"] == -6.0                        # lauter als -6 geht nicht
        d = await (await c.post("/api/dsp/test", json={"signal": "off"})).json()
        assert d == {"ok": True, "test": None} and sp.dsp.snapshot()["test"] is None
        r = await c.post("/api/dsp/test", json={"signal": "krach"})
        assert r.status == 400 and (await r.json())["ok"] is False
        assert (await c.post("/api/dsp/test", json={})).status == 400
    loop.run_until_complete(go())


def test_404_when_dsp_is_off(tmp_path, monkeypatch):
    e = make_env(tmp_path, monkeypatch, with_dsp=False)
    c, loop, sp, fake = e

    async def go():
        for method, path in [("get", "/api/dsp"), ("post", "/api/dsp"), ("post", "/api/dsp/preset"),
                             ("post", "/api/dsp/presets"), ("delete", "/api/dsp/presets/x"),
                             ("post", "/api/dsp/reset"), ("get", "/api/dsp/response"),
                             ("post", "/api/dsp/import"), ("post", "/api/dsp/test"),
                             ("post", "/api/dsp/clip/reset")]:
            r = await getattr(c, method)(path)
            assert r.status == 404, path
            assert await r.json() == {"error": "DSP ist nicht eingeschaltet"}
    loop.run_until_complete(go())
    close_env(*e)


def test_api_against_fake_camilladsp(tmp_path, monkeypatch):
    e = make_env(tmp_path, monkeypatch, demo=False, layout="front_sub")
    c, loop, sp, fake = e

    async def go():
        for _ in range(200):
            if fake.set_configs:
                break
            await asyncio.sleep(0.01)
        d = await (await c.get("/api/dsp")).json()
        assert d["status"]["available"] is True and d["status"]["version"] == "4.1.3" and d["layout"] == "front_sub"
        d = await (await c.post("/api/dsp", json={"sub": {"enabled": True, "lowpass": 85, "gain": 2},
                                                  "highpass": {"enabled": True, "freq": 115}})).json()
        assert d["ok"] and d["response"]["left"][0] < -40           # Hochpass in der Kurve
        await sp.dsp.flush()
        assert fake.config["devices"]["playback"]["channels"] == 4
        assert fake.config["filters"]["sub_lowpass"]["parameters"]["freq"] == 85.0
        assert fake.config["filters"]["level_2"]["parameters"] == {"gain": 2.0, "scale": "dB", "inverted": False, "mute": False}
        assert schema.check(fake.config) == [] and fake.config == json.loads((tmp_path / "camilladsp.yml").read_text())
        fake.clipped = 9
        await (await c.post("/api/dsp/clip/reset")).json()
        assert fake.clipped == 0 and "ResetClippedSamples" in fake.log
    loop.run_until_complete(go())
    close_env(*e)
