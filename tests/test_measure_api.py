"""HTTP-Endpunkte /api/measure... über einen kleinen aiohttp-Testserver (core.py bindet sie später ein).

Die Tests ohne numpy (404 ohne Measure-Objekt, `available: false`) laufen überall; der Rest
braucht numpy und wird sonst übersprungen.
"""

import asyncio
import json

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from soundpi.appkeys import SOUNDPI
from soundpi.measure import session
from soundpi.measure.api import measure_routes
from soundpi.measure.session import Measure

OUTPUTS = [
    {"index": 0, "key": "fl", "label": "Vorn links", "side": "left", "way": "full", "zone": "front"},
    {"index": 1, "key": "fr", "label": "Vorn rechts", "side": "right", "way": "full", "zone": "front"},
]

CAL_TEXT = '''"Sens Factor =-1.2dB, SERNO: 7001234"
* label: UMIK Testkurve
20.0	-1.50
1000,0	0,00
20000.0	3.20
'''


class FakeDsp:
    def __init__(self):
        self.settings = {"peq": [], "delay_ms": [0.0, 0.0], "gain_db": [0.0, 0.0], "invert": [False, False]}
        self.calls: list = []

    def outputs(self):
        return [dict(o) for o in OUTPUTS]

    async def measure_begin(self, target, reference, corrected, level_db):
        self.calls.append(("begin", target, reference, corrected, level_db))

    async def measure_end(self):
        self.calls.append(("end",))

    async def update(self, partial):
        self.calls.append(("update", partial))
        self.settings = {**self.settings, **partial}
        return dict(self.settings)


class FakePlayer:
    async def pause(self):
        pass


class FakeCar:
    driving = False


class FakeApp:
    def __init__(self, tmp_path, dsp=True):
        self.cfg = {"measure": {"mic_device": "mic", "mic_channel": 0, "mic_channels": 2,
                                "mic_format": "S16_LE", "calibration": "flat", "level_db": -30.0,
                                "play_device": "voice"}}
        self.data_dir = tmp_path
        self.demo = True
        self.player = FakePlayer()
        self.dsp = FakeDsp() if dsp else None
        self.car = FakeCar()
        self.measure = None
        self.changes = 0

    def changed(self):
        self.changes += 1

    def mark_busy(self):
        pass


def make_env(tmp_path, with_measure=True, dsp=True):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    sp = FakeApp(tmp_path, dsp=dsp)
    if with_measure:
        sp.measure = Measure(sp)
        sp.measure.demo_pause = 0.0
        loop.run_until_complete(sp.measure.start())
    app = web.Application()
    app[SOUNDPI] = sp
    app.add_routes(measure_routes)
    client = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(client.start_server())
    return client, loop, sp


def close_env(client, loop, sp):
    loop.run_until_complete(client.close())
    loop.close()
    asyncio.set_event_loop(None)


@pytest.fixture
def env(tmp_path):
    e = make_env(tmp_path)
    yield e
    close_env(*e)


def call(client, loop, method, url, payload=None, **kw):
    async def go():
        async with client.request(method, url, json=payload, **kw) as resp:
            text = await resp.text()
            try:
                return resp.status, json.loads(text)
            except ValueError:
                return resp.status, text
    return loop.run_until_complete(go())


# -- ohne numpy lauffähig -----------------------------------------------------------------------

def test_404_without_measure_object(tmp_path):
    client, loop, sp = make_env(tmp_path, with_measure=False)
    try:
        for method, url in (("GET", "/api/measure"), ("POST", "/api/measure/run"),
                            ("GET", "/api/measure/abc"), ("DELETE", "/api/measure/calibration/x")):
            status, data = call(client, loop, method, url, {} if method == "POST" else None)
            assert status == 404 and data == {"error": "Einmessen nicht verfügbar"}, (method, url)
    finally:
        close_env(client, loop, sp)


