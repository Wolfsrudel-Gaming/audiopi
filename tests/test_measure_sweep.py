"""Einmessen: Messsignal und Auswertung gegen eine nachgebildete Strecke mit bekannten Werten.

Die Strecke (Biquads + Verzögerung + Polarität + Rauschen) ist hier unabhängig vom Modul
nachgebaut: einmal im Frequenzbereich, einmal als Filter im Zeitbereich.
"""

import math
import time

import pytest

np = pytest.importorskip("numpy")

from soundpi.dsp import biquad  # noqa: E402
from soundpi.measure import sweep  # noqa: E402
from soundpi.measure.calibration import Calibration  # noqa: E402

RATE = 48000
BOX = [{"type": "Highpass", "freq": 70.0, "q": 0.7},
       {"type": "Peaking", "freq": 180.0, "gain": 6.0, "q": 3.0},
       {"type": "Peaking", "freq": 1200.0, "gain": -5.0, "q": 2.0},
       {"type": "Peaking", "freq": 5000.0, "gain": 4.0, "q": 2.5}]


def true_db(filters, freqs):
    return np.array([sum(biquad.gain_db(biquad.from_params(RATE, p), f, RATE) for p in filters)
                     for f in freqs])


def path(stereo, filters, delay, ref_delay, *, invert=False, gain=0.25, ref_gain=0.25,
         noise=1e-4, lead=0.3, seed=3, dc=0.0):
    """Aufnahme = Kanal B durch die Box (verzögert um `delay` Samples) + Kanal A (verzögert)."""
    x = np.asarray(stereo, dtype=float) / 32768.0
    total = len(x) + int(lead * RATE) + 4800
    n = 1 << (total + RATE).bit_length()
    f = np.fft.rfftfreq(n, 1 / RATE)
    z = np.exp(-2j * np.pi * f / RATE)
    hb = np.ones(len(f), dtype=complex)
    for p in filters:
        b0, b1, b2, a1, a2 = biquad.from_params(RATE, p)
        hb *= (b0 + b1 * z + b2 * z * z) / (1 + a1 * z + a2 * z * z)
    shift = int(lead * RATE)
    hb *= z ** (shift + delay) * gain * (-1 if invert else 1)
    ha = z ** (shift + ref_delay) * ref_gain
    y = np.fft.irfft(np.fft.rfft(x[:, 1], n) * hb + np.fft.rfft(x[:, 0], n) * ha, n)[:total]
    return y + np.random.default_rng(seed).standard_normal(total) * noise + dc


def test_signal_layout():
    sig = sweep.make_signal()
    assert sig.stereo.dtype == np.int16 and sig.stereo.shape[1] == 2
    assert sig.seconds == pytest.approx(0.1 + 0.16 + 0.3 + 3.0 + 1.0, abs=0.001)
    a, b = sig.stereo[:, 0], sig.stereo[:, 1]
    # Referenz und Sweep liegen auf getrennten Kanälen und überlappen sich zeitlich nicht
    assert not a[sig.sweep_start:].any() and not b[:sig.sweep_start].any()
    assert not a[:sig.ref_start].any() and a[sig.ref_start:sig.ref_start + len(sig.ref)].any()
    assert sig.sweep_start - (sig.ref_start + len(sig.ref)) == int(0.3 * RATE)
    # −12 dBFS, 1 s Nachlauf
    assert 20 * math.log10(np.abs(b).max() / 32768) == pytest.approx(-12.0, abs=0.05)
    assert 20 * math.log10(np.abs(a).max() / 32768) == pytest.approx(-12.0, abs=0.3)
    assert not b[sig.sweep_start + len(sig.sweep):].any()
    assert len(b) - (sig.sweep_start + len(sig.sweep)) == RATE
    # Ein-/Ausblenden: Anfang und Ende leise
    assert abs(int(b[sig.sweep_start + 5])) < 400 and abs(int(b[sig.sweep_start + len(sig.sweep) - 5])) < 400


def test_raster_and_sweep_frequencies():
    f = sweep.raster()
    assert len(f) == 241 and f[0] == pytest.approx(20) and f[-1] == pytest.approx(20000)
    assert f[24] / f[0] == pytest.approx(2.0, rel=0.01)            # 24 Punkte je Oktave
    sw = sweep.log_sweep(20, 20000, 3.0, RATE)
    spec = np.abs(np.fft.rfft(sw))
    freq = np.fft.rfftfreq(len(sw), 1 / RATE)
    inband = spec[(freq > 30) & (freq < 18000)].min()
    assert spec[freq > 22500].max() < 0.05 * inband               # außerhalb kaum Energie


