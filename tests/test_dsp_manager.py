"""Dsp und DspMixer: Demo-Modus und gegen das nachgebaute CamillaDSP."""

import asyncio
import json

import pytest
from fake_camilladsp import FakeCamilla, StandInApp, make_cfg

from soundpi.dsp import build, manager, model, schema
from soundpi.dsp.manager import Dsp, DspMixer


async def until(cond, timeout=4.0):
    """Warten, bis die Bedingung gilt (sonst schlägt der Test fehl)."""
    deadline = asyncio.get_running_loop().time() + timeout
    while not cond():
        assert asyncio.get_running_loop().time() < deadline, "Zeit abgelaufen"
        await asyncio.sleep(0.01)


@pytest.fixture
def fast(monkeypatch):
    """Kurze Wartezeiten und aufgezeichnete Systembefehle (amixer, sudo systemctl)."""
    calls = []

    async def fake_run(*cmd, **kwargs):
        calls.append(cmd)
        return 0, ""
    monkeypatch.setattr(manager, "run", fake_run)
    monkeypatch.setattr(manager, "POLL_SECONDS", 0.03)
    monkeypatch.setattr(manager, "MIN_SEND_INTERVAL", 0.05)
    monkeypatch.setattr(manager, "SETTLE_SECONDS", 0.01)
    return calls


@pytest.fixture
def demo(tmp_path, fast):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    app = StandInApp(make_cfg(tmp_path), tmp_path, demo=True)
    app.dsp = Dsp(app)
    loop.run_until_complete(app.dsp.start())
    yield loop, app, app.dsp, tmp_path
    loop.run_until_complete(app.dsp.stop())
    loop.close()
    asyncio.set_event_loop(None)


@pytest.fixture
def live(tmp_path, fast):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    fake = FakeCamilla()
    url = loop.run_until_complete(fake.start())
    app = StandInApp(make_cfg(tmp_path, url=url), tmp_path)
    app.dsp = Dsp(app)
    app.mixer = DspMixer(app.cfg, app.dsp)
    yield loop, app, app.dsp, fake, tmp_path, fast
    loop.run_until_complete(app.dsp.stop())
    loop.run_until_complete(fake.stop())
    loop.close()
    asyncio.set_event_loop(None)


# -- Demo-Modus -----------------------------------------------------------------------------------

def test_demo_mode_works_without_camilladsp(demo):
    loop, app, dsp, tmp = demo

    async def go():
        snap = dsp.snapshot()
        assert snap["available"] is True and snap["state"] == "Running" and snap["preset"] == "neutral"
        assert snap["clipped"] == 0 and snap["loudness"] is True and snap["speed_db"] == 0.0
        assert snap["layout"] == "stereo" and snap["headroom_db"] == -1.1 and snap["test"] is None
        assert snap["source"] == "player" and snap["latency_ms"] == 64.0 and snap["problem"] == ""
        assert {"available", "state", "version", "preset", "clipped", "loudness", "volume_db",
                "speed_db"} <= set(snap)
        json.dumps(snap)
        assert dsp.client is None

        eq = [0, 0, 4, 0, 0, 0, 0, 0, 0, 0]
        s = await dsp.update({"eq": eq, "loudness": {"low_boost": 8}})
        assert s["eq"] == eq and s["loudness"] == {"enabled": True, "reference_db": -15, "low_boost": 8, "high_boost": 4}
        assert s["preset"] == "" and dsp.snapshot()["preset"] == ""        # von Hand verändert
        assert app.changes == 1
        r = dsp.response()
        assert len(r["freqs"]) == len(r["left"]) == len(r["right"]) == 96
        assert max(r["left"]) == pytest.approx(4.0, abs=0.2) and r["headroom_db"] == -5.1
        assert dsp.response() is r                                         # nur einmal gerechnet
        await dsp.flush()
        assert json.loads((tmp / "dsp.json").read_text()) == dsp.settings
        assert not (tmp / "camilladsp.yml").exists()                       # Demo schreibt keine DSP-Konfig
        assert [p.name for p in tmp.iterdir()] == ["dsp.json"]             # keine temporären Reste

        s2 = await dsp.update({"eq": eq})                                  # nichts geändert
        assert s2 == s and app.changes == 1
        with pytest.raises(ValueError):
            await dsp.update("laut")
        s["eq"][0] = 99                                                    # Kopie, nicht das Original
        assert dsp.settings["eq"][0] == 0
    loop.run_until_complete(go())


