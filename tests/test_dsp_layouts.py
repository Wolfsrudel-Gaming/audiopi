"""Neue Layouts, Weichen, Hardware-Zuordnung (hw/map/live), Mess-Konfiguration, Altdaten (SPEC2 Abschnitt 2)."""

import json

import pytest

from soundpi import config
from soundpi.dsp import build, model, response, schema

ALL_LAYOUTS = ["stereo", "stereo_sub", "front_sub", "front_rear", "front_rear_sub", "two_way", "two_way_sub",
               "three_way"]


def dspcfg(**over):
    return {**config.defaults("car")["dsp"], **over}


def conf_for(layout="stereo", hw=None, dsp=None, **settings):
    settings = model.merge(model.defaults(), settings)
    settings["hw"] = model.merge(settings["hw"], {"layout": layout, **(hw or {})})
    return build.build_config(settings, dspcfg(**(dsp or {})))


def steps(conf):
    return {s.get("description"): s for s in conf["pipeline"] if s["type"] == "Filter"}


# -- Layouts und Rollen -----------------------------------------------------------------------------

def test_channel_roles_outputs_for_every_layout():
    expect = {
        "stereo": ["fl", "fr"], "stereo_sub": ["fl", "fr", "sub1", "sub2"], "front_sub": ["fl", "fr", "sub1", "sub2"],
        "front_rear": ["fl", "fr", "rl", "rr"], "front_rear_sub": ["fl", "fr", "rl", "rr", "sub1", "sub2"],
        "two_way": ["wl", "wr", "tl", "tr"], "two_way_sub": ["wl", "wr", "tl", "tr", "sub1", "sub2"],
        "three_way": ["wl", "wr", "ml", "mr", "tl", "tr"],
    }
    for layout, keys in expect.items():
        roles = build.channel_roles(layout)
        outs = roles["outputs"]
        assert [o["key"] for o in outs] == keys and [o["index"] for o in outs] == list(range(len(keys)))
        assert roles["n"] == model.LAYOUTS[layout] == len(keys) <= model.MAX_CHANNELS
        assert all(o["side"] in ("left", "right", "both") and o["zone"] in ("front", "rear") for o in outs)
        assert all(o["way"] in ("full", "woofer", "mid", "tweeter", "sub") and o["label"] for o in outs)
        assert all(o["key"] in model.OUTPUT_KEYS for o in outs)
    assert build.channel_roles("front_sub") == build.channel_roles("stereo_sub")
    three = build.channel_roles("three_way")
    assert three["woofer"] == [0, 1] and three["mid"] == [2, 3] and three["tweeter"] == [4, 5]
    assert three["left"] == [0, 2, 4] and three["main"] == [0, 1] and three["sub"] == []
    frs = build.channel_roles("front_rear_sub")
    assert frs["rear"] == [2, 3] and frs["front"] == [0, 1] and frs["sub"] == [4, 5] and frs["main"] == [0, 1, 2, 3]
    assert build.channel_roles("two_way")["outputs"][2]["label"] == "Hochtöner links"
    with pytest.raises(ValueError):
        build.channel_roles("quadro")
    assert build.output_index("two_way", "tr") == 3 and build.output_index("two_way", 1) == 1
    with pytest.raises(ValueError):
        build.output_index("stereo", "tl")
    names = {x["name"] for x in build.layouts()}
    assert names == set(ALL_LAYOUTS) - {"front_sub"} and all(x["label"] for x in build.layouts())
    assert model.LIMITS["hw"]["layouts"] == [x["name"] for x in build.layouts()]


@pytest.mark.parametrize("layout", ALL_LAYOUTS)
def test_every_layout_passes_schema_with_extremes(layout):
    for xo_type, order in (("LR", 2), ("LR", 8), ("BW", 1), ("BW", 7)):
        conf = conf_for(layout, crossover={"low": {"freq": 8000, "order": order, "type": xo_type},
                                          "mid": {"freq": 100, "order": order, "type": xo_type}},
                        invert=[True] * 8, delay_ms=[50] * 8, gain_db=[-24] * 8,
                        highpass={"enabled": True}, subsonic={"enabled": True}, sub={"enabled": True},
                        peq=[{"freq": 1000, "gain": -3, "channel": key} for key in model.OUTPUT_KEYS])
        assert schema.check(conf) == [], (layout, xo_type, order)
        assert conf["devices"]["playback"]["channels"] == model.LAYOUTS[layout]
        assert conf["pipeline"][-1]["names"] == ["limiter"]
        if model.LAYOUTS[layout] > 2:
            assert conf["pipeline"][0] == {"type": "Mixer", "name": f"to_{layout}"}


