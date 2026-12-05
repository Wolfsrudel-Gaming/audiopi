"""Bausteine des Einmessens: Kalibrierdateien (calibration.py), Auto-EQ (eqfit.py), Ablage (store.py).

Die Ablage braucht kein numpy; der Rest wird ohne numpy übersprungen.
"""

import math
import time

import pytest

from soundpi.measure import calibration, store
from soundpi.measure.calibration import Calibration, Library, clean_name, parse

try:
    import numpy as np
except ImportError:                     # pragma: no cover
    np = None

needs_numpy = pytest.mark.skipif(np is None, reason="numpy fehlt")


# -- Kalibrierung -------------------------------------------------------------------------------

REW_TEXT = '''"Sens Factor =-0.9dB, SERNO: 7000001"
* label: UMIK-1 Beispiel
* trust: measured
* f_min: 20
* f_max: 20000
20.0	-1.60
50,0	-0,40
1000.0	0.00	12.5
10000.0	1.20
# Kommentar mit Raute
; Kommentar mit Strichpunkt
20000.0	3.50
'''


def test_parse_formats_and_meta():
    cal = parse(REW_TEXT, "umik")
    assert cal.name == "umik" and cal.label == "UMIK-1 Beispiel" and cal.trust == "measured"
    assert cal.freqs == [20.0, 50.0, 1000.0, 10000.0, 20000.0]
    assert cal.db == [-1.6, -0.4, 0.0, 1.2, 3.5]
    assert cal.f_min == 20.0 and cal.f_max == 20000.0
    assert cal.head() == {"name": "umik", "label": "UMIK-1 Beispiel", "trust": "measured",
                          "f_min": 20.0, "f_max": 20000.0, "builtin": False}
    # ohne Kopf: Grenzen aus den Daten, trust vorgegeben
    plain = parse("100 1\n200 2\n", "p", trust="generic")
    assert plain.trust == "generic" and plain.f_min == 100.0 and plain.f_max == 200.0 and plain.label == ""
    with pytest.raises(ValueError, match="Kalibrierdaten"):
        parse("* nur Kommentar\n")
    with pytest.raises(ValueError, match="Unplausibler"):
        parse("100 1\n200 99\n")


def test_at_interpolates_over_log_f_and_clamps():
    cal = Calibration(name="t", freqs=[100.0, 1000.0, 10000.0], db=[-2.0, 0.0, 4.0])
    assert cal.at([10.0, 100.0]) == [-2.0, -2.0]                  # unten konstant
    assert cal.at([10000.0, 50000.0]) == [4.0, 4.0]               # oben konstant
    mid = cal.at([math.sqrt(100.0 * 1000.0)])[0]                 # geometrische Mitte -> halber Weg
    assert mid == pytest.approx(-1.0)
    assert Calibration().at([1.0, 2.0]) == [0.0, 0.0]


def test_dump_roundtrip_and_clean_name():
    cal = Calibration(name="x", freqs=[20.0, 20000.0], db=[-1.0, 2.5], label="Mein Mikro", trust="generic",
                      f_min=30.0, f_max=15000.0)
    again = parse(cal.dump(), "x")
    assert again.freqs == cal.freqs and again.db == cal.db and again.label == "Mein Mikro"
    assert again.trust == "generic" and again.f_min == 30.0 and again.f_max == 15000.0
    assert clean_name("Mein Größer Test.TXT") == "mein-groesser-test"
    assert clean_name("  --UMIK 1--  ") == "umik-1"
    assert len(clean_name("a" * 80)) == calibration.NAME_LENGTH
    with pytest.raises(ValueError):
        clean_name("***")


