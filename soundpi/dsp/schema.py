"""Statischer Prüfer für CamillaDSP-Konfigurationen (Stand v4.1.3).

CamillaDSP darf in der Entwicklungsumgebung nicht laufen. Dieser Prüfer bildet deshalb nach, was
CamillaDSP beim Laden einer Konfiguration prüft – abgeleitet aus dem Rust-Quelltext (Tag v4.1.3).
Er kennt alles, was Soundpi erzeugt, und meldet alles andere als „nicht geprüft“, statt es
durchzuwinken.

Woher die Regeln stammen
------------------------
Stufe 1 – Einlesen (serde; ein Verstoß ist in CamillaDSP ein `ConfigReadError`):

* Erlaubte Schlüssel: alle Strukturen tragen `#[serde(deny_unknown_fields)]`
  (src/config/mod.rs). Pflichtfelder sind die Felder ohne `Option<…>`; `null` zählt wie „fehlt“.
    - `Configuration`: title, description, devices (Pflicht), mixers, filters, processors, pipeline
    - `Devices`: samplerate, chunksize (Pflicht, usize), capture, playback (Pflicht), queuelimit,
      silence_threshold, silence_timeout, enable_rate_adjust, target_level, adjust_period,
      resampler, capture_samplerate, stop_on_rate_change, rate_measure_interval,
      volume_ramp_time, volume_limit, multithreaded, worker_threads
    - `Resampler` (Etikett `type`): AsyncSinc mit `profile` (VeryFast, Fast, Balanced, Accurate)
      oder frei (sinc_len, interpolation, window, f_cutoff, oversampling_factor); AsyncPoly mit
      `interpolation` (Linear, Cubic, Quintic, Septic); Synchronous
    - `CaptureDevice::Alsa`: channels (≠ 0, `validate_nonzero_usize`), device, format,
      stop_on_inactive, link_volume_control, link_mute_control, labels
    - `PlaybackDevice::Alsa`: channels (≠ 0), device, format
    - `AlsaSampleFormat`: S16_LE, S24_3_LE, S24_4_LE, S32_LE, F32_LE, F64_LE
    - `enum Filter` (Etikett `type`): description, parameters; Typen Conv, Biquad, BiquadCombo,
      Delay, Gain, Volume, Loudness, Dither, DiffEq, Limiter
    - `BiquadParameters`, `PeakingWidth`, `ShelfSteepness`, `NotchWidth`, `GeneralNotchParams`,
      `BiquadComboParameters`, `GainParameters`, `GainScale` (dB | linear), `VolumeParameters`,
      `VolumeFader` (Aux1…Aux4), `LoudnessParameters`, `LoudnessFader` (Main, Aux1…Aux4),
      `DelayParameters`, `TimeUnit` (us | ms | mm | samples), `LimiterParameters`
    - `Mixer`, `MixerChannels` (in, out ≠ 0), `MixerMapping`, `MixerSource`
    - `PipelineStep` (Etikett `type`: Mixer | Filter | Processor) mit `PipelineStepMixer`,
      `PipelineStepFilter`, `PipelineStepProcessor`
* Zahlentypen: `usize`-Felder (samplerate, chunksize, channels, dest, channel, order, …) müssen
  ganze, nicht negative Zahlen sein – serde_json lehnt 1024.0 für usize ab. Gleitkommafelder
  (`PrcFmt`, `f32`) nehmen auch ganze Zahlen.
* Strenger als serde: Bei Peaking/Shelf/Notch verlangt der Prüfer genau eine der Breitenangaben
  (q oder bandwidth bzw. slope). serde würde überzählige Schlüssel der „untagged“-Varianten
  stillschweigend ignorieren – das wäre ein Fehler im Erzeuger.

Stufe 2 – Prüfen (`validate_config` in src/config/utils.rs; Verstoß = `ConfigValidationError`):

* target_level ≤ (4 + queuelimit) · chunksize bei ALSA-Ausgabe; adjust_period > 0;
  silence_threshold ≤ 0; silence_timeout ≥ 0; volume_ramp_time ≥ 0; −150 ≤ volume_limit ≤ 50
* Pipeline: Kanalzahl startet bei capture.channels; ein Mixer muss existieren, seine
  Eingangskanalzahl muss passen, danach gilt seine Ausgangskanalzahl; Filter-Schritte dürfen nur
  vorhandene Kanäle (jeden höchstens einmal) und vorhandene Filter nennen; am Ende muss die
  Kanalzahl zu playback.channels passen. Schritte mit `bypassed: true` werden übersprungen.
* Mixer (`validate_mixer` in src/mixer.rs): dest < out, jedes Ziel höchstens einmal,
  Quellkanal < in. (Doppelte Quellen je Ziel lehnt laut README v4 ebenfalls ab; die Prüfung im
  Quelltext 4.1.3 greift wegen einer nie gefüllten Liste nicht – der Prüfer hier lehnt sie ab.)
* Biquad (`validate_config` in src/filters/biquad.rs): 0 < freq < samplerate/2; q > 0;
  bandwidth > 0; 0 < slope ≤ 12; Filter muss stabil sein (`is_stable`)
* BiquadCombo (src/filters/biquadcombo.rs): 0 < freq < samplerate/2; Linkwitz-Riley: Ordnung
  gerade und ≠ 0; Butterworth: Ordnung ≠ 0; Tilt: −100 < gain < 100
* Gain (`validate_gain_config` in src/filters/basicfilters.rs): −150 … +150 dB bzw. −10 … +10 linear
* Delay (`validate_delay_config`): delay ≥ 0;  Volume (`validate_volume_config`): ramp_time ≥ 0
* Loudness (src/filters/loudness.rs): −100 ≤ reference_level ≤ 20; 0 ≤ low_boost, high_boost ≤ 20
* Limiter (src/filters/limiter.rs): keine Wertprüfung

Abweichung: CamillaDSP prüft die Werte eines Filters nur, wenn ein nicht überbrückter Schritt ihn
benutzt. Der Prüfer hier prüft alle Filter – auch die gerade überbrückten sollen gültig sein.

Nicht geprüft (wird als Fehler gemeldet, weil Soundpi es nicht erzeugt): andere Gerätetypen als
Alsa, Processors, Filter Conv/Dither/DiffEq, Biquad GeneralNotch/LinkwitzTransform
(nur Schlüssel und Frequenzbereich, keine Stabilitätsprüfung).
"""

