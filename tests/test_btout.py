"""Bluetooth-Ausgang (soundpi/btout.py) ohne Hardware: nachgebautes BlueZ/bluez-alsa als
Objekt-Wörterbücher, ein Ersatz-`alsaloop`, das seine Argumente in eine Datei schreibt."""

import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

pytest.importorskip("dbus_fast")

from soundpi import config  # noqa: E402
from soundpi.appkeys import SOUNDPI  # noqa: E402
from soundpi.bluealsa import PCM_IFACE, Bluealsa  # noqa: E402
from soundpi.btout import (  # noqa: E402
    A2DP_SOURCE_UUID, AUDIO_SINK_UUID, DEMO_SPEAKER, HFP_AG_UUID, PROBLEM_MULTIROOM,
    BtOutput, BtOutputError, btout_routes,
)

SPEAKER = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
SPEAKER_ADDR = "AA:BB:CC:DD:EE:FF"
PHONE = "/org/bluez/hci0/dev_11_22_33_44_55_66"
PCM = "/org/bluealsa/hci0/dev_AA_BB_CC_DD_EE_FF/a2dpsrc/sink"
DEV = "org.bluez.Device1"
AVRCP = "0000110e-0000-1000-8000-00805f9b34fb"

FAKE_ALSALOOP = """#!/bin/sh
printf '%s\\n' "$@" > "$(dirname "$0")/argv"
exec sleep 30
"""


def pcm_props(running=False):
    return {"Device": SPEAKER, "Transport": "A2DP-source", "Mode": "sink", "Running": running,
            "Channels": 2, "Rate": 48000, "Format": 0x8210, "Volume": 0x7F7F}


class FakeBluez:
    """Nur das, was btout von der BluetoothSource braucht: `objects` und `_call`."""

    def __init__(self, bluealsa: Bluealsa, fail=False):
        self.bluealsa = bluealsa
        self.fail = fail
        self.calls = []
        self.objects = {
            SPEAKER: {DEV: {"Alias": "JBL Flip", "Address": SPEAKER_ADDR, "Paired": True, "Trusted": True,
                            "Connected": False, "UUIDs": [AUDIO_SINK_UUID, AVRCP]}},
            PHONE: {DEV: {"Alias": "Pixel 8", "Address": "11:22:33:44:55:66", "Paired": True,
                          "Trusted": True, "Connected": True, "UUIDs": [A2DP_SOURCE_UUID, HFP_AG_UUID, AVRCP]}},
            "/org/bluez/hci0": {"org.bluez.Adapter1": {"Powered": True}},
        }

    async def _call(self, dest, path, iface, member, signature="", body=None):
        self.calls.append((path, member, body or []))
        if member in ("Connect", "ConnectProfile"):
            if self.fail:
                raise RuntimeError(f"{member}: org.bluez.Error.Failed ['br-connection-page-timeout']")
            self.objects[path][DEV]["Connected"] = True
            if path == SPEAKER:
                self.bluealsa.objects[PCM] = {PCM_IFACE: pcm_props()}
                self.bluealsa.on_change()


def make_app(tmp_path: Path, monkeypatch, dsp=None, role="off", demo=False, fail=False):
    loop_bin = tmp_path / "alsaloop"
    loop_bin.write_text(FAKE_ALSALOOP)
    loop_bin.chmod(0o755)
    monkeypatch.setenv("SOUNDPI_ALSALOOP", str(loop_bin))
    monkeypatch.delenv("SOUNDPI_PROFILE", raising=False)

    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path / "data")
    cfg["audio"]["sink_conf"] = str(tmp_path / "asound-sink.conf")
    cfg["multiroom"]["role"] = role

    ba = Bluealsa()
    ba.available = True
    ba.problem = ""
    ba_calls = []

    async def ba_call(dest, path, iface, member, signature="", body=None):
        ba_calls.append((path, member, body))
        return SimpleNamespace(body=[])

    ba._call = ba_call
    ba.on_change = lambda: ba_calls.append(("on_change",))   # muss erhalten bleiben

    changes, restarts = [], []

    async def restart_audio():
        restarts.append(1)

    sp = SimpleNamespace(cfg=cfg, demo=demo, dsp=dsp, changed=lambda: changes.append(1),
                         restart_audio=restart_audio, bluetooth=FakeBluez(ba, fail=fail),
                         mixer=SimpleNamespace(volume=45, muted=False),
                         changes=changes, restarts=restarts, ba_calls=ba_calls,
                         sink=tmp_path / "asound-sink.conf", argv_file=tmp_path / "argv",
                         state=tmp_path / "data" / "bt-output.json")
    sp.btout = BtOutput(sp, ba)
    sp.btout.restart_delay = 0.1
    sp.btout.restart_gap = 0.1
    sp.btout.poll_s = 0.1
    return sp, ba


