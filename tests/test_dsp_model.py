"""Einstellungen prüfen/klemmen, Zusammenführen, Presets."""

import json

import pytest

from soundpi.dsp import model


def test_defaults_match_spec():
    s = model.defaults()
    assert s == model.validate({})
    assert s["preset"] == "neutral" and s["eq"] == [0.0] * 10 and s["bass"] == 0 and s["treble"] == 0
    assert s["loudness"] == {"enabled": True, "reference_db": -15, "low_boost": 6, "high_boost": 4}
    assert s["highpass"] == {"enabled": False, "freq": 110, "order": 4}
    assert s["subsonic"] == {"enabled": False, "freq": 28}
    assert s["sub"] == {"enabled": False, "lowpass": 90, "gain": 0, "invert": False}
    assert s["delay_ms"] == [0] * 8 and s["gain_db"] == [0] * 8 and s["peq"] == []
    assert s["invert"] == [False] * 8 and s["target"] == "flat"
    assert s["crossover"] == {"low": {"freq": 2500, "order": 4, "type": "LR"}, "mid": {"freq": 400, "order": 4, "type": "LR"}}
    assert s["hw"] == model.HW_DEFAULTS
    assert s["headroom"] == "auto" and s["limiter"] == {"enabled": True, "clip_db": -1.0}
    assert set(s) == set(model.DEFAULTS)
    assert model.BANDS == [31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
    assert set(model.TASTE_KEYS) | set(model.SYSTEM_KEYS) | {"preset"} == set(model.DEFAULTS)
    assert set(model.CAR_KEYS) < set(model.SYSTEM_KEYS) and "hw" in model.SYSTEM_KEYS


def test_validate_clamps_rounds_and_drops_unknown():
    s = model.validate({
        "eq": [20, -20, 0.26, "3,5", None, True, 1, 2],          # zu kurz, falsche Typen
        "bass": 99, "treble": -99, "unknown": 1,
        "loudness": {"enabled": "ja", "reference_db": -80, "low_boost": 50, "extra": 1},
        "balance": 55, "fader": -55,
        "highpass": {"enabled": True, "freq": 5, "order": 3},
        "subsonic": {"freq": 500},
        "sub": {"lowpass": 1000, "gain": 40, "invert": 1},
        "delay_ms": [-1, 5.123, 99], "gain_db": [3, -40, -1.24, -0.76],
        "headroom": 4, "limiter": {"clip_db": -40},
    })
    assert s["eq"] == [12, -12, 0.5, 3.5, 0, 0, 1, 2, 0, 0]       # 0.26 -> Raster 0.5
    assert s["bass"] == 12 and s["treble"] == -12 and "unknown" not in s
    assert s["loudness"] == {"enabled": True, "reference_db": -40, "low_boost": 12, "high_boost": 4}
    assert s["balance"] == 10 and s["fader"] == -10
    assert s["highpass"] == {"enabled": True, "freq": 40, "order": 4}      # ungerade Ordnung -> Standard
    assert s["subsonic"]["freq"] == 60 and s["subsonic"]["enabled"] is False
    assert s["sub"] == {"enabled": False, "lowpass": 200, "gain": 6, "invert": False}
    assert s["delay_ms"] == [0, 5.1, 50, 0, 0, 0, 0, 0] and s["gain_db"] == [0, -24, -1.0, -1.0, 0, 0, 0, 0]
    assert s["headroom"] == 0 and s["limiter"] == {"enabled": True, "clip_db": -12}
    for garbage in (None, [], "x", 5, {"eq": "nein", "peq": {"a": 1}, "loudness": 3, "headroom": True}):
        assert model.validate(garbage) == model.defaults()
    assert model.validate({"headroom": -6.3})["headroom"] == -6.5
    assert model.validate({"headroom": "auto"})["headroom"] == "auto"
    assert model.validate({"bass": float("nan")})["bass"] == 0
    assert model.validate({"bass": float("inf")})["bass"] == 0
    assert model.validate({"highpass": {"order": 8.0}})["highpass"]["order"] == 8
    assert isinstance(model.validate({"highpass": {"order": 8.0}})["highpass"]["order"], int)
    assert json.dumps(model.validate({"eq": [-0.1] * 10}))        # kein "-0.0"-Ärger, alles JSON
    assert "-0.0" not in json.dumps(model.validate({"eq": [-0.1] * 10, "bass": -0.2}))


def test_validate_peq():
    raw = [
        {"type": "Peaking", "freq": 2500, "gain": -4, "q": 2},
        {"type": "Notch", "freq": 50, "gain": -9, "q": 100, "channel": "left", "enabled": False},
        {"type": "Lowshelf", "freq": 5, "gain": 30, "channel": "oben"},
        {"type": "Bandpass", "freq": 100},            # Typ nicht erlaubt
        {"type": "Peaking"},                          # ohne Frequenz
        "unsinn",
    ] + [{"freq": 100 + i} for i in range(24)]
    peq = model.validate({"peq": raw})["peq"]
    assert len(peq) == model.MAX_PEQ == 24
    assert peq[0] == {"enabled": True, "type": "Peaking", "freq": 2500, "gain": -4, "q": 2, "channel": "both"}
    assert peq[1] == {"enabled": False, "type": "Notch", "freq": 50, "gain": 0, "q": 30, "channel": "left"}
    assert peq[2] == {"enabled": True, "type": "Lowshelf", "freq": 20, "gain": 6, "q": 0.7, "channel": "both"}
    assert peq[3]["freq"] == 100 and peq[3]["type"] == "Peaking" and peq[3]["q"] == 1.0
    assert model.validate({"peq": [{"freq": 63.5, "gain": -15.5, "q": 0.1}]})["peq"][0] == {
        "enabled": True, "type": "Peaking", "freq": 63.5, "gain": -15, "q": 0.3, "channel": "both"}


def test_merge_is_deep_and_replaces_lists():
    base = model.defaults()
    out = model.merge(base, {"loudness": {"low_boost": 9}, "eq": [1] * 10, "sub": {"enabled": True}})
    assert out["loudness"] == {**base["loudness"], "low_boost": 9} and out["eq"] == [1] * 10
    assert out["sub"]["enabled"] is True and out["sub"]["lowpass"] == 90
    assert base["loudness"]["low_boost"] == 6 and base["eq"] == [0.0] * 10     # Original unverändert
    assert model.merge(base, "quatsch") == base
    out["eq"][0] = 5
    assert model.merge(base, {"eq": out["eq"]})["eq"] is not out["eq"]


def test_limits_cover_all_fields():
    lim = model.LIMITS
    assert lim["eq"] == {"min": -12.0, "max": 12.0, "step": 0.5} == lim["bass"] == lim["treble"]
    assert lim["delay_ms"]["max"] == 50 and lim["gain_db"] == {"min": -24.0, "max": 0.0, "step": 0.5}
    assert lim["balance"]["min"] == -10 and lim["fader"]["max"] == 10 and lim["peq"]["max"] == 24
    assert lim["peq"]["types"] == ["Peaking", "Lowshelf", "Highshelf", "Notch"]
    assert lim["headroom"]["max"] == 0 and lim["limiter"]["clip_db"]["max"] == 0
    assert lim["loudness"]["low_boost"]["max"] <= 20          # CamillaDSP erlaubt höchstens 20
    json.dumps(lim)


def test_builtin_presets():
    presets = model.Presets("/nonexistent/dsp-presets.json")
    presets.load()
    names = [p["name"] for p in presets.list()]
    assert names == ["neutral", "fahrt", "leise", "bass", "stimme"]
    assert all(p["builtin"] and p["label"] for p in presets.list())
    for name in names:
        p = presets.get(name)
        assert set(p) == set(model.TASTE_KEYS)                    # nur der Geschmacks-EQ
        assert model.validate(p)["eq"] == p["eq"] and len(p["eq"]) == 10    # liegt in den Grenzen
    neutral, fahrt, leise, stimme = (presets.get(n) for n in ("neutral", "fahrt", "leise", "stimme"))
    assert neutral == model.taste(model.defaults())
    assert fahrt["bass"] > 0 and fahrt["treble"] > 0
    assert leise["loudness"]["low_boost"] > neutral["loudness"]["low_boost"]
    assert leise["loudness"]["reference_db"] > neutral["loudness"]["reference_db"]
    assert presets.get("bass")["bass"] > 0
    assert stimme["bass"] < 0 and stimme["eq"][0] < 0 and max(stimme["eq"][6:8]) > 0
    assert presets.get("gibt es nicht") is None


def test_user_presets(tmp_path):
    path = tmp_path / "dsp-presets.json"
    presets = model.Presets(path)
    presets.load()
    s = model.validate({"eq": [3] * 10, "bass": 2, "balance": 5, "peq": [{"freq": 100, "gain": -3}]})
    assert presets.save_user("  Mein   Klang ", s) == "Mein Klang"
    assert presets.get("Mein Klang") == model.taste(s)
    assert "balance" not in presets.get("Mein Klang") and "peq" not in presets.get("Mein Klang")
    assert presets.list()[-1] == {"name": "Mein Klang", "label": "Mein Klang", "builtin": False}
    for bad in ("", "   ", None, 5, "neutral", "Neutral", "FAHRT"):
        with pytest.raises(ValueError):
            presets.save_user(bad, s)
    assert presets.save_user("a/b\\c", s) == "a b c"
    assert len(presets.save_user("x" * 80, s)) == model.PRESET_NAME_LENGTH

    again = model.Presets(path)                                   # überlebt einen Neustart
    again.load()
    assert again.get("Mein Klang") == model.taste(s) and len(again.user) == 3
    again.delete_user("Mein Klang")
    assert again.get("Mein Klang") is None
    with pytest.raises(KeyError):
        again.delete_user("Mein Klang")
    with pytest.raises(ValueError):
        again.delete_user("neutral")
    for i in range(model.MAX_USER_PRESETS - len(again.user)):
        again.save_user(f"P{i}", s)
    with pytest.raises(ValueError, match="Höchstens"):
        again.save_user("einer zu viel", s)
    again.save_user("P0", s)                                      # überschreiben geht weiter

    path.write_text("kaputt")                                     # kaputte Datei -> leer, kein Absturz
    broken = model.Presets(path)
    broken.load()
    assert broken.user == {}
    path.write_text(json.dumps({"presets": [{"name": "neutral"}, {"name": "ok", "eq": [99] * 10}, 7]}))
    broken.load()
    assert list(broken.user) == ["ok"] and broken.user["ok"]["eq"] == [12] * 10


def test_load_and_save(tmp_path):
    path = tmp_path / "sub" / "dsp.json"
    assert model.load(path) == model.defaults()
    s = model.validate({"bass": 3, "preset": ""})
    model.save(path, s)
    assert model.load(path) == s
    assert not [p for p in path.parent.iterdir() if p.name != "dsp.json"]     # keine Reste


def test_validate_survives_absurd_numbers():
    huge = 10 ** 400                                              # passt in keine Gleitkommazahl
    s = model.validate({"bass": huge, "eq": [huge] * 10, "headroom": -huge, "delay_ms": [huge],
                        "peq": [{"freq": huge, "gain": huge, "q": huge}], "loudness": {"low_boost": huge}})
    assert s == model.defaults()
    assert model.validate(json.loads('{"treble": 1e999, "bass": ' + "9" * 400 + "}")) == model.defaults()
    # Eine unbrauchbare Zahl als Headroom heißt "auto" – nicht "fest 0 dB" (= keine Reserve)
    assert model.validate({"headroom": float("nan")})["headroom"] == "auto"
    assert model.validate({"headroom": float("-inf")})["headroom"] == "auto"
    assert model.validate({"headroom": -999})["headroom"] == -24.0
