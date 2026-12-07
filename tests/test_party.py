"""Party-Modus (ein Schalter für Beamer, Auto-DJ, Wunschbox), Beamer-Boost, Energie-Kurve, Kinder-Ruhebild."""
import asyncio
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.core import make_app
from soundpi.intents import parse
from soundpi.sidecar import DEMO, ENERGY_STEP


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


def test_party_on_off_restores(env):
    c, loop, sp, tmp = env

    async def go():
        # Ausgangslage: Beamer auf Tunnel/warm, Wunschbox zu, Auto-DJ aus
        await c.post("/api/screen", json={"visual": "tunnel", "theme": "warm", "intensity": 0.8, "wishes": False})
        await c.post("/api/wishes/settings", json={"enabled": False})
        await c.post("/api/sidecar/autodj", json={"on": False})
        st = await (await c.get("/api/state")).json()
        assert st["party"] == {"on": False, "since": 0.0} and st["screen"]["party"] is False
        r = await (await c.post("/api/party", json={"on": True})).json()
        assert r["on"] and r["since"] > 0
        assert r["screen"]["party"] is True and r["screen"]["intensity"] == 1.4 and r["screen"]["wishes"] is True
        assert r["screen"]["visual"] == "tunnel" and r["screen"]["theme"] == "warm"   # Wahl bleibt
        assert r["autodj"]["on"] is True and r["wishes"]["enabled"] is True
        saved = json.loads((tmp / "party.json").read_text())
        assert saved["on"] and saved["before"]["screen"]["intensity"] == 0.8 and saved["before"]["wishes"] is False
        # nochmal „an“ überschreibt den gemerkten Zustand nicht
        await c.post("/api/party", json={"on": True, "visual": "rings"})
        assert json.loads((tmp / "party.json").read_text())["before"]["screen"]["visual"] == "tunnel"
        assert sp.screen.settings["visual"] == "rings"
        # aus → alles wie vorher
        r = await (await c.post("/api/party", json={"on": False})).json()
        assert r["on"] is False
        s = sp.screen.settings
        assert s["party"] is False and s["visual"] == "tunnel" and s["intensity"] == 0.8 and s["wishes"] is False
        assert sp.wishes.settings["enabled"] is False and sp.sidecar.autodj_snapshot()["on"] is False
        assert json.loads((tmp / "party.json").read_text())["before"] == {}
        # aus ohne an: nichts passiert
        await c.post("/api/party", json={"on": False})
        assert sp.screen.settings["visual"] == "tunnel"
        g = await (await c.get("/api/party")).json()
        assert g["on"] is False and "screen" in g

    loop.run_until_complete(go())


def test_party_survives_restart(tmp_path):
    from soundpi.party import Party

    class App:
        cfg = {"general": {"data_dir": str(tmp_path)}}

    (tmp_path / "party.json").write_text(json.dumps({"on": True, "since": 5.0, "before": {"wishes": True}}))
    p = Party(App())
    assert p.brief() == {"on": True, "since": 5.0}
    (tmp_path / "party.json").write_text("{kaputt")
    assert Party(App()).brief()["on"] is False


@pytest.mark.parametrize("text,on", [
    ("party", True),
    ("partymodus an", True),
    ("mach den party-modus an", True),
    ("lass uns feiern", True),
    ("party aus", False),
    ("partymodus beenden", False),
    ("die party ist vorbei", False),
])
def test_party_intents(text, on):
    i = parse(text)
    assert i.name == "party" and i.slots == {"on": on}


def test_party_assistant_reply(env):
    c, loop, sp, tmp = env

    async def go():
        _, reply = await sp.assistant.handle("party an")
        assert reply.startswith("Party-Modus an: Beamer auf Party, Auto-DJ an, Wunschbox offen")
        assert sp.party.brief()["on"]
        _, reply = await sp.assistant.handle("party aus")
        assert reply == "Party-Modus aus, alles wie vorher."
        assert not sp.party.brief()["on"]

    loop.run_until_complete(go())


def test_screen_new_settings_and_contrast_theme(env):
    c, loop, sp, tmp = env

    async def go():
        s = await (await c.get("/api/screen")).json()
        assert s["boost"] is False and s["kids_calm"] is True and s["energy"] is True and s["party"] is False
        assert "contrast" in s["themes"]
        s = await (await c.post("/api/screen", json={"boost": 1, "kids_calm": False, "energy": False, "theme": "contrast"})).json()
        assert s["boost"] is True and s["kids_calm"] is False and s["energy"] is False and s["theme"] == "contrast"
        saved = json.loads((tmp / "screen.json").read_text())
        assert saved["boost"] is True and saved["theme"] == "contrast"
        st = await (await c.get("/api/state")).json()
        assert st["screen"]["boost"] is True

    loop.run_until_complete(go())


def test_energy_curve_and_levels(env):
    c, loop, sp, tmp = env
    sc = sp.sidecar
    file = "Die Wellenreiter/Küstenstraße/Morgenlicht.flac"
    curve = DEMO[file]["energy"]
    assert len(curve) == int(214 / ENERGY_STEP) and all(5 <= v <= 100 for v in curve)
    assert curve[0] < curve[len(curve) // 2]                      # Intro leiser als Mitte
    e0 = sc.energy_at(file, 0.0)
    assert e0 and 0 < e0["energy"] < 0.7 and e0["step"] == ENERGY_STEP and e0["in_step"] == 0
    e_mid = sc.energy_at(file, 100.0)
    assert e_mid["energy"] > e0["energy"] and e_mid["in_step"] == 0
    assert sc.energy_at(file, 9999.0)["energy"] == curve[-1] / 100   # über das Ende hinaus: letzter Wert
    assert sc.energy_at("", 1.0) is None and sc.energy_at("gibtsnicht.flac", 1.0) is None
    # Karaoke-Fassung nutzt die Kurve des Originals
    assert sc.energy_at("Die Wellenreiter/Küstenstraße/Morgenlicht.karaoke.mp3", 100.0) == e_mid
    # Blick nach vorn: beim Aufbau ist `ahead` höher als `energy`, `rise` positiv
    rising = [t for t in range(0, 214, 2) if (e := sc.energy_at(file, float(t))) and e["rise"] > 0.05]
    assert rising, "Demo-Kurve hat keinen Aufbau"

    async def go():
        await c.post("/api/player/play", json={})
        lv = await sp.screen.levels()
        assert lv["playing"] and "energy" in lv and "build" in lv and "ahead" in lv and isinstance(lv["drop"], bool)
        assert 0 <= lv["energy"] <= 1 and 0 <= lv["build"] <= 1
        # Energie aus → keine Felder
        sp.screen.update({"energy": False})
        lv = await sp.screen.levels()
        assert "energy" not in lv
        sp.screen.update({"energy": True})
        # ein deutlicher Sprung am Abschnittsanfang gilt als Drop
        sp.screen._energy_prev = 0.2
        sp.sidecar.energy_at = lambda f, t, ahead=8.0: {"energy": 0.9, "ahead": 0.9, "rise": 0.0, "step": 2.0, "in_step": 0.1}
        lv = await sp.screen.levels()
        assert lv["drop"] is True
        sp.sidecar.energy_at = lambda f, t, ahead=8.0: {"energy": 0.9, "ahead": 0.9, "rise": 0.0, "step": 2.0, "in_step": 1.0}
        lv = await sp.screen.levels()
        assert lv["drop"] is False and sp.screen._energy_prev == 0.9

    loop.run_until_complete(go())