def test_unavailable_without_numpy(tmp_path, monkeypatch):
    monkeypatch.setattr(session, "np", None)
    monkeypatch.setattr(session, "PROBLEM", "numpy fehlt")
    client, loop, sp = make_env(tmp_path)
    try:
        status, data = call(client, loop, "GET", "/api/measure")
        assert status == 200 and data["available"] is False and data["problem"] == "numpy fehlt"
        assert data["busy"] is False and data["calibrations"] and data["outputs"]
        status, data = call(client, loop, "POST", "/api/measure/run", {"output": "fl"})
        assert status == 400 and data["error"] == "numpy fehlt"
        status, data = call(client, loop, "POST", "/api/measure/config", {"level_db": -20})
        assert status == 200 and data["config"]["level_db"] == -20.0        # Einstellungen gehen trotzdem
    finally:
        close_env(client, loop, sp)


# -- mit numpy ----------------------------------------------------------------------------------

needs_numpy = pytest.mark.skipif(session.np is None, reason="numpy fehlt")


@needs_numpy
def test_get_info(env):
    client, loop, sp = env
    status, data = call(client, loop, "GET", "/api/measure")
    assert status == 200 and data["available"] and not data["busy"] and data["step"] == ""
    assert data["mic"] == {"device": "mic", "channel": 0, "channels": 2, "format": "S16_LE", "calibration": "flat"}
    assert data["mics"][0]["device"] == "mic"
    assert [c["name"] for c in data["calibrations"]][:1] == ["flat"]
    assert {t["name"] for t in data["targets"]} == {"flat", "warm", "car", "pa"}
    assert [o["key"] for o in data["outputs"]] == ["fl", "fr"]
    assert data["measurements"] == [] and data["level_db"] == -30.0


@needs_numpy
def test_config(env):
    client, loop, sp = env
    status, data = call(client, loop, "POST", "/api/measure/config",
                        {"mic_device": "plughw:CARD=USB,DEV=0", "mic_channel": 1, "calibration": "elektret-kugel",
                         "level_db": -25, "unbekannt": 1})
    assert status == 200 and data["ok"]
    assert data["config"]["mic_device"] == "plughw:CARD=USB,DEV=0" and data["config"]["level_db"] == -25.0
    assert sp.cfg["measure"]["calibration"] == "elektret-kugel"
    status, data = call(client, loop, "POST", "/api/measure/config", {"calibration": "nix"})
    assert status == 400 and "nix" in data["error"]
    status, data = call(client, loop, "POST", "/api/measure/config", {"mic_channel": 5})
    assert status == 400 and "Kanal" in data["error"]


@needs_numpy
def test_check_and_run_flow(env):
    client, loop, sp = env
    status, data = call(client, loop, "POST", "/api/measure/check", {"output": "fr"})
    assert status == 200 and data["ok"] is True and data["output"] == "fr"
    assert set(data) >= {"noise_db", "signal_db", "snr_db", "clipped", "hint"}

    status, data = call(client, loop, "POST", "/api/measure/run",
                        {"output": "fr", "reference": "fl", "position": 2, "name": "Test", "sweep": {"seconds": 1}})
    assert status == 200 and data["ok"]
    m = data["measurement"]
    assert m["output"] == "fr" and m["reference"] == "fl" and m["position"] == 2 and m["name"] == "Test"
    assert len(m["freqs"]) == 241 and isinstance(m["delay_ms"], float) and m["polarity"] in (1, -1)
    assert ("begin", "fr", "fl", False, -30.0) in sp.dsp.calls and sp.dsp.calls[-1] == ("end",)

    status, one = call(client, loop, "GET", f"/api/measure/{m['id']}")
    assert status == 200 and one["mag_db"] == m["mag_db"]
    status, info = call(client, loop, "GET", "/api/measure")
    assert [h["id"] for h in info["measurements"]] == [m["id"]] and "mag_db" not in info["measurements"][0]
    assert info["last"]["id"] == m["id"] and info["step"] == "done"

    status, data = call(client, loop, "GET", "/api/measure/gibt-es-nicht")
    assert status == 404 and "error" in data
    status, data = call(client, loop, "DELETE", "/api/measure/gibt-es-nicht")
    assert status == 404
    status, data = call(client, loop, "DELETE", f"/api/measure/{m['id']}")
    assert status == 200 and data["measurements"] == []

    status, data = call(client, loop, "POST", "/api/measure/run", {"output": "sub"})
    assert status == 400 and "Unbekannter Ausgang" in data["error"]
    status, data = call(client, loop, "POST", "/api/measure/run", "kein objekt")
    assert status == 200          # leerer Körper -> erster Ausgang, Standardwerte
    status, data = call(client, loop, "POST", "/api/measure/clear")
    assert status == 200 and data["removed"] == 1