def test_presets_touch_only_taste(demo):
    loop, app, dsp, tmp = demo

    async def go():
        car = {"balance": -3, "highpass": {"enabled": True, "freq": 120}, "delay_ms": [1.5, 0, 0, 0],
               "peq": [{"freq": 2500, "gain": -4, "q": 2}], "gain_db": [-2, 0, 0, 0]}
        await dsp.update(car)
        assert dsp.settings["preset"] == "neutral"            # Fahrzeugwerte lassen das Preset stehen
        s = await dsp.load_preset("stimme")
        assert s["preset"] == "stimme" and s["bass"] == -4 and s["loudness"]["enabled"] is False
        assert s["eq"] == model.Presets("/x").get("stimme")["eq"]
        assert s["balance"] == -3 and s["highpass"]["freq"] == 120 and s["delay_ms"][0] == 1.5
        assert s["peq"][0]["freq"] == 2500 and s["gain_db"][0] == -2
        assert dsp.snapshot()["loudness"] is False
        with pytest.raises(KeyError):
            await dsp.load_preset("gibt es nicht")

        await dsp.update({"bass": 2})
        assert dsp.settings["preset"] == ""
        assert await dsp.save_preset(" Mein Klang ") == "Mein Klang"
        assert dsp.settings["preset"] == "Mein Klang"
        assert {"name": "Mein Klang", "label": "Mein Klang", "builtin": False} in dsp.presets.list()
        with pytest.raises(ValueError):
            await dsp.save_preset("neutral")
        await dsp.load_preset("neutral")
        assert dsp.settings["bass"] == 0
        await dsp.load_preset("Mein Klang")
        assert dsp.settings["bass"] == 2 and dsp.settings["eq"] == s["eq"] and dsp.settings["balance"] == -3
        await dsp.flush()
        assert json.loads((tmp / "dsp.json").read_text())["preset"] == "Mein Klang"
        assert json.loads((tmp / "dsp-presets.json").read_text())["presets"][0]["name"] == "Mein Klang"

        await dsp.delete_preset("Mein Klang")
        assert dsp.settings["preset"] == "" and dsp.settings["bass"] == 2  # Klang bleibt, Name weg
        with pytest.raises(KeyError):
            await dsp.delete_preset("Mein Klang")
        with pytest.raises(ValueError):
            await dsp.delete_preset("neutral")
    loop.run_until_complete(go())


def test_reset(demo):
    loop, app, dsp, tmp = demo

    async def go():
        changed = {"bass": 5, "eq": [1] * 10, "balance": 4, "peq": [{"freq": 100, "gain": -3}],
                   "limiter": {"clip_db": -3}, "headroom": -6, "highpass": {"enabled": True}}
        await dsp.update(changed)
        await dsp.reset("eq")
        assert dsp.settings["bass"] == 0 and dsp.settings["eq"] == [0] * 10 and dsp.settings["preset"] == "neutral"
        assert dsp.settings["balance"] == 4 and dsp.settings["peq"] and dsp.settings["headroom"] == -6
        await dsp.update({"bass": 5})
        await dsp.reset("car")
        assert dsp.settings["bass"] == 5 and dsp.settings["preset"] == ""
        assert {k: dsp.settings[k] for k in model.CAR_KEYS} == {k: model.defaults()[k] for k in model.CAR_KEYS}
        await dsp.update(changed)
        await dsp.reset("all")
        assert dsp.settings == model.defaults()
        with pytest.raises(ValueError):
            await dsp.reset("alles")
    loop.run_until_complete(go())