from __future__ import annotations

import math

from . import biquad

ALSA_FORMATS = ("S16_LE", "S24_3_LE", "S24_4_LE", "S32_LE", "F32_LE", "F64_LE")
GAIN_SCALES = ("dB", "linear")
TIME_UNITS = ("us", "ms", "mm", "samples")
LOUDNESS_FADERS = ("Main", "Aux1", "Aux2", "Aux3", "Aux4")
VOLUME_FADERS = ("Aux1", "Aux2", "Aux3", "Aux4")
SINC_PROFILES = ("VeryFast", "Fast", "Balanced", "Accurate")
SINC_INTERPOLATIONS = ("Nearest", "Linear", "Quadratic", "Cubic")
SINC_WINDOWS = ("Hann", "Hann2", "Blackman", "Blackman2", "BlackmanHarris", "BlackmanHarris2")
POLY_INTERPOLATIONS = ("Linear", "Cubic", "Quintic", "Septic")

# Biquad-Untertyp -> (Pflichtschlüssel, Auswahl "genau einer davon", optionale Schlüssel)
BIQUAD_TYPES: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    "Free": (("a1", "a2", "b0", "b1", "b2"), (), ()),
    "Highpass": (("freq", "q"), (), ()),
    "Lowpass": (("freq", "q"), (), ()),
    "Peaking": (("freq", "gain"), ("q", "bandwidth"), ()),
    "Highshelf": (("freq", "gain"), ("q", "slope"), ()),
    "Lowshelf": (("freq", "gain"), ("q", "slope"), ()),
    "HighshelfFO": (("freq", "gain"), (), ()),
    "LowshelfFO": (("freq", "gain"), (), ()),
    "HighpassFO": (("freq",), (), ()),
    "LowpassFO": (("freq",), (), ()),
    "Allpass": (("freq",), ("q", "bandwidth"), ()),
    "AllpassFO": (("freq",), (), ()),
    "Bandpass": (("freq",), ("q", "bandwidth"), ()),
    "Notch": (("freq",), ("q", "bandwidth"), ()),
    "GeneralNotch": (("freq_p", "freq_z", "q_p"), (), ("normalize_at_dc",)),
    "LinkwitzTransform": (("freq_act", "q_act", "freq_target", "q_target"), (), ()),
}
_PEQ5 = tuple(f"{p}{s}" for s in ("ls", "p1", "p2", "p3", "hs") for p in ("f", "q", "g"))
COMBO_TYPES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "LinkwitzRileyHighpass": (("freq", "order"), ()),
    "LinkwitzRileyLowpass": (("freq", "order"), ()),
    "ButterworthHighpass": (("freq", "order"), ()),
    "ButterworthLowpass": (("freq", "order"), ()),
    "Tilt": (("gain",), ()),
    "FivePointPeq": (_PEQ5, ()),
    "GraphicEqualizer": (("gains",), ("freq_min", "freq_max")),
}


