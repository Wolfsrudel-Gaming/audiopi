"""CamillaClient gegen das nachgebaute CamillaDSP (tests/fake_camilladsp.py)."""

import asyncio
import json

import pytest
from fake_camilladsp import FakeCamilla

from soundpi import config
from soundpi.dsp import build, model
from soundpi.dsp.client import CamillaClient, DspError


@pytest.fixture
def env():
    loop = asyncio.new_event_loop()
    fake = FakeCamilla()
    url = loop.run_until_complete(fake.start())
    client = CamillaClient(url, timeout=1.0)
    yield loop, fake, client
    loop.run_until_complete(client.close())
    loop.run_until_complete(fake.stop())
    loop.close()


def good_config(**settings):
    return build.build_config(model.merge(model.defaults(), settings), config.defaults("car")["dsp"])


def test_wire_format_matches_websocket_md():
    fake = FakeCamilla()
    # Befehl ohne Argument = JSON-Text, mit Argument = Objekt mit einem Schlüssel
    assert fake.handle('"GetVersion"') == {"GetVersion": {"result": "Ok", "value": "4.1.3"}}
    assert fake.handle('{"SetVolume": -20.0}') == {"SetVolume": {"result": "Ok"}}
    assert fake.handle('"GetVolume"') == {"GetVolume": {"result": "Ok", "value": -20.0}}
    assert fake.handle('{"SetMute": true}') == {"SetMute": {"result": "Ok"}}
    assert fake.handle('"GetState"') == {"GetState": {"result": "Ok", "value": "Running"}}
    assert fake.handle('{"GetPlaybackSignalPeakSince": 2.0}')["GetPlaybackSignalPeakSince"]["value"] == [-12.0, -12.5]
    assert "Invalid" in fake.handle("GetVersion")                    # ohne Anführungszeichen
    assert "Invalid" in fake.handle('"GibtEsNicht"')
    assert "Invalid" in fake.handle('{"SetVolume": "laut"}')
    assert "Invalid" in fake.handle('{"SetMute": 1}')
    assert "Invalid" in fake.handle('{"SetConfigJson": {"devices": {}}}')    # muss ein Text sein
    assert fake.handle('"GetConfigJson"') == {"GetConfigJson": {"result": "Ok", "value": "null"}}
    reply = fake.handle(json.dumps({"SetConfigJson": "kein json"}))
    assert list(reply["SetConfigJson"]["result"]) == ["ConfigReadError"]
    reply = fake.handle(json.dumps({"SetConfigJson": json.dumps({"devices": {}, "extra": 1})}))
    assert list(reply["SetConfigJson"]["result"]) == ["ConfigReadError"]
    # ValidateConfigJson antwortet immer mit result UND value (Konfiguration bzw. Fehlertext)
    text = json.dumps(good_config())
    assert fake.handle(json.dumps({"ValidateConfigJson": text})) == {
        "ValidateConfigJson": {"result": "Ok", "value": text}}
    reply = fake.handle(json.dumps({"ValidateConfigJson": "kein json"}))["ValidateConfigJson"]
    assert list(reply["result"]) == ["ConfigReadError"] and reply["value"] == reply["result"]["ConfigReadError"]
    assert fake.config is None                                       # nur geprüft, nichts gesetzt


def test_basic_commands(env):
    loop, fake, client = env

    async def go():
        assert not client.connected
        assert await client.get_version() == "4.1.3"                 # verbindet von selbst
        assert client.connected and fake.connections == 1
        assert await client.get_state() == "Running"
        assert await client.get_volume() == -40.0                    # Start mit -g-40
        await client.set_volume(-12.5)
        assert await client.get_volume() == -12.5 and fake.volume == -12.5
        await client.set_volume(99)
        assert fake.volume == 50.0                                   # CamillaDSP klemmt auf +50
        assert await client.get_mute() is False
        await client.set_mute(True)
        assert await client.get_mute() is True
        fake.clipped, fake.rate_adjust, fake.buffer_level = 17, 0.9987, 1999
        assert await client.get_clipped_samples() == 17
        await client.reset_clipped_samples()
        assert await client.get_clipped_samples() == 0
        assert await client.get_rate_adjust() == 0.9987
        assert await client.get_buffer_level() == 1999
        assert await client.get_capture_rate() == 48000
        assert await client.get_processing_load() == 3.5
        assert await client.get_playback_signal_peak() == [-12.0, -12.5]
        assert await client.get_playback_signal_peak_since(2) == [-12.0, -12.5]
        fake.peak = []                                               # noch nichts gemessen
        assert await client.get_playback_signal_peak() == []
        assert await client.get_stop_reason() == "None"
        assert fake.log[:3] == ["GetVersion", "GetState", "GetVolume"]
        assert ("SetVolume", -12.5) in fake.log and ("SetMute", True) in fake.log
    loop.run_until_complete(go())