@needs_numpy
def test_driving_is_403(env):
    client, loop, sp = env
    sp.car.driving = True
    for url in ("/api/measure/run", "/api/measure/check"):
        status, data = call(client, loop, "POST", url, {"output": "fl"})
        assert status == 403 and "Fahrt" in data["error"]
    assert sp.dsp.calls == []


@needs_numpy
def test_average_fit_apply_align(env):
    client, loop, sp = env
    ids = []
    for key, pos in (("fl", 1), ("fl", 2), ("fr", 1)):
        status, data = call(client, loop, "POST", "/api/measure/run",
                            {"output": key, "reference": "fl", "position": pos, "sweep": {"seconds": 1}})
        assert status == 200
        ids.append(data["measurement"]["id"])

    status, data = call(client, loop, "POST", "/api/measure/average", {"ids": ids[:2], "name": "Links"})
    assert status == 200 and data["measurement"]["name"] == "Links" and data["measurement"]["sources"] == ids[:2]
    avg = data["measurement"]["id"]
    status, data = call(client, loop, "POST", "/api/measure/average", {"ids": []})
    assert status == 400
    status, data = call(client, loop, "POST", "/api/measure/average", {"ids": ["nix"]})
    assert status == 404

    status, fit = call(client, loop, "POST", "/api/measure/fit", {"id": avg, "target": "warm", "max_filters": 5})
    assert status == 200 and fit["ok"] and fit["target"] == "warm" and 0 < len(fit["filters"]) <= 5
    assert len(fit["target_curve"]) == 241 and fit["error_after"] < fit["error_before"]
    status, fit2 = call(client, loop, "POST", "/api/measure/fit", {"ids": ids[:2], "target": "flat", "smoothing": "1/6"})
    assert status == 200 and fit2["ids"] == ids[:2]
    status, data = call(client, loop, "POST", "/api/measure/fit", {"id": avg, "target": "bumm"})
    assert status == 400 and "Zielkurve" in data["error"]

    status, data = call(client, loop, "POST", "/api/measure/apply",
                        {"filters": fit["filters"], "channel": "fl", "replace": True})
    assert status == 200 and data["ok"] and data["channel"] == "left" and data["count"] == len(fit["filters"])
    assert all(p["channel"] == "left" for p in sp.dsp.settings["peq"])
    status, data = call(client, loop, "POST", "/api/measure/apply", {"filters": "x"})
    assert status == 400

    status, data = call(client, loop, "POST", "/api/measure/align", {"ids": [ids[0], ids[2]]})
    assert status == 200 and data["ok"] and data["applied"] is False
    assert set(data["delay_ms"]) == {"fl", "fr"} and set(data["gain_db"]) == {"fl", "fr"}
    assert 0.0 in data["delay_ms"].values() and 0.0 in data["gain_db"].values()
    assert data["invert"] == {"fl": False, "fr": False}
    status, data = call(client, loop, "POST", "/api/measure/align", {"ids": [ids[0], ids[2]], "apply": True})
    assert status == 200 and data["applied"] is True
    patch = sp.dsp.calls[-1][1]
    assert set(patch) == {"delay_ms", "gain_db", "invert"} and len(patch["delay_ms"]) == 2
    status, data = call(client, loop, "POST", "/api/measure/align", {"ids": [ids[0]]})
    assert status == 400 and "zwei" in data["error"]