class SchemaError(ValueError):
    """Die Konfiguration würde von CamillaDSP abgelehnt."""


class _Check:
    def __init__(self) -> None:
        self.read: list[str] = []       # Stufe 1: Einlesen
        self.invalid: list[str] = []    # Stufe 2: validate_config

    # -- Typen --------------------------------------------------------------------------

    def keys(self, obj, path: str, required: tuple, optional: tuple = ()) -> bool:
        """Wörterbuch mit genau den erlaubten Schlüsseln? `None` zählt wie ein fehlender Schlüssel."""
        if not isinstance(obj, dict):
            self.read.append(f"{path}: Wörterbuch erwartet")
            return False
        ok = True
        for key in obj:
            if key not in required and key not in optional:
                self.read.append(f"{path}: unbekannter Schlüssel '{key}'")
                ok = False
        for key in required:
            if obj.get(key) is None:
                self.read.append(f"{path}: Pflichtfeld '{key}' fehlt")
                ok = False
        return ok

    def num(self, obj: dict, key: str, path: str) -> float | None:
        value = obj.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            self.read.append(f"{path}.{key}: Zahl erwartet, gefunden {value!r}")
            return None
        return float(value)

    def uint(self, obj: dict, key: str, path: str, nonzero: bool = False) -> int | None:
        value = obj.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            self.read.append(f"{path}.{key}: ganze Zahl >= 0 erwartet, gefunden {value!r}")
            return None
        if nonzero and value == 0:
            self.read.append(f"{path}.{key}: darf nicht 0 sein")
            return None
        return value

    def boolean(self, obj: dict, key: str, path: str) -> None:
        if obj.get(key) is not None and not isinstance(obj[key], bool):
            self.read.append(f"{path}.{key}: true/false erwartet, gefunden {obj[key]!r}")

    def string(self, obj: dict, key: str, path: str) -> None:
        if obj.get(key) is not None and not isinstance(obj[key], str):
            self.read.append(f"{path}.{key}: Text erwartet, gefunden {obj[key]!r}")

    def choice(self, obj: dict, key: str, path: str, allowed: tuple) -> None:
        if obj.get(key) is not None and obj[key] not in allowed:
            self.read.append(f"{path}.{key}: '{obj[key]}' ist nicht erlaubt ({', '.join(allowed)})")

    def labels(self, obj: dict, path: str) -> None:
        labels = obj.get("labels")
        if labels is None:
            return
        if not isinstance(labels, list) or any(x is not None and not isinstance(x, str) for x in labels):
            self.read.append(f"{path}.labels: Liste aus Texten erwartet")

    def bad(self, msg: str) -> None:
        self.invalid.append(msg)

    # -- devices ------------------------------------------------------------------------

    def devices(self, dev) -> tuple[int | None, int | None, int | None]:
        """Liefert (samplerate, Aufnahmekanäle, Ausgabekanäle)."""
        path = "devices"
        if not self.keys(dev, path, ("samplerate", "chunksize", "capture", "playback"),
                         ("queuelimit", "silence_threshold", "silence_timeout", "enable_rate_adjust",
                          "target_level", "adjust_period", "resampler", "capture_samplerate",
                          "stop_on_rate_change", "rate_measure_interval", "volume_ramp_time",
                          "volume_limit", "multithreaded", "worker_threads")):
            if not isinstance(dev, dict):
                return None, None, None
        samplerate = self.uint(dev, "samplerate", path, nonzero=True)
        chunksize = self.uint(dev, "chunksize", path, nonzero=True)
        queuelimit = self.uint(dev, "queuelimit", path)
        target = self.uint(dev, "target_level", path)
        self.uint(dev, "capture_samplerate", path)
        self.uint(dev, "worker_threads", path)
        for key in ("enable_rate_adjust", "stop_on_rate_change", "multithreaded"):
            self.boolean(dev, key, path)
        if dev.get("resampler") is not None:
            self._resampler(dev["resampler"], "devices.resampler")
        self.num(dev, "rate_measure_interval", path)

        n_cap = self._alsa(dev.get("capture"), "devices.capture",
                           ("stop_on_inactive", "link_volume_control", "link_mute_control", "labels"))
        n_play = self._alsa(dev.get("playback"), "devices.playback", ())

        # validate_config
        if chunksize is not None:
            limit = (4 + (4 if queuelimit is None else queuelimit)) * chunksize
            if (chunksize if target is None else target) > limit:
                self.bad(f"devices.target_level darf höchstens {limit} sein")
        period = self.num(dev, "adjust_period", path)
        if period is not None and period <= 0:
            self.bad("devices.adjust_period muss > 0 sein")
        threshold = self.num(dev, "silence_threshold", path)
        if threshold is not None and threshold > 0:
            self.bad("devices.silence_threshold muss <= 0 sein")
        timeout = self.num(dev, "silence_timeout", path)
        if timeout is not None and timeout < 0:
            self.bad("devices.silence_timeout darf nicht negativ sein")
        ramp = self.num(dev, "volume_ramp_time", path)
        if ramp is not None and ramp < 0:
            self.bad("devices.volume_ramp_time darf nicht negativ sein")
        limit_db = self.num(dev, "volume_limit", path)
        if limit_db is not None and not -150.0 <= limit_db <= 50.0:
            self.bad("devices.volume_limit muss zwischen -150 und +50 dB liegen")
        return samplerate, n_cap, n_play

    def _resampler(self, res, path: str) -> None:
        """`enum Resampler` in src/config/mod.rs (serde tag = "type", deny_unknown_fields)."""
        if not isinstance(res, dict):
            self.read.append(f"{path}: Wörterbuch erwartet")
            return
        kind = res.get("type")
        if kind == "Synchronous":
            self.keys(res, path, ("type",))
        elif kind == "AsyncPoly":
            self.keys(res, path, ("type", "interpolation"))
            self.choice(res, "interpolation", path, POLY_INTERPOLATIONS)
        elif kind == "AsyncSinc":
            if "profile" in res:
                self.keys(res, path, ("type", "profile"))
                self.choice(res, "profile", path, SINC_PROFILES)
            else:
                self.keys(res, path, ("type", "sinc_len", "interpolation", "window", "oversampling_factor"),
                          ("f_cutoff",))
                self.uint(res, "sinc_len", path, nonzero=True)
                self.uint(res, "oversampling_factor", path, nonzero=True)
                self.choice(res, "interpolation", path, SINC_INTERPOLATIONS)
                self.choice(res, "window", path, SINC_WINDOWS)
                self.num(res, "f_cutoff", path)
        else:
            self.read.append(f"{path}.type: unbekannter Resampler {kind!r}")

    def _alsa(self, dev, path: str, extra: tuple) -> int | None:
        if not isinstance(dev, dict):
            if dev is not None:
                self.read.append(f"{path}: Wörterbuch erwartet")
            return None
        if dev.get("type") not in ("Alsa", "ALSA", "alsa"):
            self.read.append(f"{path}.type: Gerätetyp '{dev.get('type')}' prüft dieser Prüfer nicht (nur Alsa)")
            return None
        self.keys(dev, path, ("type", "channels", "device"), ("format",) + extra)
        self.string(dev, "device", path)
        self.choice(dev, "format", path, ALSA_FORMATS)
        self.boolean(dev, "stop_on_inactive", path)
        self.string(dev, "link_volume_control", path)
        self.string(dev, "link_mute_control", path)
        self.labels(dev, path)
        return self.uint(dev, "channels", path, nonzero=True)

    # -- filters ------------------------------------------------------------------------

    def filter(self, name: str, fdef, fs: int | None) -> None:
        path = f"filters.{name}"
        if not isinstance(fdef, dict):
            self.read.append(f"{path}: Wörterbuch erwartet")
            return
        kind = fdef.get("type")
        if kind in ("Conv", "Dither", "DiffEq"):
            self.read.append(f"{path}: Filtertyp '{kind}' prüft dieser Prüfer nicht")
            return
        if kind not in ("Biquad", "BiquadCombo", "Delay", "Gain", "Volume", "Loudness", "Limiter"):
            self.read.append(f"{path}.type: unbekannter Filtertyp {kind!r}")
            return
        if not self.keys(fdef, path, ("type", "parameters"), ("description",)):
            if not isinstance(fdef.get("parameters"), dict):
                return
        self.string(fdef, "description", path)
        p, ppath = fdef["parameters"], f"{path}.parameters"
        if not isinstance(p, dict):
            self.read.append(f"{ppath}: Wörterbuch erwartet")
            return
        getattr(self, f"_f_{kind.lower()}")(p, ppath, fs)

    def _freq(self, value: float | None, path: str, fs: int | None) -> bool:
        if value is None:
            return False
        if value <= 0:
            self.bad(f"{path}: Frequenz muss > 0 sein")
        elif fs and value >= fs / 2.0:
            self.bad(f"{path}: Frequenz {value:g} Hz muss < samplerate/2 ({fs / 2:g} Hz) sein")
        else:
            return True
        return False

    def _f_biquad(self, p: dict, path: str, fs: int | None) -> None:
        kind = p.get("type")
        if kind not in BIQUAD_TYPES:
            self.read.append(f"{path}.type: unbekannter Biquad-Typ {kind!r}")
            return
        required, one_of, optional = BIQUAD_TYPES[kind]
        ok = self.keys(p, path, ("type",) + required, one_of + optional)
        if one_of and sum(p.get(k) is not None for k in one_of) != 1:
            self.read.append(f"{path}: genau eine der Angaben {' / '.join(one_of)} erwartet")
            ok = False
        values = {k: self.num(p, k, path) for k in required + one_of if k != "type"}
        self.boolean(p, "normalize_at_dc", path)
        if not ok or any(values[k] is None for k in required) or \
                (one_of and all(values[k] is None for k in one_of)):
            return
        good = True
        for key in ("freq", "freq_p", "freq_z", "freq_act", "freq_target"):
            if key in values:
                good &= self._freq(values[key], f"{path}.{key}", fs)
        for key in ("q", "q_p", "q_act", "q_target"):
            if values.get(key) is not None and values[key] <= 0:
                self.bad(f"{path}.{key}: Q muss > 0 sein")
                good = False
        if values.get("bandwidth") is not None and values["bandwidth"] <= 0:
            self.bad(f"{path}.bandwidth: Bandbreite muss > 0 sein")
            good = False
        if values.get("slope") is not None and not 0 < values["slope"] <= 12.0:
            self.bad(f"{path}.slope: Steilheit muss > 0 und <= 12 sein")
            good = False
        if good and fs and kind in biquad.SUPPORTED:
            try:
                stable = biquad.is_stable(biquad.from_params(fs, p))
            except (ArithmeticError, ValueError):
                stable = False
            if not stable:
                self.bad(f"{path}: Filter ist nicht stabil")

    def _f_biquadcombo(self, p: dict, path: str, fs: int | None) -> None:
        kind = p.get("type")
        if kind not in COMBO_TYPES:
            self.read.append(f"{path}.type: unbekannter BiquadCombo-Typ {kind!r}")
            return
        required, optional = COMBO_TYPES[kind]
        self.keys(p, path, ("type",) + required, optional)
        if kind == "GraphicEqualizer":
            gains = p.get("gains")
            if not isinstance(gains, list) or any(
                    isinstance(g, bool) or not isinstance(g, (int, float)) for g in gains):
                self.read.append(f"{path}.gains: Liste aus Zahlen erwartet")
            elif any(not -40.0 <= g <= 40.0 for g in gains):
                self.bad(f"{path}.gains: Werte müssen innerhalb von +-40 dB liegen")
            fmin, fmax = self.num(p, "freq_min", path), self.num(p, "freq_max", path)
            fmin, fmax = 20.0 if fmin is None else fmin, 20000.0 if fmax is None else fmax
            if self._freq(fmin, f"{path}.freq_min", fs) and self._freq(fmax, f"{path}.freq_max", fs) \
                    and fmin >= fmax:
                self.bad(f"{path}: freq_min muss kleiner als freq_max sein")
            return
        if kind == "FivePointPeq":
            values = {k: self.num(p, k, path) for k in _PEQ5}
            for key, value in values.items():
                if value is None:
                    continue
                if key.startswith("q") and value <= 0:
                    self.bad(f"{path}.{key}: Q muss > 0 sein")
                if key.startswith("f") and fs and value >= fs / 2.0:
                    self.bad(f"{path}.{key}: Frequenz muss < samplerate/2 sein")
            return
        if kind == "Tilt":
            gain = self.num(p, "gain", path)
            if gain is not None and not -100.0 < gain < 100.0:
                self.bad(f"{path}.gain: muss zwischen -100 und 100 liegen")
            return
        self._freq(self.num(p, "freq", path), f"{path}.freq", fs)
        order = self.uint(p, "order", path)
        if order is None:
            return
        if kind.startswith("LinkwitzRiley") and (order % 2 or order == 0):
            self.bad(f"{path}.order: Linkwitz-Riley braucht eine gerade Ordnung > 0")
        elif order == 0:
            self.bad(f"{path}.order: Ordnung muss > 0 sein")

    def _f_gain(self, p: dict, path: str, fs) -> None:
        self.keys(p, path, ("gain",), ("inverted", "mute", "scale"))
        self.boolean(p, "inverted", path)
        self.boolean(p, "mute", path)
        self.choice(p, "scale", path, GAIN_SCALES)
        gain = self.num(p, "gain", path)
        if gain is None:
            return
        if p.get("scale") in (None, "dB"):
            if not -150.0 <= gain <= 150.0:
                self.bad(f"{path}.gain: muss zwischen -150 und +150 dB liegen")
        elif not -10.0 <= gain <= 10.0:
            self.bad(f"{path}.gain: linear muss zwischen -10 und +10 liegen")

    def _f_volume(self, p: dict, path: str, fs) -> None:
        self.keys(p, path, ("fader",), ("ramp_time", "limit"))
        self.choice(p, "fader", path, VOLUME_FADERS)
        self.num(p, "limit", path)
        ramp = self.num(p, "ramp_time", path)
        if ramp is not None and ramp < 0:
            self.bad(f"{path}.ramp_time: darf nicht negativ sein")

    def _f_loudness(self, p: dict, path: str, fs) -> None:
        self.keys(p, path, ("reference_level",), ("high_boost", "low_boost", "fader", "attenuate_mid"))
        self.choice(p, "fader", path, LOUDNESS_FADERS)
        self.boolean(p, "attenuate_mid", path)
        ref = self.num(p, "reference_level", path)
        if ref is not None and not -100.0 <= ref <= 20.0:
            self.bad(f"{path}.reference_level: muss zwischen -100 und 20 liegen")
        for key in ("high_boost", "low_boost"):
            boost = self.num(p, key, path)
            if boost is not None and not 0.0 <= boost <= 20.0:
                self.bad(f"{path}.{key}: muss zwischen 0 und 20 liegen")

    def _f_delay(self, p: dict, path: str, fs) -> None:
        self.keys(p, path, ("delay",), ("unit", "subsample"))
        self.choice(p, "unit", path, TIME_UNITS)
        self.boolean(p, "subsample", path)
        delay = self.num(p, "delay", path)
        if delay is not None and delay < 0:
            self.bad(f"{path}.delay: darf nicht negativ sein")

    def _f_limiter(self, p: dict, path: str, fs) -> None:
        self.keys(p, path, (), ("soft_clip", "clip_limit"))
        self.boolean(p, "soft_clip", path)
        self.num(p, "clip_limit", path)

    # -- mixers -------------------------------------------------------------------------

    def mixer(self, name: str, mdef) -> None:
        path = f"mixers.{name}"
        if not self.keys(mdef, path, ("channels", "mapping"), ("description", "labels")):
            return
        self.string(mdef, "description", path)
        self.labels(mdef, path)
        ch = mdef["channels"]
        if not self.keys(ch, f"{path}.channels", ("in", "out")):
            return
        n_in = self.uint(ch, "in", f"{path}.channels", nonzero=True)
        n_out = self.uint(ch, "out", f"{path}.channels", nonzero=True)
        if not isinstance(mdef["mapping"], list):
            self.read.append(f"{path}.mapping: Liste erwartet")
            return
        seen_dest: list[int] = []
        for i, mapping in enumerate(mdef["mapping"]):
            mpath = f"{path}.mapping[{i}]"
            if not self.keys(mapping, mpath, ("dest", "sources"), ("mute",)):
                continue
            self.boolean(mapping, "mute", mpath)
            dest = self.uint(mapping, "dest", mpath)
            if dest is not None and n_out is not None:
                if dest >= n_out:
                    self.bad(f"{mpath}: Zielkanal {dest} gibt es nicht (höchstens {n_out - 1})")
                if dest in seen_dest:
                    self.bad(f"{mpath}: Zielkanal {dest} kommt mehrfach vor")
                seen_dest.append(dest)
            if not isinstance(mapping["sources"], list):
                self.read.append(f"{mpath}.sources: Liste erwartet")
                continue
            seen_src: list[int] = []
            for j, src in enumerate(mapping["sources"]):
                spath = f"{mpath}.sources[{j}]"
                if not self.keys(src, spath, ("channel",), ("gain", "inverted", "mute", "scale")):
                    continue
                self.num(src, "gain", spath)
                self.boolean(src, "inverted", spath)
                self.boolean(src, "mute", spath)
                self.choice(src, "scale", spath, GAIN_SCALES)
                channel = self.uint(src, "channel", spath)
                if channel is None or n_in is None:
                    continue
                if channel >= n_in:
                    self.bad(f"{spath}: Quellkanal {channel} gibt es nicht (höchstens {n_in - 1})")
                if channel in seen_src:
                    self.bad(f"{spath}: Quellkanal {channel} kommt für dieses Ziel mehrfach vor")
                seen_src.append(channel)

    # -- pipeline -----------------------------------------------------------------------

    def pipeline(self, conf: dict, n_cap: int | None, n_play: int | None) -> None:
        steps = conf.get("pipeline")
        filters = conf.get("filters") if isinstance(conf.get("filters"), dict) else {}
        mixers = conf.get("mixers") if isinstance(conf.get("mixers"), dict) else {}
        processors = conf.get("processors") if isinstance(conf.get("processors"), dict) else {}
        channels = n_cap
        if steps is not None and not isinstance(steps, list):
            self.read.append("pipeline: Liste erwartet")
            return
        for i, step in enumerate(steps or []):
            path = f"pipeline[{i}]"
            if not isinstance(step, dict):
                self.read.append(f"{path}: Wörterbuch erwartet")
                continue
            kind = step.get("type")
            if kind == "Mixer":
                if not self.keys(step, path, ("type", "name"), ("description", "bypassed")):
                    continue
                self._step_common(step, path)
                self.string(step, "name", path)
                if step.get("bypassed"):
                    continue
                mixer = mixers.get(step["name"])
                if not isinstance(mixer, dict):
                    self.bad(f"{path}: Mixer '{step['name']}' gibt es nicht")
                    continue
                ch = mixer.get("channels") if isinstance(mixer.get("channels"), dict) else {}
                if channels is not None and ch.get("in") != channels:
                    self.bad(f"{path}: Mixer '{step['name']}' erwartet {ch.get('in')} Eingangskanäle, "
                             f"an dieser Stelle sind es {channels}")
                channels = ch.get("out") if isinstance(ch.get("out"), int) else None
            elif kind == "Filter":
                if not self.keys(step, path, ("type", "names"), ("channels", "description", "bypassed")):
                    continue
                self._step_common(step, path)
                names, chans = step["names"], step.get("channels")
                if not isinstance(names, list) or any(not isinstance(x, str) for x in names):
                    self.read.append(f"{path}.names: Liste aus Filternamen erwartet")
                    continue
                if chans is not None and (not isinstance(chans, list) or any(
                        isinstance(c, bool) or not isinstance(c, int) or c < 0 for c in chans)):
                    self.read.append(f"{path}.channels: Liste aus Kanalnummern erwartet")
                    continue
                if step.get("bypassed"):
                    continue
                for c in chans or []:
                    if channels is not None and c >= channels:
                        self.bad(f"{path}: Kanal {c} gibt es an dieser Stelle nicht")
                if chans and len(set(chans)) != len(chans):
                    self.bad(f"{path}: ein Kanal kommt mehrfach vor")
                for name in names:
                    if name not in filters:
                        self.bad(f"{path}: Filter '{name}' gibt es nicht")
            elif kind == "Processor":
                if not self.keys(step, path, ("type", "name"), ("description", "bypassed")):
                    continue
                self._step_common(step, path)
                if not step.get("bypassed") and step["name"] not in processors:
                    self.bad(f"{path}: Processor '{step['name']}' gibt es nicht")
            else:
                self.read.append(f"{path}.type: unbekannter Schritt {kind!r}")
        if channels is not None and n_play is not None and channels != n_play:
            self.bad(f"Die Pipeline liefert {channels} Kanäle, das Ausgabegerät hat {n_play}")

    def _step_common(self, step: dict, path: str) -> None:
        self.string(step, "description", path)
        self.boolean(step, "bypassed", path)

    # -- alles --------------------------------------------------------------------------

    def run(self, conf) -> None:
        if not self.keys(conf, "Konfiguration", ("devices",),
                         ("title", "description", "mixers", "filters", "processors", "pipeline")):
            if not isinstance(conf, dict):
                return
        self.string(conf, "title", "Konfiguration")
        self.string(conf, "description", "Konfiguration")
        fs, n_cap, n_play = self.devices(conf.get("devices"))
        for key in ("mixers", "filters", "processors"):
            if conf.get(key) is not None and not isinstance(conf[key], dict):
                self.read.append(f"{key}: Wörterbuch erwartet")
        if isinstance(conf.get("processors"), dict) and conf["processors"]:
            self.read.append("processors: Processors prüft dieser Prüfer nicht")
        if isinstance(conf.get("filters"), dict):
            for name, fdef in conf["filters"].items():
                self.filter(name, fdef, fs)
        if isinstance(conf.get("mixers"), dict):
            for name, mdef in conf["mixers"].items():
                self.mixer(name, mdef)
        self.pipeline(conf, n_cap, n_play)


def check_split(conf) -> tuple[list[str], list[str]]:
    """(Fehler beim Einlesen, Fehler bei der Prüfung) – beide leer = CamillaDSP nimmt die Konfig an."""
    c = _Check()
    c.run(conf)
    return c.read, c.invalid


def check(conf) -> list[str]:
    """Alle Fehler als Texte; leere Liste = gültig."""
    read, invalid = check_split(conf)
    return read + invalid


def validate(conf) -> None:
    errors = check(conf)
    if errors:
        raise SchemaError("; ".join(errors))
