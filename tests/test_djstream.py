"""Mixxx-Übertragung (Icecast-kompatibler Empfänger): PUT/SOURCE-Stream, Metadaten, Pegel per ffmpeg, aplay."""
import asyncio
import base64
import shutil
import subprocess

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.core import make_app
from soundpi.djstream import MOUNT, Analyzer, split_song

FFMPEG = shutil.which("ffmpeg")


@pytest.fixture
def env(tmp_path):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    cfg["dj"]["stream_port"] = 0          # freier Port
    cfg["dj"]["stream_host"] = "127.0.0.1"
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop, app[SOUNDPI], tmp_path
    loop.run_until_complete(c.close())
    loop.close()


def _ogg(tmp_path, seconds=5, bpm=128):
    """Kick-ähnliche Impulse im Takt (abklingender 60-Hz-Sinus), Ogg Vorbis mit Tags."""
    out = tmp_path / "mix.ogg"
    period = 60.0 / bpm
    expr = f"0.8*sin(2*PI*60*t)*exp(-25*mod(t\\,{period:.6f}))"
    subprocess.run([FFMPEG, "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", f"aevalsrc='{expr}|{expr}':s=48000:d={seconds}",
                    "-c:a", "libvorbis", "-b:a", "128k", "-metadata", "artist=Testkapelle",
                    "-metadata", "title=Bassdrum", "-f", "ogg", str(out)], check=True)
    return out.read_bytes()


def _auth(password, user="source"):
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


async def _open_source(port, password, method="PUT", version="HTTP/1.1", expect=True, user="source"):
    r, w = await asyncio.open_connection("127.0.0.1", port)
    head = [f"{method} {MOUNT} {version}", "Host: 127.0.0.1", f"Authorization: {_auth(password, user)}",
            "User-Agent: libshout/2.4.6", "Content-Type: audio/ogg", "ice-name: Soundpi DJ", "ice-public: 0"]
    if expect:
        head.append("Expect: 100-continue")
    w.write(("\r\n".join(head) + "\r\n\r\n").encode())
    await w.drain()
    line = await asyncio.wait_for(r.readline(), 5)
    return r, w, line.decode().strip()


async def _metadata(port, password, query):
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(f"GET /admin/metadata?{query} HTTP/1.0\r\nAuthorization: {_auth(password, 'admin')}\r\n\r\n".encode())
    await w.drain()
    data = await asyncio.wait_for(r.read(), 5)
    w.close()
    return data.decode()


def test_split_song_and_analyzer_scale():
    assert split_song("Daft Punk - One More Time") == ("Daft Punk", "One More Time")
    assert split_song("Nur Titel") == ("", "Nur Titel")
    assert Analyzer.to_scale(1.0) == 1.0 and Analyzer.to_scale(0.0) == 0.0
    assert 0.49 < Analyzer.to_scale(10 ** (-30 / 20)) < 0.51


def test_listening_state_and_credentials(env):
    c, loop, sp, tmp = env

    async def go():
        st = await (await c.get("/api/dj/stream")).json()
        assert st["listening"] and st["port"] > 0 and st["mount"] == MOUNT and st["login"] == "source"
        assert len(st["password"]) == 8 and st["url"].endswith(f":{st['port']}{MOUNT}")
        assert st["connected"] is False and st["play"] is False
        # Passwort bleibt über Neustarts erhalten (dj-stream.json, 0600)
        assert (tmp / "dj-stream.json").exists()
        assert oct((tmp / "dj-stream.json").stat().st_mode & 0o777) == "0o600"
        # falsches Passwort -> 401
        r, w, line = await _open_source(st["port"], "falsch")
        assert "401" in line
        w.close()
        # falscher Pfad -> 404
        r, w = await asyncio.open_connection("127.0.0.1", st["port"])
        w.write(f"PUT /anders HTTP/1.1\r\nAuthorization: {_auth(st['password'])}\r\n\r\n".encode())
        await w.drain()
        assert "404" in (await r.readline()).decode()
        w.close()
        state = sp.state()
        assert state["dj"]["stream"] == {"connected": False, "artist": "", "title": "", "play": False,
                                         "playing": False, "live": False, "bpm": 0.0}

    loop.run_until_complete(go())


