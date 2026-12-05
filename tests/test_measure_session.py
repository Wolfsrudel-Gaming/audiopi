"""Ablauf einer Messung (soundpi.measure.session) mit Ersatz-App und Ersatz-Klangprozessor.

Demo-Modus Ende-zu-Ende, Fahrsperre, Parallelschutz, Angleichen, Auto-EQ, Übernehmen,
Kalibrierung ableiten – und die echte Prozess-Strecke mit Ersatzprogrammen für aplay/arecord.
"""

import asyncio
import math
import os
import stat
import sys
import textwrap

import pytest

np = pytest.importorskip("numpy")

from soundpi.dsp import biquad, model  # noqa: E402
from soundpi.measure import session, sweep  # noqa: E402
from soundpi.measure.calibration import Calibration  # noqa: E402
from soundpi.measure.session import Measure, MeasureError  # noqa: E402

RATE = 48000
OUTPUTS = [
    {"index": 0, "key": "fl", "label": "Vorn links", "side": "left", "way": "full", "zone": "front"},
    {"index": 1, "key": "fr", "label": "Vorn rechts", "side": "right", "way": "full", "zone": "front"},
    {"index": 2, "key": "rl", "label": "Hinten links", "side": "left", "way": "full", "zone": "rear"},
    {"index": 3, "key": "rr", "label": "Hinten rechts", "side": "right", "way": "full", "zone": "rear"},
]


class FakePlayer:
    def __init__(self):
        self.paused = 0

    async def pause(self):
        self.paused += 1


class FakeDsp:
    """Nur die Haken, die Measure benutzt: measure_begin/measure_end, outputs, update, settings."""

    def __init__(self, with_invert=True):
        self.settings = {"peq": [], "delay_ms": [0.0] * 4, "gain_db": [0.0] * 4}
        if with_invert:
            self.settings["invert"] = [False] * 4
        self.calls: list = []
        self.measuring = False

    def outputs(self):
        return [dict(o) for o in OUTPUTS]

    async def measure_begin(self, target, reference, corrected, level_db):
        self.calls.append(("begin", target, reference, corrected, level_db))
        self.measuring = True

    async def measure_end(self):
        self.calls.append(("end",))
        self.measuring = False

    async def update(self, partial):
        self.calls.append(("update", partial))
        self.settings = {**self.settings, **partial}
        return dict(self.settings)


class FakeCar:
    def __init__(self, driving=False):
        self.driving = driving


class FakeApp:
    def __init__(self, tmp_path, demo=True, dsp=True, car=None):
        self.cfg = {"measure": {"mic_device": "mic", "mic_channel": 0, "mic_channels": 2,
                                "mic_format": "S16_LE", "calibration": "flat", "level_db": -30.0,
                                "play_device": "voice"}}
        self.data_dir = tmp_path
        self.demo = demo
        self.player = FakePlayer()
        self.dsp = FakeDsp() if dsp else None
        self.car = car
        self.changes = 0
        self.busy_marks = 0
        self.messages: list = []

    def changed(self):
        self.changes += 1

    def mark_busy(self):
        self.busy_marks += 1

    def broadcast(self, msg):
        self.messages.append(msg)


def make(tmp_path, **kw) -> tuple[FakeApp, Measure]:
    app = FakeApp(tmp_path, **kw)
    m = Measure(app)
    m.demo_pause = 0.0
    asyncio.run(m.start())
    return app, m


def true_db(filters, freqs):
    return np.array([sum(biquad.gain_db(biquad.from_params(RATE, p), f, RATE) for p in filters)
                     for f in freqs])


def band(freqs, lo=100.0, hi=10000.0):
    f = np.asarray(freqs)
    return (f >= lo) & (f <= hi)


# -- Demo-Lauf ----------------------------------------------------------------------------------

