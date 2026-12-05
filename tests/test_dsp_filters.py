"""Biquad-Formeln, Frequenzgang und Headroom gegen nachgerechnete Referenzwerte."""

import math

import pytest

from soundpi import config
from soundpi.dsp import biquad, build, model, response

FS = 48000


def close(value, expected, tol):
    return abs(value - expected) < tol


def db(c, f, fs=FS):
    return biquad.gain_db(c, f, fs)


def test_peaking_coefficients_by_hand():
    # Von Hand: omega = 2*pi*1000/48000 = 0.1308997, sin = 0.1305262, cos = 0.9914449,
    # A = 10^(6/40) = 1.4125375, alpha = sin/(2*1) = 0.0652631
    # b0 = 1 + alpha*A = 1.0921866, b1 = -2*cos = -1.9828897, b2 = 1 - alpha*A = 0.9078134
    # a0 = 1 + alpha/A = 1.0462027, a2 = 1 - alpha/A = 0.9537973  -> alles durch a0
    b0, b1, b2, a1, a2 = biquad.peaking(FS, 1000.0, 6.0, q=1.0)
    assert close(b0, 1.0439531, 1e-6) and close(b1, -1.8953207, 1e-6) and close(b2, 0.8677223, 1e-6)
    assert close(a1, -1.8953207, 1e-6) and close(a2, 0.9116754, 1e-6)
    c = (b0, b1, b2, a1, a2)
    assert biquad.is_stable(c)
    assert close(db(c, 1000), 6.0, 1e-9)            # in der Mitte genau die Anhebung
    assert close(db(c, 20), 0.0, 0.01) and close(db(c, 20000), 0.0, 0.05)   # weit weg ~0 dB
    assert 2.0 < db(c, 1500) < 4.5                  # Flanke


def test_peaking_zero_gain_is_transparent():
    c = biquad.peaking(FS, 1000.0, 0.0, q=1.41)
    assert all(close(db(c, f), 0.0, 1e-9) for f in (20, 500, 1000, 5000, 20000))
    cut = biquad.peaking(FS, 250.0, -9.5, q=2.0)
    assert close(db(cut, 250), -9.5, 1e-9)


def test_same_results_as_camilladsp_unit_tests():
    # Gleiche Parameter und Sollwerte wie die Tests in camilladsp src/filters/biquad.rs (44,1 kHz)
    fs = 44100
    q = 1 / math.sqrt(2)
    hp = biquad.highpass(fs, 100.0, q)
    assert close(db(hp, 100, fs), -3.0, 0.1) and close(db(hp, 25, fs), -24.0, 0.2) and close(db(hp, 400, fs), 0.0, 0.1)
    lp = biquad.lowpass(fs, 100.0, q)
    assert close(db(lp, 100, fs), -3.0, 0.1) and close(db(lp, 10, fs), 0.0, 0.1) and close(db(lp, 400, fs), -24.0, 0.2)
    lpfo = biquad.lowpass_fo(fs, 100.0)
    assert close(db(lpfo, 100, fs), -3.0, 0.1) and close(db(lpfo, 400, fs), -12.3, 0.1)
    hpfo = biquad.highpass_fo(fs, 100.0)
    assert close(db(hpfo, 100, fs), -3.0, 0.1) and close(db(hpfo, 25, fs), -12.3, 0.1)
    pk = biquad.peaking(fs, 100.0, 7.0, q=3.0)
    assert close(db(pk, 100, fs), 7.0, 0.1) and close(db(pk, 25, fs), 0.0, 0.1) and close(db(pk, 400, fs), 0.0, 0.1)
    no = biquad.notch(fs, 100.0, q=3.0)
    assert db(no, 100, fs) < -40 and close(db(no, 25, fs), 0.0, 0.1) and close(db(no, 400, fs), 0.0, 0.1)
    bp = biquad.bandpass(fs, 100.0, q=1.0)
    assert close(db(bp, 100, fs), 0.0, 0.1) and close(db(bp, 25, fs), -12.0, 0.3)
    hs = biquad.highshelf(fs, 100.0, -24.0, slope=6.0)
    assert close(db(hs, 100, fs), -12.0, 0.1) and close(db(hs, 200, fs), -18.0, 1.0)
    assert close(db(hs, 1, fs), 0.0, 0.1) and close(db(hs, 10000, fs), -24.0, 0.1)
    ls = biquad.lowshelf(fs, 100.0, -24.0, slope=6.0)
    assert close(db(ls, 100, fs), -12.0, 0.1) and close(db(ls, 50, fs), -18.0, 1.0)
    assert close(db(ls, 1, fs), -24.0, 0.1) and close(db(ls, 10000, fs), 0.0, 0.1)
    hsfo = biquad.highshelf_fo(fs, 100.0, -12.0)
    assert close(db(hsfo, 100, fs), -6.0, 0.1) and close(db(hsfo, 10000, fs), -12.0, 0.1)
    lsfo = biquad.lowshelf_fo(fs, 100.0, -12.0)
    assert close(db(lsfo, 100, fs), -6.0, 0.1) and close(db(lsfo, 1, fs), -12.0, 0.1)
    ap = biquad.allpass(fs, 100.0, q=3.0)
    assert close(db(ap, 100, fs), 0.0, 0.01) and close(db(ap, 10000, fs), 0.0, 0.01)
    assert close(db(biquad.allpass_fo(fs, 100.0), 1000, fs), 0.0, 0.01)


