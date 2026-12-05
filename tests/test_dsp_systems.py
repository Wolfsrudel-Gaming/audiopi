"""Dsp-Manager und API: Hardware-Zuordnung (set_hw), Anlagen-Profile (Systeme), Mess-Haken, robuster Start."""

import asyncio
import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from fake_camilladsp import FakeCamilla, StandInApp, make_cfg

from soundpi.appkeys import SOUNDPI
from soundpi.dsp import manager, model, schema
from soundpi.dsp.api import dsp_routes
from soundpi.dsp.manager import Dsp, DspMixer

FIXTURE = Path(__file__).parent / "fixtures" / "proc_asound"
WM = "hw:CARD=wm8960soundcard,DEV=0"


async def until(cond, timeout=4.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not cond():
        assert asyncio.get_running_loop().time() < deadline, "Zeit abgelaufen"
        await asyncio.sleep(0.01)


@pytest.fixture
def fast(monkeypatch):
    calls = []

    async def fake_run(*cmd, **kwargs):
        calls.append(cmd)
        return 0, ""
    monkeypatch.setattr(manager, "run", fake_run)
    monkeypatch.setattr(manager, "POLL_SECONDS", 0.03)
    monkeypatch.setattr(manager, "MIN_SEND_INTERVAL", 0.02)
    monkeypatch.setattr(manager, "SETTLE_SECONDS", 0.01)
    return calls


@pytest.fixture
def loop():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield loop
    loop.close()
    asyncio.set_event_loop(None)


class FakeMixer:
    def __init__(self, volume=70):
        self.volume = volume
        self.calls = []

    async def set_volume(self, percent):
        self.calls.append(percent)
        self.volume = percent
        return percent


def demo_dsp(tmp_path, **cfg_over):
    cfg = make_cfg(tmp_path)
    cfg["dsp"].update(cfg_over)
    app = StandInApp(cfg, tmp_path, demo=True)
    app.dsp = Dsp(app)
    app.mixer = FakeMixer()
    return app, app.dsp


# -- Hardware-Zuordnung ------------------------------------------------------------------------------

def test_set_hw_switches_layout_and_lowers_volume(tmp_path, fast, loop):
    app, dsp = demo_dsp(tmp_path)

    async def go():
        await dsp.start()
        assert dsp.hw["layout"] == "stereo" and dsp.hw["output"]["device"] == "hw:wm8960soundcard,0"
        assert [o["key"] for o in dsp.outputs()] == ["fl", "fr"]
        before = app.changes
        s = await dsp.set_hw({"layout": "two_way", "output": {"channels": 8, "map": [0, 1, 4, 5]}})
        assert s["hw"]["layout"] == "two_way" and dsp.layout == "two_way" and app.changes > before
        assert [o["key"] for o in dsp.outputs()] == ["wl", "wr", "tl", "tr"]
        assert dsp.conf["devices"]["playback"]["channels"] == 8 and dsp.conf["pipeline"][-1]["name"] == "to_outputs"
        assert app.mixer.calls == [30] and app.mixer.volume == 30            # vor dem Umschalten leiser
        snap = dsp.snapshot()
        assert snap["layout"] == "two_way" and snap["source"] == "player" and snap["latency_ms"] == 64.0
        assert json.loads((tmp_path / "dsp.json").read_text())["hw"]["output"]["map"] == [0, 1, 4, 5]
        # Leise genug: nicht noch weiter runter
        app.mixer.calls.clear()
        await dsp.set_hw({"source": "live", "live": {"device": WM, "chunksize": 128}})
        assert app.mixer.calls == [] and dsp.snapshot()["source"] == "live" and dsp.snapshot()["latency_ms"] < 20
        assert dsp.conf["devices"]["enable_rate_adjust"] is False
        # Ungültig: nichts ändert sich, Fehlertext kommt zurück
        hw_before, conf_before = dsp.hw, dsp.conf
        with pytest.raises(ValueError):
            await dsp.set_hw({"output": {"channels": 2}})          # two_way braucht 4
        with pytest.raises(ValueError):
            await dsp.set_hw("unsinn")
        assert dsp.hw == hw_before and dsp.conf is conf_before and dsp.problem == ""
        # Zurück auf die Vorgaben der config.toml: leere Werte
        s = await dsp.set_hw({"layout": "stereo", "source": "player", "output": {"channels": 0, "map": []}})
        assert s["hw"]["output"]["channels"] == 0 and dsp.conf["devices"]["playback"]["channels"] == 2
        assert "mixers" not in dsp.conf
        # Einstellungen überleben einen Neustart, auch das Layout
        await dsp.set_hw({"layout": "three_way"})
        await dsp.stop()
        again = Dsp(StandInApp(make_cfg(tmp_path), tmp_path, demo=True))
        assert again.layout == "three_way" and again.settings == dsp.settings and again.problem == ""
    loop.run_until_complete(go())


def test_update_rejects_settings_that_break_the_config(tmp_path, fast, loop):
    app, dsp = demo_dsp(tmp_path)

    async def go():
        await dsp.start()
        # über update() lässt sich hw auch ändern – mit derselben Prüfung
        await dsp.update({"hw": {"layout": "front_rear"}})
        assert dsp.layout == "front_rear"
        with pytest.raises(ValueError):
            await dsp.update({"hw": {"output": {"channels": 3}}})
        assert dsp.layout == "front_rear" and dsp.conf["devices"]["playback"]["channels"] == 4
        await dsp.stop()
    loop.run_until_complete(go())


def test_init_never_raises_and_reports_problem(tmp_path, fast, loop):
    # 1) dsp.json passt nicht zur Karte (Zuordnung für two_way zu kurz): Rückfall auf Stereo + Meldung
    (tmp_path / "dsp.json").write_text(json.dumps({"hw": {"layout": "two_way", "output": {"map": [0, 1]}},
                                                    "bass": 3}))
    app, dsp = demo_dsp(tmp_path)
    assert dsp.conf is not None and dsp.layout == "stereo" and dsp.settings["bass"] == 3
    assert "map" in dsp.problem and dsp.snapshot()["problem"] == dsp.problem and dsp.available is True
    # 2) Gar kein Ausgabegerät: keine Konfiguration, nicht verfügbar, aber kein Absturz
    (tmp_path / "dsp.json").unlink()
    app, dsp = demo_dsp(tmp_path, playback_device="")
    assert dsp.conf is None and dsp.available is False and "device" in dsp.problem
    snap = dsp.snapshot()
    assert snap["available"] is False and snap["latency_ms"] is None and snap["headroom_db"] == 0.0
    assert dsp.response()["left"] == [0.0] * 96 and dsp.outputs()[0]["key"] == "fl"

    async def go():
        await dsp.start()
        with pytest.raises(ValueError):
            await dsp.update({"bass": 2})      # ohne Gerät keine gültige Konfiguration
        # Gerät nachtragen heilt alles
        await dsp.set_hw({"output": {"device": "hw:DAC,0"}})
        assert dsp.conf is not None and dsp.problem == ""
        await dsp.stop()
    loop.run_until_complete(go())
    # 3) kaputte Dateien
    (tmp_path / "dsp.json").write_text("{kaputt")
    (tmp_path / "dsp-systems.json").write_text("[1, 2")
    app, dsp = demo_dsp(tmp_path)
    assert dsp.conf is not None and dsp.systems.list() == [] and dsp.settings["bass"] == 0
    # 4) unbekanntes Layout in der config.toml
    app, dsp = demo_dsp(tmp_path, layout="quadro")
    assert dsp.layout == "stereo" and "quadro" in dsp.problem and dsp.conf is not None


# -- Systeme ------------------------------------------------------------------------------------------

def test_systems_save_load_delete(tmp_path, fast, loop):
    app, dsp = demo_dsp(tmp_path)

    async def go():
        await dsp.start()
        await dsp.update({"eq": [3] * 10, "bass": 2, "delay_ms": [1, 2, 0, 0, 0, 0, 0, 0],
                          "peq": [{"freq": 100, "gain": -3, "channel": "fl"}], "crossover": {"low": {"freq": 3000}}})
        await dsp.set_hw({"layout": "two_way", "output": {"device": "hw:DAC,0", "format": "S24_3_LE"}})
        name = dsp.save_system("  Wohnzimmer  DAC ")
        assert name == "Wohnzimmer DAC"
        assert dsp.systems.list() == [{"name": "Wohnzimmer DAC", "layout": "two_way", "device": "hw:DAC,0"}]
        stored = json.loads((tmp_path / "dsp-systems.json").read_text())["systems"]["Wohnzimmer DAC"]
        assert set(stored) == set(model.SYSTEM_KEYS) and "eq" not in stored and "preset" not in stored
        assert stored["hw"]["layout"] == "two_way" and stored["delay_ms"][:2] == [1, 2] and stored["crossover"]["low"]["freq"] == 3000
        # zweites System: Auto
        await dsp.set_hw({"layout": "front_rear_sub", "output": {"device": "hw:wm8960soundcard,0", "format": "S32_LE"}})
        await dsp.update({"delay_ms": [0] * 8, "peq": [], "eq": [-3] * 10})
        dsp.save_system("Auto")
        assert [s["name"] for s in dsp.systems.list()] == ["Wohnzimmer DAC", "Auto"]
        # Laden stellt Hardware + Anlage wieder her, lässt den Geschmacks-EQ in Ruhe, dreht leiser
        app.mixer.volume, app.mixer.calls = 80, []
        s = await dsp.load_system("Wohnzimmer DAC")
        assert s["hw"]["layout"] == "two_way" and s["hw"]["output"]["format"] == "S24_3_LE" and s["eq"] == [-3] * 10
        assert s["delay_ms"][:2] == [1, 2] and s["peq"][0]["channel"] == "fl" and app.mixer.calls == [30]
        assert dsp.layout == "two_way" and dsp.conf["devices"]["playback"]["device"] == "hw:DAC,0"
        with pytest.raises(KeyError):
            await dsp.load_system("Keller")
        with pytest.raises(ValueError):
            dsp.save_system("   ")
        dsp.delete_system("Auto")
        assert [s["name"] for s in dsp.systems.list()] == ["Wohnzimmer DAC"]
        with pytest.raises(KeyError):
            dsp.delete_system("Auto")
        for i in range(model.MAX_SYSTEMS - 1):
            dsp.save_system(f"S{i}")
        with pytest.raises(ValueError):
            dsp.save_system("eins zu viel")
        await dsp.stop()
        # Systeme überleben einen Neustart
        again = Dsp(StandInApp(make_cfg(tmp_path), tmp_path, demo=True))
        assert len(again.systems.list()) == model.MAX_SYSTEMS and again.systems.get("Wohnzimmer DAC")["hw"]["layout"] == "two_way"
    loop.run_until_complete(go())


# -- Mess-Haken ---------------------------------------------------------------------------------------

def test_measure_in_demo_mode(tmp_path, fast, loop):
    app, dsp = demo_dsp(tmp_path)

    async def go():
        await dsp.start()
        await dsp.set_hw({"layout": "two_way"})
        assert dsp.outputs() == [{"index": 0, "key": "wl", "label": "Tieftöner links", "side": "left", "way": "woofer", "zone": "front"},
                                 {"index": 1, "key": "wr", "label": "Tieftöner rechts", "side": "right", "way": "woofer", "zone": "front"},
                                 {"index": 2, "key": "tl", "label": "Hochtöner links", "side": "left", "way": "tweeter", "zone": "front"},
                                 {"index": 3, "key": "tr", "label": "Hochtöner rechts", "side": "right", "way": "tweeter", "zone": "front"}]
        await dsp.measure_begin("tl", "wr", corrected=True, level_db=-25)
        assert dsp.snapshot()["measuring"] is True and dsp._measure_conf["mixers"]["measure_in"]["channels"] == {"in": 2, "out": 4}
        await dsp.measure_begin("tr")                                   # Ziel wechseln: erlaubt
        assert dsp._measure_conf["filters"]["level_3"]["parameters"]["mute"] is False
        with pytest.raises(ValueError):
            await dsp.measure_begin("sub1")
        assert dsp.snapshot()["measuring"] is True
        await dsp.measure_end()
        await dsp.measure_end()                                          # idempotent
        assert dsp.snapshot()["measuring"] is False and dsp.settings["hw"]["layout"] == "two_way"
        await dsp.stop()
    loop.run_until_complete(go())


def test_measure_against_fake_camilladsp(tmp_path, fast, loop):
    fake = FakeCamilla()
    url = loop.run_until_complete(fake.start())
    app = StandInApp(make_cfg(tmp_path, url=url, layout="stereo_sub"), tmp_path)
    app.dsp = dsp = Dsp(app)
    app.mixer = DspMixer(app.cfg, dsp)

    async def go():
        await dsp.start()
        await app.mixer.init()
        await app.mixer.set_volume(60)
        await until(lambda: dsp.snapshot()["available"] and fake.set_configs and fake.volume == dsp.volume_db)
        normal_volume = fake.volume
        assert normal_volume == app.mixer.percent_to_db(60)
        fake.log.clear()
        await dsp.measure_begin("sub1", "fl", level_db=-30.0)
        assert fake.volume == -30.0 and fake.mute is False and dsp.snapshot()["measuring"] is True
        conf = fake.config
        assert conf["mixers"]["measure_in"]["mapping"] == [
            {"dest": 0, "sources": [{"channel": 0, "gain": 0.0, "scale": "dB", "inverted": False}]},
            {"dest": 2, "sources": [{"channel": 1, "gain": 0.0, "scale": "dB", "inverted": False}]}]
        assert conf["filters"]["level_1"]["parameters"]["mute"] is True and conf["filters"]["level_3"]["parameters"]["mute"] is True
        assert conf["filters"]["level_2"]["parameters"]["mute"] is False
        assert fake.commands("SetMute")[:1] == [True] and fake.commands("SetMute")[-1] is False
        # Während der Messung: Einstellungen und Lautstärke werden gemerkt, aber nicht gesendet
        sent = len(fake.set_configs)
        await dsp.update({"bass": 4})
        await app.mixer.set_volume(80)
        await dsp.flush()
        await asyncio.sleep(0.1)
        assert len(fake.set_configs) == sent and fake.volume == -30.0 and fake.config is conf or fake.config == conf
        assert json.loads((tmp_path / "dsp.json").read_text())["bass"] == 4
        # Die Datei auf der Platte behält die normale Konfiguration (CamillaDSP-Neustart ohne Messung)
        on_disk = json.loads((tmp_path / "camilladsp.yml").read_text())
        assert "measure_in" not in on_disk.get("mixers", {}) and on_disk["filters"]["bass"]["parameters"]["gain"] == 4.0
        # Ende: normale Konfiguration mit dem neuen Bass, Lautstärke 80 %, nicht stumm
        await dsp.measure_end()
        assert fake.config == dsp.conf and fake.config["filters"]["bass"]["parameters"]["gain"] == 4.0
        assert fake.volume == app.mixer.percent_to_db(80) and fake.mute is False
        assert dsp.snapshot()["measuring"] is False and schema.check(fake.config) == []
        await dsp.measure_end()
        assert fake.volume == app.mixer.percent_to_db(80)
        # Verbindung bricht während der Messung ab: nach dem Neuverbinden gilt wieder die Mess-Konfig
        await dsp.measure_begin("fr", level_db=-40)
        assert fake.volume == -40.0
        await fake.drop_connections()
        await until(lambda: not dsp.snapshot()["available"])
        await until(lambda: dsp.snapshot()["available"] and fake.volume == -40.0 and "measure_in" in fake.config.get("mixers", {}))
        await dsp.stop()                     # stop() beendet die Messung
        assert dsp.snapshot()["measuring"] is False
    try:
        loop.run_until_complete(go())
    finally:
        loop.run_until_complete(fake.stop())


def test_measure_begin_without_camilladsp_raises(tmp_path, fast, loop):
    app = StandInApp(make_cfg(tmp_path), tmp_path)
    dsp = Dsp(app)

    async def go():
        await dsp.start()
        with pytest.raises(RuntimeError):
            await dsp.measure_begin("fl")
        await dsp.measure_end()
        await dsp.stop()
    loop.run_until_complete(go())


# -- API ----------------------------------------------------------------------------------------------

def test_api_hw_devices_and_systems(tmp_path, fast, loop, monkeypatch):
    monkeypatch.setenv("SOUNDPI_PROC_ASOUND", str(FIXTURE))
    app, dsp = demo_dsp(tmp_path)
    web_app = web.Application()
    web_app[SOUNDPI] = app
    web_app.add_routes(dsp_routes)
    client = TestClient(TestServer(web_app), loop=loop)

    async def go():
        await dsp.start()
        await client.start_server()
        d = await (await client.get("/api/dsp")).json()
        assert d["hw"]["layout"] == "stereo" and d["layouts"][0] == {"name": "stereo", "label": "Stereo", "channels": 2}
        assert [o["key"] for o in d["outputs"]] == ["fl", "fr"] and d["systems"] == []
        assert d["status"]["source"] == "player" and d["status"]["latency_ms"] == 64.0 and d["status"]["problem"] == ""
        d = await (await client.get("/api/dsp/devices")).json()
        assert [x["card"] for x in d["outputs"]] == ["wm8960soundcard", "UMC404HD"] and d["current"] == dsp.hw
        assert d["inputs"][1]["channels"] == [4]
        r = await client.post("/api/dsp/hw", json={"layout": "two_way_sub", "output": {"device": "hw:CARD=UMC404HD,DEV=0",
                                                                                   "channels": 8, "map": [0, 1, 2, 3, 4, 5]}})
        d = await r.json()
        assert r.status == 200 and d["ok"] and d["hw"]["layout"] == "two_way_sub" and len(d["outputs"]) == 6
        assert d["settings"]["hw"]["output"]["device"] == "hw:CARD=UMC404HD,DEV=0" and d["layout"] == "two_way_sub"
        assert app.mixer.calls == [30]
        r = await client.post("/api/dsp/hw", json={"output": {"channels": 4}})
        assert r.status == 400 and "error" in await r.json() and dsp.hw["output"]["channels"] == 8
        assert (await client.post("/api/dsp/hw", data="kein json")).status == 400
        assert (await client.post("/api/dsp/hw", json=[1])).status == 400
        r = await client.post("/api/dsp/system/save", json={"name": "Koffer"})
        assert (await r.json())["systems"] == [{"name": "Koffer", "layout": "two_way_sub", "device": "hw:CARD=UMC404HD,DEV=0"}]
        assert (await client.post("/api/dsp/system/save", json={})).status == 400
        await client.post("/api/dsp/hw", json={"layout": "stereo", "output": {"channels": 0, "map": []}})
        assert (await (await client.get("/api/dsp/systems")).json())["systems"][0]["name"] == "Koffer"
        r = await client.post("/api/dsp/system/load", json={"name": "Koffer"})
        d = await r.json()
        assert r.status == 200 and d["hw"]["layout"] == "two_way_sub" and d["status"]["layout"] == "two_way_sub"
        assert (await client.post("/api/dsp/system/load", json={"name": "Nix"})).status == 404
        r = await client.post("/api/dsp/system/delete", json={"name": "Koffer"})
        assert (await r.json()) == {"ok": True, "systems": []}
        assert (await client.post("/api/dsp/system/delete", json={"name": "Koffer"})).status == 404
        # Ungültige Einstellungen über POST /api/dsp -> 400 statt Absturz
        r = await client.post("/api/dsp", json={"hw": {"output": {"channels": 1}}})
        assert r.status == 400
        await client.close()
        await dsp.stop()
    loop.run_until_complete(go())