def test_two_way_crossover_and_tweeter_protection():
    conf = conf_for("two_way", crossover={"low": {"freq": 3000, "order": 2, "type": "BW"}},
                    highpass={"enabled": False})
    st = steps(conf)
    assert st["Weiche Hochtöner"]["channels"] == [2, 3] and "bypassed" not in st["Weiche Hochtöner"]
    assert st["Weiche Tieftöner"]["channels"] == [0, 1]
    assert conf["filters"]["xo_low_hp"]["parameters"] == {"type": "ButterworthHighpass", "freq": 3000.0, "order": 2}
    assert conf["filters"]["xo_low_lp"]["parameters"] == {"type": "ButterworthLowpass", "freq": 3000.0, "order": 2}
    assert st["Hochpass"]["channels"] == [0, 1] and st["Hochpass"]["bypassed"] is True   # nur Tieftöner
    assert "xo_mid_hp" not in conf["filters"]
    # Frequenzgang: Hochtöner unten weg, Tieftöner oben weg, Summe bei der Trennfrequenz ~ -3 dB (BW2)
    curves = response.pipeline_response(conf, [100.0, 3000.0, 15000.0], skip=("headroom",))
    assert curves[2][0] < -50 and curves[0][2] < -25
    assert curves[0][1] == pytest.approx(-3.0, abs=0.2) and curves[2][1] == pytest.approx(-3.0, abs=0.2)
    lr = conf_for("two_way", crossover={"low": {"freq": 2500, "order": 4, "type": "LR"}})
    assert lr["filters"]["xo_low_hp"]["parameters"]["type"] == "LinkwitzRileyHighpass"
    curves = response.pipeline_response(lr, [2500.0], skip=("headroom",))
    assert curves[0][0] == pytest.approx(-6.0, abs=0.1) and curves[2][0] == pytest.approx(-6.0, abs=0.1)


def test_three_way_bandpass_and_per_output_peq():
    conf = conf_for("three_way", crossover={"low": {"freq": 2000, "order": 4, "type": "LR"},
                                            "mid": {"freq": 250, "order": 8, "type": "LR"}},
                    invert=[0, 0, 1, 1, 0, 0, 0, 0], delay_ms=[0, 0, 1.5, 1.5, 2.25, 2.25, 9, 9],
                    peq=[{"freq": 1000, "gain": -3, "channel": "ml"}, {"freq": 800, "gain": -2, "channel": "left"},
                         {"freq": 5000, "gain": -1, "channel": "sub1"}])
    st = steps(conf)
    assert st["Weiche Mitteltöner"]["channels"] == [2, 3] and st["Weiche Mitteltöner"]["names"] == ["xo_mid_hp", "xo_low_lp"]
    assert st["Weiche Tieftöner"]["names"] == ["xo_mid_lp"] and st["Weiche Hochtöner"]["names"] == ["xo_low_hp"]
    assert conf["filters"]["xo_mid_hp"]["parameters"] == {"type": "LinkwitzRileyHighpass", "freq": 250.0, "order": 8}
    assert st["Korrektur ml"]["channels"] == [2] and st["Korrektur ml"]["names"] == ["peq_1"]
    assert st["Fahrzeugkorrektur left"]["channels"] == [0, 2, 4]
    assert "Korrektur sub1" not in st                     # Ausgang gibt es hier nicht: bleibt wirkungslos
    assert [conf["filters"][f"level_{c}"]["parameters"]["inverted"] for c in range(6)] == [False, False, True, True, False, False]
    assert [conf["filters"][f"delay_{c}"]["parameters"]["delay"] for c in range(6)] == [0, 0, 1.5, 1.5, 2.25, 2.25]
    assert schema.check(conf) == []
    # Mitteltöner ist ein Bandpass
    curves = response.pipeline_response(conf, [40.0, 700.0, 12000.0], skip=("headroom",))
    assert curves[3][0] < -40 and abs(curves[3][1]) < 0.5 and curves[3][2] < -25     # mr: ohne PEQ
    # Trennung Tief/Mittel muss unter Mittel/Hoch liegen: wird beim Prüfen nach unten gezogen
    s = model.validate({"crossover": {"low": {"freq": 1000}, "mid": {"freq": 1200}}})
    assert s["crossover"]["mid"]["freq"] == 500 and s["crossover"]["low"]["freq"] == 1000
    # Ungültige Ordnung je Typ wird auf die nächste gültige gezogen, unbekannter Typ -> Standard
    s = model.validate({"crossover": {"low": {"order": 3, "type": "LR"}, "mid": {"order": 12, "type": "XY"}}})
    assert s["crossover"]["low"] == {"freq": 2500, "order": 4, "type": "LR"}
    assert s["crossover"]["mid"] == {"freq": 400, "order": 8, "type": "LR"}