@needs_numpy
def test_calibration_upload_json_multipart_delete(env):
    client, loop, sp = env
    status, data = call(client, loop, "POST", "/api/measure/calibration",
                        {"name": "UMIK 1", "text": CAL_TEXT, "label": "Mein UMIK"})
    assert status == 200 and data["ok"]
    assert data["calibration"]["name"] == "umik-1" and data["calibration"]["label"] == "Mein UMIK"
    assert data["calibration"]["trust"] == "measured" and data["calibration"]["builtin"] is False
    assert "umik-1" in [c["name"] for c in data["calibrations"]]

    form = aiohttp.FormData()
    form.add_field("file", CAL_TEXT.encode("utf-8"), filename="iMM-6C 1234.txt", content_type="text/plain")
    status, data = call(client, loop, "POST", "/api/measure/calibration", None, data=form)
    assert status == 200 and data["calibration"]["name"] == "imm-6c-1234"
    assert data["calibration"]["label"] == "UMIK Testkurve"          # aus der Datei

    form = aiohttp.FormData()
    form.add_field("file", b"* nichts drin\n", filename="leer.txt", content_type="text/plain")
    status, data = call(client, loop, "POST", "/api/measure/calibration", None, data=form)
    assert status == 400 and "Kalibrierdaten" in data["error"]
    form = aiohttp.FormData()
    form.add_field("name", "ohne-datei")
    status, data = call(client, loop, "POST", "/api/measure/calibration", None, data=form)
    assert status == 400 and "file" in data["error"]
    status, data = call(client, loop, "POST", "/api/measure/calibration", {"name": "x", "text": ""})
    assert status == 400 and "leer" in data["error"]

    status, data = call(client, loop, "POST", "/api/measure/config", {"calibration": "umik-1"})
    assert status == 200
    status, data = call(client, loop, "DELETE", "/api/measure/calibration/umik-1")
    assert status == 200 and "umik-1" not in [c["name"] for c in data["calibrations"]]
    assert sp.cfg["measure"]["calibration"] == "flat"
    status, data = call(client, loop, "DELETE", "/api/measure/calibration/umik-1")
    assert status == 404
    status, data = call(client, loop, "DELETE", "/api/measure/calibration/flat")
    assert status == 400 and "itgelieferte" in data["error"]


@needs_numpy
def test_calibrate_endpoint(env):
    client, loop, sp = env
    m = sp.measure
    f = [20.0 * 2 ** (i / 4) for i in range(41)]
    truth = [-20.0 - 0.1 * i for i in range(41)]
    ref = m.store.save({"output": "fl", "cal": "flat", "freqs": f, "mag_db": truth, "snr_db": 60, "polarity": 1,
                        "delay_ms": 0.0})
    own = m.store.save({"output": "fl", "cal": "flat", "freqs": f, "mag_db": [v + 2.0 * (i / 40 - 0.5) for i, v in enumerate(truth)],
                        "snr_db": 60, "polarity": 1, "delay_ms": 0.0})
    status, data = call(client, loop, "POST", "/api/measure/calibrate",
                        {"reference_id": ref["id"], "own_id": own["id"], "reference_cal": "flat", "name": "Eigenes"})
    assert status == 200 and data["ok"] and data["calibration"]["name"] == "eigenes"
    assert data["calibration"]["trust"] == "generic"              # Referenz „flat“ hat trust none
    assert "eigenes" in [c["name"] for c in data["calibrations"]]
    status, data = call(client, loop, "POST", "/api/measure/calibrate",
                        {"reference_id": "nix", "own_id": own["id"], "name": "x"})
    assert status == 404
    status, data = call(client, loop, "POST", "/api/measure/calibrate",
                        {"reference_id": ref["id"], "own_id": own["id"], "name": ""})
    assert status == 400 and "Name" in data["error"]