def test_settings_survive_restart_and_broken_file(tmp_path, fast):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async def go():
        app = StandInApp(make_cfg(tmp_path), tmp_path, demo=True)
        dsp = Dsp(app)
        await dsp.update({"treble": 3, "peq": [{"type": "Notch", "freq": 120, "q": 5}]})
        await dsp.stop()                                      # stop() speichert Ausstehendes
        again = Dsp(StandInApp(make_cfg(tmp_path), tmp_path, demo=True))
        assert again.settings == dsp.settings and again.settings["treble"] == 3
        (tmp_path / "dsp.json").write_text("{ kaputt")
        fresh = Dsp(StandInApp(make_cfg(tmp_path), tmp_path, demo=True)).settings
        assert fresh == model.defaults(model.hw_from_config(make_cfg(tmp_path)["dsp"]))
        assert fresh["hw"]["output"]["device"] == "hw:wm8960soundcard,0" and fresh["hw"]["layout"] == "stereo"
        # unbekanntes Layout in der config.toml -> stereo statt Absturz
        cfg = make_cfg(tmp_path, layout="quadro")
        assert Dsp(StandInApp(cfg, tmp_path, demo=True)).layout == "stereo"
    loop.run_until_complete(go())
    loop.close()
    asyncio.set_event_loop(None)


# -- gegen das nachgebaute CamillaDSP ---------------------------------------------------------------

def test_start_connects_and_pushes_config(live):
    loop, app, dsp, fake, tmp, calls = live

    async def go():
        assert dsp.snapshot()["available"] is False and dsp.snapshot()["state"] == "offline"
        await dsp.start()
        # Die Datei steht sofort da – CamillaDSP soll auch ohne soundpi-core damit starten können
        on_disk = json.loads((tmp / "camilladsp.yml").read_text())
        assert on_disk == dsp.conf and schema.check(on_disk) == []
        await until(lambda: fake.set_configs)
        assert fake.config == dsp.conf
        snap = dsp.snapshot()
        assert snap["available"] is True and snap["state"] == "Running" and snap["version"] == "4.1.3"
        assert app.changes >= 1
        st = dsp.status()
        await until(lambda: dsp.status()["rate_adjust"] == 1.0)
        assert dsp.status()["buffer_level"] == 2048 and dsp.status()["peak_db"] == -12.0
        assert set(snap) < set(st)
    loop.run_until_complete(go())


def test_update_writes_files_and_sends_config(live):
    loop, app, dsp, fake, tmp, calls = live

    async def go():
        await dsp.start()
        await until(lambda: fake.set_configs)
        fake.log.clear()
        eq = [0, 0, 2, 0, 0, 0, 0, 0, 0, 0]
        await dsp.update({"eq": eq})
        await dsp.flush()
        assert json.loads((tmp / "dsp.json").read_text())["eq"] == eq
        disk = json.loads((tmp / "camilladsp.yml").read_text())
        assert disk["filters"]["eq_3"]["parameters"]["gain"] == 2.0 and disk == dsp.conf
        assert fake.config == dsp.conf and fake.config["filters"]["headroom"]["parameters"]["gain"] == -3.1
        # kleiner Schritt am Schieberegler: ohne Stummschalten
        assert ("SetMute", True) not in fake.log
        assert sorted(p.name for p in tmp.iterdir()) == ["camilladsp.yml", "dsp.json"]

        # Preset-Wechsel: erst stumm, dann Konfig, dann wieder laut
        fake.log.clear()
        await dsp.load_preset("bass")
        await dsp.flush()
        order = [c for c in fake.log if isinstance(c, tuple) and c[0] in ("SetMute", "SetConfigJson")]
        assert [c[0] for c in order] == ["SetMute", "SetConfigJson", "SetMute"]
        assert order[0][1] is True and order[2][1] is False and fake.mute is False
        assert fake.config["filters"]["bass"]["parameters"]["gain"] == 5.0

        # großer Sprung an einem Band, neue Frequenz, neue Laufzeit -> ebenfalls stumm umschalten
        for patch in ({"eq": [0, 0, 9, 0, 0, 0, 0, 0, 0, 0]}, {"highpass": {"enabled": True}},
                      {"highpass": {"freq": 150}}, {"delay_ms": [2, 0, 0, 0]},
                      {"peq": [{"freq": 3000, "gain": -2, "q": 2}]}):
            fake.log.clear()
            await dsp.update(patch)
            await dsp.flush()
            assert ("SetMute", True) in fake.log and fake.mute is False, patch
            assert fake.config == dsp.conf
        # kleine Schritte bei Balance und PEQ-Pegel: ohne Stummschalten
        for patch in ({"balance": 1}, {"peq": [{"freq": 3000, "gain": -3, "q": 2}]}, {"bass": 4}):
            fake.log.clear()
            await dsp.update(patch)
            await dsp.flush()
            assert ("SetMute", True) not in fake.log and fake.config == dsp.conf, patch
        # Namen speichern ändert die Konfiguration nicht -> nichts zu senden
        fake.log.clear()
        await dsp.save_preset("Test")
        await dsp.flush()
        assert not fake.commands("SetConfigJson")
    loop.run_until_complete(go())


