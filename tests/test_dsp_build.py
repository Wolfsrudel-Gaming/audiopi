"""Erzeugte CamillaDSP-Konfigurationen: Aufbau je Layout, alle Kombinationen durch den Prüfer."""

import copy
import itertools
import json
import random

import pytest

from soundpi import config
from soundpi.dsp import build, model, schema
from soundpi.dsp.build import main as build_main

LAYOUTS = list(model.LAYOUTS)


def dspcfg(**over):
    return {**config.defaults("car")["dsp"], **over}


def conf_for(layout="stereo", dsp=None, **settings):
    return build.build_config(model.merge(model.defaults(), settings), dspcfg(layout=layout, **(dsp or {})))


def step_names(conf):
    return [n for step in conf["pipeline"] if step["type"] == "Filter" for n in step["names"]]


def extreme_settings():
    """Einstellungen an den Rändern aller Bereiche."""
    lim = model.LIMITS
    peq_hi = [{"type": t, "freq": f, "gain": lim["peq"]["gain"]["max"], "q": q, "channel": c}
              for t, f, q, c in [("Peaking", 20, 30, "both"), ("Lowshelf", 20000, 0.3, "left"),
                                 ("Highshelf", 20, 30, "right"), ("Notch", 20000, 0.3, "both")]] * 3
    peq_lo = [{**e, "gain": lim["peq"]["gain"]["min"], "enabled": i % 2 == 0} for i, e in enumerate(peq_hi)]
    hi = {
        "eq": [12] * 10, "bass": 12, "treble": 12,
        "loudness": {"enabled": True, "reference_db": 0, "low_boost": 12, "high_boost": 12},
        "balance": 10, "fader": 10,
        "highpass": {"enabled": True, "freq": 250, "order": 8},
        "subsonic": {"enabled": True, "freq": 60},
        "sub": {"enabled": True, "lowpass": 200, "gain": 6, "invert": True},
        "crossover": {"low": {"freq": 8000, "order": 8, "type": "LR"}, "mid": {"freq": 1500, "order": 8, "type": "BW"}},
        "invert": [True] * 8, "delay_ms": [50] * 8, "gain_db": [0] * 8, "peq": peq_hi, "headroom": "auto",
        "limiter": {"enabled": True, "clip_db": 0},
    }
    lo = {
        "eq": [-12] * 10, "bass": -12, "treble": -12,
        "loudness": {"enabled": False, "reference_db": -40, "low_boost": 0, "high_boost": 0},
        "balance": -10, "fader": -10,
        "highpass": {"enabled": True, "freq": 40, "order": 2},
        "subsonic": {"enabled": True, "freq": 15},
        "sub": {"enabled": False, "lowpass": 40, "gain": -12, "invert": False},
        "crossover": {"low": {"freq": 800, "order": 1, "type": "BW"}, "mid": {"freq": 100, "order": 2, "type": "LR"}},
        "invert": [False] * 8, "delay_ms": [0] * 4, "gain_db": [-24] * 4, "peq": peq_lo, "headroom": -24,
        "limiter": {"enabled": False, "clip_db": -12},
    }
    return [hi, lo]


def all_cases():
    presets = model.Presets("/nonexistent")
    cases = [model.defaults()] + extreme_settings()
    for p in presets.list():
        base = model.merge(model.defaults(), presets.get(p["name"]))
        cases.append(base)
        for extreme in extreme_settings():       # jedes Preset mit jeder Fahrzeug-Einstellung
            cases.append(model.merge(base, {k: extreme[k] for k in model.CAR_KEYS}))
    return cases


@pytest.mark.parametrize("layout", LAYOUTS)
def test_all_presets_and_extremes_pass_schema(layout):
    for samplerate, fmt in itertools.product((44100, 48000, 96000), ("S32_LE", "")):
        for settings in all_cases():
            conf = build.build_config(settings, dspcfg(layout=layout, samplerate=samplerate,
                                                       playback_format=fmt))
            assert schema.check(conf) == [], (layout, samplerate, settings)
            assert conf["filters"]["headroom"]["parameters"]["gain"] <= 0.0
            json.loads(build.config_text(conf))