def test_front_rear_sub_fader_and_sub_sum():
    conf = conf_for("front_rear_sub", fader=5, balance=-5, sub={"enabled": True, "gain": -2, "invert": True},
                    invert=[False, False, False, False, True, False, False, False])
    gains = [conf["filters"][f"level_{c}"]["parameters"] for c in range(6)]
    assert [g["gain"] for g in gains] == [0, -10, -10, -20, -2, -2]
    assert [g["inverted"] for g in gains] == [False, False, False, False, False, True]   # invert XOR sub.invert
    mixer = conf["mixers"]["to_front_rear_sub"]
    assert [(m["dest"], [s["channel"] for s in m["sources"]]) for m in mixer["mapping"]] == \
        [(0, [0]), (1, [1]), (2, [0]), (3, [1]), (4, [0, 1]), (5, [0, 1])]
    assert all(s["gain"] == build.SUB_SUM_DB for m in mixer["mapping"][4:] for s in m["sources"])
    assert steps(conf)["Subwoofer-Tiefpass"]["channels"] == [4, 5] and steps(conf)["Hochpass"]["channels"] == [0, 1, 2, 3]


# -- Hardware-Zuordnung ------------------------------------------------------------------------------

def test_hw_defaults_come_from_config_and_resolve():
    cfg = dspcfg(playback_device="hw:DAC,0", playback_format="S24_3_LE", layout="two_way", playback_channels=6,
                 playback_map=[0, 1, 4, 5])
    hw = model.hw_from_config(cfg)
    assert hw["output"] == {"device": "hw:DAC,0", "format": "S24_3_LE", "channels": 6, "map": [0, 1, 4, 5]}
    assert hw["layout"] == "two_way" and hw["source"] == "player"
    assert hw["live"] == {"device": "", "format": "", "channels": 2, "left": 0, "right": 1, "chunksize": 256}
    # leere Angaben in den Einstellungen = aus der config.toml; ausgefüllte gewinnen
    eff = build.effective_hw({"output": {"device": "hw:USB,0"}, "layout": ""}, cfg)
    assert eff["output"]["device"] == "hw:USB,0" and eff["output"]["format"] == "S24_3_LE" and eff["layout"] == "two_way"
    assert model.validate({})["hw"] == model.HW_DEFAULTS
    s = model.validate({"hw": {"layout": "three_way", "output": {"channels": 99, "map": [1, 1]}, "source": "funk",
                               "live": {"channels": 2, "left": 5, "right": 7, "chunksize": 7}}})
    assert s["hw"]["output"]["channels"] == model.MAX_PHYSICAL_CHANNELS and s["hw"]["output"]["map"] == []
    assert s["hw"]["layout"] == "three_way" and s["hw"]["source"] == ""
    assert s["hw"]["live"]["left"] == 0 and s["hw"]["live"]["right"] == 1 and s["hw"]["live"]["chunksize"] == 32


