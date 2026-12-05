"""Frequenzgang und automatischer Headroom – gerechnet aus der erzeugten CamillaDSP-Konfiguration.

Die Funktionen laufen die `pipeline` der Konfiguration ab und multiplizieren die Beträge aller
Biquad-/BiquadCombo-Filter je Kanal. Dadurch zeigt die Kurve in der Oberfläche genau die Filter,
die CamillaDSP bekommt (gleiche Formeln: biquad.py).
"""

from __future__ import annotations

import math

from . import biquad

N_POINTS = 96
F_MIN, F_MAX = 20.0, 20000.0
FLOOR_DB = -200.0
# Resonanzen, die schmaler sind als dieser Anteil ihrer Frequenz (Güte über ~3), bekommen für
# den Headroom eigene Stützstellen – das Raster allein (Abstand 3,7 %) könnte sie verfehlen.
RESONANCE_MAX_WIDTH = 0.3
# Zusätzliche Reserve unter der Limiter-Schwelle: der automatische Headroom legt ein voll
# ausgesteuertes Signal sonst genau AUF die Schwelle, und der Zähler `limited` in manager.py
# (Spitzenpegel an der Schwelle) schlüge schon an, bevor der Limiter wirklich eingreift.
LIMIT_MARGIN_DB = 0.1


def log_freqs(n: int = N_POINTS, lo: float = F_MIN, hi: float = F_MAX) -> list[float]:
    """n Frequenzen von lo bis hi, logarithmisch gleichmäßig verteilt."""
    ratio = (hi / lo) ** (1.0 / (n - 1))
    return [lo * ratio ** i for i in range(n)]


FREQS = log_freqs()


def _db(mag: float) -> float:
    return 20.0 * math.log10(mag) if mag > 1e-10 else FLOOR_DB


def loudness_rel_boost(volume_db: float, reference_db: float) -> float:
    """Anteil der Loudness-Anhebung (0 ... 1) – wie `rel_boost` in src/filters/loudness.rs."""
    return max(0.0, min(1.0, (reference_db - volume_db) / 20.0))


def _filter_mags(fdef: dict, fs: float, freqs: list[float], gains: bool,
                 loudness_volume: float | None) -> list[float] | None:
    """Betrag eines Filters je Frequenz (linear) oder None, wenn er den Betrag nicht ändert."""
    kind, p = fdef.get("type"), fdef.get("parameters", {})
    sections: list[biquad.Coeffs] = []
    factor = 1.0
    if kind == "Biquad":
        sections = [biquad.from_params(fs, p)]
    elif kind == "BiquadCombo":
        sections = biquad.combo_from_params(fs, p)
    elif kind == "Gain":
        if not gains:
            return None
        if p.get("mute"):
            factor = 0.0
        elif p.get("scale", "dB") == "dB":
            factor = 10.0 ** (p["gain"] / 20.0)
        else:
            factor = abs(p["gain"])
    elif kind == "Loudness":
        if loudness_volume is None:
            return None
        # src/filters/loudness.rs: Highshelf 3500 Hz und Lowshelf 70 Hz, jeweils Steilheit 12
        rel = loudness_rel_boost(loudness_volume, p["reference_level"])
        high, low = rel * p.get("high_boost", 10.0), rel * p.get("low_boost", 10.0)
        if rel <= 0.0:
            return None
        sections = [biquad.highshelf(fs, 3500.0, high, slope=12.0),
                    biquad.lowshelf(fs, 70.0, low, slope=12.0)]
        if p.get("attenuate_mid"):
            factor = 10.0 ** (-max(high, low) / 20.0)
    else:
        return None      # Delay, Limiter, ...: kein Einfluss auf den Betrag
    out = []
    for f in freqs:
        mag = factor
        for c in sections:
            mag *= biquad.magnitude(c, f, fs)
        out.append(mag)
    return out