def test_updates_are_debounced(live, monkeypatch):
    loop, app, dsp, fake, tmp, calls = live
    monkeypatch.setattr(manager, "MIN_SEND_INTERVAL", 0.2)

    async def go():
        await dsp.start()
        await until(lambda: fake.set_configs)
        fake.set_configs.clear()
        start = loop.time()
        for i in range(40):                                   # Finger zieht am Regler: 40 Werte in 0,4 s
            await dsp.update({"bass": -8 + i * 0.5})
            await asyncio.sleep(0.01)
        await dsp.flush()
        elapsed = loop.time() - start
        assert 1 <= len(fake.set_configs) <= elapsed / 0.2 + 2      # höchstens ~5 pro Sekunde
        assert fake.config["filters"]["bass"]["parameters"]["gain"] == 11.5      # der letzte Wert kommt an
        assert json.loads((tmp / "dsp.json").read_text())["bass"] == 11.5
    loop.run_until_complete(go())


def test_rate_limit_and_rejected_config(live):
    loop, app, dsp, fake, tmp, calls = live

    async def go():
        await dsp.start()
        await until(lambda: fake.set_configs)
        fake.rate_limit = 2                                   # Warteschlange von CamillaDSP voll
        await dsp.update({"treble": 1.5})
        await dsp.flush()
        assert fake.config["filters"]["treble"]["parameters"]["gain"] == 1.5
        assert len(fake.commands("SetConfigJson")) >= 4
        # Lehnt CamillaDSP eine Konfiguration ab, bleibt der Dienst am Leben und meldet den Fehler
        dsp.conf = {**dsp.conf, "unbekannt": 1}
        dsp._schedule()
        await dsp.flush()
        assert "ConfigReadError" in dsp.status()["error"] and dsp.snapshot()["available"] is True
        await dsp.update({"treble": 2})
        await dsp.flush()
        assert dsp.status()["error"] == "" and fake.config["filters"]["treble"]["parameters"]["gain"] == 2.0
    loop.run_until_complete(go())


def test_reconnect_pushes_current_state(live):
    loop, app, dsp, fake, tmp, calls = live

    async def go():
        await dsp.start()
        await app.mixer.init()
        await app.mixer.set_volume(60)
        await until(lambda: fake.set_configs and fake.volume == app.mixer.percent_to_db(60))
        port = fake.port
        await fake.stop()                                     # CamillaDSP stürzt ab ...
        await until(lambda: dsp.snapshot()["available"] is False)
        assert dsp.snapshot()["state"] == "offline"
        await app.mixer.set_volume(40)                        # ... währenddessen wird bedient
        await dsp.update({"bass": 3})
        await dsp.flush()
        assert json.loads((tmp / "camilladsp.yml").read_text())["filters"]["bass"]["parameters"]["gain"] == 3.0
        fake.volume, fake.config, fake.set_configs = -40.0, None, []      # ... und startet neu (-g-40)
        await fake.start(port)
        await until(lambda: fake.set_configs and dsp.snapshot()["available"])
        assert fake.volume == app.mixer.percent_to_db(40)
        assert fake.config == dsp.conf and fake.config["filters"]["bass"]["parameters"]["gain"] == 3.0
    loop.run_until_complete(go())


