"""Biquad-Koeffizienten in reinem Python – dieselben Formeln wie CamillaDSP 4.1.3.

Quelle: camilladsp `src/filters/biquad.rs` (`BiquadCoefficients::from_config`, `normalize`,
`is_stable`) und `src/filters/biquadcombo.rs` (`butterworth_q`, `linkwitzriley_q`,
`make_highpass`, `make_lowpass`). Die Formeln sind Zeile für Zeile übernommen, damit der hier
gerechnete Frequenzgang dem entspricht, was CamillaDSP tatsächlich filtert.

Ein Koeffizientensatz ist das Tupel (b0, b1, b2, a1, a2), bereits auf a0 = 1 normiert:

    H(z) = (b0 + b1 z^-1 + b2 z^-2) / (1 + a1 z^-1 + a2 z^-2)
"""

from __future__ import annotations

import cmath
import math

Coeffs = tuple[float, float, float, float, float]

# Biquad-Untertypen, für die es hier Formeln gibt (CamillaDSP kennt zusätzlich GeneralNotch
# und LinkwitzTransform; die erzeugt Soundpi nicht).
SUPPORTED = ("Free", "Highpass", "Lowpass", "HighpassFO", "LowpassFO", "Peaking", "Highshelf",
             "Lowshelf", "HighshelfFO", "LowshelfFO", "Notch", "Bandpass", "Allpass", "AllpassFO")


def _normalize(a0: float, a1: float, a2: float, b0: float, b1: float, b2: float) -> Coeffs:
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def _omega(fs: float, freq: float) -> tuple[float, float, float]:
    omega = 2.0 * math.pi * freq / fs
    return omega, math.sin(omega), math.cos(omega)


def _alpha_bw(omega: float, sn: float, bandwidth: float) -> float:
    return sn * math.sinh(math.log(2.0) / 2.0 * bandwidth * omega / sn)


def highpass(fs: float, freq: float, q: float) -> Coeffs:
    _, sn, cs = _omega(fs, freq)
    alpha = sn / (2.0 * q)
    return _normalize(1.0 + alpha, -2.0 * cs, 1.0 - alpha,
                      (1.0 + cs) / 2.0, -(1.0 + cs), (1.0 + cs) / 2.0)


def lowpass(fs: float, freq: float, q: float) -> Coeffs:
    _, sn, cs = _omega(fs, freq)
    alpha = sn / (2.0 * q)
    return _normalize(1.0 + alpha, -2.0 * cs, 1.0 - alpha,
                      (1.0 - cs) / 2.0, 1.0 - cs, (1.0 - cs) / 2.0)


def highpass_fo(fs: float, freq: float) -> Coeffs:
    k = math.tan(math.pi * freq / fs)
    alpha = 1.0 + k
    return _normalize(1.0, -(1.0 - k) / alpha, 0.0, 1.0 / alpha, -1.0 / alpha, 0.0)


def lowpass_fo(fs: float, freq: float) -> Coeffs:
    k = math.tan(math.pi * freq / fs)
    alpha = 1.0 + k
    return _normalize(1.0, -(1.0 - k) / alpha, 0.0, k / alpha, k / alpha, 0.0)


def peaking(fs: float, freq: float, gain: float, q: float | None = None,
            bandwidth: float | None = None) -> Coeffs:
    omega, sn, cs = _omega(fs, freq)
    ampl = 10.0 ** (gain / 40.0)
    alpha = sn / (2.0 * q) if q is not None else _alpha_bw(omega, sn, bandwidth)
    return _normalize(1.0 + alpha / ampl, -2.0 * cs, 1.0 - alpha / ampl,
                      1.0 + alpha * ampl, -2.0 * cs, 1.0 - alpha * ampl)


def _shelf_beta(sn: float, ampl: float, q: float | None, slope: float | None) -> float:
    if q is not None:
        return sn * math.sqrt(ampl) / q
    alpha = sn / 2.0 * math.sqrt((ampl + 1.0 / ampl) * (1.0 / (slope / 12.0) - 1.0) + 2.0)
    return 2.0 * math.sqrt(ampl) * alpha