def test_demo_run_end_to_end(tmp_path):
    app, m = make(tmp_path)
    assert m.available and m.snapshot() == {"available": True, "busy": False, "step": ""}
    res = asyncio.run(m.run("fl", name="Hörplatz", sweep={"seconds": 1.0}))
    assert res["output"] == "fl" and res["reference"] == "fl" and res["name"] == "Hörplatz"
    assert res["position"] == 1 and res["cal"] == "flat" and res["corrected"] is False
    assert res["mic"] == {"device": "mic", "channel": 0} and res["play_level_db"] == -30.0
    assert len(res["freqs"]) == len(res["mag_db"]) == 241
    # Referenz = Ziel -> Laufzeit ~ 0, Polung richtig, Störabstand gut, nicht übersteuert
    assert res["delay_ms"] == pytest.approx(0.0, abs=0.1)
    assert res["polarity"] == 1 and res["snr_db"] > 30 and not res["clipped"] and res["ref_ok"]
    box = session.DEMO_BOXES["fl"]
    f = np.array(res["freqs"])
    err = np.array(res["mag_db"]) - (true_db(box["filters"], f) + box["gain_db"])
    assert np.abs(err)[band(f)].max() < 1.0
    # Ablage, Zustand, Meldungen
    assert [h["id"] for h in m.store.list()] == [res["id"]]
    assert m.store.get(res["id"])["mag_db"] == res["mag_db"]
    assert m.last["id"] == res["id"] and "mag_db" not in m.last
    assert not m.busy and m.step == "done" and m.error == ""
    steps = [msg["step"] for msg in app.messages if msg["type"] == "measure"]
    assert steps[:4] == ["prepare", "play", "analyze", "done"]
    assert app.player.paused == 1 and app.busy_marks >= 4 and app.changes >= 4
    assert app.dsp.calls[0] == ("begin", "fl", "fl", False, -30.0) and app.dsp.calls[-1] == ("end",)
    assert not app.dsp.measuring


def test_demo_other_outputs_delay_polarity(tmp_path):
    app, m = make(tmp_path)
    fr = asyncio.run(m.run("fr", reference="fl", position=2, sweep={"seconds": 1.0}))
    rl = asyncio.run(m.run("rl", reference="fl", sweep={"seconds": 1.0}))
    boxes = session.DEMO_BOXES
    want_fr = (boxes["fr"]["delay"] + 0.0002 - boxes["fl"]["delay"]) * 1000.0
    assert fr["delay_ms"] == pytest.approx(want_fr, abs=0.1)
    assert rl["delay_ms"] == pytest.approx((boxes["rl"]["delay"] - boxes["fl"]["delay"]) * 1000.0, abs=0.1)
    assert fr["polarity"] == 1 and rl["polarity"] == -1
    assert fr["name"] == "fr Position 2"
    assert app.dsp.calls[0] == ("begin", "fr", "fl", False, -30.0)


def test_demo_corrected_uses_current_peq(tmp_path):
    """„Mit Korrektur messen“: im Demo-Modus wirken die PEQs des Kanals auf die nachgebildete Box."""
    app, m = make(tmp_path)
    plain = asyncio.run(m.run("fl", sweep={"seconds": 1.0}))
    peq = {"enabled": True, "type": "Peaking", "freq": 180.0, "gain": -6.0, "q": 3.0, "channel": "left"}
    app.dsp.settings["peq"] = [peq, {**peq, "freq": 400.0, "channel": "right"}]
    fixed = asyncio.run(m.run("fl", corrected=True, sweep={"seconds": 1.0}))
    f = np.array(plain["freqs"])
    diff = np.array(fixed["mag_db"]) - np.array(plain["mag_db"])
    assert diff[np.argmin(np.abs(f - 180))] == pytest.approx(-6.0, abs=0.5)
    assert abs(diff[np.argmin(np.abs(f - 400))]) < 0.5         # rechter Kanal wirkt nicht links
    assert fixed["corrected"] is True
    assert ("begin", "fl", "fl", True, -30.0) in app.dsp.calls


def test_sweep_parameters_are_limited(tmp_path):
    app, m = make(tmp_path)
    res = asyncio.run(m.run("fl", sweep={"f0": 1000, "f1": 20000, "seconds": 0.1}))
    assert res["sweep"] == {"f0": 1000.0, "f1": 20000.0, "seconds": 1.0}
    with pytest.raises(MeasureError, match="Oktave"):
        asyncio.run(m.run("fl", sweep={"f0": 5000, "f1": 6000}))
    with pytest.raises(MeasureError, match="Unbekannter Ausgang"):
        asyncio.run(m.run("sub"))
    # Fehler räumen auf: Klangprozessor zurück, nicht mehr beschäftigt
    assert app.dsp.calls[-1] == ("end",) and not m.busy and not app.dsp.measuring


