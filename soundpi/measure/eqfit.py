"""Auto-EQ: aus einer gemessenen Kurve und einer Zielkurve Peaking-Filter vorschlagen.

Verfahren:
 1. Abweichung = Messung − Zielkurve − Pegel (Pegelbezug: mittlerer Wert 300 Hz–3 kHz).
 2. Schmale Einbrüche werden aus der Abweichung herausgenommen (gleitender Median über eine
    Oktave): das sind Auslöschungen, die sich mit einem Equalizer nicht auffüllen lassen.
 3. Größte Fläche zuerst: Peaking-Filter ansetzen (Frequenz = Schwerpunkt, Gain = −Abweichung,
    Güte aus der Breite auf halber Höhe), abziehen, wiederholen.
 4. Alle Filter gemeinsam nachstellen (Koordinatenabstieg, quadratischer Fehler; Anhebungen
    kosten extra).

Korrigiert wird nur zwischen `f_lo` und `f_hi` und nur dort, wo die Box überhaupt spielt
(unterhalb/oberhalb ihres natürlichen Abfalls wird nichts angehoben). Der Frequenzgang der
Filter kommt aus soundpi/dsp/biquad.py – also genau das, was CamillaDSP später filtert.
"""

from __future__ import annotations

import math

import numpy as np

from ..dsp import biquad
from . import sweep

TARGETS = [
    {"name": "flat", "label": "Neutral (flach)"},
    {"name": "warm", "label": "Warm (Wohnraum)"},
    {"name": "car", "label": "Auto"},
    {"name": "pa", "label": "PA (flach, Bass ausgespart)"},
]
TARGET_NAMES = tuple(t["name"] for t in TARGETS)
# Bass-Anhebung (dB), bis zu welcher Frequenz voll, Neigung ab 1 kHz (dB je Oktave)
_SHAPES = {"warm": (4.0, 100.0, 1.0), "car": (6.0, 80.0, 1.5)}
BASS_FADE_OCT = 1.5         # die Bass-Anhebung läuft über so viele Oktaven aus
LEVEL_BAND = (300.0, 3000.0)

Q_MIN = 0.5
MIN_GAIN = 0.5              # Filter mit weniger Wirkung lohnen nicht
THRESHOLD = 0.75            # dB: ab hier zählt eine Abweichung
MIN_AREA = 0.25             # dB·Oktave: kleinere Flächen bekommen kein Filter
BOOST_WEIGHT = 0.5          # Senken zählen bei der Reihenfolge halb
BOOST_PENALTY = 0.03        # Zusatzkosten je dB² Anhebung
DIP_WINDOW_OCT = 1.0        # Einbrüche schmaler als die Hälfte davon bleiben, wie sie sind
ROLLOFF_DB = 6.0            # nutzbarer Bereich: bis hier fällt die Box gegenüber ihrem Pegel ab
MAX_PASSES = 40


def target_curve(name: str, freqs) -> np.ndarray:
    """Zielkurve in dB relativ zum Pegel der Mitten."""
    if name not in TARGET_NAMES:
        raise ValueError(f"Unbekannte Zielkurve '{name}'")
    f = np.asarray(freqs, dtype=float)
    if name not in _SHAPES:
        return np.zeros(len(f))
    bass, corner, slope = _SHAPES[name]
    fade = np.clip(np.log2(f / corner) / BASS_FADE_OCT, 0.0, 1.0)
    return bass * np.cos(0.5 * np.pi * fade) ** 2 - slope * np.maximum(np.log2(f / 1000.0), 0.0)


def filters_db(filters, freqs, rate: int = sweep.RATE) -> np.ndarray:
    """Gemeinsamer Frequenzgang (dB) einer Filterliste [{type, freq, gain, q}, …]."""
    mag = np.abs(sweep.filter_response([_params(p) for p in filters], freqs, rate))
    return 20.0 * np.log10(np.maximum(mag, 1e-10))


def _params(p: dict) -> dict:
    out = {"type": p.get("type", "Peaking"), "freq": float(p["freq"]), "q": float(p.get("q", 1.0))}
    if out["type"] != "Notch":
        out["gain"] = float(p.get("gain", 0.0))
    return out


def _running_median(x: np.ndarray, half: int) -> np.ndarray:
    padded = np.concatenate((np.full(half, x[0]), x, np.full(half, x[-1])))
    return np.median(np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1), axis=1)