def test_shelves_with_q():
    ls = biquad.lowshelf(FS, 100.0, 6.0, q=0.7)
    assert close(db(ls, 1), 6.0, 0.01)              # ganz unten die volle Anhebung
    assert close(db(ls, 100), 3.0, 1e-6)            # an der Eckfrequenz genau die Hälfte (in dB)
    assert close(db(ls, 20000), 0.0, 0.01)
    hs = biquad.highshelf(FS, 10000.0, -4.0, q=0.7)
    assert close(db(hs, 23900), -4.0, 0.01) and close(db(hs, 10000), -2.0, 1e-6) and close(db(hs, 100), 0.0, 0.01)
    # Steilheit 12 dB/Oktave ist dasselbe wie Q = 0.7071 (S = 1)
    a, b = biquad.lowshelf(FS, 70.0, 6.0, slope=12.0), biquad.lowshelf(FS, 70.0, 6.0, q=1 / math.sqrt(2))
    assert all(close(x, y, 1e-12) for x, y in zip(a, b))


def test_from_params_matches_functions():
    assert biquad.from_params(FS, {"type": "Peaking", "freq": 1000, "gain": 6, "q": 1}) == \
        biquad.peaking(FS, 1000, 6, q=1)
    assert biquad.from_params(FS, {"type": "Peaking", "freq": 1000, "gain": 6, "bandwidth": 1}) == \
        biquad.peaking(FS, 1000, 6, bandwidth=1)
    assert biquad.from_params(FS, {"type": "Notch", "freq": 50, "q": 5}) == biquad.notch(FS, 50, q=5)
    assert biquad.from_params(FS, {"type": "Free", "a1": 0.1, "a2": 0.2, "b0": 1, "b1": 2, "b2": 3}) == \
        (1, 2, 3, 0.1, 0.2)
    with pytest.raises(ValueError):
        biquad.from_params(FS, {"type": "LinkwitzTransform", "freq": 1})
    # eine Oktave Bandbreite entspricht etwa Q 1.41
    a, b = biquad.peaking(FS, 1000, 6, bandwidth=1.0), biquad.peaking(FS, 1000, 6, q=1.41)
    assert close(db(a, 1400), db(b, 1400), 0.1)


def test_butterworth_and_linkwitz_riley_q():
    # Sollwerte aus den Tests in camilladsp src/filters/biquadcombo.rs
    def same(a, b):
        return len(a) == len(b) and all(close(x, y, 0.01) for x, y in zip(a, b))
    assert same(biquad.butterworth_q(2), [0.707])
    assert same(biquad.butterworth_q(5), [1.62, 0.62, -1.0])
    assert same(biquad.butterworth_q(8), [2.56, 0.9, 0.6, 0.51])
    assert same(biquad.linkwitzriley_q(2), [0.5])
    assert same(biquad.linkwitzriley_q(4), [0.707, 0.707])
    assert same(biquad.linkwitzriley_q(10), [1.62, 0.62, 1.62, 0.62, 0.5])