# -- Sperren ------------------------------------------------------------------------------------

def test_driving_blocks_measuring(tmp_path):
    app, m = make(tmp_path, car=FakeCar(driving=True))
    with pytest.raises(MeasureError) as info:
        asyncio.run(m.run("fl"))
    assert info.value.status == 403 and "Fahrt" in str(info.value)
    with pytest.raises(MeasureError):
        asyncio.run(m.check("fl"))
    assert app.dsp.calls == [] and app.player.paused == 0
    app.car.driving = False
    asyncio.run(m.check("fl"))


def test_busy_rejects_parallel_runs(tmp_path):
    app, m = make(tmp_path)
    m.demo_pause = 0.2

    async def both():
        return await asyncio.gather(m.run("fl", sweep={"seconds": 1.0}),
                                    m.run("fr", sweep={"seconds": 1.0}), return_exceptions=True)

    results = asyncio.run(both())
    errors = [r for r in results if isinstance(r, Exception)]
    assert len(errors) == 1 and isinstance(errors[0], MeasureError) and "läuft" in str(errors[0])
    assert len(m.store.list()) == 1 and not m.busy
    assert app.dsp.calls.count(("end",)) == 1


def test_unavailable_without_numpy(tmp_path, monkeypatch):
    monkeypatch.setattr(session, "np", None)
    monkeypatch.setattr(session, "PROBLEM", "kein numpy")
    app, m = make(tmp_path)
    assert m.snapshot()["available"] is False and m.problem == "kein numpy"
    assert m.info()["available"] is False
    with pytest.raises(MeasureError, match="kein numpy"):
        asyncio.run(m.run("fl"))
    with pytest.raises(MeasureError):
        m.fit(["x"], "flat")


# -- Pegelprobe ---------------------------------------------------------------------------------

def test_check_levels(tmp_path):
    app, m = make(tmp_path)
    res = asyncio.run(m.check("fr"))
    assert res["output"] == "fr" and res["ok"] is True and "Gut" in res["hint"]
    assert res["snr_db"] > 40 and res["noise_db"] < res["signal_db"] and not res["clipped"]
    assert app.dsp.calls[0] == ("begin", "fr", "fr", False, -30.0) and app.dsp.calls[-1] == ("end",)
    assert m.step == "done" and not m.busy


# -- Mitteln, Auto-EQ, Übernehmen -------------------------------------------------------------

def test_average_and_fit(tmp_path):
    app, m = make(tmp_path)
    ids = [asyncio.run(m.run("fl", position=p, sweep={"seconds": 1.0}))["id"] for p in (1, 2, 3)]
    avg = m.average(ids, "Hörplatz Mittel")
    assert avg["name"] == "Hörplatz Mittel" and avg["sources"] == ids and avg["output"] == "fl"
    assert m.store.get(avg["id"]) and avg["position"] == 0
    fit = m.fit([avg["id"]], "flat", f_lo=40, f_hi=12000, max_filters=6)
    assert fit["filters"] and len(fit["filters"]) <= 6
    assert all(f["type"] == "Peaking" and f["q"] > 0 for f in fit["filters"])
    assert fit["error_after"] < fit["error_before"]
    assert len(fit["target_curve"]) == len(fit["predicted"]) == 241
    assert fit["ids"] == [avg["id"]] and fit["output"] == "fl"
    assert fit["cal"]["trust"] == "none" and "Ohne Mikrofon-Korrektur" in fit["hint"]
    # mehrere IDs werden gemittelt, Zielkurve geprüft
    assert m.fit(ids, "warm")["target"] == "warm"
    with pytest.raises(MeasureError, match="Zielkurve"):
        m.fit(ids, "loud")
    with pytest.raises(MeasureError, match="Glättung"):
        m.fit(ids, "flat", smoothing="1/48")
    with pytest.raises(MeasureError) as info:
        m.fit(["gibt-es-nicht"], "flat")
    assert info.value.status == 404