def usable_range(freqs, mag_db, drop: float = ROLLOFF_DB) -> tuple[float, float]:
    """Bereich, in dem die Box spielt: längstes Stück, das höchstens `drop` dB unter dem Pegel
    des Durchlassbereichs liegt (über eine Oktave geglättet, damit Einbrüche nicht trennen)."""
    f = np.asarray(freqs, dtype=float)
    s = sweep.smooth(f, mag_db, "1/1", domain="db")
    level = float(np.median(s[s >= s.max() - 10.0]))
    ok = np.concatenate((s >= level - drop, [False]))
    best, start = (0, 0), None
    for i, flag in enumerate(ok):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = None
    if best[1] <= best[0]:
        return float(f[0]), float(f[-1])
    return float(f[best[0]]), float(f[best[1] - 1])


class _Peaks:
    """Rechnet den Betrag von Peaking-Filtern auf einem festen Frequenzraster."""

    def __init__(self, freqs: np.ndarray, rate: int):
        self.rate = rate
        self.z1 = np.exp(-2j * np.pi * freqs / rate)
        self.z2 = self.z1 * self.z1

    def db(self, log2f: float, gain: float, q: float) -> np.ndarray:
        b0, b1, b2, a1, a2 = biquad.peaking(self.rate, 2.0 ** log2f, gain, q)
        h = (b0 + b1 * self.z1 + b2 * self.z2) / (1.0 + a1 * self.z1 + a2 * self.z2)
        return 20.0 * np.log10(np.abs(h))


def _seed(lf: np.ndarray, resid: np.ndarray, band: np.ndarray, step: float,
          max_boost: float, max_cut: float, q_max: float):
    """Größte zusammenhängende Abweichung -> Startwerte (log2 f, Gain, Güte) oder None."""
    sign = np.where(band & (np.abs(resid) >= THRESHOLD), np.sign(resid), 0.0)
    n = len(sign)
    best = None
    i = 0
    while i < n:
        if sign[i] == 0 or (sign[i] < 0 and max_boost < MIN_GAIN):
            i += 1
            continue
        j = i
        while j + 1 < n and sign[j + 1] == sign[i]:
            j += 1
        area = float(np.sum(np.abs(resid[i:j + 1]))) * step * (1.0 if sign[i] > 0 else BOOST_WEIGHT)
        if best is None or area > best[0]:
            best = (area, i, j)
        i = j + 1
    if best is None or best[0] < MIN_AREA:
        return None
    _, i, j = best
    k = i + int(np.argmax(np.abs(resid[i:j + 1])))
    peak = float(resid[k])
    half = abs(peak) / 2.0
    a = b = k
    while a > 0 and band[a - 1] and resid[a - 1] * peak > 0 and abs(resid[a - 1]) >= half:
        a -= 1
    while b + 1 < n and band[b + 1] and resid[b + 1] * peak > 0 and abs(resid[b + 1]) >= half:
        b += 1
    weights = np.abs(resid[a:b + 1])
    center = float(np.sum(lf[a:b + 1] * weights) / np.sum(weights))
    width = (b - a + 1) * step                                   # Oktaven auf halber Höhe
    q = 1.0 / (2.0 * math.sinh(math.log(2.0) / 2.0 * width))
    gain = min(max(-peak, -max_cut), max_boost)
    if abs(gain) < MIN_GAIN:
        return None
    return [center, gain, min(max(q, Q_MIN), q_max)]


def _round_filter(log2f: float, gain: float, q: float) -> dict:
    freq = 2.0 ** log2f
    return {"type": "Peaking", "freq": round(freq, 1) if freq < 200 else float(round(freq)),
            "gain": round(gain, 1), "q": round(q, 2)}