def highshelf(fs: float, freq: float, gain: float, q: float | None = None,
              slope: float | None = None) -> Coeffs:
    """Shelf mit Güte `q` oder mit Steilheit `slope` in dB/Oktave (0 < slope <= 12)."""
    _, sn, cs = _omega(fs, freq)
    ampl = 10.0 ** (gain / 40.0)
    beta = _shelf_beta(sn, ampl, q, slope)
    return _normalize(
        (ampl + 1.0) - (ampl - 1.0) * cs + beta,
        2.0 * ((ampl - 1.0) - (ampl + 1.0) * cs),
        (ampl + 1.0) - (ampl - 1.0) * cs - beta,
        ampl * ((ampl + 1.0) + (ampl - 1.0) * cs + beta),
        -2.0 * ampl * ((ampl - 1.0) + (ampl + 1.0) * cs),
        ampl * ((ampl + 1.0) + (ampl - 1.0) * cs - beta))


def lowshelf(fs: float, freq: float, gain: float, q: float | None = None,
             slope: float | None = None) -> Coeffs:
    _, sn, cs = _omega(fs, freq)
    ampl = 10.0 ** (gain / 40.0)
    beta = _shelf_beta(sn, ampl, q, slope)
    return _normalize(
        (ampl + 1.0) + (ampl - 1.0) * cs + beta,
        -2.0 * ((ampl - 1.0) + (ampl + 1.0) * cs),
        (ampl + 1.0) + (ampl - 1.0) * cs - beta,
        ampl * ((ampl + 1.0) - (ampl - 1.0) * cs + beta),
        2.0 * ampl * ((ampl - 1.0) - (ampl + 1.0) * cs),
        ampl * ((ampl + 1.0) - (ampl - 1.0) * cs - beta))


def highshelf_fo(fs: float, freq: float, gain: float) -> Coeffs:
    tn = math.tan(math.pi * freq / fs)
    ampl = 10.0 ** (gain / 40.0)
    return _normalize(ampl * tn + 1.0, ampl * tn - 1.0, 0.0,
                      ampl * tn + ampl ** 2, ampl * tn - ampl ** 2, 0.0)


def lowshelf_fo(fs: float, freq: float, gain: float) -> Coeffs:
    tn = math.tan(math.pi * freq / fs)
    ampl = 10.0 ** (gain / 40.0)
    return _normalize(tn + ampl, tn - ampl, 0.0,
                      ampl ** 2 * tn + ampl, ampl ** 2 * tn - ampl, 0.0)


def _width_alpha(fs: float, freq: float, q: float | None, bandwidth: float | None
                 ) -> tuple[float, float]:
    omega, sn, cs = _omega(fs, freq)
    alpha = sn / (2.0 * q) if q is not None else _alpha_bw(omega, sn, bandwidth)
    return alpha, cs


def notch(fs: float, freq: float, q: float | None = None, bandwidth: float | None = None) -> Coeffs:
    alpha, cs = _width_alpha(fs, freq, q, bandwidth)
    return _normalize(1.0 + alpha, -2.0 * cs, 1.0 - alpha, 1.0, -2.0 * cs, 1.0)


def bandpass(fs: float, freq: float, q: float | None = None, bandwidth: float | None = None) -> Coeffs:
    alpha, cs = _width_alpha(fs, freq, q, bandwidth)
    return _normalize(1.0 + alpha, -2.0 * cs, 1.0 - alpha, alpha, 0.0, -alpha)


def allpass(fs: float, freq: float, q: float | None = None, bandwidth: float | None = None) -> Coeffs:
    alpha, cs = _width_alpha(fs, freq, q, bandwidth)
    return _normalize(1.0 + alpha, -2.0 * cs, 1.0 - alpha, 1.0 - alpha, -2.0 * cs, 1.0 + alpha)


def allpass_fo(fs: float, freq: float) -> Coeffs:
    tn = math.tan(math.pi * freq / fs)
    alpha = (tn + 1.0) / (tn - 1.0)
    return _normalize(alpha, 1.0, 0.0, 1.0, alpha, 0.0)


def is_stable(c: Coeffs) -> bool:
    """Wie `BiquadCoefficients::is_stable`: |a2| < 1 und |a1| < a2 + 1."""
    _, _, _, a1, a2 = c
    return abs(a2) < 1.0 and abs(a1) < (a2 + 1.0)