def test_fit_is_limited_by_calibration_range(tmp_path):
    app, m = make(tmp_path)
    m.set_config(calibration="dynamisch-gesang")         # gültig 80 Hz … 8 kHz, grob
    res = asyncio.run(m.run("fl", sweep={"seconds": 1.0}))
    assert res["cal"] == "dynamisch-gesang" and res["cal_trust"] == "generic"
    fit = m.fit(res["id"], "flat", f_lo=20, f_hi=20000)
    # f_lo kommt von der Kalibrierung; f_hi höchstens 8 kHz (eqfit engt weiter auf den nutzbaren Bereich ein)
    assert fit["f_lo"] == pytest.approx(80.0) and 80.0 < fit["f_hi"] <= 8000.0
    assert all(80 <= f["freq"] <= 8000 for f in fit["filters"])
    with pytest.raises(MeasureError, match="Frequenzbereich"):
        m.fit(res["id"], "flat", f_lo=7000, f_hi=20000)
    assert "Grobe Korrekturkurve" in fit["hint"]


def test_apply_writes_peq(tmp_path):
    app, m = make(tmp_path)
    app.dsp.settings["peq"] = [
        {"enabled": True, "type": "Peaking", "freq": 100.0, "gain": -2.0, "q": 1.0, "channel": "left"},
        {"enabled": True, "type": "Peaking", "freq": 200.0, "gain": -2.0, "q": 1.0, "channel": "right"},
    ]
    filters = [{"type": "Peaking", "freq": 180.0, "gain": -5.5, "q": 3.2},
               {"type": "Peaking", "freq": 1200.0, "gain": 3.0, "q": 2.0}]
    res = asyncio.run(m.apply(filters, channel="fl", replace=True))
    assert res["ok"] and res["channel"] == "left" and res["count"] == 2
    peq = app.dsp.settings["peq"]
    assert [p["freq"] for p in peq] == [200.0, 180.0, 1200.0]         # linker alter weg, rechter bleibt
    assert all(p["channel"] == "left" for p in peq[1:]) and peq[1]["gain"] == -5.5
    res = asyncio.run(m.apply(filters[:1], channel="both", replace=False))
    assert len(app.dsp.settings["peq"]) == 4 and app.dsp.settings["peq"][-1]["channel"] == "both"
    too_many = [{"freq": 100.0 + 50.0 * i} for i in range(model.MAX_PEQ - 3)]
    with pytest.raises(MeasureError, match=f"Höchstens {model.MAX_PEQ}"):
        asyncio.run(m.apply(too_many, channel="right", replace=False))
    assert len(app.dsp.settings["peq"]) == 4                              # nichts geändert
    asyncio.run(m.apply(too_many, channel="both", replace=True))          # ersetzt beide „both“-Einträge
    assert len(app.dsp.settings["peq"]) == 3 + len(too_many) <= model.MAX_PEQ
    with pytest.raises(MeasureError, match="Filtertyp"):
        asyncio.run(m.apply([{"type": "Lowpass", "freq": 100.0}], channel="both"))
    with pytest.raises(MeasureError, match="freq"):
        asyncio.run(m.apply([{"gain": 1.0}], channel="both"))


def test_apply_without_dsp_fails(tmp_path):
    app, m = make(tmp_path, dsp=False)
    assert [o["key"] for o in m.outputs()] == ["fl", "fr"]
    res = asyncio.run(m.run("fr", sweep={"seconds": 1.0}))       # Demo ohne DSP geht trotzdem
    assert res["output"] == "fr" and res["reference"] == "fl"
    with pytest.raises(MeasureError, match="Klangprozessor"):
        asyncio.run(m.apply([{"freq": 100.0}], "both"))
    with pytest.raises(MeasureError, match="Klangprozessor"):
        asyncio.run(m.align([res["id"], asyncio.run(m.run("fl", sweep={"seconds": 1.0}))["id"]], apply=True))


# -- Angleichen ---------------------------------------------------------------------------------