@pytest.mark.parametrize("order", [2, 4, 8])
def test_linkwitz_riley_minus_6_db_at_crossover(order):
    hp = biquad.combo_from_params(FS, {"type": "LinkwitzRileyHighpass", "freq": 110.0, "order": order})
    lp = biquad.combo_from_params(FS, {"type": "LinkwitzRileyLowpass", "freq": 110.0, "order": order})
    assert len(hp) == len(biquad.linkwitzriley_q(order))

    def total(sections, f):
        return sum(db(c, f) for c in sections)
    assert close(total(hp, 110), -6.02, 0.01) and close(total(lp, 110), -6.02, 0.01)
    assert close(total(hp, 5000), 0.0, 0.05) and close(total(lp, 5), 0.0, 0.05)
    # Sperrbereich: 6 dB je Ordnung und Oktave -> eine Dekade tiefer ca. 20 dB * Ordnung
    assert close(total(hp, 11), -20.0 * order, 1.0)
    if order == 4:
        # LR4-Hoch- und -Tiefpass sind gleichphasig: ihre Beträge ergänzen sich zu 1
        for f in (30, 80, 110, 200, 1000):
            mag = lambda s: math.prod(biquad.magnitude(c, f, FS) for c in s)  # noqa: E731
            assert close(mag(hp) + mag(lp), 1.0, 1e-6)


def test_butterworth_combo_and_tilt():
    hp = biquad.combo_from_params(FS, {"type": "ButterworthHighpass", "freq": 100.0, "order": 3})
    assert len(hp) == 2 and close(sum(db(c, 100) for c in hp), -3.01, 0.01)
    tilt = biquad.combo_from_params(FS, {"type": "Tilt", "gain": 6.0})
    assert close(sum(db(c, 5) for c in tilt), -3.0, 0.2) and close(sum(db(c, 23000) for c in tilt), 3.0, 0.2)
    with pytest.raises(ValueError):
        biquad.combo_from_params(FS, {"type": "FivePointPeq"})


def test_frequency_grid():
    f = response.FREQS
    assert len(f) == 96 and close(f[0], 20.0, 1e-9) and close(f[-1], 20000.0, 1e-6)
    ratios = {round(b / a, 9) for a, b in zip(f, f[1:])}
    assert len(ratios) == 1                          # logarithmisch gleichmäßig


# -- Frequenzgang der ganzen Kette und Headroom -------------------------------------------------

def dspcfg(**over):
    return {**config.defaults("car")["dsp"], **over}


def conf_for(layout="stereo", **settings):
    return build.build_config(model.merge(model.defaults(), settings), dspcfg(layout=layout))


def at(curve, freq):
    i = min(range(len(response.FREQS)), key=lambda n: abs(response.FREQS[n] - freq))
    return curve[i]


def test_flat_settings_give_flat_response():
    r = response.display(conf_for(), -1.0)
    assert r["freqs"][0] == 20.0 and r["freqs"][-1] == 20000.0 and len(r["left"]) == len(r["right"]) == 96
    assert all(abs(v) < 0.01 for v in r["left"] + r["right"]) and r["headroom_db"] == -1.0


def test_response_follows_eq_and_peq_per_channel():
    eq = [0] * 10
    eq[5] = 6           # 1 kHz
    conf = conf_for(eq=eq, bass=4, peq=[
        {"type": "Peaking", "freq": 4000, "gain": -8, "q": 3, "channel": "left"},
        {"type": "Notch", "freq": 8000, "q": 8, "channel": "right"}])
    r = response.display(conf, 0)
    assert close(at(r["left"], 1000), 6.0, 0.2) and close(at(r["right"], 1000), 6.0, 0.2)
    assert close(at(r["left"], 20), 4.0, 0.3)                    # Bass-Shelf
    assert at(r["left"], 4000) < -6.5 and abs(at(r["right"], 4000)) < 1.0
    # die Kerbe liegt zwischen zwei Stützstellen, die Kurve zeigt sie trotzdem deutlich
    assert at(r["right"], 8000) < -4 and abs(at(r["left"], 8000)) < 2.5