@pytest.mark.parametrize("layout", LAYOUTS)
def test_random_settings_pass_schema(layout):
    rng = random.Random(42)
    lim = model.LIMITS

    def pick(limit):
        return rng.uniform(limit["min"] - 5, limit["max"] + 5)
    for _ in range(150):
        raw = {
            "eq": [pick(lim["eq"]) for _ in range(10)], "bass": pick(lim["bass"]), "treble": pick(lim["treble"]),
            "loudness": {"enabled": rng.random() < 0.5, "reference_db": pick(lim["loudness"]["reference_db"]),
                         "low_boost": pick(lim["loudness"]["low_boost"]),
                         "high_boost": pick(lim["loudness"]["high_boost"])},
            "balance": pick(lim["balance"]), "fader": pick(lim["fader"]),
            "highpass": {"enabled": rng.random() < 0.5, "freq": pick(lim["highpass"]["freq"]),
                         "order": rng.choice([2, 4, 8, 3, 0])},
            "subsonic": {"enabled": rng.random() < 0.5, "freq": pick(lim["subsonic"]["freq"])},
            "sub": {"enabled": rng.random() < 0.5, "lowpass": pick(lim["sub"]["lowpass"]),
                    "gain": pick(lim["sub"]["gain"]), "invert": rng.random() < 0.5},
            "delay_ms": [pick(lim["delay_ms"]) for _ in range(4)],
            "gain_db": [pick(lim["gain_db"]) for _ in range(4)],
            "peq": [{"enabled": rng.random() < 0.8, "type": rng.choice(model.PEQ_TYPES),
                     "freq": rng.uniform(1, 30000), "gain": rng.uniform(-30, 30),
                     "q": rng.uniform(-1, 50), "channel": rng.choice(model.PEQ_CHANNELS)}
                    for _ in range(rng.randint(0, 15))],
            "headroom": rng.choice(["auto", -3, 7, -40]),
            "limiter": {"enabled": rng.random() < 0.5, "clip_db": pick(lim["limiter"]["clip_db"])},
        }
        conf = build.build_config(raw, dspcfg(layout=layout, samplerate=rng.choice([44100, 48000])))
        assert schema.check(conf) == [], raw


def test_stereo_structure_and_order():
    conf = conf_for(dsp={"playback_format": ""},
                    peq=[{"freq": 2500, "gain": -4, "q": 2}, {"freq": 300, "gain": 2, "channel": "left"},
                         {"type": "Notch", "freq": 50, "q": 10, "channel": "right"}])
    assert set(conf) == {"title", "description", "devices", "filters", "pipeline"}     # kein Mixer
    dev = conf["devices"]
    assert dev["samplerate"] == 48000 and dev["chunksize"] == 1024 and dev["enable_rate_adjust"] is True
    assert dev["volume_limit"] == 0.0 and 100 <= dev["volume_ramp_time"] <= 200
    assert dev["capture"] == {"type": "Alsa", "channels": 2, "device": "hw:Loopback,1,0", "format": "S32_LE"}
    assert dev["playback"]["device"] == "hw:wm8960soundcard,0" and dev["playback"]["channels"] == 2
    assert "format" not in dev["playback"]                      # leer = CamillaDSP wählt
    assert isinstance(dev["samplerate"], int) and isinstance(dev["target_level"], int)

    names = step_names(conf)
    eq = [f"eq_{i}" for i in range(1, 11)]
    assert names == (["headroom", "loudness", "bass", "treble"] + eq + ["peq_1", "peq_2", "peq_3",
                     "highpass", "subsonic", "level_0", "delay_0", "level_1", "delay_1", "limiter"])
    assert names[-1] == "limiter" and conf["pipeline"][-1]["channels"] == [0, 1]
    steps = {s["description"]: s for s in conf["pipeline"]}
    assert steps["Fahrzeugkorrektur left"]["channels"] == [0] and steps["Fahrzeugkorrektur left"]["names"] == ["peq_2"]
    assert steps["Fahrzeugkorrektur right"]["channels"] == [1]
    assert steps["Hochpass"]["bypassed"] is True and steps["Subsonic"]["bypassed"] is True
    assert steps["Limiter"]["bypassed"] is False

    f = conf["filters"]
    assert set(names) == set(f)                                 # nichts Unbenutztes, nichts Fehlendes
    assert [f[n]["parameters"]["freq"] for n in eq] == model.BANDS
    assert all(f[n]["parameters"] == {"type": "Peaking", "freq": b, "q": 1.41, "gain": 0.0}
               for n, b in zip(eq, model.BANDS))                # immer vorhanden, auch bei 0 dB
    assert f["bass"]["parameters"] == {"type": "Lowshelf", "freq": 100.0, "q": 0.7, "gain": 0.0}
    assert f["treble"]["parameters"]["type"] == "Highshelf" and f["treble"]["parameters"]["freq"] == 10000.0
    assert f["loudness"]["parameters"] == {"fader": "Main", "reference_level": -15.0, "low_boost": 6.0,
                                           "high_boost": 4.0, "attenuate_mid": False}
    assert f["limiter"]["parameters"] == {"clip_limit": -1.0, "soft_clip": False}
    assert f["highpass"]["parameters"] == {"type": "LinkwitzRileyHighpass", "freq": 110.0, "order": 4}
    assert f["subsonic"]["parameters"] == {"type": "Highpass", "freq": 28.0, "q": 0.707}
    assert f["peq_3"]["parameters"] == {"type": "Notch", "freq": 50.0, "q": 10.0}
    assert f["delay_0"]["parameters"] == {"delay": 0.0, "unit": "ms", "subsample": False}
    assert f["level_0"]["parameters"] == {"gain": 0.0, "scale": "dB", "inverted": False, "mute": False}