def test_analyze_finds_magnitude_delay_polarity():
    sig = sweep.make_signal()
    rec = path(sig.stereo, BOX, delay=347, ref_delay=140, invert=True)
    start = time.perf_counter()
    res = sweep.analyze(rec, sig)
    elapsed = time.perf_counter() - start
    f = np.array(res["freqs"])
    got = np.array(res["mag_db"])
    want = true_db(BOX, f) + 20 * math.log10(0.25)
    band = (f >= 100) & (f <= 10000)
    assert np.abs(got - want)[band].max() < 0.5
    assert res["delay_ms"] == pytest.approx((347 - 140) / RATE * 1000, abs=0.05)
    assert res["polarity"] == -1
    assert res["ref_ok"] and not res["clipped"]
    # Sweep −12 dBFS · 0,25 ≈ −27 dBFS effektiv, Rauschen −80 dBFS -> rund 50 dB Abstand
    assert 40 < res["snr_db"] < 62
    sel = (f >= 300) & (f <= 3000)
    assert res["level_db"] == pytest.approx(float(np.mean(got[sel])), abs=0.02)
    assert elapsed < 1.0                                           # Pi 4 ist ~5x langsamer


def test_delay_is_relative_to_reference():
    sig = sweep.make_signal(seconds=1.0)
    flat = [{"type": "Highpass", "freq": 40.0, "q": 0.7}]
    base = sweep.analyze(path(sig.stereo, flat, delay=200, ref_delay=200), sig)
    late = sweep.analyze(path(sig.stereo, flat, delay=296, ref_delay=200, lead=0.37), sig)
    early = sweep.analyze(path(sig.stereo, flat, delay=104, ref_delay=200, lead=0.21), sig)
    assert base["delay_ms"] == pytest.approx(0.0, abs=0.05)
    assert late["delay_ms"] - base["delay_ms"] == pytest.approx(2.0, abs=0.05)
    assert early["delay_ms"] - base["delay_ms"] == pytest.approx(-2.0, abs=0.05)
    assert base["polarity"] == late["polarity"] == 1


def _biquad_time(x, coeffs):
    b0, b1, b2, a1, a2 = coeffs
    y = [0.0] * len(x)
    x1 = x2 = y1 = y2 = 0.0
    for i, v in enumerate(x.tolist()):
        out = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, v, y1, out
        y[i] = out
    return np.array(y)


def test_analyze_against_time_domain_filter():
    """Gegenprobe mit einem echten IIR-Filter im Zeitbereich (keine FFT in der Strecke)."""
    sig = sweep.make_signal(f0=40, f1=20000, seconds=1.0)
    box = [{"type": "Peaking", "freq": 800.0, "gain": 6.0, "q": 2.0}]
    b = sig.stereo[:, 1] / 32768.0
    for p in box:
        b = _biquad_time(b, biquad.from_params(RATE, p))
    lead, delay, ref_delay = int(0.3 * RATE), 100, 52
    rec = np.zeros(len(b) + lead + 4800)
    rec[lead + delay:lead + delay + len(b)] += 0.5 * b
    rec[lead + ref_delay:lead + ref_delay + len(b)] += 0.5 * sig.stereo[:, 0] / 32768.0
    rec += np.random.default_rng(1).standard_normal(len(rec)) * 1e-4
    res = sweep.analyze(rec, sig)
    f = np.array(res["freqs"])
    band = (f >= 100) & (f <= 10000)
    err = np.array(res["mag_db"]) - (true_db(box, f) + 20 * math.log10(0.5))
    assert np.abs(err)[band].max() < 0.5
    assert res["delay_ms"] == pytest.approx(1.0, abs=0.05)
    assert res["polarity"] == 1


def test_fixed_window_and_smoothing():
    sig = sweep.make_signal(seconds=1.0)
    rec = path(sig.stereo, BOX, delay=300, ref_delay=300)
    fixed = sweep.analyze(rec, sig, window_ms=200.0)
    f = np.array(fixed["freqs"])
    band = (f >= 100) & (f <= 10000)
    want = true_db(BOX, f) + 20 * math.log10(0.25)
    assert np.abs(np.array(fixed["mag_db"]) - want)[band].max() < 0.5
    # Glättung macht die Überhöhung bei 180 Hz flacher, ändert aber den Pegel kaum
    raw = np.array(sweep.analyze(rec, sig)["mag_db"])
    third = np.array(sweep.analyze(rec, sig, smoothing="1/3")["mag_db"])
    i = int(np.argmin(np.abs(f - 180)))
    assert third[i] < raw[i] - 0.5
    assert abs(third[band].mean() - raw[band].mean()) < 0.5