def from_params(fs: float, p: dict) -> Coeffs:
    """Koeffizienten aus dem `parameters`-Block eines CamillaDSP-Filters vom Typ Biquad."""
    kind = p["type"]
    if kind == "Free":
        return (p["b0"], p["b1"], p["b2"], p["a1"], p["a2"])
    f = p["freq"]
    if kind == "Highpass":
        return highpass(fs, f, p["q"])
    if kind == "Lowpass":
        return lowpass(fs, f, p["q"])
    if kind == "HighpassFO":
        return highpass_fo(fs, f)
    if kind == "LowpassFO":
        return lowpass_fo(fs, f)
    if kind == "Peaking":
        return peaking(fs, f, p["gain"], p.get("q"), p.get("bandwidth"))
    if kind == "Highshelf":
        return highshelf(fs, f, p["gain"], p.get("q"), p.get("slope"))
    if kind == "Lowshelf":
        return lowshelf(fs, f, p["gain"], p.get("q"), p.get("slope"))
    if kind == "HighshelfFO":
        return highshelf_fo(fs, f, p["gain"])
    if kind == "LowshelfFO":
        return lowshelf_fo(fs, f, p["gain"])
    if kind == "Notch":
        return notch(fs, f, p.get("q"), p.get("bandwidth"))
    if kind == "Bandpass":
        return bandpass(fs, f, p.get("q"), p.get("bandwidth"))
    if kind == "Allpass":
        return allpass(fs, f, p.get("q"), p.get("bandwidth"))
    if kind == "AllpassFO":
        return allpass_fo(fs, f)
    raise ValueError(f"Biquad-Typ '{kind}' wird hier nicht berechnet")


# -- Kombinationen (biquadcombo.rs) -----------------------------------------------------------

def butterworth_q(order: int) -> list[float]:
    """Güten der Teilfilter eines Butterworth-Filters; -1.0 steht für ein Filter 1. Ordnung."""
    qvalues = [1.0 / (2.0 * math.sin(math.pi / order * (n + 0.5))) for n in range(order // 2)]
    if order % 2:
        qvalues.append(-1.0)
    return qvalues


def linkwitzriley_q(order: int) -> list[float]:
    """Güten eines Linkwitz-Riley-Filters gerader Ordnung (= zwei Butterworth halber Ordnung)."""
    q_temp = butterworth_q(order // 2)
    if order % 4:
        q_temp.pop()
        return q_temp + q_temp + [0.5]
    return q_temp + q_temp


def _sections(kind: str, fs: float, freq: float, qvalues: list[float]) -> list[Coeffs]:
    out = []
    for q in qvalues:
        if kind == "highpass":
            out.append(highpass(fs, freq, q) if q >= 0.0 else highpass_fo(fs, freq))
        else:
            out.append(lowpass(fs, freq, q) if q >= 0.0 else lowpass_fo(fs, freq))
    return out


def combo_from_params(fs: float, p: dict) -> list[Coeffs]:
    """Teilfilter aus dem `parameters`-Block eines Filters vom Typ BiquadCombo."""
    kind = p["type"]
    if kind == "LinkwitzRileyHighpass":
        return _sections("highpass", fs, p["freq"], linkwitzriley_q(p["order"]))
    if kind == "LinkwitzRileyLowpass":
        return _sections("lowpass", fs, p["freq"], linkwitzriley_q(p["order"]))
    if kind == "ButterworthHighpass":
        return _sections("highpass", fs, p["freq"], butterworth_q(p["order"]))
    if kind == "ButterworthLowpass":
        return _sections("lowpass", fs, p["freq"], butterworth_q(p["order"]))
    if kind == "Tilt":  # make_tilt: zwei Shelves mit halber Wirkung, 110 Hz und 3500 Hz, Q 0.35
        return [lowshelf(fs, 110.0, -p["gain"] / 2.0, q=0.35),
                highshelf(fs, 3500.0, p["gain"] / 2.0, q=0.35)]
    raise ValueError(f"BiquadCombo-Typ '{kind}' wird hier nicht berechnet")


# -- Frequenzgang -------------------------------------------------------------------------------

def magnitude(c: Coeffs, freq: float, fs: float) -> float:
    """Betrag der Übertragungsfunktion bei `freq` (linear)."""
    b0, b1, b2, a1, a2 = c
    z1 = cmath.exp(-2j * math.pi * freq / fs)
    z2 = z1 * z1
    return abs((b0 + b1 * z1 + b2 * z2) / (1.0 + a1 * z1 + a2 * z2))


def gain_db(c: Coeffs, freq: float, fs: float) -> float:
    """Verstärkung in dB bei `freq`; nach unten auf -200 dB begrenzt (Nullstelle)."""
    mag = magnitude(c, freq, fs)
    return 20.0 * math.log10(mag) if mag > 1e-10 else -200.0