def test_source_without_ffmpeg_counts_bytes_and_takes_metadata(env):
    """SOURCE HTTP/1.0 (altes libshout) ohne ffmpeg: Stream wird angenommen, Titel kommt über /admin/metadata."""
    c, loop, sp, tmp = env
    sp.djstream.ffmpeg = None

    async def go():
        port, pw = sp.djstream.port, sp.djstream.password
        await c.post("/api/player/pause")
        r, w, line = await _open_source(port, pw, method="SOURCE", version="HTTP/1.0", expect=False)
        assert line == "HTTP/1.0 200 OK"
        w.write(b"\x00" * 10000)
        await w.drain()
        await asyncio.sleep(0.2)
        st = await (await c.get("/api/dj/stream")).json()
        assert st["connected"] and st["bytes"] == 10000 and st["decoder"] is False and st["format"] == "audio/ogg"
        assert st["peer"] == "127.0.0.1"
        # Beamer: DJ läuft (Stream verbunden), aber ohne Pegel -> fester Takt
        lv = await sp.screen.levels()
        assert lv["dj"] is True and lv["source"] == "synth" and lv["playing"] is True
        # zweiter Sender wird abgewiesen
        r2, w2, line2 = await _open_source(port, pw)
        assert "403" in line2
        w2.close()
        # Metadaten wie libshout (MP3: song=; Ogg dynamisch: zusätzlich artist/title)
        out = await _metadata(port, pw, f"mode=updinfo&mount={MOUNT}&song=Daft+Punk+-+One+More+Time")
        assert "200 OK" in out and "<return>1</return>" in out
        assert (sp.djstream.artist, sp.djstream.title) == ("Daft Punk", "One More Time")
        await _metadata(port, pw, f"mode=updinfo&mount={MOUNT}&song=x&artist=Moderat&title=A%20New%20Error")
        assert sp.state()["dj"]["stream"]["title"] == "A New Error"
        assert sp.state()["dj"]["stream"]["artist"] == "Moderat"
        # Metadaten mit falschem Passwort -> 401, Titel bleibt
        out = await _metadata(port, "nein", f"mode=updinfo&mount={MOUNT}&song=Hacker")
        assert "401" in out and sp.djstream.title == "A New Error"
        w.close()
        await asyncio.sleep(0.2)
        assert sp.djstream.connected is False
        assert (await sp.screen.levels())["dj"] is False

    loop.run_until_complete(go())


@pytest.mark.skipif(not FFMPEG, reason="ffmpeg fehlt")
def test_stream_decoded_levels_bpm_and_player(env, tmp_path):
    """Ogg-Stream wie von Mixxx: ffmpeg dekodiert, Pegel/Beat/BPM auf dem Beamer, aplay bekommt die PCM-Daten."""
    c, loop, sp, tmp = env
    data = _ogg(tmp_path, seconds=6, bpm=128)
    pcm_out = tmp_path / "aplay.raw"
    fake_aplay = tmp_path / "aplay"
    fake_aplay.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >'{tmp_path}/aplay.args'\ncat >'{pcm_out}'\n")
    fake_aplay.chmod(0o755)
    sp.djstream.aplay = str(fake_aplay)

    async def go():
        port, pw = sp.djstream.port, sp.djstream.password
        await c.post("/api/dj/stream", json={"play": True})
        await c.post("/api/player/play")
        assert sp.is_playing()
        r, w, line = await _open_source(port, pw)
        assert line == "HTTP/1.1 100 Continue"
        for i in range(0, len(data), 8192):
            w.write(data[i:i + 8192])
            await w.drain()
            await asyncio.sleep(0.03)
        # ffmpeg hat den Stream dekodiert: Pegel sind da, Beat kommt an, BPM ≈ 128
        for _ in range(50):
            await asyncio.sleep(0.1)
            if sp.djstream.analyzer.bpm:
                break
        st = await (await c.get("/api/dj/stream")).json()
        assert st["connected"] and st["decoder"] and st["live"] and st["playing"] is True
        assert 122 <= st["bpm"] <= 134, st["bpm"]
        lv = await sp.screen.levels()
        assert lv["source"] == "stream" and lv["dj"] and lv["playing"] and lv["rms"][0] > 0.3 and lv["peak"][0] > 0.4
        assert sp.is_playing() is False            # Soundpi hat pausiert, die Anlage gehört dem Laptop-DJ
        assert "-D music" in (tmp_path / "aplay.args").read_text()
        w.close()
        for _ in range(30):
            await asyncio.sleep(0.1)
            if not sp.djstream.connected and not sp.djstream.player:
                break
        assert sp.djstream.connected is False and sp.djstream.player is None
        # ganze 6 s S16 stereo 48 kHz sind bei aplay angekommen (± Encoder-Rand)
        assert pcm_out.stat().st_size > 6 * 48000 * 4 * 0.9
        # Wiedergabe aus: nächster Stream geht nicht an aplay; läuft Mixxx lokal, ebenfalls nicht
        await c.post("/api/dj/stream", json={"play": False})
        assert sp.djstream.play is False
        sp.djstream.play = True
        sp.dj.demo_state["running"] = True
        r, w, line = await _open_source(port, pw)
        w.write(data[:20000]); await w.drain(); await asyncio.sleep(0.3)
        assert sp.djstream.decoder is not None and sp.djstream.player is None
        w.close()
        await asyncio.sleep(0.2)

    loop.run_until_complete(go())
