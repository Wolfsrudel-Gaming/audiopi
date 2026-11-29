"""API-Tests im Demo-Modus (ohne Audio-Hardware)."""

import asyncio
import subprocess
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.core import SOUNDPI, make_app
from soundpi.sources.airplay import parse_items

ROOT = Path(__file__).resolve().parent.parent


def test_shipped_config_loads():
    cfg = config.load(str(ROOT / "config" / "soundpi.toml"))
    assert cfg["voice"]["wake_model"] == "hey_jarvis"
    assert len(cfg["radio"]) >= 5
    assert all("url" in s and "name" in s for s in cfg["radio"])
    assert cfg["mpd"]["port"] == 6600  # Standardwert bleibt erhalten


def test_no_voice_awk_only_touches_voice_section(tmp_path):
    cfg = tmp_path / "c.toml"
    cfg.write_text((ROOT / "config" / "soundpi.toml").read_text())
    out = subprocess.run(
        ["awk", '/^\\[/{s=($0=="[voice]")} s && /^enabled *=/{$0="enabled = false"} {print}', str(cfg)],
        capture_output=True, text=True, check=True).stdout
    cfg.write_text(out)
    loaded = config.load(str(cfg))
    assert loaded["voice"]["enabled"] is False
    assert loaded["weather"]["enabled"] is True


def test_airplay_metadata_parser():
    import base64
    title = base64.b64encode("Bohemian Rhapsody".encode()).decode()
    buf = (
        "<item><type>636f7265</type><code>6d696e6d</code><length>17</length>\n"
        f"<data encoding=\"base64\">\n{title}</data></item>\n"
        "<item><type>73736e63</type><code>70626567</code><length>0</length></item>\n"
        "<item><type>636f7265</type>"
    )
    items, rest = parse_items(buf)
    assert items == [("core", "minm", b"Bohemian Rhapsody"), ("ssnc", "pbeg", b"")]
    assert rest.strip().startswith("<item>")


@pytest.fixture
def client(tmp_path):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop
    loop.run_until_complete(c.close())
    loop.close()


def run(loop, coro):
    return loop.run_until_complete(coro)


def test_state_and_controls(client):
    c, loop = client

    async def go():
        st = await (await c.get("/api/state")).json()
        assert st["now"]["status"] == "play"
        first = st["now"]["title"]
        assert (await (await c.post("/api/player/next")).json())["ok"]
        await asyncio.sleep(0.1)
        st = await (await c.get("/api/state")).json()
        assert st["now"]["title"] != first
        await c.post("/api/player/toggle")
        st = await (await c.get("/api/state")).json()
        assert st["now"]["status"] == "pause"
        r = await (await c.post("/api/volume", json={"value": 33})).json()
        assert r["volume"] == 33
    run(loop, go())


def test_voice_commands(client):
    c, loop = client

    async def go():
        r = await (await c.post("/api/voice/command", json={"text": "lautstärke auf zwanzig"})).json()
        assert r["intent"] == "volume_set"
        st = await (await c.get("/api/state")).json()
        assert st["volume"] == 20
        r = await (await c.post("/api/voice/command", json={"text": "spiel deutschlandfunk"})).json()
        assert r["reply"] == "Hier ist Deutschlandfunk."
        st = await (await c.get("/api/state")).json()
        assert st["now"]["station"] == "Deutschlandfunk"
        r = await (await c.post("/api/voice/command", json={"text": "timer zehn sekunden"})).json()
        assert "10 Sekunden" in r["reply"]
        st = await (await c.get("/api/state")).json()
        assert len(st["timers"]) == 1
        await c.delete("/api/timer/all")
        st = await (await c.get("/api/state")).json()
        assert st["timers"] == []
    run(loop, go())


def test_radio_and_library(client):
    c, loop = client

    async def go():
        stations = await (await c.get("/api/radio")).json()
        assert stations[0]["name"] == "Deutschlandfunk"
        r = await (await c.post("/api/radio/play", json={"index": 3})).json()
        assert r["ok"]
        artists = await (await c.get("/api/library/artists")).json()
        assert artists
        r = await c.get("/")
        assert r.status == 200 and "Soundpi" in await r.text()
        r = await c.get("/ui/app.js")
        assert r.status == 200
    run(loop, go())