def test_response_shows_highpass_but_not_gains_or_loudness():
    conf = conf_for(highpass={"enabled": True, "freq": 110, "order": 4}, balance=10, gain_db=[-6, -6, 0, 0],
                    loudness={"enabled": True, "low_boost": 12, "high_boost": 12})
    r = response.display(conf, 0)
    assert at(r["left"], 20) < -50 and close(at(r["left"], 1000), 0.0, 0.05)     # Hochpass sichtbar
    assert close(at(r["left"], 10000), 0.0, 0.05)                              # keine Pegel, keine Loudness
    # mit Pegeln gerechnet: links -6 dB Kanalpegel und -20 dB Balance
    full = response.pipeline_response(conf, [1000.0], skip=("headroom",))
    assert close(full[0][0], -26.0, 0.05) and close(full[1][0], -6.0, 0.05)


def test_auto_headroom_equals_largest_boost():
    assert conf_for(limiter={"enabled": False})["filters"]["headroom"]["parameters"]["gain"] == 0.0
    eq = [0] * 10
    eq[5] = 6
    head = conf_for(eq=eq, limiter={"enabled": False})["filters"]["headroom"]["parameters"]["gain"]
    assert close(head, -6.0, 0.11) and head <= -6.0
    # Bänder überlagern sich: zwei Nachbarn mit +6 dB ergeben mehr als 6 dB
    eq[4] = 6
    both = conf_for(eq=eq, limiter={"enabled": False})["filters"]["headroom"]["parameters"]["gain"]
    assert both < -6.5
    # nur Absenkungen: nie über 0
    cut = conf_for(eq=[-6] * 10, bass=-12, limiter={"enabled": False})
    assert cut["filters"]["headroom"]["parameters"]["gain"] == 0.0
    # ein schmales Filter zwischen den 96 Stützstellen wird trotzdem gefunden
    narrow = conf_for(peq=[{"type": "Peaking", "freq": 1033, "gain": 6, "q": 30}], limiter={"enabled": False})
    assert close(narrow["filters"]["headroom"]["parameters"]["gain"], -6.0, 0.11)
    # nur ein Kanal angehoben: zählt trotzdem
    left = conf_for(peq=[{"type": "Peaking", "freq": 500, "gain": 5, "q": 2, "channel": "left"}],
                    limiter={"enabled": False})
    assert close(left["filters"]["headroom"]["parameters"]["gain"], -5.0, 0.11)


def test_auto_headroom_accounts_for_limiter_threshold_and_levels():
    # Der Limiter ist ein harter Clipper bei clip_db: der Headroom hält volle Aussteuerung darunter
    # (plus 0,1 dB Reserve-Marge, damit volle Aussteuerung nicht genau auf der Schwelle liegt)
    assert conf_for()["filters"]["headroom"]["parameters"]["gain"] == -1.1
    assert conf_for(limiter={"enabled": True, "clip_db": -3})["filters"]["headroom"]["parameters"]["gain"] == -3.1
    eq = [0] * 10
    eq[2] = 4
    assert close(conf_for(eq=eq)["filters"]["headroom"]["parameters"]["gain"], -5.1, 0.11)
    # Kanalpegel -3 dB auf allen Kanälen nimmt 3 dB der Anhebung auf
    conf = conf_for(eq=eq, gain_db=[-3, -3, -3, -3], limiter={"enabled": False})
    assert close(conf["filters"]["headroom"]["parameters"]["gain"], -1.0, 0.11)
    # Subwoofer mit +6 dB braucht Reserve, obwohl der EQ flach ist
    sub = conf_for("front_sub", sub={"enabled": True, "gain": 6}, limiter={"enabled": False})
    assert close(sub["filters"]["headroom"]["parameters"]["gain"], -6.0, 0.11)
    assert response.limiter_ceiling(conf_for()) == -1.0 and response.limiter_ceiling(conf) == 0.0