async def until(cond, timeout=5.0, what="Bedingung"):
    start = time.monotonic()
    while not cond():
        if time.monotonic() - start > timeout:
            raise AssertionError(f"{what} nicht innerhalb von {timeout} s eingetreten")
        await asyncio.sleep(0.02)


def proc_alive(bt: BtOutput) -> bool:
    return bt._proc is not None and bt._proc.returncode is None


def run(coro):
    return asyncio.run(coro)


# -- Geräte und Betriebsart ----------------------------------------------------------

def test_devices_classification(tmp_path, monkeypatch):
    sp, ba = make_app(tmp_path, monkeypatch)
    devs = sp.btout.devices()
    assert [d["name"] for d in devs] == ["JBL Flip", "Pixel 8"]    # Lautsprecher zuerst
    speaker, phone = devs
    assert speaker == {"path": SPEAKER, "name": "JBL Flip", "address": SPEAKER_ADDR, "connected": False,
                       "paired": True, "speaker": True, "phone": False}
    assert phone["phone"] and not phone["speaker"] and phone["connected"]
    # on_change von bluez-alsa wurde verkettet, nicht ersetzt
    ba.on_change()
    assert ("on_change",) in sp.ba_calls and sp.btout._wakeup.is_set()

    snap = sp.btout.snapshot()
    assert snap["available"] and snap["mode"] == "alsa" and snap["problem"] == ""
    assert not snap["active"] and snap["device"] is None and not snap["running"]
    assert len(snap["devices"]) == 2


def test_unsupported_with_multiroom_server(tmp_path, monkeypatch):
    sp, _ = make_app(tmp_path, monkeypatch, role="server")
    snap = sp.btout.snapshot()
    assert snap == {**snap, "available": False, "mode": "unsupported", "problem": PROBLEM_MULTIROOM}
    with pytest.raises(BtOutputError, match="Multiroom"):
        run(sp.btout.select(SPEAKER))
    assert sp.restarts == [] and not sp.sink.exists()


def test_disabled_and_bluealsa_missing(tmp_path, monkeypatch):
    sp, ba = make_app(tmp_path, monkeypatch)
    ba.available = False
    ba.problem = "nicht verbunden"
    snap = sp.btout.snapshot()
    assert not snap["available"] and "bluez-alsa" in snap["problem"]
    with pytest.raises(BtOutputError, match="bluez-alsa"):
        run(sp.btout.select(SPEAKER))

    sp.cfg["bluetooth"]["output"] = False
    bt = BtOutput(sp, ba)
    ba.available = True
    assert not bt.snapshot()["available"] and "abgeschaltet" in bt.snapshot()["problem"]


# -- Betriebsart "alsa" ------------------------------------------------------------------