def test_smooth_modes():
    f = sweep.raster()
    spike = np.zeros(len(f))
    spike[120] = 12.0
    assert np.array_equal(sweep.smooth(f, spike, "none"), spike)
    widths = {}
    for mode in ("1/12", "1/6", "1/3", "1/1"):
        out = sweep.smooth(f, spike, mode)
        widths[mode] = int(np.count_nonzero(out > 0.01))
        assert out.max() < 12.0
        # Leistung bleibt erhalten (energetische Mittelung)
        assert np.sum(10 ** (out / 10) - 1) == pytest.approx(10 ** 1.2 - 1, rel=0.02)
    assert widths["1/12"] < widths["1/6"] < widths["1/3"] < widths["1/1"]
    assert widths["1/3"] == pytest.approx(8, abs=1)               # 1/3 Oktave = 8 Rasterpunkte
    # "var": im Bass schmal (1/12), in den Höhen breit (1/3)
    low, high = np.zeros(len(f)), np.zeros(len(f))
    low[30], high[200] = 12.0, 12.0
    assert np.count_nonzero(sweep.smooth(f, low, "var") > 0.01) < np.count_nonzero(
        sweep.smooth(f, high, "var") > 0.01)
    # dB-Mittelung: Mittelwert eines Sprungs
    flat = sweep.smooth(f, np.full(len(f), -7.0), "1/3", domain="db")
    assert np.allclose(flat, -7.0)
    with pytest.raises(ValueError):
        sweep.smooth(f, spike, "1/5")


def test_clipping_and_noise_are_reported():
    sig = sweep.make_signal(seconds=1.0)
    loud = np.clip(path(sig.stereo, BOX, 300, 300, gain=8.0), -1.0, 1.0)
    res = sweep.analyze(loud, sig)
    assert res["clipped"] and res["peak_db"] > -0.1
    noisy = sweep.analyze(path(sig.stereo, BOX, 300, 300, noise=0.02), sig)
    clean = sweep.analyze(path(sig.stereo, BOX, 300, 300, noise=1e-5), sig)
    assert not noisy["clipped"] and noisy["snr_db"] < 12
    assert clean["snr_db"] > noisy["snr_db"] + 40
    # Gleichanteil (Mikrofon-Offset) stört weder Pegel noch Störabstand
    offset = sweep.analyze(path(sig.stereo, BOX, 300, 300, noise=1e-5, dc=0.05), sig)
    assert offset["snr_db"] == pytest.approx(clean["snr_db"], abs=1.0)
    assert offset["level_db"] == pytest.approx(clean["level_db"], abs=0.05)


def test_reference_missing_gives_no_delay():
    sig = sweep.make_signal(seconds=1.0)
    rec = path(sig.stereo, BOX, 300, 300, ref_gain=0.0)
    res = sweep.analyze(rec, sig)
    assert res["ref_ok"] is False and res["delay_ms"] is None
    f = np.array(res["freqs"])
    band = (f >= 100) & (f <= 10000)
    want = true_db(BOX, f) + 20 * math.log10(0.25)
    assert np.abs(np.array(res["mag_db"]) - want)[band].max() < 0.5   # Kurve stimmt trotzdem
    with pytest.raises(ValueError):
        sweep.analyze(rec[:20000], sig)


def test_calibration_is_subtracted():
    sig = sweep.make_signal(seconds=1.0)
    rec = path(sig.stereo, BOX, 300, 300)
    cal = Calibration(name="t", freqs=[20.0, 1000.0, 20000.0], db=[-6.0, 0.0, 5.0])
    plain = np.array(sweep.analyze(rec, sig)["mag_db"])
    fixed = sweep.analyze(rec, sig, cal=cal)
    f = np.array(fixed["freqs"])
    diff = plain - np.array(fixed["mag_db"])
    assert np.allclose(diff, np.array(cal.at(f)), atol=0.011)
    i = int(np.argmin(np.abs(f - 10000)))
    assert diff[i] == pytest.approx(5.0 * math.log(10) / math.log(20), abs=0.05)   # log-f-Interpolation


