"""Core mit Auto-Profil (Klangprozessor + Fahrzeug) im Demo-Modus – Zusammenspiel der Module."""

import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.core import SOUNDPI, make_app


@pytest.fixture
def car(tmp_path):
    cfg = config.defaults("car")
    cfg["general"]["data_dir"] = str(tmp_path)
    cfg["dsp"]["config_file"] = str(tmp_path / "camilladsp.yml")
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop, tmp_path
    loop.run_until_complete(c.close())
    loop.close()


def test_home_profile_has_no_car_or_dsp(tmp_path):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    app = make_app(cfg, demo=True)
    sp = app[SOUNDPI]
    assert sp.profile == "home" and sp.dsp is None and sp.car is None
    st = sp.state()
    assert st["profile"] == "home" and st["dsp"] is None and st["car"] is None
    assert st["usb"] == []


def test_car_state_and_pages(car):
    c, loop, _ = car

    async def go():
        st = await (await c.get("/api/state")).json()
        assert st["profile"] == "car"
        assert st["dsp"]["available"] and st["dsp"]["state"] == "Running"
        assert st["car"]["ignition"] and st["car"]["driving"] and st["car"]["locked"]
        assert st["network"]["online"] is True
        # Fahrsperre: Startseite und Klangseite führen zur Fahr-Ansicht
        r = await c.get("/", allow_redirects=False)
        assert r.status == 302 and r.headers["Location"] == "/car"
        r = await c.get("/?full=1", allow_redirects=False)
        assert r.status == 302 and r.headers["Location"] == "/car"
        r = await c.get("/sound", allow_redirects=False)
        assert r.status == 302 and r.headers["Location"] == "/car"
        # Im Stand bewusst entsperrt: alle Funktionen erreichbar
        assert (await (await c.post("/api/car/unlock", json={"confirm": True})).json())["ok"]
        st = await (await c.get("/api/state")).json()
        assert st["car"]["driving"] is False
        r = await c.get("/?full=1", allow_redirects=False)
        assert r.status == 200
        r = await c.get("/", allow_redirects=False)
        assert r.status == 302          # ohne ?full=1 bleibt die Fahr-Ansicht die Startseite
        await c.post("/api/car/lock", json={})
        st = await (await c.get("/api/state")).json()
        assert st["car"]["driving"] is True
    loop.run_until_complete(go())


def test_volume_runs_through_dsp(car):
    c, loop, _ = car

    async def go():
        r = await (await c.post("/api/volume", json={"value": 50})).json()
        assert r["volume"] == 50
        st = await (await c.get("/api/state")).json()
        # 1 % = 0,5 dB unter 0 dB bei 100 %
        assert st["volume"] == 50 and st["dsp"]["volume_db"] == pytest.approx(-25.0)
        d = await (await c.get("/api/dsp")).json()
        assert len(d["settings"]["eq"]) == 10 and len(d["response"]["freqs"]) == 96
        r = await (await c.post("/api/dsp", json={"eq": [3, 0, 0, 0, 0, 0, 0, 0, 0, 0]})).json()
        assert r["ok"] and r["settings"]["preset"] == "" and r["response"]["headroom_db"] <= -3
        st = await (await c.get("/api/state")).json()
        assert st["dsp"]["preset"] == ""
        r = await (await c.post("/api/dsp/preset", json={"name": "neutral"})).json()
        assert r["ok"]
    loop.run_until_complete(go())


def test_dsp_settings_saved_and_config_built(car):
    c, loop, tmp = car
    import json

    async def go():
        await c.post("/api/dsp", json={"bass": 4})
        dsp = c.server.app[SOUNDPI].dsp
        await dsp.flush()
        return dsp.conf
    conf = loop.run_until_complete(go())
    # Im Demo-Modus wird die CamillaDSP-Datei nicht geschrieben, die Konfiguration aber gebaut
    assert conf["devices"]["samplerate"] == 48000
    assert conf["devices"]["capture"]["device"] == "hw:Loopback,1,0"
    assert conf["devices"]["playback"]["device"] == "hw:wm8960soundcard,0"
    assert json.loads((tmp / "dsp.json").read_text())["bass"] == 4


def test_car_button_and_idle(car):
    c, loop, _ = car

    async def go():
        await c.post("/api/volume", json={"value": 20})
        r = await c.post("/api/car/event", json={"type": "button", "name": "vol_up", "event": "press"})
        assert (await r.json())["ok"]
        await asyncio.sleep(0.1)
        st = await (await c.get("/api/state")).json()
        assert st["volume"] > 20
        idle = await (await c.get("/api/idle")).json()
        assert idle["metered"] is False and idle["online"] is True
        out = await (await c.get("/api/car/outputs")).json()
        assert out["amp"] is True
    loop.run_until_complete(go())


def test_case_profile_manual_drive_view(tmp_path):
    """Profil Koffer: Startseite normal, Fahr-Ansicht erst nach dem Einschalten am Display."""
    cfg = config.defaults("case")
    cfg["general"]["data_dir"] = str(tmp_path)
    cfg["dsp"]["config_file"] = str(tmp_path / "camilladsp.yml")
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())

    async def go():
        st = await (await c.get("/api/state")).json()
        assert st["profile"] == "case" and st["car"]["manual"] is True and st["car"]["active"] is False
        r = await c.get("/", allow_redirects=False)
        assert r.status == 200                                   # normale Oberfläche
        assert (await c.get("/car", allow_redirects=False)).status == 200   # erreichbar bleibt sie
        body = await (await c.post("/api/car/mode", json={"active": True})).json()
        assert body["state"]["driving"] is True
        r = await c.get("/", allow_redirects=False)
        assert r.status == 302 and r.headers["Location"] == "/car"
        await c.post("/api/car/mode", json={"active": False})
        assert (await c.get("/", allow_redirects=False)).status == 200
    try:
        loop.run_until_complete(go())
    finally:
        loop.run_until_complete(c.close())
        loop.close()