def test_output_map_adds_mixer_at_the_end():
    conf = conf_for("two_way_sub", hw={"output": {"channels": 8, "map": [0, 1, 2, 3, 6, 7]}})
    assert conf["devices"]["playback"]["channels"] == 8
    assert conf["pipeline"][-1] == {"type": "Mixer", "name": "to_outputs"}
    mixer = conf["mixers"]["to_outputs"]
    assert mixer["channels"] == {"in": 6, "out": 8}
    assert [(m["dest"], m["sources"][0]["channel"]) for m in mixer["mapping"]] == [(0, 0), (1, 1), (2, 2), (3, 3), (6, 4), (7, 5)]
    assert schema.check(conf) == []
    # Kanalzahl aus der Zuordnung, wenn channels 0 ist
    conf = conf_for("stereo", hw={"output": {"map": [3, 2]}})
    assert conf["devices"]["playback"]["channels"] == 4 and conf["mixers"]["to_outputs"]["channels"] == {"in": 2, "out": 4}
    # Anzeige: links/rechts bleiben die logischen Ausgänge, nicht die physischen Kanäle
    r = response.display(conf_for("stereo", hw={"output": {"map": [1, 0]}}, bass=6), -1.0)
    assert r["left"][0] > 3 and r["right"][0] > 3
    # 1:1 ohne Mixer, mehr Kanäle als nötig -> Mixer, zu wenige -> Fehler
    assert "mixers" not in conf_for("stereo", hw={"output": {"channels": 2, "map": [0, 1]}})
    assert conf_for("stereo", hw={"output": {"channels": 4}})["mixers"]["to_outputs"]["channels"] == {"in": 2, "out": 4}
    with pytest.raises(ValueError):
        conf_for("two_way", hw={"output": {"channels": 2}})
    with pytest.raises(ValueError):
        conf_for("two_way", hw={"output": {"map": [0, 1]}})
    with pytest.raises(ValueError):
        conf_for("stereo", hw={"output": {"channels": 1}})
    with pytest.raises(ValueError):
        conf_for("stereo", hw={"output": {"channels": 2, "map": [0, 2]}})       # Kanal 2 gibt es nicht


def test_live_source_same_card_and_other_card():
    assert build.alsa_card("hw:CARD=DAC,DEV=0") == build.alsa_card("plughw:DAC,0") == "DAC"
    assert build.alsa_card("hw:0,0") == "0" and build.same_card("hw:CARD=X,DEV=1", "hw:X,0")
    assert not build.same_card("", "hw:X,0") and not build.same_card("hw:A,0", "hw:B,0")
    same = conf_for("stereo", hw={"source": "live", "live": {"device": "hw:CARD=wm8960soundcard,DEV=0", "chunksize": 128}})
    dev = same["devices"]
    assert dev["enable_rate_adjust"] is False and dev["chunksize"] == 128 and dev["target_level"] == 128
    assert "resampler" not in dev and "capture_samplerate" not in dev
    assert dev["capture"] == {"type": "Alsa", "channels": 2, "device": "hw:CARD=wm8960soundcard,DEV=0"}
    assert build.latency_ms(same) == pytest.approx(5.3, abs=0.05) and build.latency_ms(same) < 20
    assert "mixers" not in same and schema.check(same) == []
    other = conf_for("stereo", hw={"source": "live", "live": {"device": "hw:USB,0", "channels": 4, "left": 2,
                                                              "right": 3, "format": "S16_LE"}})
    dev = other["devices"]
    assert dev["enable_rate_adjust"] is True and dev["resampler"] == {"type": "AsyncSinc", "profile": "Balanced"}
    assert dev["capture_samplerate"] == 48000 and dev["chunksize"] == 256 and dev["target_level"] == 512
    assert dev["capture"] == {"type": "Alsa", "channels": 4, "device": "hw:USB,0", "format": "S16_LE"}
    assert other["pipeline"][0] == {"type": "Mixer", "name": "live_in"}
    assert other["mixers"]["live_in"]["channels"] == {"in": 4, "out": 2}
    assert [(m["dest"], m["sources"][0]["channel"]) for m in other["mixers"]["live_in"]["mapping"]] == [(0, 2), (1, 3)]
    assert schema.check(other) == []
    # Live + Layout mit Mixer: erst Eingang -> Stereo, dann Stereo -> Ausgänge
    both = conf_for("two_way", hw={"source": "live", "live": {"device": "hw:USB,0", "channels": 1, "left": 0, "right": 0}})
    assert [s["name"] for s in both["pipeline"][:2]] == ["live_in", "to_two_way"] and schema.check(both) == []
    assert build.latency_ms(conf_for()) == 64.0
    with pytest.raises(ValueError):
        conf_for("stereo", hw={"source": "live"})                       # kein Gerät
    with pytest.raises(ValueError):
        conf_for("stereo", dsp={"source": "funk"})
    assert conf_for("", dsp={"layout": "front_rear"})["devices"]["playback"]["channels"] == 4   # "" = aus config