def test_loudness_off_keeps_filter_with_zero_boost():
    on, off = conf_for(), conf_for(loudness={"enabled": False})
    assert off["filters"]["loudness"]["parameters"]["low_boost"] == 0.0
    assert off["filters"]["loudness"]["parameters"]["high_boost"] == 0.0
    assert off["pipeline"] == on["pipeline"]                    # kein Umbau der Pipeline nötig


def test_small_changes_only_touch_filter_parameters():
    base = conf_for()
    eq = [0, 0, 3, 0, 0, 0, 0, 0, 0, 0]
    changed = conf_for(eq=eq, bass=2, balance=-3, delay_ms=[1.5, 0, 0, 0], gain_db=[0, -2, 0, 0],
                       limiter={"clip_db": -2})
    assert changed["pipeline"] == base["pipeline"] and changed["devices"] == base["devices"]
    assert {n: f["type"] for n, f in changed["filters"].items()} == {n: f["type"] for n, f in base["filters"].items()}
    # PEQ ausschalten: neutrales Filter am selben Platz
    peq = [{"type": "Notch", "freq": 120, "q": 5}]
    on, off = conf_for(peq=peq), conf_for(peq=[{**peq[0], "enabled": False}])
    assert on["pipeline"] == off["pipeline"]
    assert off["filters"]["peq_1"]["parameters"] == {"type": "Peaking", "freq": 120.0, "q": 1.0, "gain": 0.0}
    # Hochpass einschalten ändert nur das bypassed-Flag
    hp = conf_for(highpass={"enabled": True})
    assert [s for s in hp["pipeline"] if s != base["pipeline"][hp["pipeline"].index(s)]] == \
        [{**next(s for s in base["pipeline"] if s["description"] == "Hochpass"), "bypassed": False}]


def test_balance_and_channel_levels():
    def gains(layout="stereo", **s):
        conf = conf_for(layout, **s)
        return [conf["filters"][f"level_{c}"]["parameters"]["gain"] for c in range(model.LAYOUTS[layout])]
    assert gains() == [0, 0]
    assert gains(balance=10) == [-20, 0] and gains(balance=-10) == [0, -20] and gains(balance=3) == [-6, 0]
    assert gains(balance=-5, gain_db=[-1, -2, 0, 0]) == [-1, -12]
    assert gains(fader=10) == [0, 0]                            # Fader gibt es nur bei front_rear
    assert gains("front_rear", fader=10) == [0, 0, -20, -20]    # ganz vorn
    assert gains("front_rear", fader=-4) == [-8, -8, 0, 0]
    assert gains("front_rear", balance=5, fader=5, gain_db=[0, 0, -3, -3]) == [-10, 0, -23, -13]
    assert gains("front_sub", balance=10, fader=10, sub={"enabled": True, "gain": -4}) == [-20, 0, -4, -4]


