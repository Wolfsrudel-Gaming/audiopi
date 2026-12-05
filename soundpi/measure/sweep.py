"""Messsignale und Auswertung (numpy).

Ein Durchlauf spielt eine Stereo-Datei: Kanal A trägt die Zeitreferenz (drei kurze Chirps),
Kanal B den logarithmischen Sweep. Die Aufnahme wird mit dem Sweep entfaltet (Farina), aus der
Impulsantwort kommen Frequenzgang, Laufzeit und Polarität.

    Datei:  | Vorlauf | Chirps (A) | Stille | Sweep (B) ................ | Nachlauf |

Alles rechnet in Blöcken (FFT-Größen sind Zweierpotenzen, keine Schleifen über Samples) – eine
Auswertung bleibt auf einem Pi 4 deutlich unter zwei Sekunden.
"""

from __future__ import annotations

import math
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..dsp import biquad

RATE = 48000
F_MIN, F_MAX, N_POINTS = 20.0, 20000.0, 241      # Raster: 1/24 Oktave
LEVEL_BAND = (300.0, 3000.0)                     # Pegel = Mittel in diesem Bereich

LEAD_S = 0.1            # Vorlauf: Stille, bis die Wiedergabe sicher läuft
GAP_S = 0.3             # Stille zwischen Zeitreferenz und Sweep
TAIL_S = 1.0            # Nachlauf (Nachhall)
FADE_S = 0.02           # Ein-/Ausblenden des Sweeps
CHIRP_S = 0.03          # Länge eines Referenz-Chirps
CHIRP_BAND = (2000.0, 8000.0)
# Ungleiche Abstände: so hat das Muster nur EIN klares Korrelationsmaximum.
CHIRP_STARTS_S = (0.0, 0.05, 0.13)

PRE_MS = 5.0            # Fenster: so viel vor dem Maximum der Impulsantwort
PERIODS = 8.0           # frequenzabhängiges Fenster: so viele Perioden ...
WIN_MIN_MS, WIN_MAX_MS = 5.0, 300.0   # ... aber mindestens/höchstens so lang
N_WINDOWS = 13
REF_MIN_CORR = 0.2      # darunter gilt die Zeitreferenz als nicht gefunden
CLIP_LEVEL, CLIP_COUNT = 0.998, 3
FLOOR_DB = -150.0

SMOOTHING = {"none": 0.0, "1/24": 0.0, "1/12": 1 / 12, "1/6": 1 / 6, "1/3": 1 / 3, "1/2": 0.5,
             "1/1": 1.0, "var": -1.0}


def raster() -> np.ndarray:
    """241 Frequenzen von 20 Hz bis 20 kHz, logarithmisch gleichmäßig (1/24 Oktave)."""
    return np.geomspace(F_MIN, F_MAX, N_POINTS)


def _pow2(n: int) -> int:
    return 1 << max(1, int(n) - 1).bit_length()


# ---------------------------------------------------------------------------------------------
# Signale
# ---------------------------------------------------------------------------------------------

@dataclass
class Signal:
    """Ein Messsignal samt der Stellen, an denen Referenz und Sweep in der Datei liegen."""
    rate: int
    stereo: np.ndarray          # int16, Form (n, 2): Kanal A = Referenz, Kanal B = Sweep
    sweep: np.ndarray           # der Sweep, wie er gespielt wird (float, mit Pegel)
    ref: np.ndarray             # das Chirp-Muster, wie es gespielt wird
    ref_start: int
    sweep_start: int
    f0: float
    f1: float

    @property
    def seconds(self) -> float:
        return len(self.stereo) / self.rate