def test_select_alsa_mode_and_off(tmp_path, monkeypatch):
    sp, ba = make_app(tmp_path, monkeypatch)
    bt = sp.btout

    async def go():
        await bt.select(SPEAKER)
        # BlueZ: Connect() auf dem Lautsprecher, nicht ConnectProfile
        assert [(p, m) for p, m, _ in sp.bluetooth.calls] == [(SPEAKER, "Connect")]
        # Senke steht auf dem Loopback-Substream 2, Dienste wurden neu gestartet
        text = sp.sink.read_text()
        assert 'card "Loopback"' in text and "subdevice 2" in text and "pcm.soundpi_sink" in text
        assert sp.restarts == [1]
        # Wahl gemerkt
        assert json.loads(sp.state.read_text()) == {"address": SPEAKER_ADDR, "path": SPEAKER}
        # Weiterleiter mit den richtigen Argumenten
        await until(sp.argv_file.exists, what="alsaloop-Start")
        assert sp.argv_file.read_text().split("\n")[:-1] == [
            "-C", "hw:Loopback,1,2", "-P", f"bluealsa:DEV={SPEAKER_ADDR},PROFILE=a2dp",
            "-c", "2", "-r", "48000", "-f", "S16_LE", "-t", "200000"]
        await until(lambda: bt.snapshot()["running"], what="running")
        snap = bt.snapshot()
        assert snap["active"] and snap["device"] == {"name": "JBL Flip", "address": SPEAKER_ADDR, "path": SPEAKER}
        assert snap["mode"] == "alsa"
        # Mixer-Lautstärke (45 %) wurde beim Start ans PCM gegeben: 45*127/100 = 57 -> 0x3939
        vol = [c for c in sp.ba_calls if len(c) == 3 and c[1] == "Set"]
        assert vol[-1][0] == PCM and vol[-1][2][1] == "Volume" and vol[-1][2][2].value == 0x3939
        assert sp.changes

        await bt.set_volume(50, False)
        vol = [c for c in sp.ba_calls if len(c) == 3 and c[1] == "Set"]
        assert vol[-1][2][2].value == (64 << 8) | 64
        await bt.set_volume(50, True)
        vol = [c for c in sp.ba_calls if len(c) == 3 and c[1] == "Set"]
        assert vol[-1][2][2].value == 0x8080

        proc = bt._proc
        await bt.off()
        assert proc.returncode is not None and bt._proc is None
        assert 'card "wm8960soundcard"' in sp.sink.read_text() and "Loopback" not in sp.sink.read_text()
        assert sp.restarts == [1, 1]
        assert not sp.state.exists()
        snap = bt.snapshot()
        assert not snap["active"] and snap["device"] is None and not snap["running"]
        await bt.stop()

    run(go())


def test_pcm_disappears_and_returns(tmp_path, monkeypatch):
    sp, ba = make_app(tmp_path, monkeypatch)
    bt = sp.btout

    async def go():
        await bt.select(SPEAKER)
        await until(lambda: bt.running and proc_alive(bt), what="Start")
        # Lautsprecher weg: PCM verschwindet -> Weiterleiter stoppt, Wahl bleibt
        ba.objects.pop(PCM)
        ba.on_change()
        await until(lambda: not bt.running and bt._proc is None, what="Stopp")
        assert bt.snapshot()["active"] and not bt.snapshot()["running"]
        assert sp.state.exists()
        # Lautsprecher zurück -> Weiterleiter läuft wieder
        sp.argv_file.unlink()
        ba.objects[PCM] = {PCM_IFACE: pcm_props()}
        ba.on_change()
        await until(lambda: bt.running and proc_alive(bt) and sp.argv_file.exists(), what="Neustart")
        await bt.off()
        await bt.stop()

    run(go())


def test_forwarder_crash_restarts(tmp_path, monkeypatch):
    sp, ba = make_app(tmp_path, monkeypatch)
    bt = sp.btout
    # Ersatz-alsaloop, das sofort stirbt und mitzählt
    (tmp_path / "alsaloop").write_text("#!/bin/sh\necho x >> \"$(dirname \"$0\")/starts\"\nexit 1\n")

    async def go():
        await bt.select(SPEAKER)
        await until(lambda: (tmp_path / "starts").exists() and
                    len((tmp_path / "starts").read_text().splitlines()) >= 3, what="Neustarts")
        await bt.off()
        await bt.stop()

    run(go())


