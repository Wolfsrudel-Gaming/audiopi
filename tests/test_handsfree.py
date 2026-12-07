"""Freisprechen (soundpi/handsfree.py) ohne Handy und ohne bluez-alsa.

Der AT-Kanal wird durch ein Socketpaar (SOCK_SEQPACKET, wie der Socket aus `RFCOMM1.Open()`)
ersetzt: eine Seite bekommt `Handsfree`, die andere spielt das Handy. Die Objekte von bluez-alsa
werden von Hand in `Bluealsa.objects` gelegt und `on_change()` ausgelöst. Die Sprachketten laufen
gegen Ersatzskripte für arecord/aplay (SOUNDPI_ARECORD/SOUNDPI_APLAY).
"""

import asyncio
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.bluealsa import PCM_IFACE, RFCOMM_IFACE, Bluealsa
from soundpi.handsfree import (CallError, Handsfree, handsfree_routes, parse_ciev, parse_cind_list,
                               parse_cind_values, parse_clip, parse_clip_name, parse_messages,
                               status_from_indicators)

DEV = "/org/bluealsa/hci0/dev_AA_BB_CC_DD_EE_FF"
RFCOMM = DEV + "/rfcomm"
PCM_SRC = DEV + "/hfphf/source"
PCM_SNK = DEV + "/hfphf/sink"
BLUEZ_DEV = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
ADDR = "AA:BB:CC:DD:EE:FF"

CIND_LIST = ('+CIND: ("service",(0,1)),("call",(0,1)),("callsetup",(0-3)),("callheld",(0-2)),'
             '("signal",(0-5)),("roam",(0,1)),("battchg",(0-5))')


# -- Zerleger -----------------------------------------------------------------------------------


def test_parse_messages():
    lines, rest = parse_messages(b"\r\nRING\r\n\r\n+CLIP: \"0123\",129\r\n+CIEV")
    assert lines == ["RING", '+CLIP: "0123",129']
    assert rest == b"+CIEV"
    lines, rest = parse_messages(rest + b": 3,1\r")
    assert lines == ["+CIEV: 3,1"] and rest == b""
    assert parse_messages(b"OK\nERROR\n") == (["OK", "ERROR"], b"")


def test_parse_cind():
    assert parse_cind_list(CIND_LIST) == ["service", "call", "callsetup", "callheld", "signal",
                                          "roam", "battchg"]
    assert parse_cind_values("+CIND: 1,0,0,0,5,0,3") == [1, 0, 0, 0, 5, 0, 3]
    assert parse_cind_values("+CIND: 1,,x") == [1, 0, 0]
    assert parse_cind_list("+CIND: 1,0,0") == []


def test_parse_clip_and_ciev():
    assert parse_clip('+CLIP: "+491701234567",145') == "+491701234567"
    assert parse_clip('+CLIP: "0301234",129,,,"Oma"') == "0301234"
    assert parse_clip_name('+CLIP: "0301234",129,,,"Oma"') == "Oma"
    assert parse_clip_name('+CLIP: "0301234",129') == ""
    assert parse_clip("+CLIP: kaputt") == ""
    assert parse_ciev("+CIEV: 2,1") == (2, 1)
    assert parse_ciev("+CIEV: 3 , 0") == (3, 0)
    assert parse_ciev("+CIEV: x") == (0, 0)


def test_status_from_indicators():
    assert status_from_indicators({}) == "idle"
    assert status_from_indicators({"call": 1, "callsetup": 0}) == "active"
    assert status_from_indicators({"call": 0, "callsetup": 1}) == "incoming"
    assert status_from_indicators({"call": 0, "callsetup": 2}) == "outgoing"
    assert status_from_indicators({"call": 0, "callsetup": 3}) == "outgoing"
    assert status_from_indicators({"call": 1, "callsetup": 1}) == "active"


# -- Hilfen -------------------------------------------------------------------------------------


class FakeMixer:
    def __init__(self):
        self.ducks: list[bool] = []

    async def duck(self, on: bool) -> None:
        self.ducks.append(on)


class FakeSpeaker:
    def __init__(self):
        self.played: list[tuple[str, str | None]] = []

    async def play_sound(self, name: str, device: str | None = None) -> None:
        self.played.append((name, device))