def test_alt_text_prefers_station(client):
    c, loop = client

    async def go():
        r = await (await c.post("/api/voice/command",
                                json={"text": "spiel es war er drei", "alt": "spiel swr drei"})).json()
        assert r["reply"] == "Hier ist SWR3."
        r = await (await c.post("/api/voice/command", json={"text": "shop", "alt": "stopp"})).json()
        assert r["intent"] == "pause"
        r = await (await c.post("/api/voice/command",
                                json={"text": "träume zehn minuten", "alt": "timer zehn minuten"})).json()
        assert r["intent"] == "timer_set"
    run(loop, go())


def test_streaming_and_bluetooth_demo(client):
    c, loop = client

    async def go():
        st = await (await c.get("/api/state")).json()
        assert st["streaming"]["available"] and st["bluetooth"]["devices"][0]["name"] == "Pixel 8"
        items = await (await c.get("/api/streaming/library/playlists")).json()
        assert {i["service"] for i in items} == {"spotify", "tidal", "ytmusic"}
        only = await (await c.get("/api/streaming/search?q=x&service=tidal")).json()
        assert {i["service"] for i in only} == {"tidal"}
        assert (await (await c.post("/api/streaming/play", json={"uri": "demo://1"})).json())["ok"]
        r = await c.post("/api/system/restart-streaming", json={})
        assert (await r.json())["ok"]
        r = await c.post("/api/system/gibt-es-nicht", json={})
        assert r.status == 404
    run(loop, go())


def test_service_command_without_music_assistant(client):
    c, loop = client

    async def go():
        r = await (await c.post("/api/voice/command", json={"text": "spiel queen auf tidal"})).json()
        assert r["intent"] == "play_query" and r["slots"]["service"] == "tidal"
        assert "Tidal ist über Music Assistant noch nicht eingerichtet" in r["reply"]
        r = await (await c.post("/api/voice/command", json={"text": "bluetooth koppeln"})).json()
        assert r["reply"] == "Bluetooth ist nicht verfügbar."
    run(loop, go())


def test_module_start_serves_kids(tmp_path):
    """Regression: `python -m soundpi.core` lädt das Modul als __main__ – Kinder-API muss trotzdem gehen."""
    import os
    import socket
    import subprocess
    import sys
    import time
    import urllib.request
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cfgfile = tmp_path / "c.toml"
    cfgfile.write_text(f'[general]\nhttp_port = {port}\n')
    env = {**os.environ, "SOUNDPI_DEMO": "1", "SOUNDPI_CONFIG": str(cfgfile), "SOUNDPI_DATA": str(tmp_path)}
    proc = subprocess.Popen([sys.executable, "-m", "soundpi.core"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                body = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/kids", timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise AssertionError("Server nicht erreichbar")
        assert b'"tiles"' in body
    finally:
        proc.terminate()
        proc.wait()


def test_update_endpoints_demo(client):
    c, loop = client

    async def go():
        u = await (await c.get("/api/update")).json()
        assert u["auto"] is True and u["status"]["result"] == "current"
        assert (await (await c.post("/api/update/check", json={})).json())["ok"]
        assert (await (await c.post("/api/update/auto", json={"on": False})).json())["auto"] is False
    run(loop, go())


def test_idle_tracking(client):
    c, loop = client

    async def go():
        # Demo spielt -> beschäftigt
        st = await (await c.get("/api/idle")).json()
        assert st["playing"] and st["busy"] and st["idle_for"] == 0
        await c.post("/api/player/pause")
        await asyncio.sleep(0.05)
        st = await (await c.get("/api/idle")).json()
        assert not st["busy"] and st["idle_for"] < 5   # gerade noch gespielt
        # Berührung am Display zählt als Bedienung
        sp = c.server.app[SOUNDPI]
        sp.last_busy -= 1000
        assert (await (await c.get("/api/idle")).json())["idle_for"] >= 1000
        await c.post("/api/activity")
        assert (await (await c.get("/api/idle")).json())["idle_for"] < 5
    run(loop, go())
