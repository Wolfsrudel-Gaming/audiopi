"""Auto-DJ (passenden Titel kurz vor dem Ende einreihen) und MPD-Quelle gegen einen echten mpd."""
import asyncio
import json
import shutil
import socket
import subprocess
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.core import make_app


@pytest.fixture
def env(tmp_path):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    cfg["mpd"]["music_dir"] = str(tmp_path / "music")
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop, app[SOUNDPI], tmp_path
    loop.run_until_complete(c.close())
    loop.close()


def test_autodj_demo(env):
    c, loop, sp, tmp = env
    sc = sp.sidecar
    demo = sp.player.library

    async def go():
        st = await (await c.get("/api/state")).json()
        assert st["autodj"] == {"on": False, "crossfade": 4, "lead": 25, "mood": "auto", "available": True, "last": None,
                                "moods": {"auto": "halten", "calm": "ruhig", "mid": "mittel", "high": "Party"}}
        assert st["now"]["next_title"] is None and st["now"]["crossfade"] == 0
        # Einschalten: Crossfade an der Quelle, Einstellungen gespeichert
        r = await (await c.post("/api/sidecar/autodj", json={"on": True, "crossfade": 99, "lead": 5})).json()
        assert r["on"] is True and r["crossfade"] == 15 and r["lead"] == 10
        assert demo.crossfade == 15
        assert json.loads((tmp / "autodj.json").read_text())["on"] is True
        # Titel läuft noch lange → nichts eingereiht
        assert await sc.autodj_step() is None and demo.queued == []
        # kurz vor dem Ende → bester passender Titel wird eingereiht, nur einmal
        demo.update(elapsed=demo.duration - 5)
        pick = await sc.autodj_step()
        assert pick == "Lena Sommer/Fernweh/Nachtzug.flac" and demo.queued == [pick]
        assert await sc.autodj_step() is None and len(demo.queued) == 1
        n = sp.now()
        assert n["next_title"] == "Nachtzug" and n["next_artist"] == "Lena Sommer" and n["next_file"] == pick
        assert (await (await c.get("/api/sidecar/autodj")).json())["last"] == pick
        # „Weiter" spielt den eingereihten Titel; der Verlauf meidet Wiederholungen
        await demo.next()
        assert demo.title == "Nachtzug" and demo.queued == []
        demo.update(elapsed=demo.duration - 5)
        pick2 = await sc.autodj_step()
        # zu 9A/126 passt in der Demo nur Morgenlicht (8A/124): schon gespielt, aber einziger Kandidat → erlaubt
        assert pick2 == "Die Wellenreiter/Küstenstraße/Morgenlicht.flac"
        assert sc._history[-1] == pick2
        # Ausschalten → Crossfade 0
        r = await (await c.post("/api/sidecar/autodj", json={"on": False})).json()
        assert r["on"] is False and demo.crossfade == 0
        assert (await c.post("/api/sidecar/autodj", json={"crossfade": "x"})).status == 400
        # Pause/anderer Titel ohne Sidecar → nichts
        await sp.player.command("pause")
        assert await sc.autodj_step() is None

    loop.run_until_complete(go())


# -- Echter mpd ------------------------------------------------------------------------------
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wav(path: Path, seconds: float = 3.0, freq: float = 220.0) -> None:
    sr = 22050
    t = np.arange(int(seconds * sr)) / sr
    x = (0.3 * np.sin(2 * np.pi * freq * t) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())