def test_resume_after_restart(tmp_path, monkeypatch):
    sp, ba = make_app(tmp_path, monkeypatch)
    sp.state.parent.mkdir(parents=True)
    sp.state.write_text(json.dumps({"address": SPEAKER_ADDR}))
    bt = sp.btout
    bt.resume_timeout = 3.0

    async def go():
        await bt.start()
        # Noch nicht verbunden; BlueZ-Autoconnect (nachgestellt) kommt etwas später
        await asyncio.sleep(0.3)
        assert not bt.active_path
        sp.bluetooth.objects[SPEAKER][DEV]["Connected"] = True
        ba.objects[PCM] = {PCM_IFACE: pcm_props()}
        ba.on_change()
        await until(lambda: bt.active_path == SPEAKER and bt.running, what="Wiederaufnahme")
        assert "Loopback" in sp.sink.read_text() and sp.restarts == [1]
        assert sp.argv_file.exists()
        await bt.off()
        await bt.stop()

    run(go())


def test_resume_connects_itself_when_autoconnect_fails(tmp_path, monkeypatch):
    sp, ba = make_app(tmp_path, monkeypatch)
    sp.state.parent.mkdir(parents=True)
    sp.state.write_text(json.dumps({"address": SPEAKER_ADDR, "path": SPEAKER}))
    bt = sp.btout
    bt.resume_timeout = 0.3

    async def go():
        await bt.start()
        await until(lambda: bt.active_path == SPEAKER and bt.running, what="Wiederaufnahme")
        assert [(p, m) for p, m, _ in sp.bluetooth.calls] == [(SPEAKER, "Connect")]
        await bt.off()
        await bt.stop()

    run(go())


def test_start_repairs_stale_sink(tmp_path, monkeypatch):
    sp, _ = make_app(tmp_path, monkeypatch)
    sp.sink.write_text('pcm.soundpi_sink {\n type hw\n card "Loopback"\n device 0\n subdevice 2\n}\n')

    async def go():
        await sp.btout.start()
        await asyncio.sleep(0.05)
        assert 'card "wm8960soundcard"' in sp.sink.read_text() and sp.restarts == [1]

    run(go())


def test_connect_failure_leaves_chain_alone(tmp_path, monkeypatch):
    sp, _ = make_app(tmp_path, monkeypatch, fail=True)
    bt = sp.btout

    async def go():
        with pytest.raises(BtOutputError, match="JBL Flip nicht erreichbar"):
            await bt.select(SPEAKER)
        assert [(p, m) for p, m, _ in sp.bluetooth.calls] == [(SPEAKER, "Connect"), (SPEAKER, "ConnectProfile")]
        assert sp.bluetooth.calls[1][2] == [AUDIO_SINK_UUID]
        assert sp.restarts == [] and not sp.sink.exists() and not sp.state.exists()
        assert not bt.snapshot()["active"]

    run(go())


def test_phone_and_unknown_rejected(tmp_path, monkeypatch):
    sp, _ = make_app(tmp_path, monkeypatch)
    with pytest.raises(BtOutputError, match="Handy"):
        run(sp.btout.select(PHONE))
    with pytest.raises(BtOutputError, match="Unbekannt"):
        run(sp.btout.select("/org/bluez/hci0/dev_00_00_00_00_00_00"))
    assert sp.bluetooth.calls == []


# -- Betriebsart "dsp" --------------------------------------------------------------------

def test_dsp_mode_uses_output_override(tmp_path, monkeypatch):
    overrides = []

    async def set_output_override(spec):
        overrides.append(spec)

    dsp = SimpleNamespace(set_output_override=set_output_override)
    sp, ba = make_app(tmp_path, monkeypatch, dsp=dsp)
    bt = sp.btout
    assert bt.snapshot()["mode"] == "dsp"

    async def go():
        await bt.select(SPEAKER)
        assert overrides == [{"device": "hw:Loopback,0,2", "format": "S32_LE", "channels": 2}]
        assert sp.restarts == [] and not sp.sink.exists()          # asound.conf bleibt in Ruhe
        await until(sp.argv_file.exists, what="alsaloop-Start")
        argv = sp.argv_file.read_text().split("\n")[:-1]
        assert argv[argv.index("-f") + 1] == "S32_LE"
        await until(lambda: bt.running, what="running")
        # PCM einmal auf 100 % – Lautstärke bleibt im DSP
        vol = [c for c in sp.ba_calls if len(c) == 3 and c[1] == "Set"]
        assert len(vol) == 1 and vol[0][2][2].value == 0x7F7F
        await bt.off()
        assert overrides[-1] is None and sp.restarts == []
        await bt.stop()

    run(go())