def test_front_rear_layout():
    conf = conf_for("front_rear", highpass={"enabled": True}, delay_ms=[0, 1.4, 2, 3.25],
                    peq=[{"freq": 500, "gain": -3, "channel": "left"}, {"freq": 700, "gain": -3, "channel": "right"}])
    assert conf["pipeline"][0] == {"type": "Mixer", "name": "to_front_rear"}
    mixer = conf["mixers"]["to_front_rear"]
    assert mixer["channels"] == {"in": 2, "out": 4}
    assert [(m["dest"], [s["channel"] for s in m["sources"]]) for m in mixer["mapping"]] == \
        [(0, [0]), (1, [1]), (2, [0]), (3, [1])]
    assert conf["devices"]["playback"]["channels"] == 4 and conf["devices"]["capture"]["channels"] == 2
    steps = {s.get("description"): s for s in conf["pipeline"]}
    assert steps["Headroom, Loudness, Klangregler, Equalizer"]["channels"] == [0, 1, 2, 3]
    assert steps["Hochpass"]["channels"] == [0, 1, 2, 3] and steps["Hochpass"]["bypassed"] is False
    assert steps["Fahrzeugkorrektur left"]["channels"] == [0, 2]
    assert steps["Fahrzeugkorrektur right"]["channels"] == [1, 3]
    assert [conf["filters"][f"delay_{c}"]["parameters"]["delay"] for c in range(4)] == [0, 1.4, 2, 3.25]
    assert "sub_lowpass" not in conf["filters"]
    assert step_names(conf)[-1] == "limiter" and conf["pipeline"][-1]["channels"] == [0, 1, 2, 3]


def test_front_sub_layout():
    conf = conf_for("front_sub", highpass={"enabled": True, "freq": 120},
                    sub={"enabled": True, "lowpass": 80, "gain": 3, "invert": True},
                    peq=[{"freq": 500, "gain": -3, "channel": "left"}])
    mixer = conf["mixers"]["to_front_sub"]
    assert [(m["dest"], [(s["channel"], s["gain"]) for s in m["sources"]]) for m in mixer["mapping"]] == \
        [(0, [(0, 0.0)]), (1, [(1, 0.0)]), (2, [(0, -6.02), (1, -6.02)]), (3, [(0, -6.02), (1, -6.02)])]
    steps = {s.get("description"): s for s in conf["pipeline"]}
    assert steps["Hochpass"]["channels"] == [0, 1]              # der Sub bekommt keinen Hochpass
    assert steps["Subwoofer-Tiefpass"]["channels"] == [2, 3]
    assert steps["Subsonic"]["channels"] == [0, 1, 2, 3]
    assert steps["Fahrzeugkorrektur left"]["channels"] == [0]
    assert conf["filters"]["sub_lowpass"]["parameters"] == {"type": "LinkwitzRileyLowpass", "freq": 80.0, "order": 4}
    assert conf["filters"]["level_2"]["parameters"] == {"gain": 3.0, "scale": "dB", "inverted": True, "mute": False}
    assert conf["filters"]["level_0"]["parameters"]["inverted"] is False
    names = step_names(conf)
    assert names.index("highpass") < names.index("subsonic") < names.index("sub_lowpass") < names.index("level_0")
    # Sub ausgeschaltet -> stumm, Aufbau bleibt gleich
    off = conf_for("front_sub", highpass={"enabled": True, "freq": 120}, sub={"enabled": False, "lowpass": 80},
                   peq=[{"freq": 500, "gain": -3, "channel": "left"}])
    assert off["filters"]["level_3"]["parameters"]["mute"] is True and off["pipeline"] == conf["pipeline"]