def pipeline_response(conf: dict, freqs: list[float] | None = None, *, gains: bool = True,
                      skip: tuple[str, ...] = (), loudness_volume: float | None = None
                      ) -> list[list[float]]:
    """Betragsfrequenzgang in dB für jeden Ausgangskanal der Konfiguration.

    gains=False      reine Pegelsteller (Filter vom Typ Gain) auslassen – für die gezeichnete Kurve
    skip             Filternamen, die nicht mitgerechnet werden (z. B. "headroom")
    loudness_volume  Stellung des Main-Faders in dB, für die die Loudness-Anhebung eingerechnet
                     wird; None = Loudness auslassen
    An einem Mixer werden die Quellen betragsmäßig addiert (ungünstigster Fall: gleiches Signal
    auf allen Kanälen, gleiche Phase).
    """
    freqs = FREQS if freqs is None else freqs
    fs = float(conf["devices"]["samplerate"])
    filters = conf.get("filters") or {}
    mixers = conf.get("mixers") or {}
    n = len(freqs)
    levels = [[1.0] * n for _ in range(conf["devices"]["capture"]["channels"])]
    cache: dict[str, list[float] | None] = {}
    for step in conf.get("pipeline") or []:
        if step.get("bypassed"):
            continue
        if step["type"] == "Mixer":
            mixer = mixers[step["name"]]
            new = [[0.0] * n for _ in range(mixer["channels"]["out"])]
            for mapping in mixer["mapping"]:
                if mapping.get("mute"):
                    continue
                dest = new[mapping["dest"]]
                for src in mapping["sources"]:
                    if src.get("mute"):
                        continue
                    gain = src.get("gain", 0.0)
                    lin = 10.0 ** (gain / 20.0) if src.get("scale", "dB") == "dB" else abs(gain)
                    for i, value in enumerate(levels[src["channel"]]):
                        dest[i] += lin * value
            levels = new
        elif step["type"] == "Filter":
            channels = step.get("channels")
            channels = range(len(levels)) if channels is None else channels
            for name in step["names"]:
                if name in skip:
                    continue
                if name not in cache:
                    cache[name] = _filter_mags(filters[name], fs, freqs, gains, loudness_volume)
                mags = cache[name]
                if mags is None:
                    continue
                for ch in channels:
                    row = levels[ch]
                    for i in range(n):
                        row[i] *= mags[i]
    return [[_db(v) for v in row] for row in levels]


def _resonance_freqs(c: biquad.Coeffs, fs: float) -> list[float]:
    """Stützstellen rund um eine schmale Resonanz eines Biquads (leer, wenn es keine gibt).

    Ein Shelf mit hoher Güte hat neben seiner Eckfrequenz eine Überhöhung, die weit über die
    eingestellte Anhebung hinausgeht (Lowshelf +6 dB mit Q 30: fast +30 dB) und so schmal ist,
    dass sie zwischen zwei Rasterpunkten liegen kann. Sie sitzt beim Polpaar des Filters:
    Winkel = Frequenz, Abstand vom Einheitskreis = Breite.
    """
    _, _, _, a1, a2 = c
    if a2 <= 0.0 or a1 * a1 >= 4.0 * a2:
        return []                       # reelle Pole: keine Resonanz
    radius = math.sqrt(a2)
    if radius >= 1.0:
        return []
    f_pole = math.acos(max(-1.0, min(1.0, -a1 / (2.0 * radius)))) * fs / (2.0 * math.pi)
    width = -math.log(radius) * fs / math.pi        # 3-dB-Breite der Resonanz in Hz
    if f_pole <= 0.0 or width >= RESONANCE_MAX_WIDTH * f_pole:
        return []                       # breit genug: das Raster trifft sie
    step = width / 10.0
    return [f for f in (f_pole + k * step for k in range(-12, 13)) if F_MIN <= f <= F_MAX]


def _critical_freqs(conf: dict) -> list[float]:
    """Dichteres Raster plus die Stellen, an denen die Maxima sitzen: die Mittenfrequenzen aller
    Filter und die Umgebung schmaler Resonanzen."""
    freqs = log_freqs(2 * N_POINTS)
    fs = float(conf["devices"]["samplerate"])
    for fdef in (conf.get("filters") or {}).values():
        p = fdef.get("parameters", {})
        f = p.get("freq")
        if isinstance(f, (int, float)) and F_MIN <= f <= F_MAX:
            freqs.append(float(f))
        try:
            if fdef.get("type") == "Biquad":
                sections = [biquad.from_params(fs, p)]
            elif fdef.get("type") == "BiquadCombo":
                sections = biquad.combo_from_params(fs, p)
            else:
                continue
        except (ArithmeticError, KeyError, TypeError, ValueError):
            continue                    # ungültiger Filter: den meldet schema.py, nicht wir
        for c in sections:
            freqs.extend(_resonance_freqs(c, fs))
    return freqs


