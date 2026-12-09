"""Beamer-/Party-Bild: /screen, /api/screen (Einstellungen, Pegel, Bilder, Liedtexte), WebSocket-Pegel, Kiosk/Service."""
import asyncio
import json
import os
import subprocess
from pathlib import Path

import pytest
from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.core import make_app
from soundpi.screen import parse_lrc

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def env(tmp_path):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    pics = tmp_path / "pics"
    pics.mkdir()
    (pics / "b.jpg").write_bytes(b"\xff\xd8\xff")
    (pics / "a.png").write_bytes(b"\x89PNG")
    (pics / ".versteckt.png").write_bytes(b"")
    (pics / "notiz.txt").write_text("x")
    (pics / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    cfg["screen"]["pictures_dir"] = str(pics)
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop, app[SOUNDPI], tmp_path
    loop.run_until_complete(c.close())
    loop.close()


def test_parse_lrc():
    text = "[ti:Test]\n[00:12.50]Erste Zeile\n[00:05.00][01:05.00]Refrain\nohne Zeit\n[00:20]Letzte"
    assert parse_lrc(text) == [[5.0, "Refrain"], [12.5, "Erste Zeile"], [20.0, "Letzte"], [65.0, "Refrain"]]
    assert parse_lrc("") == []


def test_settings_pictures_lyrics(env):
    c, loop, sp, tmp = env

    async def go():
        r = await (await c.get("/screen")).text()
        assert 'id="viz"' in r and "/ui/screen.js" in r
        s = await (await c.get("/api/screen")).json()
        assert s["mode"] == "auto" and s["theme"] == "neon" and s["pictures"] == 3 and s["viewers"] == 0
        assert set(s["modes"]) >= {"auto", "cover", "visual", "lyrics", "text", "slideshow", "clock"}
        assert s["levels_source"] == "synth"
        s = await (await c.post("/api/screen", json={"mode": "visual", "theme": "warm", "visual": "rings",
                                                     "slideshow_seconds": 1, "intensity": 9})).json()
        assert s["mode"] == "visual" and s["theme"] == "warm" and s["visual"] == "rings"
        assert s["slideshow_seconds"] == 3 and s["intensity"] == 2.0
        assert json.loads((tmp / "screen.json").read_text())["theme"] == "warm"
        assert (await c.post("/api/screen", json={"mode": "disco"})).status == 400
        # Ankündigung mit Ablauf; Zustand trägt sie mit
        s = await (await c.post("/api/screen", json={"text": "  Buffet ist eröffnet ", "text_seconds": 30})).json()
        assert s["text"] == "Buffet ist eröffnet" and s["text_until"] > 0
        st = await (await c.get("/api/state")).json()
        assert st["screen"]["text"] == "Buffet ist eröffnet"
        sp.screen.settings["text_until"] = 1.0   # abgelaufen
        assert (await (await c.get("/api/screen")).json())["text"] == ""
        assert sp.state()["screen"]["text"] == ""
        # Bilder: sortiert, keine versteckten/anderen Dateien, kein Pfad-Ausbruch
        p = await (await c.get("/api/screen/pictures")).json()
        assert p["pictures"] == ["/pictures/a.png", "/pictures/b.jpg", "/pictures/clip.mp4"]
        assert p["videos"] == ["/pictures/clip.mp4"]
        assert (await c.get("/pictures/clip.mp4")).content_type == "video/mp4"
        assert (await c.get("/pictures/a.png")).status == 200
        assert (await c.get("/pictures/notiz.txt")).status == 404
        assert (await c.get("/pictures/..%2Fscreen.json")).status == 404
        # Liedtext (Demo) und Pegel
        ly = await (await c.get("/api/screen/lyrics?artist=Demo&title=Song&duration=200")).json()
        assert ly["source"] == "demo" and ly["synced"][0][1]
        assert (await (await c.get("/api/screen/lyrics?title=")).json())["source"] == "none"
        lv = await (await c.get("/api/screen/levels")).json()
        assert lv["source"] == "synth" and lv["playing"] is True and 0 <= lv["rms"][0] <= 1 and lv["bpm"] == 124   # BPM aus dem Demo-Sidecar
        await sp.player.command("pause")
        lv = await (await c.get("/api/screen/levels")).json()
        assert lv["playing"] is False and lv["rms"] == [0.0, 0.0]

    loop.run_until_complete(go())


def test_ws_screen_gets_levels(env):
    c, loop, sp, tmp = env

    async def go():
        ws = await c.ws_connect("/ws?role=screen")
        first = json.loads((await ws.receive()).data)
        assert first["type"] == "state" and "screen" in first
        assert len(sp.screen.subscribers) == 1
        got = None
        for _ in range(10):
            m = await ws.receive(timeout=2)
            assert m.type == WSMsgType.TEXT
            d = json.loads(m.data)
            if d["type"] == "levels":
                got = d
                break
        assert got and "rms" in got and "beat" in got
        await ws.send_str(json.dumps({"type": "subscribe", "levels": False}))
        await asyncio.sleep(0.1)
        assert not sp.screen.subscribers
        # normale Oberfläche kann Pegel nachträglich abonnieren
        ws2 = await c.ws_connect("/ws")
        await ws2.receive()
        await ws2.send_str(json.dumps({"type": "subscribe", "levels": True}))
        await asyncio.sleep(0.1)
        assert len(sp.screen.subscribers) == 1
        await ws2.close()
        await asyncio.sleep(0.1)
        assert not sp.screen.subscribers
        await ws.close()

    loop.run_until_complete(go())


def test_service_screen_actions_demo(env):
    c, loop, sp, tmp = env

    async def go():
        r = await (await c.post("/api/system/service", json={"action": "screen-on"})).json()
        assert r["ok"] and r["service"]["screen"] is True
        r = await (await c.post("/api/system/service", json={"action": "screen-off"})).json()
        assert r["service"]["screen"] is False

    loop.run_until_complete(go())


def test_lyrics_cache_and_offline(tmp_path):
    """Ohne Demo: kein HTTP-Client -> source none, nichts stürzt; Zwischenspeicher wird gelesen."""
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    app = make_app(cfg, demo=False)
    sp = app[SOUNDPI]
    loop = asyncio.new_event_loop()
    d = loop.run_until_complete(sp.screen.lyrics("A", "B", 100))
    assert d["source"] == "none" and d["synced"] == []
    import hashlib
    key = hashlib.sha1("a|b".encode()).hexdigest()[:16]
    (tmp_path / "lyrics").mkdir(exist_ok=True)
    (tmp_path / "lyrics" / f"{key}.json").write_text(json.dumps({"synced": [[1.0, "x"]], "plain": "", "source": "lrclib"}))
    sp.screen._lyrics_cache.clear()
    d = loop.run_until_complete(sp.screen.lyrics("A", "B"))
    assert d["source"] == "lrclib" and d["synced"] == [[1.0, "x"]]


def test_profile_screen_and_installer():
    cfg = config.load("/nonexistent")
    assert cfg["screen"]["pictures_dir"] == "/srv/soundpi/pictures"
    assert "screen" in config.PROFILES and "screen" in config.MODES
    inst = (ROOT / "install.sh").read_text()
    assert "--screen-server) SCREEN_SERVER_CLI=" in inst and 'SCREEN_SERVER="$SCREEN_SERVER"' in inst
    assert "home|car|case|satellite|full|screen)" in inst
    assert 'SOUNDPI_URL=${SCREEN_SERVER:-http://soundpi.local:8080}/screen' in inst
    assert "/srv/soundpi/pictures" in inst
    assert "screen)" in (ROOT / "scripts" / "mode.sh").read_text()
    html = (ROOT / "ui" / "index.html").read_text()
    js = (ROOT / "ui" / "app.js").read_text()
    assert 'id="screen-card"' in html and "initScreen();" in js and '"screen-on"' in js


def test_kiosk_sh_waits_on_base_url(tmp_path):
    """kiosk.sh: Wartezeit auf <zentrale>/api/state auch bei /screen-Adresse; Profil- und Schalter-Umgebung."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls"
    (bin_dir / "curl").write_text(f"#!/bin/sh\necho \"curl $*\" >>'{calls}'\nexit 0\n")
    (bin_dir / "chromium").write_text(f"#!/bin/sh\necho \"chromium $*\" >>'{calls}'\n")
    (bin_dir / "sed").write_text("#!/bin/sh\nexit 0\n")
    for f in bin_dir.iterdir():
        os.chmod(f, 0o755)
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", HOME=str(tmp_path),
               SOUNDPI_URL="http://zentrale.local:8080/screen", SOUNDPI_KIOSK_PROFILE="soundpi-screen",
               SOUNDPI_KIOSK_FLAGS="--window-position=1024,0")
    r = subprocess.run(["bash", str(ROOT / "scripts" / "kiosk.sh")], env=env, capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stdout + r.stderr
    text = calls.read_text()
    assert "http://zentrale.local:8080/api/state" in text
    assert "--kiosk http://zentrale.local:8080/screen" in text and "soundpi-screen" in text and "--window-position=1024,0" in text


def test_levels_in_dj_mode(env):
    """Mixxx legt auf (Soundpi gestoppt): Pegel laufen im festen Takt weiter, damit der Beamer nicht einschläft."""
    c, loop, sp, tmp = env

    async def go():
        await c.post("/api/player/stop", json={})
        lv = await sp.screen.levels()
        assert lv["playing"] is False and lv["dj"] is False and lv["rms"] == [0.0, 0.0]
        await c.post("/api/dj", json={"action": "start"})
        lv = await sp.screen.levels()
        assert lv["playing"] is True and lv["dj"] is True and lv["bpm"] == 124.0 and max(lv["rms"]) > 0
        assert "energy" not in lv
        await c.post("/api/dj", json={"action": "stop"})
        assert (await sp.screen.levels())["dj"] is False

    loop.run_until_complete(go())


def test_screen_light_visual_and_blackout(env):
    c, loop, sp, tmp = env

    async def go():
        st = await (await c.get("/api/screen")).json()
        assert st["visuals"]["light"] == "Lichtorgel" and st["blackout"] is False
        r = await (await c.post("/api/screen", json={"visual": "light", "blackout": True})).json()
        assert r["visual"] == "light" and r["blackout"] is True
        assert sp.state()["screen"]["blackout"] is True
        r = await (await c.post("/api/screen", json={"blackout": False})).json()
        assert r["blackout"] is False

    loop.run_until_complete(go())


def test_screen_countdown_settings(env):
    import time as _t
    c, loop, sp, tmp = env

    async def go():
        st = await (await c.get("/api/screen")).json()
        assert st["countdown_at"] == 0 and st["countdown_text"] == "Frohes neues Jahr!"
        at = _t.time() + 300
        r = await (await c.post("/api/screen", json={"countdown_at": at, "countdown_text": " Prost! "})).json()
        assert r["countdown_at"] == at and r["countdown_text"] == "Prost!"
        assert sp.state()["screen"]["countdown_at"] == at
        # leerer Text -> Standard; Vergangenheit (> 2 Min.) -> aus; Unsinn -> 400
        r = await (await c.post("/api/screen", json={"countdown_text": ""})).json()
        assert r["countdown_text"] == "Frohes neues Jahr!"
        r = await (await c.post("/api/screen", json={"countdown_at": _t.time() - 600})).json()
        assert r["countdown_at"] == 0
        assert (await c.post("/api/screen", json={"countdown_at": "morgen"})).status == 400
        # gerade abgelaufen (< 2 Min.) bleibt sichtbar (Konfetti + Text), danach verschwindet er aus brief()
        sp.screen.settings["countdown_at"] = _t.time() - 30
        assert sp.screen.brief()["countdown_at"] > 0
        sp.screen.settings["countdown_at"] = _t.time() - 200
        assert sp.screen.brief()["countdown_at"] == 0

    loop.run_until_complete(go())