def test_connection_lost_while_muted_for_a_switch(live):
    """Reißt die Verbindung mitten im stummen Umschalten ab, darf CamillaDSP danach nicht stumm
    bleiben und muss den letzten Stand bekommen – und die Lautstärke bleibt, wo sie war."""
    loop, app, dsp, fake, tmp, calls = live

    async def go():
        await dsp.start()
        await app.mixer.init()
        await app.mixer.set_volume(50)
        await until(lambda: fake.set_configs and fake.volume == app.mixer.percent_to_db(50))
        sent = len(fake.set_configs)
        task = asyncio.create_task(dsp.load_preset("bass"))   # großer Sprung -> erst stumm
        await until(lambda: fake.mute is True)
        await fake.drop_connections()
        await task
        await dsp.flush()
        await until(lambda: dsp.snapshot()["available"] and len(fake.set_configs) > sent
                    and fake.mute is False)
        assert fake.set_configs[-1] == dsp.conf and dsp.settings["preset"] == "bass"
        assert fake.volume == app.mixer.percent_to_db(50)
        assert json.loads((tmp / "camilladsp.yml").read_text()) == dsp.conf
    loop.run_until_complete(go())


def test_poll_reports_state_and_clipping(live):
    loop, app, dsp, fake, tmp, calls = live

    async def go():
        await dsp.start()
        await until(lambda: dsp.snapshot()["available"])
        changes = app.changes
        await asyncio.sleep(0.15)
        assert app.changes == changes                         # nichts geändert -> keine Meldung
        fake.clipped, fake.state = 7, "Stalled"
        await until(lambda: dsp.snapshot()["clipped"] == 7 and dsp.snapshot()["state"] == "Stalled")
        assert app.changes > changes
        await dsp.reset_clipped()
        assert fake.clipped == 0 and dsp.snapshot()["clipped"] == 0
        # Limiter spricht an: Spitzenpegel an der Schwelle (-1 dB) – der Zähler von CamillaDSP bleibt 0
        fake.state, fake.peak = "Running", [-1.0, -7.0]
        await until(lambda: dsp.snapshot()["limited"] >= 2)
        assert dsp.snapshot()["clipped"] == 0
        fake.peak = [-3.0, -3.0]
        await dsp.reset_clipped()
        await asyncio.sleep(0.1)
        assert dsp.snapshot()["limited"] == 0
    loop.run_until_complete(go())


def test_rate_adjust_watchdog_restarts_in_pause(live, monkeypatch):
    loop, app, dsp, fake, tmp, calls = live
    monkeypatch.setattr(manager, "STUCK_SECONDS", 0.15)

    async def go():
        app.playing = True
        fake.rate_adjust = 0.0                                # Startwert: noch nie geregelt
        await dsp.start()
        await until(lambda: dsp.status()["rate_adjust"] == 0.0)
        await asyncio.sleep(0.3)
        fake.rate_adjust = 1.0031                             # normale Regelung
        await asyncio.sleep(0.3)
        assert not calls and not dsp._restart_pending
        fake.rate_adjust = 0.995                              # am Anschlag
        await until(lambda: dsp._restart_pending)
        await asyncio.sleep(0.1)
        assert not calls                                      # Musik läuft: nicht unterbrechen
        fake.state = "Stalled"                                # Pause: Wert bleibt stehen, Vormerkung auch
        app.playing = False
        await until(lambda: calls)
        assert calls == [("sudo", "-n", "/usr/bin/systemctl", "restart", "soundpi-camilladsp")]
        assert dsp.status()["restarts"] == 1
        fake.state = "Running"                                # hängt weiter: nicht sofort noch einmal
        await asyncio.sleep(0.4)
        assert len(calls) == 1
    loop.run_until_complete(go())