def limiter_ceiling(conf: dict) -> float:
    """Niedrigste Schwelle aller aktiven Limiter in dB (0.0, wenn keiner aktiv ist)."""
    ceiling = 0.0
    filters = conf.get("filters") or {}
    for step in conf.get("pipeline") or []:
        if step.get("type") != "Filter" or step.get("bypassed"):
            continue
        for name in step["names"]:
            fdef = filters.get(name, {})
            if fdef.get("type") == "Limiter":
                ceiling = min(ceiling, float(fdef.get("parameters", {}).get("clip_limit", 0.0)))
    return ceiling


def max_boost(conf: dict, max_db: float = 0.0, skip: tuple[str, ...] = ("headroom",)) -> float:
    """Größte Anhebung in dB über alle Frequenzen und Ausgangskanäle (ohne den Headroom-Steller).

    Loudness wird mit der Anhebung eingerechnet, die bei der höchsten erreichbaren Lautstärke
    (`max_db`) wirkt. Das ist der ungünstigste Fall: Der Main-Fader sitzt vor allen Filtern, und
    Fader + Loudness-Anhebung wachsen mit der Lautstärke monoton (die Anhebung fällt um höchstens
    boost/20 dB je dB, boost <= 20). Bei reference_db <= max_db ist die Reserve deshalb 0.
    """
    curves = pipeline_response(conf, _critical_freqs(conf), gains=True, skip=skip,
                               loudness_volume=max_db)
    return max((max(row) for row in curves), default=0.0)


def auto_headroom(conf: dict, max_db: float = 0.0) -> float:
    """Headroom in dB (nie > 0), mit dem ein voll ausgesteuertes Signal nicht begrenzt wird.

    = Limiter-Schwelle (falls aktiv, sonst 0) minus größte Anhebung, bei aktivem Limiter noch
    minus LIMIT_MARGIN_DB. Die Schwelle gehört dazu, weil der Limiter von CamillaDSP 4.1.3 ein
    harter Clipper ist (src/filters/limiter.rs): ohne diesen Abzug würde er bei voller Lautstärke
    jede voll ausgesteuerte Spitze kappen.
    """
    head = limiter_ceiling(conf) - max(0.0, max_boost(conf, max_db))
    if has_limiter(conf):
        head -= LIMIT_MARGIN_DB
    return min(0.0, math.floor(head * 10.0 + 1e-6) / 10.0) + 0.0   # auf 0,1 dB abrunden = sichere Seite


def has_limiter(conf: dict) -> bool:
    """Ist in der Pipeline ein Limiter aktiv (nicht überbrückt)?"""
    filters = conf.get("filters") or {}
    return any(step.get("type") == "Filter" and not step.get("bypassed")
               and any(filters.get(n, {}).get("type") == "Limiter" for n in step.get("names", []))
               for step in conf.get("pipeline") or [])


def display(conf: dict, headroom_db: float) -> dict:
    """`R` laut API: Kurven der logischen Ausgänge 0/1 ohne Loudness, Lautstärke und reine Pegelsteller.

    Eine Kanal-Zuordnung auf die Soundkarte (Mixer am Pipeline-Ende, hw.output.map) wird
    ausgelassen, damit links/rechts die logischen Ausgänge bleiben.
    """
    steps = list(conf.get("pipeline") or [])
    if steps and steps[-1].get("type") == "Mixer" and steps[-1].get("name") == "to_outputs":
        conf = {**conf, "pipeline": steps[:-1]}
    curves = pipeline_response(conf, FREQS, gains=False)
    left = curves[0]
    right = curves[1] if len(curves) > 1 else curves[0]
    return {
        "freqs": [round(f, 1) for f in FREQS],
        "left": [round(v, 2) for v in left],
        "right": [round(v, 2) for v in right],
        "headroom_db": round(headroom_db, 1),
    }