def _fade(x: np.ndarray, n: int) -> np.ndarray:
    n = min(n, len(x) // 2)
    if n > 0:
        ramp = np.sin(0.5 * np.pi * np.arange(n) / n) ** 2
        x[:n] *= ramp
        x[-n:] *= ramp[::-1]
    return x


def log_sweep(f0: float, f1: float, seconds: float, rate: int = RATE) -> np.ndarray:
    """Logarithmischer Sinus-Sweep (Amplitude 1) mit kurzem Ein- und Ausblenden."""
    n = int(round(seconds * rate))
    t = np.arange(n) / rate
    k = math.log(f1 / f0)
    phase = 2.0 * np.pi * f0 * seconds / k * (np.exp(t * k / seconds) - 1.0)
    return _fade(np.sin(phase), int(FADE_S * rate))


def ref_pattern(rate: int = RATE) -> np.ndarray:
    """Zeitreferenz: drei kurze Chirps 2–8 kHz (Hann-gefenstert) in ungleichen Abständen."""
    n = int(round(CHIRP_S * rate))
    t = np.arange(n) / rate
    fa, fb = CHIRP_BAND
    chirp = np.sin(2.0 * np.pi * (fa * t + (fb - fa) / (2.0 * CHIRP_S) * t * t)) * np.hanning(n)
    out = np.zeros(int(round(CHIRP_STARTS_S[-1] * rate)) + n)
    for start in CHIRP_STARTS_S:
        i = int(round(start * rate))
        out[i:i + n] += chirp
    return out


def make_signal(f0: float = 20.0, f1: float = 20000.0, seconds: float = 3.0,
                level_db: float = -12.0, rate: int = RATE) -> Signal:
    amp = 10.0 ** (level_db / 20.0)
    ref = ref_pattern(rate)
    sweep = log_sweep(f0, f1, seconds, rate)
    ref_start = int(LEAD_S * rate)
    sweep_start = ref_start + len(ref) + int(GAP_S * rate)
    n = sweep_start + len(sweep) + int(TAIL_S * rate)
    stereo = np.zeros((n, 2), dtype=np.int16)
    stereo[ref_start:ref_start + len(ref), 0] = np.round(amp * ref * 32767.0)
    stereo[sweep_start:sweep_start + len(sweep), 1] = np.round(amp * sweep * 32767.0)
    return Signal(rate, stereo,
                  stereo[sweep_start:sweep_start + len(sweep), 1] / 32768.0,
                  stereo[ref_start:ref_start + len(ref), 0] / 32768.0,
                  ref_start, sweep_start, float(f0), float(f1))


def pink_noise(seconds: float, rate: int = RATE, level_db: float = -20.0, seed: int = 1) -> np.ndarray:
    """Rosa Rauschen 20 Hz–20 kHz; `level_db` ist der Effektivwert in dBFS."""
    n = int(round(seconds * rate))
    size = _pow2(n)
    rng = np.random.default_rng(seed)
    spec = np.fft.rfft(rng.standard_normal(size))
    f = np.fft.rfftfreq(size, 1.0 / rate)
    shape = np.zeros_like(f)
    band = (f >= 20.0) & (f <= 20000.0)
    shape[band] = 1.0 / np.sqrt(f[band])
    x = np.fft.irfft(spec * shape, size)[:n]
    x *= 10.0 ** (level_db / 20.0) / max(float(np.sqrt(np.mean(x * x))), 1e-12)
    return np.clip(_fade(x, int(FADE_S * rate)), -1.0, 1.0)


CHECK_SILENCE_S, CHECK_NOISE_S, CHECK_TAIL_S = 1.0, 2.0, 0.3


def make_check(rate: int = RATE, level_db: float = -20.0) -> np.ndarray:
    """Pegelprobe: 1 s Stille, dann 2 s rosa Rauschen auf Kanal B (Ziel-Ausgang)."""
    noise = pink_noise(CHECK_NOISE_S, rate, level_db)
    start = int(CHECK_SILENCE_S * rate)
    stereo = np.zeros((start + len(noise) + int(CHECK_TAIL_S * rate), 2), dtype=np.int16)
    stereo[start:start + len(noise), 1] = np.round(noise * 32767.0)
    return stereo


def write_wav(path: str | Path, stereo: np.ndarray, rate: int = RATE) -> None:
    data = np.ascontiguousarray(stereo, dtype="<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(data.shape[1] if data.ndim > 1 else 1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(data.tobytes())


def read_raw(path: str | Path, fmt: str = "S16_LE", channels: int = 2, channel: int = 0) -> np.ndarray:
    """Rohaufnahme von arecord lesen -> ein Kanal als float (−1 … +1)."""
    dtype, scale = ("<i4", 2147483648.0) if fmt == "S32_LE" else ("<i2", 32768.0)
    data = np.fromfile(str(path), dtype=dtype)
    channels = max(1, int(channels))
    data = data[:len(data) - len(data) % channels].reshape(-1, channels)
    return data[:, min(max(int(channel), 0), channels - 1)] / scale


# ---------------------------------------------------------------------------------------------
# Auswertung
# ---------------------------------------------------------------------------------------------

def smooth(freqs, mag_db, mode: str | None = "1/6", domain: str = "power") -> np.ndarray:
    """Glättung über Bruchteile einer Oktave auf einem log-gleichmäßigen Raster.

    `mode`: "none", "1/12", "1/6", "1/3", "1/2", "1/1" oder "var" (1/12 Oktave bis 100 Hz,
    gleitend auf 1/3 Oktave ab 1 kHz). `domain="power"` mittelt die Leistung, "db" die dB-Werte.
    """
    f = np.asarray(freqs, dtype=float)
    m = np.asarray(mag_db, dtype=float)
    width = SMOOTHING.get(mode or "none")
    if width is None:
        raise ValueError(f"Unbekannte Glättung '{mode}'")
    n = len(f)
    if width == 0.0 or n < 3:
        return m.copy()
    step = math.log2(f[-1] / f[0]) / (n - 1)         # Oktaven je Rasterpunkt
    if width < 0:
        widths = np.interp(np.log(f), [math.log(100.0), math.log(1000.0)], [1 / 12, 1 / 3])
    else:
        widths = np.full(n, width)
    idx = np.arange(n)
    half = np.minimum(np.maximum(widths / step / 2.0, 0.5), np.minimum(idx + 0.5, n - idx - 0.5))
    vals = 10.0 ** (m / 10.0) if domain == "power" else m
    cum = np.concatenate(([0.0], np.cumsum(vals)))
    grid = np.arange(n + 1)
    avg = (np.interp(idx + 0.5 + half, grid, cum) - np.interp(idx + 0.5 - half, grid, cum)) / (2 * half)
    return 10.0 * np.log10(np.maximum(avg, 1e-30)) if domain == "power" else avg


def band_mean(freqs, mag_db, band=LEVEL_BAND) -> float:
    """Mittel der dB-Werte zwischen band[0] und band[1] (ganze Kurve, falls dort nichts liegt)."""
    f = np.asarray(freqs, dtype=float)
    m = np.asarray(mag_db, dtype=float)
    sel = (f >= band[0]) & (f <= band[1])
    return float(np.mean(m[sel] if sel.any() else m))


def filter_response(filters, freqs, rate: int = RATE) -> np.ndarray:
    """Komplexer Frequenzgang einer Kette von Biquads (Parameter wie in CamillaDSP).

    Die Koeffizienten kommen aus soundpi/dsp/biquad.py – dieselbe Rechnung wie im Klangprozessor.
    """
    f = np.asarray(freqs, dtype=float)
    z1 = np.exp(-2j * np.pi * f / rate)
    z2 = z1 * z1
    out = np.ones(len(f), dtype=complex)
    for p in filters:
        b0, b1, b2, a1, a2 = biquad.from_params(rate, p) if isinstance(p, dict) else p
        out *= (b0 + b1 * z1 + b2 * z2) / (1.0 + a1 * z1 + a2 * z2)
    return out


def _parabola(y: np.ndarray, i: int) -> float:
    """Lage des Maximums zwischen den Stützstellen (−0,5 … +0,5) um den Index i."""
    n = len(y)
    a, b, c = float(y[(i - 1) % n]), float(y[i]), float(y[(i + 1) % n])
    den = a - 2.0 * b + c
    return 0.0 if den >= 0 else max(-0.5, min(0.5, 0.5 * (a - c) / den))


BELOW_OCT = 2 / 3       # Bandbegrenzung: so weit unter f0 läuft die Entfaltung weich auf 0
ABOVE_OCT = 1 / 6       # ... und so weit über f1


def _band_taper(f: np.ndarray, f0: float, f1: float) -> np.ndarray:
    """Bandbegrenzung der Entfaltung: 1 im Sweep-Bereich, außerhalb weich auf 0 – als
    minimalphasiger (kausaler) Frequenzgang, komplex.

    Eine reelle (nullphasige) Begrenzung erzeugt eine symmetrische Impulsantwort, deren vordere
    Hälfte das Fenster (5 ms vor dem Maximum) abschneidet – das verfälschte den Betrag bis gut
    zwei Oktaven über f0 um bis zu 1 dB. Minimalphasig liegt alles hinter dem Maximum.
    """
    w = np.zeros_like(f)
    pos = f > 0
    lf = np.log2(f[pos])
    below = np.clip((lf - (math.log2(f0) - BELOW_OCT)) / BELOW_OCT, 0.0, 1.0)
    above = np.clip(((math.log2(f1) + ABOVE_OCT) - lf) / ABOVE_OCT, 0.0, 1.0)
    w[pos] = np.sin(0.5 * np.pi * below) ** 2 * np.sin(0.5 * np.pi * above) ** 2
    # Minimalphase über das reelle Cepstrum (Hilbert-Transformation des log-Betrags)
    n = 2 * (len(f) - 1)
    cep = np.fft.irfft(np.log(np.maximum(w, 1e-7)), n)
    cep[1:n // 2] *= 2.0
    cep[n // 2 + 1:] = 0.0
    return np.exp(np.fft.rfft(cep, n))


def _to_raster(power: np.ndarray, df: float, freqs: np.ndarray) -> np.ndarray:
    """FFT-Leistung auf das Raster bringen: Mittel über ±1/48 Oktave, im Bass interpoliert."""
    k = freqs / df
    lo, hi = k * 2.0 ** (-1 / 48), k * 2.0 ** (1 / 48)
    cum = np.concatenate(([0.0], np.cumsum(power)))
    edges = np.arange(len(cum)) - 0.5                 # cum[j] = Summe aller Bins unterhalb j−0,5
    band = (np.interp(hi, edges, cum) - np.interp(lo, edges, cum)) / (hi - lo)
    point = np.interp(k, np.arange(len(power)), power)
    return np.where(hi - lo >= 1.0, band, point)


def windowed_response(ir: np.ndarray, peak: int, rate: int, freqs: np.ndarray,
                      window_ms: float | None = None, periods: float = PERIODS) -> np.ndarray:
    """Betrag (dB) aus der gefensterten Impulsantwort.

    Ohne `window_ms` ist das Fenster frequenzabhängig: `periods` Perioden lang, mindestens
    5 ms, höchstens 300 ms. Dafür werden 13 Fensterlängen gerechnet und je Frequenz gemischt.
    """
    pre = int(round(PRE_MS * rate / 1000.0))
    if window_ms:
        lengths = np.array([max(1.0, float(window_ms)) / 1000.0])
    else:
        lengths = np.geomspace(WIN_MIN_MS, WIN_MAX_MS, N_WINDOWS) / 1000.0
    nmax = int(round(lengths[-1] * rate))
    seg = ir[(peak - pre + np.arange(pre + nmax)) % len(ir)]
    nfft = _pow2(2 * (pre + nmax))
    left = np.ones(pre)
    ramp = pre // 2
    left[:ramp] = np.sin(0.5 * np.pi * np.arange(ramp) / max(ramp, 1)) ** 2
    curves = []
    for seconds in lengths:
        n = int(round(seconds * rate))
        r = np.arange(n) / n
        win = np.zeros(pre + nmax)
        win[:pre] = left
        win[pre:pre + n] = np.where(r < 0.5, 1.0, np.cos(np.pi * (r - 0.5)) ** 2)
        power = np.abs(np.fft.rfft(seg * win, nfft)) ** 2
        curves.append(10.0 * np.log10(np.maximum(_to_raster(power, rate / nfft, freqs), 1e-30)))
    if len(curves) == 1:
        return curves[0]
    want = np.clip(periods / freqs, lengths[0], lengths[-1])
    pos = np.log(want / lengths[0]) / math.log(lengths[1] / lengths[0])
    i0 = np.minimum(np.floor(pos).astype(int), len(lengths) - 2)
    frac = pos - i0
    stack = np.vstack(curves)
    cols = np.arange(len(freqs))
    return stack[i0, cols] * (1.0 - frac) + stack[i0 + 1, cols] * frac


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x * x))) if len(x) else 0.0


def _db(value: float) -> float:
    return 20.0 * math.log10(max(value, 1e-9))


def analyze(recording, signal: Signal, *, window_ms: float | None = None, periods: float = PERIODS,
            smoothing: str | None = "none", cal=None, level_band=LEVEL_BAND) -> dict:
    """Eine Aufnahme (ein Kanal, float −1 … +1) auswerten.

    Ergebnis: `freqs`, `mag_db` (relativ: 0 dB = aufgenommen so laut wie gespielt), `delay_ms`
    (Abstand Impulsantwort-Maximum zur Zeitreferenz; None, wenn die Referenz nicht zu hören war),
    `polarity` (+1/−1), `level_db`, `snr_db`, `clipped`, `ref_ok`, `peak_db`.
    `cal` ist eine Kalibrierung (Objekt mit `.at(freqs)`), sie wird abgezogen.
    """
    rate = signal.rate
    raw = np.asarray(recording, dtype=np.float64)
    if len(raw) < signal.sweep_start + len(signal.sweep) // 2:
        raise ValueError("Aufnahme ist zu kurz")
    peak_abs = float(np.max(np.abs(raw)))
    clipped = int(np.count_nonzero(np.abs(raw) >= CLIP_LEVEL)) >= CLIP_COUNT
    x = raw - raw.mean()
    length = len(x)
    n = _pow2(length)
    spec = np.fft.rfft(x, n)

    # Zeitreferenz: Hüllkurve der Kreuzkorrelation mit dem Chirp-Muster
    corr = spec * np.conj(np.fft.rfft(signal.ref, n))
    full = np.zeros(n, dtype=complex)
    full[:len(corr)] = corr
    full[1:n // 2] *= 2.0
    env = np.abs(np.fft.ifft(full))[:max(1, length - len(signal.ref))]
    i_ref = int(np.argmax(env))
    energy = math.sqrt(float(np.sum(signal.ref ** 2)) * float(np.sum(x[i_ref:i_ref + len(signal.ref)] ** 2)))
    ref_ok = energy > 0 and env[i_ref] / energy >= REF_MIN_CORR
    offset = signal.sweep_start - signal.ref_start

    # Entfaltung: H = Y·X* / |X|², nur im Sweep-Bereich
    sweep_spec = np.fft.rfft(signal.sweep, n)
    power = np.abs(sweep_spec) ** 2
    taper = _band_taper(np.fft.rfftfreq(n, 1.0 / rate), signal.f0, signal.f1)
    ir = np.fft.irfft(spec * np.conj(sweep_spec) / (power + 1e-12 * power.max()) * taper, n)
    # Die minimalphasige Bandbegrenzung verschiebt das Maximum etwas nach hinten – ihr eigenes
    # Maximum wird von der Laufzeit abgezogen (sonst hinge die Laufzeit vom Sweep-Bereich ab).
    taper_ir = np.abs(np.fft.irfft(taper, n))
    i_tap = int(np.argmax(taper_ir[:n // 2]))
    taper_shift = i_tap + _parabola(taper_ir, i_tap)
    mag = np.abs(ir)
    if ref_ok:
        lo = i_ref + offset - int(0.1 * rate)
        idx = (lo + np.arange(int(0.4 * rate))) % n
        peak = int(idx[int(np.argmax(mag[idx]))])
    else:
        peak = int(np.argmax(mag[:length]))
    polarity = 1 if ir[peak] >= 0 else -1
    delay_ms = None
    if ref_ok:
        delta = (peak + _parabola(mag, peak)) - (i_ref + _parabola(env, i_ref)) - offset - taper_shift
        if delta > n / 2:
            delta -= n
        delay_ms = round(delta / rate * 1000.0, 2)

    freqs = raster()
    mag_db = windowed_response(ir, peak, rate, freqs, window_ms, periods)
    if cal is not None:
        mag_db = mag_db - np.asarray(cal.at(freqs), dtype=float)
    mag_db = np.maximum(smooth(freqs, mag_db, smoothing), FLOOR_DB)

    # Störabstand: Stille vor dem Signal gegen den Sweep
    ref_at = i_ref if ref_ok else peak - offset
    guard = int(0.02 * rate)
    noise = x[guard:max(guard, ref_at - guard)]
    if len(noise) < int(0.05 * rate):
        noise = x[-int(0.1 * rate):]
    sig = x[max(0, peak):max(0, peak) + len(signal.sweep)]
    snr_db = min(120.0, _db(_rms(sig)) - _db(_rms(noise)))

    return {
        "freqs": [round(float(v), 2) for v in freqs],
        "mag_db": [round(float(v), 2) for v in mag_db],
        "delay_ms": delay_ms,
        "polarity": polarity,
        "level_db": round(band_mean(freqs, mag_db, level_band), 2),
        "snr_db": round(snr_db, 1),
        "clipped": bool(clipped),
        "ref_ok": bool(ref_ok),
        "peak_db": round(_db(peak_abs), 1),
    }


def analyze_check(recording, rate: int = RATE, lead: float = 0.3) -> dict:
    """Pegelprobe auswerten: Grundgeräusch (vor dem Rauschen) und Signal (im Rauschen), dBFS.

    Die Aufnahme beginnt `lead` Sekunden vor der Wiedergabe; wie lange Wiedergabe und
    Klangprozessor verzögern, ist unbekannt – deshalb zählen Blöcke mit sicherem Abstand.
    """
    raw = np.asarray(recording, dtype=np.float64)
    clipped = int(np.count_nonzero(np.abs(raw) >= CLIP_LEVEL)) >= CLIP_COUNT
    x = raw - (raw.mean() if len(raw) else 0.0)
    block = int(0.05 * rate)
    count = len(x) // block
    if count < 20:
        raise ValueError("Aufnahme ist zu kurz")
    rms = np.sqrt(np.mean(x[:count * block].reshape(count, block) ** 2, axis=1))
    t = np.arange(count) * 0.05
    quiet = rms[(t >= 0.1) & (t < lead + CHECK_SILENCE_S - 0.1)]
    start = lead + CHECK_SILENCE_S
    loud = rms[(t >= start + 0.3) & (t < start + CHECK_NOISE_S - 0.2)]
    noise_db = _db(float(np.median(quiet))) if len(quiet) else -180.0
    signal_db = _db(float(np.median(loud))) if len(loud) else -180.0
    return {"noise_db": round(noise_db, 1), "signal_db": round(signal_db, 1),
            "snr_db": round(signal_db - noise_db, 1), "clipped": bool(clipped),
            "peak_db": round(_db(float(np.max(np.abs(raw)))), 1)}


# ---------------------------------------------------------------------------------------------
# Nachgebildete Messstrecke (Demo-Modus, Entwicklung der Oberfläche ohne Hardware)
# ---------------------------------------------------------------------------------------------

def simulate(stereo: np.ndarray, rate: int = RATE, *, filters=(), delay: float = 0.004,
             ref_delay: float = 0.004, invert: bool = False, gain_db: float = -12.0,
             ref_gain_db: float = -12.0, noise_db: float = -72.0, lead: float = 0.3,
             seed: int = 0) -> np.ndarray:
    """Aus der gespielten Stereo-Datei eine „Aufnahme“ erzeugen.

    Kanal B läuft durch `filters` (Biquad-Parameter), wird um `delay` Sekunden verzögert und
    ggf. umgepolt; Kanal A (Zeitreferenz) kommt nur verzögert an. Dazu Rauschen.
    """
    data = np.asarray(stereo, dtype=np.float64) / 32768.0
    total = len(data) + int((lead + 0.2) * rate)
    n = _pow2(total + int(0.5 * rate))
    f = np.fft.rfftfreq(n, 1.0 / rate)
    turn = -2j * np.pi * f
    path_b = filter_response(filters, f, rate) * np.exp(turn * (lead + delay))
    path_b *= 10.0 ** (gain_db / 20.0) * (-1.0 if invert else 1.0)
    path_a = np.exp(turn * (lead + ref_delay)) * 10.0 ** (ref_gain_db / 20.0)
    out = np.fft.irfft(np.fft.rfft(data[:, 1], n) * path_b + np.fft.rfft(data[:, 0], n) * path_a, n)
    out = out[:total] + np.random.default_rng(seed).standard_normal(total) * 10.0 ** (noise_db / 20.0)
    return np.clip(out, -1.0, 1.0)