def test_align(tmp_path):
    app, m = make(tmp_path)
    ids = [asyncio.run(m.run(k, reference="fl", sweep={"seconds": 1.0}))["id"] for k in ("fl", "fr", "rl")]
    boxes = session.DEMO_BOXES
    res = asyncio.run(m.align(ids))
    assert res["applied"] is False and res["hint"] == ""
    # fr ist am spätesten -> 0 ms; fl und rl werden verzögert
    assert res["delay_ms"]["fr"] == 0.0
    assert res["delay_ms"]["fl"] == pytest.approx((boxes["fr"]["delay"] - boxes["fl"]["delay"]) * 1000, abs=0.1)
    assert res["delay_ms"]["rl"] == pytest.approx((boxes["fr"]["delay"] - boxes["rl"]["delay"]) * 1000, abs=0.1)
    # fr ist am leisesten -> 0 dB; die anderen runter
    assert res["gain_db"]["fr"] == 0.0
    assert res["gain_db"]["fl"] == pytest.approx(boxes["fr"]["gain_db"] - boxes["fl"]["gain_db"], abs=0.5)
    assert res["invert"] == {"fl": False, "fr": False, "rl": True}
    assert all(v % 0.05 < 1e-9 or 0.05 - v % 0.05 < 1e-9 for v in res["delay_ms"].values())
    # Übernehmen: Listen nach Ausgangs-Index
    done = asyncio.run(m.align(ids, apply=True))
    assert done["applied"] is True
    patch = app.dsp.calls[-1][1]
    assert patch["delay_ms"][1] == 0.0 and patch["delay_ms"][0] == res["delay_ms"]["fl"]
    assert patch["delay_ms"][2] == res["delay_ms"]["rl"] and patch["delay_ms"][3] == 0.0
    assert patch["gain_db"][1] == 0.0 and patch["gain_db"][0] == res["gain_db"]["fl"]
    assert patch["invert"] == [False, False, True, False]
    with pytest.raises(MeasureError, match="zwei Ausgänge"):
        asyncio.run(m.align(ids[:1]))


def test_align_without_invert_list_warns(tmp_path):
    app, m = make(tmp_path)
    app.dsp.settings.pop("invert")
    ids = [asyncio.run(m.run(k, reference="fl", sweep={"seconds": 1.0}))["id"] for k in ("fl", "rl")]
    res = asyncio.run(m.align(ids, apply=True))
    assert "invert" not in app.dsp.calls[-1][1] and "Verpolung" in res["hint"]
    other = asyncio.run(m.run("fr", reference="fr", sweep={"seconds": 1.0}))["id"]
    res = asyncio.run(m.align([ids[0], other]))
    assert "Referenz" in res["hint"]
    with pytest.raises(MeasureError, match="Referenz"):
        asyncio.run(m.align([ids[0], other], apply=True))


# -- Ablage -------------------------------------------------------------------------------------

def test_delete_and_clear(tmp_path):
    app, m = make(tmp_path)
    a = asyncio.run(m.run("fl", sweep={"seconds": 1.0}))["id"]
    b = asyncio.run(m.run("fr", sweep={"seconds": 1.0}))["id"]
    m.delete(a)
    assert [h["id"] for h in m.store.list()] == [b]
    with pytest.raises(MeasureError) as info:
        m.delete(a)
    assert info.value.status == 404
    assert m.clear() == 1 and m.store.list() == [] and m.last is None


# -- Einstellungen, Mikrofone, Kalibrierungen -------------------------------------------------

def test_set_config_persists(tmp_path):
    app, m = make(tmp_path)
    cfg = m.set_config(mic_device="plughw:CARD=USB,DEV=0", mic_channel=1, mic_channels=2,
                       level_db=-5, calibration="elektret-kugel")
    assert cfg["mic_device"] == "plughw:CARD=USB,DEV=0" and cfg["mic_channel"] == 1
    assert cfg["level_db"] == -10.0 and cfg["calibration"] == "elektret-kugel"
    assert app.cfg["measure"]["calibration"] == "elektret-kugel"      # auch in app.cfg sichtbar
    # neue Instanz liest die gespeicherten Werte
    again = Measure(FakeApp(tmp_path))
    assert again.cfg["mic_channel"] == 1 and again.cfg["calibration"] == "elektret-kugel"
    for bad in ({"calibration": "gibt-es-nicht"}, {"mic_device": "rm -rf /"}, {"mic_format": "FLOAT"},
                {"mic_channel": 2, "mic_channels": 2}):
        with pytest.raises(MeasureError):
            m.set_config(**bad)
    assert m.set_config(mic_format="s32_le")["mic_format"] == "S32_LE"