def make_app(demo: bool = False, with_bluez: bool = True):
    changes: list[int] = []
    bluetooth = None
    if with_bluez:
        bluetooth = SimpleNamespace(objects={
            BLUEZ_DEV: {"org.bluez.Device1": {"Alias": "Mein Handy", "Address": ADDR, "Connected": True}},
        })
    app = SimpleNamespace(cfg=config.load("/nonexistent"), demo=demo, changed=lambda: changes.append(1),
                          mixer=FakeMixer(), speaker=FakeSpeaker(), bluetooth=bluetooth, handsfree=None)
    app.changes = changes
    return app


class Phone:
    """Die Handy-Seite des Socketpaars."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.sock.setblocking(False)
        self.received: list[str] = []

    async def expect(self, command: str, timeout: float = 2.0) -> None:
        loop = asyncio.get_running_loop()
        data = await asyncio.wait_for(loop.sock_recv(self.sock, 1024), timeout)
        text = data.decode()
        self.received.append(text)
        assert text == command + "\r", f"erwartet {command!r}, bekommen {text!r}"

    async def send(self, *lines: str) -> None:
        loop = asyncio.get_running_loop()
        for line in lines:
            await loop.sock_sendall(self.sock, f"\r\n{line}\r\n".encode())
            await asyncio.sleep(0)

    async def reply(self, command: str, *lines: str) -> None:
        await self.expect(command)
        await self.send(*lines, "OK")

    def close(self) -> None:
        self.sock.close()


async def until(pred, timeout: float = 2.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while not pred():
        if loop.time() > end:
            raise AssertionError("Bedingung nicht erfüllt")
        await asyncio.sleep(0.01)


def rfcomm_props() -> dict:
    return {RFCOMM_IFACE: {"Transport": "HFP-HF", "Features": ["three-way-calling", "CLI-presentation"],
                           "Battery": -1, "Device": BLUEZ_DEV}}


def pcm_props(mode: str, running: bool, rate: int = 16000) -> dict:
    return {PCM_IFACE: {"Device": BLUEZ_DEV, "Transport": "HFP-HF", "Mode": mode, "Running": running,
                        "Rate": rate, "Channels": 1, "Format": "S16_LE", "Codec": "mSBC"}}


def linked_pair(monkeypatch, app):
    """Bluealsa mit RFCOMM-Objekt, dessen open_rfcomm() unsere Socketseite liefert."""
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)

    async def fake_open(self, path):
        assert path == RFCOMM
        ours.setblocking(False)
        return ours

    monkeypatch.setattr(Bluealsa, "open_rfcomm", fake_open)
    ba = Bluealsa()
    ba.available = True
    ba.problem = ""
    ba.objects[RFCOMM] = rfcomm_props()
    hf = Handsfree(app, ba)
    app.handsfree = hf
    return ba, hf, Phone(theirs)


async def bring_up(hf: Handsfree, phone: Phone) -> None:
    """start() + Einrichtung des AT-Kanals wie ein Handy, das alles beantwortet."""
    await hf.start()
    await phone.reply("AT+CIND=?", CIND_LIST)
    await phone.reply("AT+CIND?", "+CIND: 1,0,0,0,5,0,3")
    await phone.reply("AT+CLIP=1")
    await until(lambda: hf.call.indicators.get("signal") == 5)


# -- Zustandsautomat über das Socketpaar ----------------------------------------------------------


def test_incoming_call_answer_hangup(monkeypatch):
    app = make_app()
    ba, hf, phone = linked_pair(monkeypatch, app)
    other_listener = []
    ba.on_change = lambda: other_listener.append(1)

    async def go():
        await bring_up(hf, phone)
        assert hf.call.linked and hf.call.phone == "Mein Handy"
        assert hf.call.status == "idle" and not hf.in_call
        assert hf.call.indicators == {"service": 1, "call": 0, "callsetup": 0, "callheld": 0,
                                      "signal": 5, "roam": 0, "battchg": 3}
        snap = hf.snapshot()
        assert snap["available"] and snap["phone"] == "Mein Handy" and snap["status"] == "idle"

        # Verkettung: der alte Hörer wird weiterhin gerufen
        n = len(other_listener)
        ba.on_change()
        assert len(other_listener) == n + 1

        # Nichts annehmen, wenn kein Anruf da ist
        with pytest.raises(CallError):
            await hf.answer()

        # Anruf kommt: callsetup=1 (Index 3), RING, +CLIP
        await phone.send("+CIEV: 3,1", "RING", '+CLIP: "+491701234567",145')
        await until(lambda: hf.call.status == "incoming" and hf.call.number == "+491701234567")
        assert hf.in_call and hf.call.name == "Mein Handy"
        await until(lambda: app.mixer.ducks == [True])
        await until(lambda: ("ring.wav", "voice") in app.speaker.played)
        assert hf.snapshot()["status"] == "incoming"

        # Annehmen -> ATA, Handy sagt OK, dann call=1, callsetup=0
        task = asyncio.ensure_future(hf.answer())
        await phone.reply("ATA")
        await task
        await phone.send("+CIEV: 2,1", "+CIEV: 3,0")
        await until(lambda: hf.call.status == "active")
        assert hf.call.since is not None and hf.call.number == "+491701234567"

        # Auflegen -> AT+CHUP, danach call=0
        task = asyncio.ensure_future(hf.hangup())
        await phone.reply("AT+CHUP")
        await task
        await phone.send("+CIEV: 2,0")
        await until(lambda: hf.call.status == "idle")
        assert hf.call.number == "" and hf.call.since is None and not hf.in_call
        await until(lambda: app.mixer.ducks == [True, False])
        assert app.changes

        # Handy-seitig ERROR -> CallError
        await phone.send("+CIEV: 3,1")
        await until(lambda: hf.call.status == "incoming")
        task = asyncio.ensure_future(hf.answer())
        await phone.expect("ATA")
        await phone.send("ERROR")
        with pytest.raises(CallError):
            await task

        await hf.stop()
        assert not hf.call.linked
        phone.close()

    asyncio.run(go())


def test_ring_without_indicators_and_dial(monkeypatch):
    """Handy ohne Antwort auf +CIND: RING reicht für 'incoming'; wählen/Wahlwiederholung."""
    app = make_app(with_bluez=False)
    ba, hf, phone = linked_pair(monkeypatch, app)

    async def go():
        await hf.start()
        await phone.reply("AT+CIND=?")       # keine Liste
        await phone.reply("AT+CIND?")
        await phone.expect("AT+CLIP=1")
        await phone.send("ERROR")
        await until(lambda: hf.call.linked)
        assert hf.call.phone == ADDR          # kein BlueZ-Alias -> Adresse

        await phone.send("RING")
        await until(lambda: hf.call.status == "incoming")
        assert hf.call.number == ""
        # Abweisen
        task = asyncio.ensure_future(hf.hangup())
        await phone.reply("AT+CHUP")
        await task
        # Ohne Anzeigen weiß der Pi nicht, dass der Anruf weg ist – Handy geht weg und kommt wieder
        ba.objects.pop(RFCOMM)
        ba.on_change()
        await until(lambda: not hf.call.linked and hf.call.status == "idle")

        # Wählen: ungültige Nummer, dann gültig
        with pytest.raises(CallError):
            await hf.dial("abc")
        with pytest.raises(CallError):      # kein Handy
            await hf.dial("0123456")

        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        phone2 = Phone(theirs)

        async def fake_open(self, path):
            ours.setblocking(False)
            return ours

        monkeypatch.setattr(Bluealsa, "open_rfcomm", fake_open)
        hf._open_failed_at.clear()
        ba.objects[RFCOMM] = rfcomm_props()
        ba.on_change()
        await phone2.reply("AT+CIND=?", CIND_LIST)
        await phone2.reply("AT+CIND?", "+CIND: 1,0,0,0,5,0,3")
        await phone2.reply("AT+CLIP=1")
        await until(lambda: hf.call.indicators.get("signal") == 5)

        task = asyncio.ensure_future(hf.dial("+49 170 1234567"))
        await phone2.reply("ATD+491701234567;")
        await task
        assert hf.call.status == "outgoing" and hf.call.number == "+491701234567"
        await phone2.send("+CIEV: 3,2", "+CIEV: 3,3")
        await asyncio.sleep(0.05)
        assert hf.call.status == "outgoing"
        await phone2.send("+CIEV: 2,1", "+CIEV: 3,0")
        await until(lambda: hf.call.status == "active")
        with pytest.raises(CallError):
            await hf.redial()
        await phone2.send("+CIEV: 2,0")
        await until(lambda: hf.call.status == "idle")

        task = asyncio.ensure_future(hf.redial())
        await phone2.reply("AT+BLDN")
        await task
        assert hf.call.status == "outgoing"
        await hf.stop()
        phone.close()
        phone2.close()

    asyncio.run(go())


# -- Sprachketten -------------------------------------------------------------------------------


def write_fake_tools(tmp_path: Path) -> Path:
    log = tmp_path / "calls.log"
    arecord = tmp_path / "arecord"
    aplay = tmp_path / "aplay"
    arecord.write_text(f"#!/bin/sh\nprintf 'arecord|%s|%s\\n' \"$*\" \"$LIBASOUND_THREAD_SAFE\" >> {log}\n"
                       "exec sleep 30\n")
    aplay.write_text(f"#!/bin/sh\nprintf 'aplay|%s|%s\\n' \"$*\" \"$LIBASOUND_THREAD_SAFE\" >> {log}\n"
                     "exec cat > /dev/null\n")
    for p in (arecord, aplay):
        p.chmod(0o755)
    return log


def test_audio_pipes_follow_running(monkeypatch, tmp_path):
    log = write_fake_tools(tmp_path)
    monkeypatch.setenv("SOUNDPI_ARECORD", str(tmp_path / "arecord"))
    monkeypatch.setenv("SOUNDPI_APLAY", str(tmp_path / "aplay"))
    app = make_app()
    ba, hf, phone = linked_pair(monkeypatch, app)

    async def go():
        await bring_up(hf, phone)
        ba.objects[PCM_SRC] = pcm_props("source", False)
        ba.objects[PCM_SNK] = pcm_props("sink", False)
        ba.on_change()
        await asyncio.sleep(0.05)
        assert not hf.call.audio and not hf._procs        # Running false -> nichts starten

        ba.objects[PCM_SRC][PCM_IFACE]["Running"] = True
        ba.objects[PCM_SNK][PCM_IFACE]["Running"] = True
        ba.on_change()
        await until(lambda: hf.call.audio)
        assert len(hf._procs) == 4 and all(p.returncode is None for p in hf._procs)
        assert hf.call.codec == "mSBC"
        await until(lambda: log.exists() and len(log.read_text().splitlines()) == 4)
        lines = sorted(log.read_text().splitlines())
        fmt = "-t raw -f S16_LE -c 1 -r 16000"
        assert lines == sorted([
            f"arecord|-q -D bluealsa:DEV={ADDR},PROFILE=sco {fmt}|0",
            f"aplay|-q -D voice {fmt}|0",
            f"arecord|-q -D mic {fmt}|0",
            f"aplay|-q -D bluealsa:DEV={ADDR},PROFILE=sco {fmt}|0",
        ])
        procs = list(hf._procs)

        ba.objects[PCM_SRC][PCM_IFACE]["Running"] = False
        ba.objects[PCM_SNK][PCM_IFACE]["Running"] = False
        ba.on_change()
        await until(lambda: not hf.call.audio and not hf._procs)
        assert all(p.returncode is not None for p in procs)

        # Nochmal an, dann verschwinden die Objekte ganz
        ba.objects[PCM_SRC][PCM_IFACE]["Running"] = True
        ba.on_change()
        await until(lambda: hf.call.audio)
        procs = list(hf._procs)
        ba.objects.pop(PCM_SRC)
        ba.objects.pop(PCM_SNK)
        ba.on_change()
        await until(lambda: not hf.call.audio)
        assert all(p.returncode is not None for p in procs)
        await hf.stop()
        phone.close()

    asyncio.run(go())


def test_audio_stops_when_call_ends(monkeypatch, tmp_path):
    write_fake_tools(tmp_path)
    monkeypatch.setenv("SOUNDPI_ARECORD", str(tmp_path / "arecord"))
    monkeypatch.setenv("SOUNDPI_APLAY", str(tmp_path / "aplay"))
    app = make_app()
    ba, hf, phone = linked_pair(monkeypatch, app)

    async def go():
        await bring_up(hf, phone)
        await phone.send("+CIEV: 3,1", "RING")
        await until(lambda: hf.call.status == "incoming")
        ba.objects[PCM_SRC] = pcm_props("source", True, rate=8000)
        ba.on_change()
        await until(lambda: hf.call.audio)
        procs = list(hf._procs)
        await phone.send("+CIEV: 2,1", "+CIEV: 3,0")
        await until(lambda: hf.call.status == "active")
        # Klingeln endet mit dem Gespräch
        played = len(app.speaker.played)
        await asyncio.sleep(0.05)
        assert len(app.speaker.played) == played
        # Gespräch zu Ende -> Sprachketten werden beendet, auch wenn Running noch wahr ist
        await phone.send("+CIEV: 2,0")
        await until(lambda: hf.call.status == "idle")
        ba.objects.pop(PCM_SRC)
        await until(lambda: not hf.call.audio and all(p.returncode is not None for p in procs))
        await hf.stop()
        phone.close()

    asyncio.run(go())


# -- HTTP ---------------------------------------------------------------------------------------


def test_routes_demo():
    app = make_app(demo=True)
    ba = Bluealsa()
    hf = Handsfree(app, ba)
    app.handsfree = hf

    async def go():
        await hf.start()
        web_app = web.Application()
        web_app[SOUNDPI] = app
        web_app.add_routes(handsfree_routes)
        async with TestClient(TestServer(web_app)) as c:
            r = await c.get("/api/call")
            d = await r.json()
            assert d["available"] and d["phone"] == "Demo-Handy" and d["status"] == "idle"

            r = await c.post("/api/call/answer")
            assert r.status == 400 and (await r.json()) == {"ok": False, "message": "Kein eingehender Anruf"}

            r = await c.post("/api/call/demo", json={"status": "incoming", "number": "0301234"})
            d = await r.json()
            assert r.status == 200 and d["ok"] and d["status"] == "incoming" and d["number"] == "0301234"
            assert hf.in_call

            r = await c.post("/api/call/answer")
            d = await r.json()
            assert d["ok"] and d["status"] == "active" and d["since"] and d["audio"]

            r = await c.post("/api/call/hangup")
            d = await r.json()
            assert d["ok"] and d["status"] == "idle" and d["number"] == ""

            r = await c.post("/api/call/dial", json={"number": "x"})
            assert r.status == 400 and (await r.json())["message"] == "Ungültige Rufnummer"
            r = await c.post("/api/call/dial", json={"number": "0171 234567"})
            d = await r.json()
            assert d["ok"] and d["status"] == "outgoing" and d["number"] == "0171234567"
            r = await c.post("/api/call/hangup")
            assert (await r.json())["status"] == "idle"
            r = await c.post("/api/call/redial")
            d = await r.json()
            assert d["ok"] and d["status"] == "outgoing" and d["number"] == "0171234567"

            r = await c.post("/api/call/demo", json={"status": "kaputt"})
            assert r.status == 400
        await hf.stop()

    asyncio.run(go())


def test_routes_real_without_phone_and_missing(monkeypatch):
    app = make_app()
    ba = Bluealsa()      # nicht verbunden
    hf = Handsfree(app, ba)
    app.handsfree = hf

    async def go():
        await hf.start()
        web_app = web.Application()
        web_app[SOUNDPI] = app
        web_app.add_routes(handsfree_routes)
        async with TestClient(TestServer(web_app)) as c:
            r = await c.get("/api/call")
            d = await r.json()
            assert d["available"] is False and d["problem"] == "nicht verbunden" and d["status"] == "idle"
            r = await c.post("/api/call/hangup")
            assert r.status == 400 and (await r.json())["message"] == "Kein Handy verbunden"
            r = await c.post("/api/call/demo", json={"status": "incoming"})
            assert r.status == 400 and (await r.json())["message"] == "Nur im Demo-Modus"

            app.handsfree = None
            r = await c.get("/api/call")
            assert (await r.json())["available"] is False
            r = await c.post("/api/call/answer")
            assert r.status == 404
        await hf.stop()

    asyncio.run(go())


def test_disabled_by_config():
    app = make_app()
    app.cfg["handsfree"] = {"enabled": False}
    ba = Bluealsa()
    ba.available = True
    hf = Handsfree(app, ba)

    async def go():
        before = ba.on_change
        await hf.start()
        assert ba.on_change is before          # nichts eingehängt
        snap = hf.snapshot()
        assert snap["available"] is False and snap["problem"] == "abgeschaltet"
        with pytest.raises(CallError):
            await hf.hangup()
        await hf.stop()

    asyncio.run(go())