# -- HTTP -----------------------------------------------------------------------------------

def test_routes(tmp_path, monkeypatch):
    sp, _ = make_app(tmp_path, monkeypatch)
    app = web.Application()
    app[SOUNDPI] = sp
    app.add_routes(btout_routes)

    async def go():
        async with TestClient(TestServer(app)) as c:
            r = await c.get("/api/bluetooth/output")
            assert r.status == 200
            snap = await r.json()
            assert snap["available"] and not snap["active"] and len(snap["devices"]) == 2

            r = await c.post("/api/bluetooth/output", json={"path": "/org/bluez/hci0/dev_00_00_00_00_00_00"})
            assert r.status == 400 and (await r.json()) == {"ok": False, "message": "Unbekanntes Bluetooth-Gerät"}
            r = await c.post("/api/bluetooth/output", json={})
            assert r.status == 400 and "path" in (await r.json())["message"]

            r = await c.post("/api/bluetooth/output", json={"path": SPEAKER})
            assert r.status == 200
            body = await r.json()
            assert body["ok"] and body["active"] and body["device"]["name"] == "JBL Flip"
            await until(sp.argv_file.exists, what="alsaloop-Start")

            r = await c.post("/api/bluetooth/output", json={"path": None})
            assert r.status == 200 and not (await r.json())["active"]

            r = await c.post("/api/bluetooth/output", json={"path": SPEAKER})
            assert (await r.json())["active"]
            r = await c.post("/api/bluetooth/output", json={"off": True})
            assert r.status == 200 and not (await r.json())["active"]
            assert sp.restarts == [1, 1, 1, 1]
            await sp.btout.stop()

    run(go())


# -- Demo ------------------------------------------------------------------------------------

def test_demo_mode(tmp_path, monkeypatch):
    sp, _ = make_app(tmp_path, monkeypatch, role="server", demo=True)   # Rolle egal im Demo-Modus
    bt = sp.btout

    async def go():
        await bt.start()
        snap = bt.snapshot()
        assert snap["available"] and snap["mode"] == "alsa" and not snap["active"]
        assert [d["name"] for d in snap["devices"]] == ["JBL Flip", "Pixel 8"]
        with pytest.raises(BtOutputError, match="Handy"):
            await bt.select("/demo/dev")
        await bt.select(DEMO_SPEAKER)
        snap = bt.snapshot()
        assert snap["active"] and snap["running"] and snap["device"]["name"] == "JBL Flip"
        assert snap["devices"][0]["connected"]
        assert sp.restarts == [] and not sp.argv_file.exists() and not sp.state.exists()
        await bt.set_volume(30)
        await bt.off()
        assert not bt.snapshot()["active"] and len(sp.changes) == 2

    run(go())


def test_without_bluealsa(tmp_path, monkeypatch):
    """Der Core gibt im Demo-Betrieb (und ohne dbus-fast) None herein – nichts darf brechen."""
    sp, _ = make_app(tmp_path, monkeypatch, demo=True)
    bt = BtOutput(sp, None)
    assert bt.snapshot()["available"] and [d["name"] for d in bt.snapshot()["devices"]] == ["JBL Flip", "Pixel 8"]
    run(bt.select(DEMO_SPEAKER))
    assert bt.snapshot()["running"]

    sp, _ = make_app(tmp_path, monkeypatch)
    bt = BtOutput(sp, None)
    snap = bt.snapshot()
    assert not snap["available"] and "bluez-alsa" in snap["problem"] and snap["mode"] == "alsa"
    with pytest.raises(BtOutputError, match="bluez-alsa"):
        run(bt.select(SPEAKER))
    run(bt.set_volume(40))
    run(bt.start())
    run(bt.stop())