def test_config_roundtrip_and_errors(env):
    loop, fake, client = env

    async def go():
        assert await client.get_config_json() is None
        conf = good_config(bass=3)
        await client.set_config_json(conf)
        assert fake.config == conf and await client.get_config_json() == conf
        assert isinstance(fake.commands("SetConfigJson")[0], str)    # JSON-Text im JSON
        await client.validate_config_json(good_config(bass=6))
        assert fake.config == conf                                   # nur geprüft, nicht gesetzt
        with pytest.raises(DspError) as exc:                         # Fehler trotz `value` in der Antwort
            await client.validate_config_json({"devices": {}})
        assert exc.value.code == "ConfigReadError"

        bad = good_config()
        bad["filters"]["eq_1"]["parameters"]["freq"] = 30000         # über samplerate/2
        with pytest.raises(DspError) as exc:
            await client.set_config_json(bad)
        assert exc.value.code == "ConfigValidationError" and "eq_1" in str(exc.value)
        bad = good_config()
        bad["devices"]["volume"] = 5
        with pytest.raises(DspError) as exc:
            await client.set_config_json(bad)
        assert exc.value.code == "ConfigReadError"
        fake.rate_limit = 1
        with pytest.raises(DspError) as exc:
            await client.set_config_json(good_config(bass=1))
        assert exc.value.code == "RateLimitExceededError"
        await client.set_config_json(good_config(bass=1))            # danach geht es wieder
        assert fake.config["filters"]["bass"]["parameters"]["gain"] == 1.0
        with pytest.raises(DspError) as exc:
            await client.call("GibtEsNicht")
        assert exc.value.code == "Invalid"
        assert client.connected                                      # Fehler trennen die Verbindung nicht
    loop.run_until_complete(go())


def test_reconnects_automatically(env):
    loop, fake, client = env

    async def go():
        assert await client.get_version() == "4.1.3"
        await fake.drop_connections()
        await asyncio.sleep(0.05)
        # Der erste Befehl nach dem Abriss darf scheitern, danach steht die Verbindung wieder
        try:
            await client.get_state()
        except DspError as exc:
            assert exc.code == "offline"
        assert await client.get_state() == "Running"
        assert fake.connections == 2

        # Keine Antwort -> Zeitüberschreitung -> Verbindung wird verworfen und neu aufgebaut
        fake.silent = True
        with pytest.raises(DspError) as exc:
            await client.get_state()
        assert exc.value.code == "offline" and not client.connected
        fake.silent = False
        assert await client.get_volume() == -40.0 and fake.connections == 3

        # Server ganz weg
        port = fake.port
        await fake.stop()
        with pytest.raises(DspError) as exc:
            await client.get_version()
        assert exc.value.code == "offline"
        await fake.start(port)                                       # ... und wieder da
        assert await client.get_version() == "4.1.3"
    loop.run_until_complete(go())


def test_parallel_calls_keep_their_answers(env):
    loop, fake, client = env

    async def go():
        fake.clipped, fake.buffer_level = 5, 777
        results = await asyncio.gather(client.get_version(), client.get_clipped_samples(),
                                       client.get_buffer_level(), client.get_state(), client.get_volume())
        assert results == ["4.1.3", 5, 777, "Running", -40.0]
    loop.run_until_complete(go())


def test_cancelled_call_does_not_shift_answers(env):
    """Antworten tragen keine Kennung. Wird ein Aufruf abgebrochen, während die Antwort noch
    aussteht (Dsp.stop() bricht die Überwachung ab), darf der nächste Befehl nicht die alte
    Antwort bekommen."""
    loop, fake, client = env

    async def go():
        assert await client.get_version() == "4.1.3"
        fake.delay = 0.2
        task = asyncio.create_task(client.get_clipped_samples())
        for _ in range(100):
            if "GetClippedSamples" in fake.log:
                break
            await asyncio.sleep(0.005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        fake.delay = 0.0
        assert await client.get_state() == "Running"            # neue Verbindung, richtige Antwort
        assert await client.get_buffer_level() == 2048
        assert fake.connections == 2
    loop.run_until_complete(go())


def test_connection_refused_is_dsp_error():
    loop = asyncio.new_event_loop()
    client = CamillaClient("ws://127.0.0.1:9", timeout=0.5)

    async def go():
        with pytest.raises(DspError) as exc:
            await client.get_version()
        assert exc.value.code == "offline"
        await client.close()
    loop.run_until_complete(go())
    loop.close()