def test_mics_from_proc_asound(tmp_path, monkeypatch):
    proc = tmp_path / "asound"
    (proc / "card0" / "pcm0c").mkdir(parents=True)
    (proc / "card0" / "pcm0p").mkdir()
    (proc / "card1" / "pcm0c").mkdir(parents=True)
    (proc / "cards").write_text(
        " 0 [wm8960soundcard]: wm8960-soundcard - wm8960-soundcard\n"
        "                      wm8960-soundcard\n"
        " 1 [USB            ]: USB-Audio - USB Audio Device\n"
        "                      C-Media Electronics Inc. USB Audio Device at usb-0000:01:00.0-1.3\n")
    (proc / "card0" / "pcm0c" / "info").write_text("card: 0\ndevice: 0\nid: wm8960-hifi\nname: wm8960-hifi\n")
    (proc / "card1" / "pcm0c" / "info").write_text("card: 1\ndevice: 0\nid: USB Audio\nname: USB Audio\n")
    monkeypatch.setenv("SOUNDPI_PROC_ASOUND", str(proc))
    app, m = make(tmp_path / "data")
    mics = m.mics()
    assert mics[0] == {"device": "mic", "label": "Mikrofone des HAT (mic)"}
    assert {"device": "plughw:CARD=wm8960soundcard,DEV=0", "label": "wm8960-soundcard – wm8960-hifi"} in mics
    assert {"device": "plughw:CARD=USB,DEV=0", "label": "USB Audio Device – USB Audio"} in mics
    assert len(mics) == 3
    m.set_config(mic_device="plughw:CARD=USB,DEV=0")
    assert len(m.mics()) == 2                                  # eingestelltes Gerät nicht doppelt
    monkeypatch.setenv("SOUNDPI_PROC_ASOUND", str(tmp_path / "leer"))
    assert m.mics() == [{"device": "plughw:CARD=USB,DEV=0", "label": "plughw:CARD=USB,DEV=0"}]


def test_calibration_upload_delete(tmp_path):
    app, m = make(tmp_path)
    head = m.add_calibration("Mein Mikro.txt", "* label: Mein Mikro\n20 -3.0\n1000 0\n20000, 2.5\n")
    assert head["name"] == "mein-mikro" and head["label"] == "Mein Mikro" and head["trust"] == "measured"
    assert (tmp_path / "mics" / "mein-mikro.txt").is_file()
    names = [c["name"] for c in m.library.list()]
    assert names[:4] == ["flat", "dynamisch-gesang", "elektret-kugel", "wm8960-mems"] and "mein-mikro" in names
    m.set_config(calibration="mein-mikro")
    m.delete_calibration("mein-mikro")
    assert m.cfg["calibration"] == "flat"
    with pytest.raises(MeasureError) as info:
        m.delete_calibration("mein-mikro")
    assert info.value.status == 404
    with pytest.raises(MeasureError, match="itgelieferte"):
        m.delete_calibration("flat")
    with pytest.raises(MeasureError):
        m.add_calibration("leer", "* nur Kommentar\n")