def test_limited_sweep_range_for_tweeter():
    sig = sweep.make_signal(f0=1250, f1=20000, seconds=1.0)
    assert not np.any(np.abs(np.fft.rfft(sig.sweep))[:int(600 / (RATE / len(sig.sweep)))] > 5.0)
    box = [{"type": "Highpass", "freq": 2500.0, "q": 0.7}]
    res = sweep.analyze(path(sig.stereo, box, 250, 250), sig)
    f = np.array(res["freqs"])
    band = (f >= 1500) & (f <= 10000)
    want = true_db(box, f) + 20 * math.log10(0.25)
    assert np.abs(np.array(res["mag_db"]) - want)[band].max() < 0.5
    assert res["delay_ms"] == pytest.approx(0.0, abs=0.05)
    assert min(res["mag_db"]) >= sweep.FLOOR_DB


def test_check_signal_and_analysis():
    stereo = sweep.make_check()
    assert not stereo[:, 0].any() and not stereo[:RATE, 1].any()
    noise = stereo[RATE:3 * RATE, 1] / 32768.0
    assert 20 * math.log10(np.sqrt(np.mean(noise ** 2))) == pytest.approx(-20.0, abs=0.5)
    # rosa: je Oktave gleich viel Energie
    spec = np.abs(np.fft.rfft(noise)) ** 2
    freq = np.fft.rfftfreq(len(noise), 1 / RATE)
    octaves = [spec[(freq >= lo) & (freq < 2 * lo)].sum() for lo in (100, 400, 1600, 6400)]
    assert max(octaves) / min(octaves) < 1.6
    rec = path(stereo, [], 400, 400, gain=0.5, noise=1e-3)
    res = sweep.analyze_check(rec)
    assert res["noise_db"] == pytest.approx(-60.0, abs=1.5)
    assert res["signal_db"] == pytest.approx(-26.0, abs=1.5)
    assert res["snr_db"] == pytest.approx(res["signal_db"] - res["noise_db"], abs=0.11)
    assert not res["clipped"]
    assert sweep.analyze_check(np.clip(rec * 40, -1, 1))["clipped"]
    with pytest.raises(ValueError):
        sweep.analyze_check(rec[:4000])


def test_wav_and_raw_io(tmp_path):
    import wave
    sig = sweep.make_signal(seconds=0.5)
    sweep.write_wav(tmp_path / "s.wav", sig.stereo)
    with wave.open(str(tmp_path / "s.wav")) as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (2, 2, RATE)
        data = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").reshape(-1, 2)
    assert np.array_equal(data, sig.stereo)
    frames = np.zeros((1000, 2), dtype="<i4")
    frames[:, 1] = 2 ** 30
    (tmp_path / "r.raw").write_bytes(frames.tobytes() + b"\x01\x02\x03")     # abgeschnittener Rest
    assert np.allclose(sweep.read_raw(tmp_path / "r.raw", "S32_LE", 2, 1), 0.5)
    assert np.allclose(sweep.read_raw(tmp_path / "r.raw", "S32_LE", 2, 0), 0.0)
    assert np.allclose(sweep.read_raw(tmp_path / "r.raw", "S32_LE", 2, 7), 0.5)   # Kanal geklemmt
    (tmp_path / "m.raw").write_bytes(np.full(10, -16384, dtype="<i2").tobytes())
    assert np.allclose(sweep.read_raw(tmp_path / "m.raw", "S16_LE", 1, 0), -0.5)


def test_simulate_roundtrip():
    """Die Demo-Strecke liefert, was sie verspricht (Betrag, Laufzeit, Polarität)."""
    sig = sweep.make_signal(seconds=1.0)
    rec = sweep.simulate(sig.stereo, RATE, filters=BOX, delay=0.006, ref_delay=0.004, invert=True,
                         gain_db=-12.0)
    res = sweep.analyze(rec, sig)
    f = np.array(res["freqs"])
    band = (f >= 100) & (f <= 10000)
    assert np.abs(np.array(res["mag_db"]) - (true_db(BOX, f) - 12.0))[band].max() < 0.5
    assert res["delay_ms"] == pytest.approx(2.0, abs=0.05)
    assert res["polarity"] == -1 and res["snr_db"] > 30
    assert np.allclose(np.abs(sweep.filter_response(BOX, f, RATE)), 10 ** (true_db(BOX, f) / 20))
