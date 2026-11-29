"""Kindermodus im Demo-Modus testen."""

import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.core import SOUNDPI, make_app


@pytest.fixture
def env(tmp_path):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop, app[SOUNDPI], tmp_path
    loop.run_until_complete(c.close())
    loop.close()


def test_tiles_and_mode(env):
    c, loop, sp, tmp = env

    async def go():
        add = lambda d: c.post("/api/kids/tiles", json=d)  # noqa: E731
        radio = await (await add({"kind": "radio", "name": "Deutschlandfunk",
                                  "ref": {"station": "Deutschlandfunk"}})).json()
        stream = await (await add({"kind": "streaming", "name": "Kinderlieder",
                                   "ref": {"uri": "demo://1", "type": "playlist"},
                                   "image": "http://img/x.jpg"})).json()
        assert radio["symbol"] and radio["image"] is None      # ohne Bild -> Symbol
        assert stream["image"] and stream["symbol"] is None
        # doppelt hinzufügen -> dieselbe Kachel
        again = await (await add({"kind": "radio", "name": "x", "ref": {"station": "Deutschlandfunk"}})).json()
        assert again["id"] == radio["id"]
        for n in range(4):
            await add({"kind": "radio", "name": f"S{n}", "ref": {"station": f"S{n}"}})
        r = await add({"kind": "radio", "name": "zu viel", "ref": {"station": "zu viel"}})
        assert r.status == 400 and "Höchstens 6" in (await r.json())["error"]
        r = await add({"kind": "video", "name": "x", "ref": {}})
        assert r.status == 400

        # Reihenfolge, Symbol, Entfernen
        await c.post(f"/api/kids/tiles/{stream['id']}", json={"move": -1})
        await c.post(f"/api/kids/tiles/{stream['id']}", json={"symbol": "🐻", "use_image": False})
        k = await (await c.get("/api/kids")).json()
        assert k["tiles"][0]["id"] == stream["id"] and k["tiles"][0]["symbol"] == "🐻"
        assert k["tiles"][0]["image"] is None
        await c.delete(f"/api/kids/tiles/{k['tiles'][-1]['id']}")
        assert len((await (await c.get("/api/kids")).json())["tiles"]) == 5

        # Modus an: Startseite leitet um, Lautstärke wird begrenzt, Sprache aus
        await c.post("/api/volume", json={"value": 80})
        await c.post("/api/kids/mode", json={"enabled": True})
        st = await (await c.get("/api/state")).json()
        assert st["kids"]["enabled"] and st["volume"] == 50 and st["listen"] is False
        r = await c.get("/", allow_redirects=False)
        assert r.status == 302 and r.headers["Location"] == "/kids"
        assert (await c.get("/kids")).status == 200
        await c.post("/api/volume", json={"value": 95})
        assert (await (await c.get("/api/state")).json())["volume"] == 50
        r = await c.post("/api/voice/command", json={"text": "lautstärke auf hundert"})
        assert (await (await c.get("/api/state")).json())["volume"] == 50

        # Einstellungen
        await c.post("/api/kids/settings", json={"max_volume": 30, "voice": True, "sleep_minutes": 20})
        st = await (await c.get("/api/state")).json()
        assert st["volume"] == 30 and st["listen"] is True and st["kids"]["sleep_minutes"] == 20

        # gespeichert -> überlebt Neustart
        assert '"enabled": true' in (tmp / "kids.json").read_text()

        # Modus aus: wieder Elternoberfläche, keine Grenze
        await c.post("/api/kids/mode", json={"enabled": False})
        assert (await c.get("/", allow_redirects=False)).status == 200
        await c.post("/api/volume", json={"value": 90})
        assert (await (await c.get("/api/state")).json())["volume"] == 90

    loop.run_until_complete(go())


def test_play_and_sleep_timer(env):
    c, loop, sp, tmp = env

    async def go():
        tile = await (await c.post("/api/kids/tiles", json={
            "kind": "radio", "name": "Deutschlandfunk", "ref": {"station": "Deutschlandfunk"}})).json()
        await c.post("/api/kids/mode", json={"enabled": True})
        await c.post("/api/kids/settings", json={"sleep_minutes": 1})
        r = await (await c.post(f"/api/kids/play/{tile['id']}")).json()
        assert r["ok"]
        await asyncio.sleep(0.1)
        st = await (await c.get("/api/state")).json()
        assert st["kids"]["current"] == tile["id"] and st["now"]["station"] == "Deutschlandfunk"
        assert 0 < st["kids"]["sleep_left"] <= 60

        # Mehrfach tippen startet nicht neu
        started = st["now"]["elapsed_at"]
        await c.post(f"/api/kids/play/{tile['id']}")
        await asyncio.sleep(0.05)
        assert (await (await c.get("/api/state")).json())["now"]["elapsed_at"] == started

        # Schlaf-Timer: blendet aus und pausiert, Lautstärke danach wie vorher
        sp.kids._sleep_task.cancel()
        volume = sp.mixer.volume
        orig_sleep = asyncio.sleep

        async def fast_sleep(t, *a, **k):
            await orig_sleep(0)
        import soundpi.kids as kids_mod
        kids_mod.asyncio.sleep = fast_sleep
        try:
            await sp.kids._sleep(60)
        finally:
            kids_mod.asyncio.sleep = orig_sleep
        st = await (await c.get("/api/state")).json()
        assert st["now"]["status"] == "pause" and st["volume"] == volume

        assert (await c.post("/api/kids/play/gibtsnicht")).status == 404

    loop.run_until_complete(go())