def test_calibrate_from_comparison(tmp_path):
    """Referenz-Mikro mit Kurve und eigenes Mikro an derselben Stelle -> Unterschied als Kalibrierung."""
    app, m = make(tmp_path)
    f = sweep.raster()
    truth = -3.0 * np.log2(f / 1000.0) ** 2 / 10.0 - 20.0                 # so klingt die Box
    ref_cal = Calibration(name="ref", freqs=[20.0, 1000.0, 20000.0], db=[2.0, 0.0, -4.0], trust="measured")
    m.library.add(Calibration(name="refmic", freqs=ref_cal.freqs, db=ref_cal.db, trust="measured",
                              f_min=20.0, f_max=20000.0))
    own_dev = 4.0 * np.tanh(np.log2(f / 3000.0))                           # Eigenklang des eigenen Mikros
    ref_m = m.store.save({"output": "fl", "cal": "refmic", "freqs": list(map(float, f)),
                          "mag_db": list(map(float, truth)), "snr_db": 60, "polarity": 1, "delay_ms": 0.0})
    own_m = m.store.save({"output": "fl", "cal": "flat", "freqs": list(map(float, f)),
                          "mag_db": list(map(float, truth + own_dev)), "snr_db": 60, "polarity": 1,
                          "delay_ms": 0.0})
    head = m.calibrate(ref_m["id"], own_m["id"], name="Mein Elektret")
    assert head["name"] == "mein-elektret" and head["trust"] == "measured" and head["label"] == "Mein Elektret"
    cal = m.library.get("mein-elektret")
    got = np.array(cal.at(f))
    want = own_dev - sweep.band_mean(f, own_dev)
    inner = (f >= 50) & (f <= 15000)
    assert np.abs(got - want)[inner].max() < 0.3
    with pytest.raises(MeasureError, match="gibt es nicht"):
        m.calibrate(ref_m["id"], own_m["id"], reference_cal="nix", name="x")
    with pytest.raises(MeasureError) as info:
        m.calibrate("fehlt", own_m["id"], name="x")
    assert info.value.status == 404


def test_info_contains_everything(tmp_path):
    app, m = make(tmp_path)
    info = m.info()
    for key in ("available", "busy", "step", "mic", "mics", "calibrations", "targets", "outputs",
                "measurements", "level_db", "smoothings", "dsp", "last", "problem", "error"):
        assert key in info
    assert info["mic"]["calibration"] == "flat" and info["dsp"] is True
    assert [t["name"] for t in info["targets"]] == ["flat", "warm", "car", "pa"]
    assert [o["key"] for o in info["outputs"]] == ["fl", "fr", "rl", "rr"]


# -- Echte Prozess-Strecke mit Ersatzprogrammen ------------------------------------------------

FAKE_ARECORD = textwrap.dedent('''\
    #!{python}
    """Ersatz für arecord: liest die WAV-Datei neben der Ausgabedatei und „nimmt“ sie auf:
    Kanal A + Kanal B (um 96 Samples verzögert, −6 dB) auf Mikrofon-Kanal 1 von 2, Kanal 0 leer."""
    import struct, sys, wave, os
    args = sys.argv[1:]
    def opt(flag, default):
        return args[args.index(flag) + 1] if flag in args else default
    if opt("-D", "") == "kaputt":
        sys.stderr.write("arecord: main:830: audio open error: No such file or directory\\n")
        sys.exit(1)
    out = args[-1]
    frames = int(opt("-s", "0")); channels = int(opt("-c", "2")); fmt = opt("-f", "S16_LE")
    assert opt("-r", "") == "48000" and opt("-t", "") == "raw", args
    with wave.open(os.path.join(os.path.dirname(out), "play.wav"), "rb") as w:
        n = w.getnframes(); data = struct.unpack("<%dh" % (2 * n), w.readframes(n))
    lead = int(0.3 * 48000) + 240
    a = [0] * lead + list(data[0::2])
    b = [0] * (lead + 96) + [v // 2 for v in data[1::2]]
    rec = [0] * frames
    for i in range(min(frames, len(a))):
        rec[i] += a[i]
    for i in range(min(frames, len(b))):
        rec[i] += b[i]
    scale = 65536 if fmt == "S32_LE" else 1
    code = "i" if fmt == "S32_LE" else "h"
    inter = []
    for v in rec:
        row = [0] * channels
        row[1 % channels] = max(-32768, min(32767, v)) * scale
        inter.extend(row)
    with open(out, "wb") as fh:
        fh.write(struct.pack("<%d%s" % (len(inter), code), *inter))
    import time
    time.sleep(frames / 48000.0)            # echtes arecord läuft so lange, wie die Aufnahme dauert
''')

FAKE_APLAY = "#!/bin/sh\n[ \"$3\" = \"kaputt\" ] && { echo 'aplay: main:834: audio open error' >&2; exit 1; }\nsleep 0.1\nexit 0\n"