def test_library_builtin_and_user(tmp_path):
    lib = Library(tmp_path / "mics")
    names = [c["name"] for c in lib.list()]
    assert names == ["flat", "dynamisch-gesang", "elektret-kugel", "wm8960-mems"]
    assert all(c["builtin"] for c in lib.list())
    flat = lib.get("flat")
    assert flat.trust == "none" and flat.at([20.0, 1000.0, 20000.0]) == [0.0, 0.0, 0.0]
    for name in ("elektret-kugel", "wm8960-mems", "dynamisch-gesang"):
        cal = lib.get(name)
        assert cal.trust == "generic" and 0 < cal.f_min < 100 and 8000 <= cal.f_max <= 10000
        assert cal.at([1000.0]) == [0.0]                          # Bezug 1 kHz
    assert lib.get("dynamisch-gesang").at([50.0])[0] < -5          # Bassabfall der Niere
    assert lib.get("dynamisch-gesang").at([4000.0])[0] > 3         # Präsenzanhebung
    assert lib.get("wm8960-mems").at([16000.0])[0] > 4             # MEMS-Resonanz
    assert lib.get("elektret-kugel").at([10000.0])[0] > 2

    saved = lib.save("Mein Mikro", REW_TEXT, label="Umik")
    assert saved.name == "mein-mikro" and saved.label == "Umik" and not saved.builtin
    assert (tmp_path / "mics" / "mein-mikro.txt").is_file()
    assert lib.get("mein-mikro").db == saved.db
    assert [c["name"] for c in lib.list()][-1] == "mein-mikro"     # eigene nach den mitgelieferten
    with pytest.raises(ValueError, match="mitgelieferten"):
        lib.save("flat", REW_TEXT)
    with pytest.raises(ValueError, match="löschen"):
        lib.delete("flat")
    with pytest.raises(ValueError, match="zu groß"):
        lib.save("gross", "1 1\n" * 200000)
    lib.delete("mein-mikro")
    assert lib.get("mein-mikro") is None
    with pytest.raises(KeyError):
        lib.delete("mein-mikro")


def test_library_user_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(calibration, "MAX_USER", 2)
    lib = Library(tmp_path / "mics")
    lib.save("a", "100 1\n200 2\n")
    lib.save("b", "100 1\n200 2\n")
    lib.save("b", "100 1\n200 3\n")                                # überschreiben zählt nicht
    with pytest.raises(ValueError, match="Höchstens 2"):
        lib.save("c", "100 1\n200 2\n")


@needs_numpy
def test_derive_with_different_rasters():
    from soundpi.measure import sweep

    f = sweep.raster()
    truth = -20.0 - 0.5 * np.log2(f / 1000.0)
    ref_cal = Calibration(name="ref", freqs=[20.0, 20000.0], db=[1.0, -3.0], trust="measured")
    ref_m = {"freqs": list(f), "mag_db": list(truth + np.array(ref_cal.at(f)))}      # Referenz-Mikro färbt
    coarse = f[::3]
    own_dev = 3.0 * np.tanh(np.log2(coarse / 2000.0))
    own_m = {"freqs": list(coarse), "mag_db": list(np.interp(np.log(coarse), np.log(f), truth) + own_dev)}
    cal = calibration.derive(ref_m, own_m, ref_cal, name="eigen", label="Eigenes")
    assert cal.name == "eigen" and cal.label == "Eigenes" and cal.trust == "measured"
    assert cal.f_min <= 25 and cal.f_max >= 19000
    want = np.interp(np.log(f), np.log(coarse), own_dev)
    want -= sweep.band_mean(f, want)
    inner = (f >= 50) & (f <= 15000)
    assert np.abs(np.array(cal.at(f)) - want)[inner].max() < 0.3
    generic = calibration.derive(ref_m, own_m, Calibration(name="g", freqs=[20.0, 20000.0], db=[0.0, 0.0],
                                                           trust="generic"), name="g2")
    assert generic.trust == "generic"
    with pytest.raises(ValueError, match="Kurve"):
        calibration.derive({"freqs": [1.0], "mag_db": [1.0]}, own_m, ref_cal)
    # kein gemeinsamer Bereich: Referenz-Kalibrierung gilt nur in einem winzigen Band
    narrow = Calibration(name="n", freqs=[19000.0, 19100.0], db=[0.0, 0.0], f_min=19000.0, f_max=19050.0)
    with pytest.raises(ValueError, match="brauchbaren Bereich"):
        calibration.derive(ref_m, own_m, narrow)


# -- Auto-EQ ------------------------------------------------------------------------------------