def test_watchdog_logic():
    class App:
        cfg = None
        playing = False

        def is_playing(self):
            return self.playing

    dsp = Dsp.__new__(Dsp)
    dsp.app, dsp.state = App(), "Running"
    dsp._stuck_since, dsp._restart_pending, dsp._last_restart = None, False, 0.0
    dsp.signals = type("S", (), {"active": None})()
    for rate in (None, 0.0, 1.0, 0.9952, 1.0048):
        dsp.rate_adjust = rate
        assert dsp._watch_rate(1000.0) is False and dsp._stuck_since is None
    for rate in (0.995, 0.9951, 1.0049, 1.005):
        dsp._stuck_since, dsp._restart_pending = None, False
        dsp.rate_adjust = rate
        assert dsp._watch_rate(10.0) is False                 # erst seit eben
        assert dsp._watch_rate(10.0 + manager.STUCK_SECONDS - 1) is False
        assert dsp._watch_rate(10.0 + manager.STUCK_SECONDS) is True
    dsp.rate_adjust = 1.001                                   # erholt sich von selbst
    assert dsp._watch_rate(500.0) is False and not dsp._restart_pending
    dsp.rate_adjust = 1.005
    dsp._watch_rate(600.0)
    dsp._last_restart = 600.0 + manager.STUCK_SECONDS - 10    # vor kurzem schon neu gestartet
    assert dsp._watch_rate(600.0 + manager.STUCK_SECONDS) is False
    assert dsp._watch_rate(600.0 + manager.STUCK_SECONDS + manager.RESTART_COOLDOWN) is True
    dsp.signals.active = {"signal": "pink"}                   # Testsignal läuft: nicht stören
    assert dsp._watch_rate(9999.0) is False


def test_is_big():
    from soundpi import config

    def conf(**s):
        return build.build_config(model.merge(model.defaults(), s), config.defaults("car")["dsp"])
    base = conf()
    assert Dsp._is_big(None, base) is False and Dsp._is_big(base, conf()) is False
    assert Dsp._is_big(base, conf(bass=3)) is False and Dsp._is_big(base, conf(bass=3.5)) is True
    assert Dsp._is_big(base, conf(balance=3)) is False and Dsp._is_big(base, conf(balance=4)) is True
    assert Dsp._is_big(base, conf(loudness={"low_boost": 12})) is False       # nur der Loudness-Filter
    assert Dsp._is_big(base, conf(limiter={"clip_db": -6})) is False          # Headroom 5 dB tiefer
    assert Dsp._is_big(base, conf(limiter={"clip_db": -9})) is True           # Headroom springt um 8 dB
    assert Dsp._is_big(base, conf(subsonic={"enabled": True})) is True        # Pipeline ändert sich
    assert Dsp._is_big(base, conf(subsonic={"freq": 40})) is True
    assert Dsp._is_big(base, conf(delay_ms=[0.5, 0, 0, 0])) is True


# -- DspMixer ---------------------------------------------------------------------------------------

def test_mixer_percent_and_db(live):
    loop, app, dsp, fake, tmp, calls = live
    mixer = app.mixer
    assert mixer.percent_to_db(1) == -49.5 and mixer.percent_to_db(100) == 0.0
    assert mixer.percent_to_db(50) == -25.0 and mixer.percent_to_db(99) == -0.5
    assert mixer.percent_to_db(0) == -49.5 and mixer.percent_to_db(500) == 0.0
    assert all(mixer.db_to_percent(mixer.percent_to_db(p)) == p for p in range(1, 101))
    assert mixer.db_to_percent(-200) == 1 and mixer.db_to_percent(20) == 100
    # dieselbe Schnittstelle wie soundpi.audio.Mixer
    from soundpi.audio import Mixer
    for name in ("volume", "muted", "max_volume"):
        assert hasattr(mixer, name)
    for name in ("init", "set_volume", "change", "set_muted", "duck"):
        assert asyncio.iscoroutinefunction(getattr(mixer, name)) and hasattr(Mixer, name)
    assert mixer.volume == app.cfg["audio"]["start_volume"] and mixer.muted is False and mixer.max_volume == 100
    cfg = make_cfg(tmp)
    cfg["dsp"].update(min_db=-30.0, max_db=-6.0)
    other = DspMixer(cfg, dsp)
    assert other.percent_to_db(1) == -30.0 and other.percent_to_db(100) == -6.0
    cfg["dsp"].update(min_db=0.0, max_db=0.0)                 # unsinnige Einstellung -> kein Absturz
    assert DspMixer(cfg, dsp).percent_to_db(1) == -49.5