def install_fakes(tmp_path, monkeypatch):
    arecord = tmp_path / "arecord"
    arecord.write_text(FAKE_ARECORD.format(python=sys.executable))
    aplay = tmp_path / "aplay"
    aplay.write_text(FAKE_APLAY)
    for p in (arecord, aplay):
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("SOUNDPI_ARECORD", str(arecord))
    monkeypatch.setenv("SOUNDPI_APLAY", str(aplay))


@pytest.mark.skipif(os.name != "posix", reason="Ersatzprogramme brauchen eine POSIX-Shell")
def test_real_processes_with_fake_tools(tmp_path, monkeypatch):
    install_fakes(tmp_path, monkeypatch)
    app, m = make(tmp_path / "data", demo=False)
    m.set_config(mic_channel=1, mic_channels=2)
    res = asyncio.run(m.run("fr", reference="fl", sweep={"seconds": 1.0}))
    assert res["delay_ms"] == pytest.approx(2.0, abs=0.05)                  # 96 Samples
    assert res["level_db"] == pytest.approx(-6.0, abs=0.3) and res["polarity"] == 1
    assert res["ref_ok"] and res["snr_db"] > 40
    assert app.dsp.calls[0][0] == "begin" and app.dsp.calls[-1] == ("end",)
    # S32_LE wird ebenfalls gelesen
    m.set_config(mic_format="S32_LE")
    res = asyncio.run(m.run("fr", reference="fl", sweep={"seconds": 1.0}))
    assert res["level_db"] == pytest.approx(-6.0, abs=0.3)
    # Pegelprobe über dieselbe Strecke
    chk = asyncio.run(m.check("fr"))
    assert chk["ok"] and chk["snr_db"] > 40


@pytest.mark.skipif(os.name != "posix", reason="Ersatzprogramme brauchen eine POSIX-Shell")
def test_process_errors_are_reported(tmp_path, monkeypatch):
    install_fakes(tmp_path, monkeypatch)
    app, m = make(tmp_path / "data", demo=False)
    m.set_config(mic_device="kaputt")
    with pytest.raises(MeasureError, match="Aufnahme auf „kaputt“"):
        asyncio.run(m.run("fr", sweep={"seconds": 1.0}))
    assert not m.busy and m.error and app.dsp.calls[-1] == ("end",) and m.step == ""
    m.set_config(mic_device="mic", play_device="kaputt")
    with pytest.raises(MeasureError, match="Wiedergabe auf „kaputt“"):
        asyncio.run(m.run("fr", sweep={"seconds": 1.0}))
    monkeypatch.setenv("SOUNDPI_ARECORD", str(tmp_path / "gibt-es-nicht"))
    with pytest.raises(MeasureError, match="startet nicht"):
        asyncio.run(m.run("fr", sweep={"seconds": 1.0}))


def test_plain_stereo_without_dsp_swaps_channels(tmp_path):
    """Ohne Klangprozessor: Sweep auf dem Ziel-Kanal, Referenz auf dem anderen, Messpegel digital."""
    app, m = make(tmp_path, dsp=False)
    sig = sweep.make_signal(seconds=1.0)
    right = m._plain(sig.stereo, "fr", "fl")
    assert np.array_equal(np.sign(right[:, 1]), np.sign(np.round(sig.stereo[:, 1] * 0.1)))
    assert np.abs(right).max() == pytest.approx(np.abs(sig.stereo).max() * 10 ** (-20 / 20), rel=0.01)
    left = m._plain(sig.stereo, "fl", "fr")
    assert np.array_equal(left[:, 0], right[:, 1]) and np.array_equal(left[:, 1], right[:, 0])
    same = m._plain(sig.stereo, "fl", "fl")
    assert not same[:, 1].any() and same[:, 0].any()          # Referenz = Ziel: anderer Kanal stumm
    m.set_config(level_db=-10)
    assert np.abs(m._plain(sig.stereo, "fr", "fl")).max() == np.abs(sig.stereo).max()
    assert math.isclose(float(m.cfg["level_db"]), -10.0)