@needs_numpy
def test_target_curves():
    from soundpi.measure import eqfit, sweep

    f = sweep.raster()
    assert not eqfit.target_curve("flat", f).any() and not eqfit.target_curve("pa", f).any()
    warm = eqfit.target_curve("warm", f)
    car = eqfit.target_curve("car", f)
    at = lambda curve, x: float(curve[np.argmin(np.abs(f - x))])   # noqa: E731
    assert at(warm, 30) == pytest.approx(4.0, abs=0.05) and at(car, 30) == pytest.approx(6.0, abs=0.05)
    assert at(warm, 500) == pytest.approx(0.0, abs=0.1) and at(warm, 4000) == pytest.approx(-2.0, abs=0.1)
    assert at(car, 4000) == pytest.approx(-3.0, abs=0.1)
    assert at(warm, 1000) == pytest.approx(0.0, abs=0.05)
    assert [t["name"] for t in eqfit.TARGETS] == ["flat", "warm", "car", "pa"]
    with pytest.raises(ValueError):
        eqfit.target_curve("laut", f)


@needs_numpy
def test_fit_cuts_peaks_and_leaves_narrow_dips():
    from soundpi.dsp import biquad
    from soundpi.measure import eqfit, sweep

    f = sweep.raster()
    box = [{"type": "Peaking", "freq": 160.0, "gain": 7.0, "q": 3.0},         # Dröhnen
           {"type": "Peaking", "freq": 2500.0, "gain": 4.0, "q": 1.5},        # breite Überhöhung
           {"type": "Peaking", "freq": 700.0, "gain": -9.0, "q": 12.0}]       # schmale Auslöschung
    mag = -20.0 + np.array([sum(biquad.gain_db(biquad.from_params(48000, p), x, 48000) for p in box) for x in f])
    res = eqfit.fit(f, mag, "flat", 30.0, 16000.0, max_filters=6)
    # der schmale Einbruch bleibt absichtlich -> Restfehler, aber deutlich kleiner
    assert 1 <= len(res["filters"]) <= 6 and res["error_after"] < 0.6 * res["error_before"]
    assert all(fl["type"] == "Peaking" and 30.0 <= fl["freq"] <= 16000.0 for fl in res["filters"])
    cuts = {round(fl["freq"], -1): fl for fl in res["filters"] if fl["gain"] < -2}
    assert any(130 <= fr <= 200 for fr in cuts) and any(1800 <= fr <= 3500 for fr in cuts)
    assert all(fl["gain"] <= 3.0 for fl in res["filters"])                   # höchstens +3 dB
    assert not any(600 <= fl["freq"] <= 800 and fl["gain"] > 2 for fl in res["filters"])   # Einbruch bleibt
    assert len(res["predicted"]) == len(res["target_curve"]) == len(f)
    assert res["level"] == pytest.approx(sweep.band_mean(f, mag), abs=0.5)
    assert set(res) >= {"filters", "predicted", "error_before", "error_after", "target", "target_curve",
                        "level", "f_lo", "f_hi", "freqs", "mag_db"}
    # Vorhersage = Messung + Filterwirkung (dieselbe Biquad-Mathematik)
    total = eqfit.filters_db(res["filters"], f)
    assert np.allclose(np.array(res["predicted"]), mag + total, atol=0.02)
    assert np.allclose(total, 20 * np.log10(np.abs(sweep.filter_response(res["filters"], f))), atol=1e-6)


@needs_numpy
def test_fit_respects_range_and_count():
    from soundpi.measure import eqfit, sweep

    f = sweep.raster()
    mag = -20.0 + 6.0 * np.exp(-0.5 * ((np.log2(f / 60.0)) / 0.3) ** 2) \
        + 5.0 * np.exp(-0.5 * ((np.log2(f / 8000.0)) / 0.4) ** 2)
    low = eqfit.fit(f, mag, "flat", 20.0, 300.0, max_filters=8)
    assert low["filters"] and all(fl["freq"] <= 300.0 for fl in low["filters"])
    assert low["f_hi"] <= 300.0
    one = eqfit.fit(f, mag, "flat", 20.0, 20000.0, max_filters=1)
    assert len(one["filters"]) == 1
    none = eqfit.fit(f, mag, "flat", 20.0, 20000.0, max_filters=0)
    assert none["filters"] == [] and none["error_after"] == pytest.approx(none["error_before"], abs=1e-6)
    flat = eqfit.fit(f, np.full(len(f), -20.0), "flat", 20.0, 20000.0)
    assert flat["filters"] == [] and flat["error_before"] < 0.01
    smoothed = eqfit.fit(f, mag + np.random.default_rng(1).normal(0, 1.5, len(f)), "flat", 20.0, 20000.0,
                         smoothing="1/3")
    assert len(smoothed["filters"]) <= 8
    with pytest.raises(ValueError):
        eqfit.fit(f[:4], mag[:4], "flat")