def test_fixed_headroom_and_loudness_reserve():
    eq = [12] * 10
    assert conf_for(eq=eq, headroom=-3)["filters"]["headroom"]["parameters"]["gain"] == -3.0
    assert conf_for(headroom=5)["filters"]["headroom"]["parameters"]["gain"] == 0.0     # nie > 0
    # Loudness braucht Reserve nur, wenn sie bei der höchsten Lautstärke noch anhebt:
    # reference_db -15 und max_db 0 -> keine Anhebung bei voller Lautstärke
    loud = {"enabled": True, "reference_db": -15, "low_boost": 12, "high_boost": 12}
    s = model.merge(model.defaults(), {"loudness": loud, "limiter": {"enabled": False}})
    assert build.build_config(s, dspcfg())["filters"]["headroom"]["parameters"]["gain"] == 0.0
    # max_db -25: Fader 10 dB unter der Referenz -> halbe Anhebung (6 dB) als Reserve
    conf = build.build_config(s, dspcfg(max_db=-25.0))
    assert close(conf["filters"]["headroom"]["parameters"]["gain"], -6.0, 0.11)
    assert response.loudness_rel_boost(-25, -15) == 0.5 and response.loudness_rel_boost(0, -15) == 0.0
    assert response.loudness_rel_boost(-60, -15) == 1.0
    # ausgeschaltet -> keine Reserve
    s["loudness"]["enabled"] = False
    assert build.build_config(s, dspcfg(max_db=-25.0))["filters"]["headroom"]["parameters"]["gain"] == 0.0


def test_mixer_sum_for_subwoofer_is_unity():
    conf = conf_for("front_sub", sub={"enabled": True, "lowpass": 90})
    curves = response.pipeline_response(conf, [30.0, 90.0, 1000.0], skip=("headroom",))
    assert len(curves) == 4
    assert close(curves[2][0], 0.0, 0.2) and close(curves[2][1], -6.0, 0.1) and curves[2][2] < -60
    assert curves[3] == curves[2]
    # Sub aus -> stumm
    off = response.pipeline_response(conf_for("front_sub"), [30.0], skip=("headroom",))
    assert off[2][0] == response.FLOOR_DB and close(off[0][0], 0.0, 0.01)


@pytest.mark.parametrize("kind,freq,gain,q", [
    ("Lowshelf", 1000, 6, 30), ("Lowshelf", 15500, -15, 30), ("Highshelf", 9000, -6, 30),
    ("Highshelf", 113, 3, 10), ("Lowshelf", 15500, -15, 5), ("Highshelf", 61, 6, 5),
])
def test_auto_headroom_finds_resonance_of_steep_shelves(kind, freq, gain, q):
    """Ein Shelf mit hoher Güte überhöht neben seiner Eckfrequenz weit über die eingestellte
    Anhebung hinaus – sogar bei einer Absenkung. Die Spitze ist schmal und liegt nicht auf dem
    Raster; der Headroom muss sie trotzdem abdecken."""
    conf = conf_for(peq=[{"type": kind, "freq": freq, "gain": gain, "q": q}], limiter={"enabled": False})
    # wahres Maximum: sehr feines Raster zwei Oktaven um die Eckfrequenz
    fine = [f for f in (freq * 2 ** (i / 4000) for i in range(-8000, 8001)) if 20 <= f <= 20000]
    peak = max(response.pipeline_response(conf, fine, skip=("headroom",))[0])
    assert peak > abs(gain) / 2 + 3                       # die Überhöhung gibt es wirklich
    head = conf["filters"]["headroom"]["parameters"]["gain"]
    assert head <= -peak + 0.06, f"Spitze {peak:.2f} dB, Headroom nur {head} dB"
    assert head >= -peak - 0.11                           # und nicht mehr Reserve als nötig


def test_resonance_points_only_for_narrow_resonances():
    # Die EQ-Bänder und Bass/Höhen brauchen (fast) keine Zusatzpunkte – Rechenzeit beim Schieben.
    # Nur die obersten Bänder werden nahe der halben Abtastrate schmal (je höchstens 25 Punkte).
    assert len(response._critical_freqs(conf_for(eq=[12] * 8 + [0, 0], bass=12, treble=12))) <= 2 * 96 + 14 + 25
    assert len(response._critical_freqs(conf_for(eq=[12] * 10, bass=12, treble=12))) <= 2 * 96 + 14 + 50
    c = biquad.lowshelf(FS, 1000, 6, q=30)
    points = response._resonance_freqs(c, FS)
    assert points and 800 < min(points) and max(points) < 900       # Pol bei 1000 Hz / sqrt(A)
    assert response._resonance_freqs(biquad.lowshelf(FS, 100, 12, q=0.7), FS) == []
    assert response._resonance_freqs(biquad.highpass_fo(FS, 100), FS) == []