def fit(freqs, mag_db, target: str = "flat", f_lo: float = 20.0, f_hi: float = 20000.0,
        max_filters: int = 8, max_boost: float = 3.0, max_cut: float = 12.0, q_max: float = 8.0,
        *, smoothing: str | None = None, rate: int = sweep.RATE) -> dict:
    """Filtervorschlag für eine Messung (`freqs` log-gleichmäßig, `mag_db` in dB).

    Ergebnis: `filters` (nach Frequenz sortiert), `predicted` (Kurve mit Filtern),
    `error_before`/`error_after` (mittlere quadratische Abweichung in dB zwischen f_lo und f_hi),
    dazu `target_curve` (Zielkurve auf dem Pegel der Messung), `level`, `f_lo`, `f_hi`,
    `freqs`, `mag_db` (die Kurve, mit der gerechnet wurde).
    """
    f = np.asarray(freqs, dtype=float)
    m = np.asarray(mag_db, dtype=float)
    if len(f) < 8 or len(f) != len(m):
        raise ValueError("Messung ohne Kurve")
    if smoothing:
        m = sweep.smooth(f, m, smoothing)
    tgt = target_curve(target, f)
    max_filters = max(0, int(max_filters))
    max_boost, max_cut = max(0.0, float(max_boost)), max(0.0, float(max_cut))
    q_max = max(Q_MIN, float(q_max))

    # Bereich: gewünschte Grenzen, eingeschränkt auf den Teil, den die Box wiedergibt
    lo_use, hi_use = usable_range(f, m, 3.0 if target == "pa" else ROLLOFF_DB)
    if target == "pa" and lo_use > f[0]:
        lo_use *= 2.0 ** (1 / 3)                 # Hochpass-Bereich ausgespart
    f_lo = max(float(f_lo), float(f[0]), lo_use)
    f_hi = min(float(f_hi), float(f[-1]), hi_use)
    band = (f >= f_lo) & (f <= f_hi)
    lf = np.log2(f)
    step = float(lf[-1] - lf[0]) / (len(f) - 1)

    ref = band & (f >= LEVEL_BAND[0]) & (f <= LEVEL_BAND[1])
    if np.count_nonzero(ref) < 3:
        ref = band
    level = float(np.median((m - tgt)[ref])) if ref.any() else float(np.median(m - tgt))
    dev = m - tgt - level

    params: list[list[float]] = []
    total = np.zeros(len(f))
    if np.count_nonzero(band) >= 3 and max_filters > 0:
        peaks = _Peaks(f, rate)
        half = max(1, int(round(DIP_WINDOW_OCT / step / 2.0)))
        work = np.maximum(dev, _running_median(dev, half))      # schmale Einbrüche bleiben
        lo_l, hi_l = math.log2(f_lo), math.log2(f_hi)
        responses: list[np.ndarray] = []
        while len(params) < max_filters:
            start = _seed(lf, work + total, band, step, max_boost, max_cut, q_max)
            if start is None:
                break
            params.append(start)
            responses.append(peaks.db(*start))
            total = total + responses[-1]

        def cost(err: np.ndarray) -> float:
            boost = sum(max(p[1], 0.0) ** 2 for p in params)
            return float(np.mean(err[band] ** 2)) + BOOST_PENALTY * boost

        steps = [0.12, 1.0, 0.3]                  # Oktaven, dB, Anteil der Güte
        limits = [(lo_l, hi_l), (-max_cut, max_boost), (Q_MIN, q_max)]
        best = cost(work + total)
        for _ in range(MAX_PASSES):
            improved = False
            for k, p in enumerate(params):
                for dim in (1, 0, 2):
                    for direction in (1.0, -1.0):
                        old = p[dim]
                        new = old * (1.0 + direction * steps[2]) if dim == 2 else old + direction * steps[dim]
                        new = min(max(new, limits[dim][0]), limits[dim][1])
                        if new == old:
                            continue
                        p[dim] = new
                        resp = peaks.db(*p)
                        trial_total = total - responses[k] + resp
                        value = cost(work + trial_total)
                        if value < best - 1e-9:
                            best, total, improved = value, trial_total, True
                            responses[k] = resp
                            break
                        p[dim] = old
            if not improved:
                steps = [s / 2.0 for s in steps]
                if steps[1] < 0.05:
                    break

    filters = sorted((_round_filter(*p) for p in params if abs(p[1]) >= MIN_GAIN),
                     key=lambda flt: flt["freq"])
    filters = [flt for flt in filters if abs(flt["gain"]) >= MIN_GAIN]
    total = filters_db(filters, f, rate) if filters else np.zeros(len(f))

    def rms(err: np.ndarray) -> float:
        return round(float(np.sqrt(np.mean(err[band] ** 2))), 2) if band.any() else 0.0

    return {
        "filters": filters,
        "predicted": [round(float(v), 2) for v in m + total],
        "error_before": rms(dev),
        "error_after": rms(dev + total),
        "target": target,
        "target_curve": [round(float(v), 2) for v in tgt + level],
        "level": round(level, 2),
        "f_lo": round(f_lo, 1),
        "f_hi": round(f_hi, 1),
        "freqs": [round(float(v), 2) for v in f],
        "mag_db": [round(float(v), 2) for v in m],
    }