# -- Ablage -------------------------------------------------------------------------------------

def measurement(output="fl", level=-20.0, n=5, **extra):
    freqs = [20.0 * 2 ** i for i in range(n)]
    data = {"output": output, "position": 1, "freqs": freqs, "mag_db": [level] * n, "level_db": level,
            "delay_ms": 1.0, "polarity": 1, "snr_db": 50.0, "clipped": False, "cal": "flat", "corrected": False}
    data.update(extra)
    return data


def test_store_save_list_delete(tmp_path):
    st = store.Store(tmp_path / "measure", limit=3)
    a = st.save(measurement(time=1000.0))
    b = st.save(measurement(output="fr", time=2000.0))
    assert store.valid_id(a["id"]) and a["id"] != b["id"] and a["time"] == 1000.0
    assert [h["id"] for h in st.list()] == [b["id"], a["id"]]                 # neueste zuerst
    assert "mag_db" not in st.list()[0] and st.list()[0]["output"] == "fr"
    assert st.get(a["id"])["mag_db"] == a["mag_db"] and st.get("nix") is None and st.get("../x") is None
    assert (tmp_path / "measure" / f"{a['id']}.json").is_file()
    # Grenze: älteste fallen raus
    st.save(measurement(time=3000.0))
    st.save(measurement(time=4000.0))
    assert len(st.list()) == 3 and a["id"] not in [h["id"] for h in st.list()]
    # neue Instanz liest dieselbe Ablage
    again = store.Store(tmp_path / "measure", limit=3)
    assert [h["id"] for h in again.list()] == [h["id"] for h in st.list()]
    assert st.delete(b["id"]) and not st.delete(b["id"])
    assert st.clear() == 2 and st.list() == []
    now = st.save(measurement())
    assert abs(now["time"] - time.time()) < 5
    assert st.save({**now, "name": "neu"})["id"] == now["id"]                 # gleiche ID bleibt


def test_average_is_energetic():
    first = measurement(level=0.0, name="a", delay_ms=2.5, snr_db=50.0)
    second = measurement(level=-10.0, polarity=-1, snr_db=30.0, clipped=True)
    avg = store.average([first, second], "Mittel")
    want = 10 * math.log10((1 + 0.1) / 2)
    assert all(v == pytest.approx(want, abs=0.01) for v in avg["mag_db"])
    assert avg["level_db"] == pytest.approx(want, abs=0.01)
    assert avg["name"] == "Mittel" and avg["output"] == "fl" and avg["position"] == 0
    assert avg["delay_ms"] == 2.5 and avg["snr_db"] == 30.0 and avg["clipped"] is True
    assert avg["polarity"] == 1 and "id" not in avg and "time" not in avg
    mixed = store.average([first, measurement(output="fr")])
    assert mixed["output"] == "" and mixed["name"] == "Mittel aus 2 Messungen"
    assert store.average([first, second, measurement(polarity=-1)])["polarity"] == -1
    with pytest.raises(ValueError):
        store.average([{"output": "fl"}])


def test_average_interpolates_other_raster():
    base = measurement(level=-10.0, n=5)                                      # 20 … 320 Hz, 5 Punkte
    other = {"output": "fl", "freqs": [20.0, 320.0], "mag_db": [-10.0, 0.0], "snr_db": 40}
    avg = store.average([base, other])
    assert avg["freqs"] == base["freqs"]
    # bei 80 Hz (Mitte über log f) hat „other“ −5 dB -> Mittel aus −10 und −5 dB
    assert avg["mag_db"][2] == pytest.approx(10 * math.log10((0.1 + 10 ** -0.5) / 2), abs=0.01)
    assert avg["mag_db"][0] == pytest.approx(-10.0, abs=0.01)
    assert avg["sources"] == []