def test_schema_checks_resampler():
    base = conf_for()
    for res in ({"type": "AsyncSinc", "profile": "Balanced"}, {"type": "Synchronous"},
                {"type": "AsyncPoly", "interpolation": "Cubic"},
                {"type": "AsyncSinc", "sinc_len": 128, "interpolation": "Cubic", "window": "Blackman2",
                 "oversampling_factor": 128, "f_cutoff": 0.9}):
        assert schema.check({**base, "devices": {**base["devices"], "resampler": res}}) == [], res
    for res in ({"type": "AsyncSinc", "profile": "Egal"}, {"type": "AsyncSinc"}, {"type": "Sync"}, "AsyncSinc",
                {"type": "AsyncPoly", "interpolation": "Nearest"}, {"type": "Synchronous", "profile": "Fast"}):
        assert schema.check({**base, "devices": {**base["devices"], "resampler": res}}), res


# -- Mess-Konfiguration -----------------------------------------------------------------------------

def test_measure_config_routes_inputs_and_keeps_protection():
    settings = model.merge(model.defaults(), {
        "hw": {"layout": "two_way", "source": "live", "live": {"device": "hw:USB,0"}},
        "eq": [6] * 10, "bass": 4, "balance": 5, "loudness": {"enabled": True},
        "peq": [{"freq": 1000, "gain": -3, "channel": "tl"}, {"freq": 900, "gain": -3, "channel": "wl"},
                {"freq": 300, "gain": -2, "channel": "both"}, {"freq": 200, "gain": -2, "channel": "right"}],
        "delay_ms": [0, 0, 0.5, 0.5, 0, 0, 0, 0], "highpass": {"enabled": True, "freq": 80}})
    cfg = dspcfg()
    conf = build.measure_config(settings, cfg, "tl", "wr", corrected=True)
    assert schema.check(conf) == []
    assert conf["pipeline"][0] == {"type": "Mixer", "name": "measure_in"} and "to_two_way" not in conf["mixers"]
    assert [(m["dest"], m["sources"][0]["channel"]) for m in conf["mixers"]["measure_in"]["mapping"]] == [(1, 0), (2, 1)]
    assert [conf["filters"][f"level_{c}"]["parameters"]["mute"] for c in range(4)] == [True, False, False, True]
    assert all(conf["filters"][f"level_{c}"]["parameters"]["gain"] == 0.0 for c in range(4))     # Balance neutral
    assert conf["filters"]["headroom"]["parameters"]["gain"] == 0.0
    assert conf["filters"]["loudness"]["parameters"]["low_boost"] == 0.0 and conf["filters"]["bass"]["parameters"]["gain"] == 0.0
    assert all(conf["filters"][f"eq_{i}"]["parameters"]["gain"] == 0.0 for i in range(1, 11))
    # Weiche des Hochtöners bleibt, Schutz-Hochpass bleibt, Laufzeit bleibt
    st = steps(conf)
    assert st["Weiche Hochtöner"]["channels"] == [2, 3] and st["Hochpass"]["bypassed"] is False
    assert conf["filters"]["delay_2"]["parameters"]["delay"] == 0.5
    # corrected: PEQs des Ziels (tl, both) bleiben – nicht die von wl oder right
    names = [n for s in conf["pipeline"] if s["type"] == "Filter" for n in s["names"] if n.startswith("peq")]
    assert names == ["peq_2", "peq_1"] and st["Korrektur tl"]["names"] == ["peq_1"]
    assert conf["filters"]["peq_2"]["parameters"]["freq"] == 300.0 and conf["filters"]["peq_1"]["parameters"]["freq"] == 1000.0
    # Messsignal kommt immer vom Loopback, auch wenn sonst live gehört wird
    assert conf["devices"]["capture"]["device"] == cfg["capture_device"] and "resampler" not in conf["devices"]
    plain = build.measure_config(settings, cfg, "tl", None, corrected=False)
    assert not [n for n in plain["filters"] if n.startswith("peq")]
    assert plain["mixers"]["measure_in"]["mapping"] == [{"dest": 2, "sources": [{"channel": 1, "gain": 0.0, "scale": "dB", "inverted": False}]}]
    assert schema.check(plain) == []
    # Stereo: Mixer wird eingefügt; Sub-Ausgang wird für die Messung eingeschaltet
    st2 = build.measure_config(model.defaults(), cfg, "fr")
    assert st2["pipeline"][0]["name"] == "measure_in" and st2["mixers"]["measure_in"]["channels"] == {"in": 2, "out": 2}
    assert st2["filters"]["level_0"]["parameters"]["mute"] is True and schema.check(st2) == []
    sub = build.measure_config(model.merge(model.defaults(), {"hw": {"layout": "stereo_sub"}}), cfg, "sub1", "fl")
    assert sub["filters"]["level_2"]["parameters"]["mute"] is False and sub["filters"]["level_3"]["parameters"]["mute"] is True
    assert steps(sub)["Subwoofer-Tiefpass"]["channels"] == [2, 3] and schema.check(sub) == []
    with pytest.raises(ValueError):
        build.measure_config(settings, cfg, "sub1")
    # Referenz = Ziel (Messung des Referenz-Lautsprechers selbst): beide Eingänge auf diesen Ausgang
    same = build.measure_config(settings, cfg, "tl", "tl")
    mapping = same["mixers"]["measure_in"]["mapping"]
    assert len(mapping) == 1 and mapping[0]["dest"] == 2
    assert sorted(src["channel"] for src in mapping[0]["sources"]) == [0, 1] and schema.check(same) == []