def test_device_settings_from_config():
    conf = conf_for(dsp={"samplerate": 44100, "chunksize": 512, "capture_device": "hw:Loopback,1,1",
                         "capture_format": "", "playback_device": "hw:DAC,0", "playback_format": "S24_3_LE",
                         "max_db": -6})
    dev = conf["devices"]
    assert dev["samplerate"] == 44100 and dev["chunksize"] == 512 and dev["target_level"] == 1024
    assert dev["capture"] == {"type": "Alsa", "channels": 2, "device": "hw:Loopback,1,1"}
    assert dev["playback"] == {"type": "Alsa", "channels": 2, "device": "hw:DAC,0", "format": "S24_3_LE"}
    assert dev["volume_limit"] == -6.0
    assert schema.check(conf) == []
    # niedrige Abtastrate: Filterfrequenzen bleiben unter samplerate/2
    low = conf_for(dsp={"samplerate": 32000}, peq=[{"freq": 20000, "gain": -3}])
    assert schema.check(low) == [] and low["filters"]["eq_10"]["parameters"]["freq"] == 14400.0
    for bad in ({"layout": "quadro"}, {"playback_format": "S24_LE"}, {"capture_format": "S32LE"},
                {"samplerate": 0}):
        with pytest.raises(ValueError):
            build.build_config(model.defaults(), dspcfg(**bad))


def test_config_text_is_json_without_exponents():
    conf = conf_for(eq=[0.5] * 10, delay_ms=[0.05, 0, 0, 0], peq=[{"freq": 20.1, "gain": -0.1, "q": 0.31}])
    text = build.config_text(conf)
    assert json.loads(text) == conf and text.endswith("\n")
    # YAML-Leser stolpern über Exponentenschreibweise und Tabulatoren
    assert not __import__("re").search(r"\d[eE][-+]?\d", text) and "\t" not in text and "-0.0," not in text
    assert "ä" in text or "ö" in text or "ü" in text             # Umlaute bleiben lesbar (UTF-8)