@pytest.fixture
def mpd(tmp_path):
    if not shutil.which("mpd"):
        pytest.skip("mpd fehlt")
    music = tmp_path / "music" / "Band" / "Album"
    music.mkdir(parents=True)
    _wav(music / "eins.wav")
    _wav(music / "zwei.wav", freq=330.0)
    (tmp_path / "pl").mkdir()
    port = _free_port()
    conf = tmp_path / "mpd.conf"
    conf.write_text(
        f'music_directory "{tmp_path / "music"}"\nplaylist_directory "{tmp_path / "pl"}"\n'
        f'db_file "{tmp_path / "db"}"\nlog_file "{tmp_path / "log"}"\nstate_file "{tmp_path / "state"}"\n'
        f'bind_to_address "127.0.0.1"\nport "{port}"\n'
        'audio_output {\n  type "null"\n  name "null"\n  mixer_type "none"\n}\n')
    proc = subprocess.Popen(["mpd", "--no-daemon", str(conf)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.2)
    else:
        proc.kill()
        pytest.skip("mpd startet hier nicht")
    yield port, tmp_path
    proc.terminate()
    proc.wait(timeout=5)


def test_mpd_source_play_file_next_crossfade(mpd):
    port, tmp = mpd
    from soundpi.sources.mpd_source import MpdSource

    src = MpdSource({"mpd": {"host": "127.0.0.1", "port": port}})

    async def go():
        await src.client.connect("127.0.0.1", port)
        await src.client.update()
        for _ in range(50):
            if await src.client.listall():
                break
            await asyncio.sleep(0.1)
        src.connected = True
        assert await src.play_file("Band/Album/eins.wav")
        await src._refresh()
        assert src.status == "play" and src.extra["file"] == "Band/Album/eins.wav"
        assert src.extra["next_file"] is None and src.extra["crossfade"] == 0
        # einreihen hinter den laufenden Titel (addid +0)
        assert await src.play_file("Band/Album/zwei.wav", enqueue=True)
        await src._refresh()
        assert src.extra["next_file"] == "Band/Album/zwei.wav" and src.extra["next_title"] == "zwei.wav"
        await src.set_crossfade(4)
        await src._refresh()
        assert src.extra["crossfade"] == 4
        snap = src.snapshot()
        assert snap["next_title"] == "zwei.wav" and snap["file"] == "Band/Album/eins.wav"
        await src.stop()
        src.client.disconnect()

    asyncio.run(go())


def test_karaoke_demo_toggle(env):
    c, loop, sp, tmp = env
    demo = sp.player.library

    async def go():
        n = sp.now()
        assert n["karaoke"] == "Die Wellenreiter/Küstenstraße/Morgenlicht.karaoke.mp3" and n["karaoke_on"] is False
        demo.update(elapsed=30.0)
        sp.screen.update({"mode": "visual"})
        r = await (await c.post("/api/sidecar/karaoke", json={"on": True})).json()
        assert r["on"] is True and r["file"].endswith("Morgenlicht.karaoke.mp3")
        n = sp.now()
        assert n["title"] == "Morgenlicht (Karaoke)" and n["karaoke_on"] is True and n["bpm"] == 124.0
        assert n["original"] == "Die Wellenreiter/Küstenstraße/Morgenlicht.flac" and abs(n["elapsed"] - 30.0) < 1.5
        assert sp.screen.settings["mode"] == "lyrics"
        # Liedtext bezieht sich auf das Original
        ly = await (await c.get("/api/screen/lyrics?artist=Die%20Wellenreiter&title=Morgenlicht%20(Karaoke)"
                                "&file=Die%20Wellenreiter/K%C3%BCstenstra%C3%9Fe/Morgenlicht.karaoke.mp3")).json()
        assert ly["source"] == "demo"
        # Vorschläge gelten weiter für das Original
        m = await (await c.get("/api/sidecar/matching")).json()
        assert m and all(not x["file"].endswith(".karaoke.mp3") for x in m)
        r = await (await c.post("/api/sidecar/karaoke", json={"on": False})).json()
        assert r["on"] is False and sp.now()["title"] == "Morgenlicht" and sp.screen.settings["mode"] == "visual"
        # Titel ohne Karaoke-Datei
        await demo.next()
        assert (await c.post("/api/sidecar/karaoke", json={"on": True})).status == 400
        # Sprachbefehl
        _, reply = await sp.assistant.handle("gesang raus")
        assert "Karaoke" in reply

    loop.run_until_complete(go())


def test_mpd_swap_file_keeps_position(mpd):
    port, tmp = mpd
    from soundpi.sources.mpd_source import MpdSource

    src = MpdSource({"mpd": {"host": "127.0.0.1", "port": port}})

    async def go():
        await src.client.connect("127.0.0.1", port)
        await src.client.update()
        for _ in range(50):
            if await src.client.listall():
                break
            await asyncio.sleep(0.1)
        src.connected = True
        await src.play_file("Band/Album/eins.wav")
        await src.client.seekcur(1.5)
        await asyncio.sleep(0.2)
        assert await src.swap_file("Band/Album/zwei.wav")
        await src._refresh()
        assert src.extra["file"] == "Band/Album/zwei.wav" and src.status == "play" and 1.4 <= src.elapsed <= 2.5
        assert int((await src.client.status())["playlistlength"]) == 2
        # pausiert bleibt pausiert
        await src.pause()
        assert await src.swap_file("Band/Album/eins.wav")
        await src._refresh()
        assert src.status == "pause" and src.extra["file"] == "Band/Album/eins.wav"
        await src.stop()
        src.client.disconnect()

    asyncio.run(go())


def test_autodj_mood_prefers_energy(env):
    """Stimmung: ruhig zieht leise Titel nach vorn, Party laute; auto hält die Energie des laufenden Titels."""
    c, loop, sp, tmp = env
    sc = sp.sidecar
    cur = "Die Wellenreiter/Küstenstraße/Morgenlicht.flac"
    base = sc.matching(cur, limit=10, mood="auto")
    assert base and all("energy" in m for m in base)
    energies = {m["file"]: m["energy"] for m in base}
    assert sc.mean_energy({"lufs": -20.0}) == 0.0 and sc.mean_energy({"lufs": -8.0}) == 1.0 and sc.mean_energy({}) is None
    calm = sc.matching(cur, limit=10, mood="calm")
    high = sc.matching(cur, limit=10, mood="high")
    # Rangfolge ändert sich mit der Stimmung: bei „ruhig“ steht ein leiserer Titel weiter vorn als bei „Party“
    quiet = min(energies, key=energies.get)
    pos = lambda lst, f: [m["file"] for m in lst].index(f)   # noqa: E731
    assert pos(calm, quiet) <= pos(high, quiet)
    assert any(m["score"] != n["score"] for m, n in zip(calm, high))

    async def go():
        r = await (await c.post("/api/sidecar/autodj", json={"mood": "high"})).json()
        assert r["mood"] == "high"
        assert json.loads((tmp / "autodj.json").read_text())["mood"] == "high"
        assert (await c.post("/api/sidecar/autodj", json={"mood": "wild"})).status == 400
        assert sc.autodj["mood"] == "high"
        # Party-Modus stellt Stimmung Party ein und danach zurück
        await c.post("/api/sidecar/autodj", json={"mood": "calm", "on": False})
        await c.post("/api/party", json={"on": True})
        assert sp.sidecar.autodj["mood"] == "high" and sp.sidecar.autodj["on"] is True
        await c.post("/api/party", json={"on": False})
        assert sp.sidecar.autodj["mood"] == "calm" and sp.sidecar.autodj["on"] is False

    loop.run_until_complete(go())