# -- Altdaten -----------------------------------------------------------------------------------------

def test_old_dsp_json_with_four_channel_lists_is_extended(tmp_path):
    old = {"preset": "", "eq": [1] * 10, "bass": 2, "delay_ms": [1, 2, 3, 4], "gain_db": [-1, -2, -3, -4],
           "peq": [{"freq": 100, "gain": -3, "channel": "left"}], "sub": {"enabled": True, "lowpass": 80},
           "highpass": {"enabled": True, "freq": 110, "order": 4}}
    path = tmp_path / "dsp.json"
    path.write_text(json.dumps(old))
    cfg = dspcfg(layout="front_sub", playback_device="hw:DAC,0")
    s = model.load(path, cfg)
    assert s["delay_ms"] == [1, 2, 3, 4, 0, 0, 0, 0] and s["gain_db"] == [-1, -2, -3, -4, 0, 0, 0, 0]
    assert s["invert"] == [False] * 8 and s["crossover"] == model.defaults()["crossover"] and s["target"] == "flat"
    assert s["peq"] == [{"enabled": True, "type": "Peaking", "freq": 100, "gain": -3, "q": 1.0, "channel": "left"}]
    assert s["hw"]["layout"] == "front_sub" and s["hw"]["output"]["device"] == "hw:DAC,0" and s["hw"]["source"] == "player"
    conf = build.build_config(s, cfg)
    assert schema.check(conf) == [] and conf["mixers"]["to_front_sub"]["channels"] == {"in": 2, "out": 4}
    assert [conf["filters"][f"delay_{c}"]["parameters"]["delay"] for c in range(4)] == [1, 2, 3, 4]
    assert conf["filters"]["sub_lowpass"]["parameters"]["freq"] == 80.0
    # ohne config.toml bleiben die Hardware-Angaben leer ("aus config.toml")
    assert model.load(path)["hw"]["layout"] == "" and model.load(path)["delay_ms"][:4] == [1, 2, 3, 4]