def test_cli_writes_default_config(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("SOUNDPI_PROFILE", raising=False)
    out = tmp_path / "sub" / "camilladsp.yml"
    toml = tmp_path / "config.toml"
    toml.write_text('[general]\nprofile = "car"\n[dsp]\nlayout = "front_rear"\nplayback_device = "hw:DAC,0"\n'
                    'playback_format = "S24_3_LE"\n')
    assert build_main(["--config", str(toml), "--out", str(out)]) == 0
    conf = json.loads(out.read_text())
    assert schema.check(conf) == [] and conf["devices"]["playback"] == {
        "type": "Alsa", "channels": 4, "device": "hw:DAC,0", "format": "S24_3_LE"}
    assert conf == build.build_config(model.defaults(), {**dspcfg(), "layout": "front_rear",
                                                         "playback_device": "hw:DAC,0",
                                                         "playback_format": "S24_3_LE"})
    assert [p.name for p in out.parent.iterdir()] == ["camilladsp.yml"]

    settings = tmp_path / "dsp.json"
    settings.write_text(json.dumps({"bass": 6, "unsinn": 1}))
    assert build_main(["--config", str(toml), "--settings", str(settings), "--print"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["filters"]["bass"]["parameters"]["gain"] == 6.0

    toml.write_text('[dsp]\nlayout = "kaputt"\n')
    assert build_main(["--config", str(toml), "--out", str(out)]) == 1
    assert "layout" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        build_main(["--config", str(toml)])                      # weder --out noch --print


# -- der Prüfer selbst: findet er Fehler? ---------------------------------------------------------

def broken(path, value, layout="front_sub", delete=False):
    conf = copy.deepcopy(conf_for(layout, peq=[{"type": "Notch", "freq": 100, "q": 3}]))
    node = conf
    for key in path[:-1]:
        node = node[key]
    if delete:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return schema.check_split(conf)


@pytest.mark.parametrize("path, value", [
    (["neu"], 1),                                                        # deny_unknown_fields
    (["devices", "volume"], 1),
    (["devices", "samplerate"], 48000.0),                                # usize
    (["devices", "chunksize"], "1024"),
    (["devices", "capture", "channels"], 0),                             # validate_nonzero_usize
    (["devices", "capture", "format"], "S32LE"),                         # Name aus v3
    (["devices", "playback", "format"], "S24_4_RJ_LE"),                  # gibt es nur für Dateien
    (["devices", "playback", "stop_on_inactive"], False),                # nur beim Aufnahmegerät
    (["devices", "playback", "type"], "File"),
    (["devices", "enable_rate_adjust"], "yes"),
    (["filters", "bass", "parameters", "gain"], "3"),
    (["filters", "bass", "parameters", "bandwidth"], 1.0),               # Shelf kennt kein bandwidth
    (["filters", "eq_1", "parameters", "bandwidth"], 1.0),               # q UND bandwidth
    (["filters", "eq_1", "parameters", "type"], "Peak"),
    (["filters", "eq_1", "type"], "Biquads"),
    (["filters", "eq_1", "channel"], 0),
    (["filters", "loudness", "parameters", "fader"], "Aux5"),
    (["filters", "loudness", "parameters", "ramp_time"], 100),
    (["filters", "level_0", "parameters", "scale"], "db"),
    (["filters", "delay_0", "parameters", "unit"], "sec"),
    (["filters", "limiter", "parameters", "threshold"], -1),
    (["filters", "highpass", "parameters", "order"], 4.0),
    (["filters", "highpass", "parameters", "q"], 0.7),
    (["mixers", "to_front_sub", "channels", "in"], 0),
    (["mixers", "to_front_sub", "mapping", 0, "sources", 0, "volume"], 1),
    (["pipeline", 1, "channel"], 0),                                     # v2-Schreibweise
    (["pipeline", 1, "type"], "Filters"),
    (["pipeline", 1, "names"], "headroom"),
    (["pipeline", 1, "channels"], [0.0, 1.0]),
])
def test_schema_finds_read_errors(path, value):
    read, _ = broken(path, value)
    assert read, path


@pytest.mark.parametrize("path, value", [
    (["devices", "target_level"], 8193),                                 # > (4 + 4) * 1024
    (["devices", "volume_limit"], 51),
    (["devices", "volume_limit"], -151),
    (["devices", "volume_ramp_time"], -1),
    (["devices", "adjust_period"], 0),
    (["devices", "silence_threshold"], 1),
    (["devices", "silence_timeout"], -1),
    (["devices", "playback", "channels"], 2),                            # Pipeline liefert 4
    (["devices", "capture", "channels"], 1),                             # Mixer erwartet 2
    (["filters", "eq_10", "parameters", "freq"], 24000),                 # = samplerate/2
    (["filters", "eq_1", "parameters", "freq"], 0),
    (["filters", "eq_1", "parameters", "q"], 0),
    (["filters", "peq_1", "parameters", "q"], -1),
    (["filters", "highpass", "parameters", "order"], 3),                 # LR nur gerade
    (["filters", "highpass", "parameters", "order"], 0),
    (["filters", "sub_lowpass", "parameters", "freq"], 30000),
    (["filters", "headroom", "parameters", "gain"], 151),
    (["filters", "delay_1", "parameters", "delay"], -0.1),
    (["filters", "loudness", "parameters", "reference_level"], 21),
    (["filters", "loudness", "parameters", "low_boost"], 21),
    (["filters", "loudness", "parameters", "high_boost"], -1),
    (["mixers", "to_front_sub", "mapping", 1, "dest"], 0),               # Ziel doppelt
    (["mixers", "to_front_sub", "mapping", 1, "dest"], 4),
    (["mixers", "to_front_sub", "mapping", 0, "sources", 0, "channel"], 2),
    (["mixers", "to_front_sub", "mapping", 2, "sources", 1, "channel"], 0),   # Quelle doppelt
    (["mixers", "to_front_sub", "channels", "out"], 2),
    (["pipeline", 0, "name"], "gibt_es_nicht"),
    (["pipeline", 1, "names"], ["headroom", "fehlt"]),
    (["pipeline", 1, "channels"], [0, 1, 2, 4]),
    (["pipeline", 1, "channels"], [0, 0]),
])
def test_schema_finds_validation_errors(path, value):
    read, invalid = broken(path, value)
    assert not read and invalid, path


def test_schema_details():
    assert broken(["devices", "samplerate"], None, delete=True)[0]       # Pflichtfelder
    assert broken(["devices", "capture", "device"], None, delete=True)[0]
    assert broken(["filters", "eq_1", "parameters", "q"], None, delete=True)[0]
    assert broken(["filters", "loudness", "parameters", "reference_level"], None, delete=True)[0]
    assert broken(["pipeline", 1, "names"], None, delete=True)[0]
    assert broken(["mixers"], None, delete=True)[1]                      # Mixer-Schritt ohne Mixer
    # null zählt wie "fehlt"; optionale Felder dürfen fehlen
    assert broken(["devices", "target_level"], None) == ([], [])
    assert broken(["filters", "limiter", "parameters"], {}) == ([], [])
    assert broken(["filters", "eq_1", "description"], "Text") == ([], [])
    # überbrückte Schritte werden nicht auf Kanäle/Namen geprüft (wie validate_config)
    assert broken(["pipeline", 2], {"type": "Filter", "names": ["fehlt"], "channels": [9], "bypassed": True}) == ([], [])
    assert broken(["pipeline", 2], {"type": "Filter", "names": ["fehlt"], "channels": [9]})[1]
    # instabiles Filter (freie Koeffizienten)
    unstable = {"type": "Biquad", "parameters": {"type": "Free", "a1": 0.0, "a2": 1.5, "b0": 1.0, "b1": 0.0, "b2": 0.0}}
    assert "stabil" in broken(["filters", "eq_1"], unstable)[1][0]
    # was der Prüfer nicht kennt, winkt er nicht durch
    assert broken(["filters", "eq_1"], {"type": "Conv", "parameters": {"type": "Dummy", "length": 10}})[0]
    assert broken(["processors"], {"x": {"type": "Compressor", "parameters": {}}})[0]
    assert not broken(["devices", "resampler"], {"type": "Synchronous"})[0]
    assert not broken(["devices", "resampler"], {"type": "AsyncSinc", "profile": "Balanced"})[0]
    assert broken(["devices", "resampler"], {"type": "AsyncSinc", "profile": "Egal"})[0]
    assert broken(["devices", "resampler"], {"type": "Synchronous", "profile": "Fast"})[0]
    assert broken(["devices", "resampler"], {"type": "AsyncPoly"})[0]
    with pytest.raises(schema.SchemaError):
        schema.validate({"devices": {}})
    schema.validate(conf_for("front_rear"))
    assert schema.check("keine Konfig") and schema.check({"devices": 5})


def test_schema_accepts_camilladsp_style_configs():
    # Schreibweisen aus der CamillaDSP-Doku, die Soundpi nicht erzeugt, die aber gültig sind
    conf = {
        "devices": {"samplerate": 44100, "chunksize": 1024, "queuelimit": 1, "silence_threshold": -60,
                    "silence_timeout": 3.0, "adjust_period": 10, "stop_on_rate_change": False,
                    "capture": {"type": "Alsa", "channels": 2, "device": "hw:Loopback,1", "format": "S16_LE",
                                "stop_on_inactive": True, "labels": ["L", None]},
                    "playback": {"type": "Alsa", "channels": 2, "device": "hw:0"}},
        "filters": {
            "a": {"type": "Biquad", "parameters": {"type": "Peaking", "freq": 100, "gain": -3, "bandwidth": 1.5}},
            "b": {"type": "Biquad", "parameters": {"type": "Highshelf", "freq": 3500, "gain": 2, "slope": 6}},
            "c": {"type": "Biquad", "parameters": {"type": "HighpassFO", "freq": 20}},
            "d": {"type": "BiquadCombo", "parameters": {"type": "ButterworthLowpass", "freq": 8000, "order": 3}},
            "e": {"type": "BiquadCombo", "parameters": {"type": "Tilt", "gain": -2}},
            "f": {"type": "BiquadCombo", "parameters": {"type": "GraphicEqualizer", "gains": [0, 1, -2]}},
            "g": {"type": "Gain", "parameters": {"gain": 0.5, "scale": "linear"}},
            "h": {"type": "Volume", "parameters": {"fader": "Aux1", "ramp_time": 200}},
            "i": {"type": "Delay", "parameters": {"delay": 343, "unit": "mm"}},
            "j": {"type": "Biquad", "parameters": {"type": "GeneralNotch", "freq_p": 500, "freq_z": 1000, "q_p": 1}},
        },
        "pipeline": [{"type": "Filter", "names": list("abcdefghij")}],     # ohne channels = alle Kanäle
    }
    assert schema.check(conf) == []
    conf["filters"]["b"]["parameters"]["slope"] = 13
    conf["filters"]["f"]["parameters"]["gains"] = [41]
    conf["filters"]["g"]["parameters"]["gain"] = 11
    conf["filters"]["e"]["parameters"]["gain"] = 100
    assert len(schema.check_split(conf)[1]) == 4 and not schema.check_split(conf)[0]