def test_mixer_controls_main_fader(live):
    loop, app, dsp, fake, tmp, calls = live
    mixer = app.mixer

    async def go():
        # CamillaDSP noch nicht verbunden: Zielwert merken
        await mixer.init()
        assert calls == [("amixer", "-q", "-M", "-c", "Loopback", "sset", "Soundpi Music", "100%")]
        assert await mixer.set_volume(70) == 70
        assert fake.volume == -40.0 and dsp.snapshot()["volume_db"] == mixer.percent_to_db(70)
        await dsp.start()
        await until(lambda: fake.volume == mixer.percent_to_db(70))      # beim Verbinden gesetzt
        assert fake.mute is False

        assert await mixer.set_volume(50) == 50
        assert fake.volume == -25.0 and dsp.snapshot()["volume_db"] == -25.0
        assert await mixer.change(-10) == 40 and fake.volume == mixer.percent_to_db(40)
        assert await mixer.set_volume(250) == 100 and fake.volume == 0.0
        assert await mixer.set_volume(-5) == 0
        assert fake.mute is True and mixer.volume == 0 and mixer.muted is False    # 0 % = stumm
        assert await mixer.set_volume(30) == 30
        assert fake.mute is False

        await mixer.set_muted(True)
        assert fake.mute is True and mixer.muted is True and mixer.volume == 30
        await mixer.set_muted(False)
        assert fake.mute is False
        await mixer.set_muted(True)
        await mixer.set_volume(35)                            # Lautstärke ändern hebt Stumm auf
        assert mixer.muted is False and fake.mute is False

        # stumm geschaltet + Preset-Wechsel: bleibt stumm
        await mixer.set_muted(True)
        await dsp.load_preset("fahrt")
        await dsp.flush()
        assert fake.mute is True and fake.config == dsp.conf
        await mixer.set_muted(False)
        mixer.max_volume = 60
        assert await mixer.set_volume(90) == 60               # Obergrenze aus der Konfiguration
    loop.run_until_complete(go())


def test_mixer_speed_offset_and_ducking(live):
    loop, app, dsp, fake, tmp, calls = live
    mixer = app.mixer

    async def go():
        await dsp.start()
        await mixer.init()
        await mixer.set_volume(50)
        await until(lambda: fake.volume == -25.0)
        changes = app.changes
        assert await mixer.set_speed_offset(4.0) == 4.0
        assert fake.volume == -21.0 and mixer.volume == 50    # Prozentwert bleibt, nur der Fader steigt
        assert dsp.snapshot()["speed_db"] == 4.0 and dsp.snapshot()["volume_db"] == -21.0
        assert app.changes > changes
        await mixer.set_volume(98)                            # nie über max_db
        assert fake.volume == 0.0 and dsp.snapshot()["speed_db"] == 1.0
        await mixer.set_volume(100)
        assert fake.volume == 0.0 and dsp.snapshot()["speed_db"] == 0.0
        assert await mixer.set_speed_offset(-3) == 0.0        # nur Anhebung, keine Absenkung
        await mixer.set_speed_offset(6.0)
        await mixer.set_volume(0)                             # stumm bleibt stumm
        assert fake.mute is True and dsp.snapshot()["speed_db"] == 0.0
        mixer.max_volume = 50                                 # z. B. Kindermodus-Grenze
        await mixer.set_volume(48)
        assert fake.volume == mixer.percent_to_db(50) and fake.mute is False

        calls.clear()
        await mixer.duck(True)
        await mixer.duck(True)                                # doppelt -> nur ein Aufruf
        await mixer.duck(False)
        assert calls == [("amixer", "-q", "-M", "-c", "Loopback", "sset", "Soundpi Music", "25%"),
                         ("amixer", "-q", "-M", "-c", "Loopback", "sset", "Soundpi Music", "100%")]
    loop.run_until_complete(go())


def test_mixer_uses_main_card_without_loopback(tmp_path, fast):
    cfg = make_cfg(tmp_path)
    cfg["audio"]["music_control_card"] = ""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    app = StandInApp(cfg, tmp_path, demo=True)
    mixer = DspMixer(cfg, Dsp(app))

    async def go():
        await mixer.init()
        assert fast[0][4] == cfg["audio"]["card"]
        assert await mixer.set_volume(80) == 80               # Demo: kein CamillaDSP, Zielwert steht trotzdem
        assert app.dsp is None and mixer.dsp.snapshot()["volume_db"] == mixer.percent_to_db(80)
    loop.run_until_complete(go())
    loop.close()
    asyncio.set_event_loop(None)
